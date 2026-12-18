"""Plan changes in memory. Apply the reviewed diff under the studio revision lock."""
from datetime import datetime, timedelta
import hmac
import json
from typing import Literal
from zoneinfo import ZoneInfo
from pydantic import Field
from .calendar import Model, civil, describe, verify_spans, Span
from .store import require, sql, one, uid


class Entry(Model):
    kind: Literal["Class","Duty","Meeting","Non-contact","Other"]
    course: str = ""
    room: str = ""
    label: str = Field(default="",max_length=80)


class Slot(Entry):
    cycle: int
    weekday: int
    period: str


class Template(Model):
    year: str
    slots: list[Slot] = Field(max_length=1100)


class DateQuery(Model):
    day: str


class Override(Model):
    id: str
    action: Literal["Cancel","Change","Reset"]
    entry: Entry|None = None
    start: str = ""
    end: str = ""


def clock(config):
    return datetime.now(ZoneInfo(config.timezone))


def templates(w):
    return {year:json.loads(raw) for year,raw in sql(w,"SELECT year,slots FROM templates")}


def days(year):
    return set(year.days)|{civil(e.day).weekday() for e in year.exceptions if e.kind=="Teaching"}


def valid_slots(year):
    for cycle in range(1,year.length+1):
        for weekday in days(year):
            selected=max((a for a in year.alternatives if weekday in a.days and a.cycle in (0,cycle)),
                         key=lambda a:a.cycle,default=year)
            for p in selected.periods:
                if p.kind=="Lesson":
                    yield (cycle,weekday,p.id),p.name


def key(slot):
    return slot["cycle"],slot["weekday"],slot["period"]


def pairs(w):
    return {(c,r):dict(label=n,colour=k,place=p) for c,r,n,k,p in sql(w,"""
        SELECT c.id,r.id,c.name,c.colour,r.name FROM class_rooms l
        JOIN classes c ON c.id=l.course JOIN rooms r ON r.id=l.room
        WHERE l.active AND c.status='Active'""")}


def resolved(e,links):
    if e["kind"]=="Class":
        details=links.get((e["course"],e["room"]))
        require(details and not e["label"],422,"Choose an active class and one of its associated rooms.")
        return dict(e,**details)
    require(e["label"] and not e["course"] and not e["room"],422,"Give this activity a name.")
    return e


def next_day(config,start):
    for year in config.years:
        for term in year.terms:
            day=max(start,term.start)
            while day<=term.end:
                if describe(config,day)["teaching"]:
                    return day
                day=(civil(day)+timedelta(days=1)).isoformat()


def agenda(w,config,day):
    civil(day)
    raw=sql(w,"SELECT context FROM school_days WHERE day=:d",d=day).scalar()
    info=json.loads(raw) if raw else describe(config,day)
    entries=[dict(json.loads(raw),id=i) for i,raw in sql(w,
             "SELECT id,snapshot FROM occurrences WHERE day=:d",d=day)]
    filled={e["period"] for e in entries if not e["retired"]}
    for p in info.get("periods",[]):
        if p["id"] not in filled:
            entries.append(dict(start=p["start"],end=p["end"],label=p["name"],
                                kind="Break" if p["kind"]=="Break" else "Unassigned"))
    return dict(info=info,entries=sorted(entries,key=lambda e:e["start"]))


def overview(w,config,day):
    target=next_day(config,day)
    return dict(templates=templates(w),agenda=agenda(w,config,target or day),nextDay=target)


def freeze(w,*configs):
    # Persist the latest civil watermark even if the teacher later changes timezone.
    previous=sql(w,"SELECT frozen_through FROM studio").scalar_one()
    value=max(previous,*(clock(c).isoformat(timespec="minutes") for c in configs))
    sql(w,"UPDATE studio SET frozen_through=:t",t=value)
    return value


def locked(e,cutoff):
    return e["day"]+"T"+e["start"]<=cutoff


def check_times(entries,context):
    spans=[Span(name="Entry",start=e["start"],end=e["end"]) for e in entries
           if not e["cancelled"] and not e["retired"]]
    spans.extend(Span(name="Break",start=p["start"],end=p["end"])
                 for p in context.get("periods",[]) if p["kind"]=="Break")
    verify_spans(spans,"entries or breaks on "+context["day"],True)


def persist(w,changes,revision):
    from .planner import reconcile
    for (day,period),(ident,e) in changes.items():
        reconcile(w,ident,e,revision)
        raw=json.dumps(e)
        sql(w,"""INSERT INTO occurrences VALUES(:i,:d,:p,:cid,:r,:s)
            ON CONFLICT(id) DO UPDATE SET course=:cid, room=:r, snapshot=:s""",
            i=ident,d=day,p=period,cid=e["course"] or None,r=e["room"] or None,s=raw)
        sql(w,"INSERT INTO occurrence_versions VALUES(:i,:v,:s)",i=ident,v=revision,s=raw)


def override(w,config,data,rev):
    row=one(w,"SELECT day,period,snapshot FROM occurrences WHERE id=:i",i=data.id)
    require(row,404,"Lesson unavailable.")
    day,p,raw=row.values()
    e=json.loads(raw)
    cutoff=freeze(w,config)
    require(not locked(e,cutoff) and not e["retired"],409,"This entry is historical or retired.")
    if data.action=="Cancel":
        e.update(cancelled=True,override=True)
    elif data.action=="Reset":
        e=dict(e["base"],base=e["base"])
    else:
        require(data.entry,422,"Select a replacement.")
        e.update(resolved(data.entry.model_dump(),pairs(w)),start=data.start,end=data.end,
                 override=True,cancelled=False)
        if e["kind"]!="Class":
            e.pop("place",None)
            e.pop("colour",None)
    require(not locked(e,cutoff),409,"Choose a time in the future.")
    others=[json.loads(r) for r, in sql(w,
            "SELECT snapshot FROM occurrences WHERE day=:d AND id<>:i",d=day,i=data.id)]
    check_times(others+[e],describe(config,day))
    persist(w,{(day,p):(data.id,e)},rev)


def regenerate(w,old,config,command,data,token):
    tables=templates(w)
    editing=command.op=="timetable"
    if command.op=="class" and not data.id:
        return
    if not editing and not tables:
        return
    years={y.id:y for y in config.years}
    if editing:
        require(data.year in years,422,"Unknown academic year.")
        tables[data.year]=[x.model_dump() for x in data.slots]
    links=pairs(w)
    # Never unlock history by moving the timezone west.
    cutoff=freeze(w,config,old)
    start=cutoff[:10]
    existing={(d,p):(i,json.loads(raw)) for i,d,p,raw in sql(w,
        "SELECT id,day,period,snapshot FROM occurrences WHERE day>=:d",d=start)}
    changes={}
    contexts={}
    removed=[]
    targets={}
    for ident,slots in tables.items():
        y=years.get(ident)
        allowed=dict(valid_slots(y)) if y else {}
        seen={}
        kept=[]
        for slot in slots:
            k=key(slot)
            if k not in allowed or (slot["kind"]=="Class" and (slot["course"],slot["room"]) not in links):
                require(not editing,422,"Period, weekday, cycle or class-room link unavailable.")
                removed.append(f'{y.name if y else "Removed year"} · {chr(64+k[0])} · {["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][k[1]]} · {allowed.get(k,"removed period")}')
                continue
            require(k not in seen,422,"Two entries use the same period.")
            seen[k]=resolved(slot,links)
            kept.append(slot)
        tables[ident]=kept
        if not y:continue
        d=civil(max(start,y.start))
        while d.isoformat()<=y.end:
            day=d.isoformat()
            info=describe(config,day)
            if info["teaching"]:
                contexts[day]=info
                for p in info["periods"]:
                    slot=seen.get((ord(info["cycle"])-64,d.weekday(),p["id"]))
                    if slot:
                        targets[day,p["id"]]=dict(slot,day=day,start=p["start"],end=p["end"],
                            periodName=p["name"],cancelled=False,retired=False,override=False,
                            term=info["term"],week=info["week"],timezone=config.timezone)
            d+=timedelta(days=1)
    require(len(targets)<=30000,422,"Reduce future timetable size to 30,000 entries.")
    summary=[]
    active={}
    for k in sorted(existing.keys()|targets.keys()):
        i,prev=existing.get(k,(None,None))
        base=targets.get(k)
        if prev and locked(prev,cutoff):
            new=prev
        elif base and prev and prev["override"] and (not prev["course"] or (prev["course"],prev["room"]) in links):
            # A valid exception can still be upcoming after its recurring start.
            new=dict(prev,base=base,retired=False)
            if prev["course"]:
                new.update(links[prev["course"],prev["room"]])
        elif not base or locked(base,cutoff):
            if not prev or prev["retired"]:continue
            new=dict(prev,retired=True)
        else:
            new=dict(base,base=base)
        if prev and prev["override"] and not new["override"]:
            removed.append(k[0]+" · reset unavailable dated override for "+prev["label"]+" "+prev.get("place",""))
        if not new["retired"]:
            active.setdefault(k[0],[]).append(new)
        if new!=prev:
            changes[k]=(i or uid(),new)
            def detail(x):
                if not x:return "—"
                return " ".join(filter(None,[x["start"]+"–"+x["end"],x["label"],x.get("place"),
                    "override" if x["override"] else "", "cancelled" if x["cancelled"] else "",
                    "retired" if x["retired"] else ""]))
            summary.append([k[0],detail(prev),detail(new)])
    for day,entries in active.items():
        check_times(entries,contexts.get(day) or describe(config,day))
    if editing or removed or changes or command.confirm:
        payload=json.dumps([command.op,command.revision,command.data,start,removed,summary],sort_keys=True)
        proof=hmac.digest(token.encode(),payload.encode(),"sha256").hex()
        if not command.confirm:
            return dict(review=dict(ticket=proof,removed=removed,changes=summary))
        require(hmac.compare_digest(proof,command.confirm),409,"Schedule changed. Preview again.")
    if command.op=="class" and not changes and not removed:
        return
    sql(w,"DELETE FROM templates")
    for ident,slots in tables.items():
        if ident in years:
            sql(w,"INSERT INTO templates VALUES(:y,:s)",y=ident,s=json.dumps(slots))
    sql(w,"DELETE FROM school_days WHERE day>=:d",d=start)
    if contexts:
        w.exec_driver_sql(w.info.get("academic_tables",str)("INSERT INTO school_days VALUES(?,?)"),[(d,json.dumps(v)) for d,v in contexts.items()])
    persist(w,changes,command.revision+1)
