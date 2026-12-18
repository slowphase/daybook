"""Transactional year rollover. Account preferences, students and revision stay shared."""
from contextlib import contextmanager
import hmac
import json
import re
from pydantic import Field
from . import planner, roster, seating, timetable
from .auth import now
from .calendar import Calendar, Model, Span, Year, bind, validate
from .store import sql, one, require, uid, valid

# Only identifiers in authored SQL are translated. Values remain bound parameters.
TABLES="""calendars classes rooms class_rooms enrolments membership templates school_days
occurrences occurrence_versions writing writing_versions task_versions assessments scores
reports report_templates report_overrides submissions layouts room_objects seating_plans
seating_selection arrangements placements""".split()
PATTERN=re.compile(r"(?<!:)\b("+"|".join(TABLES)+r")\b")


def select(w,space):
    if space:
        require(one(w,"SELECT 1 FROM academic_spaces WHERE id=:i",i=valid(space)),404,"Academic year unavailable.")
        w.info["academic_tables"]=lambda statement:PATTERN.sub(lambda m:"y"+space+"_"+m[0],statement)
    else:
        w.info.pop("academic_tables",None)
    w.info["space"]=space


@contextmanager
def within(w,space):
    previous=w.info.get("space","")
    select(w,space)
    try:
        yield
    finally:
        select(w,previous)


def catalog(w):
    from .studio import current
    result=[]
    for key in ["",*sql(w,"SELECT id FROM academic_spaces ORDER BY created").scalars()]:
        with within(w,key):
            for y in current(w).years:
                result.append(dict(space=key,id=y.id,name=y.name,start=y.start,end=y.end))
    return sorted(result,key=lambda y:y["start"])


def check_calendar(w,space,config):
    others=[x for x in catalog(w) if x["space"]!=space]
    if space:
        require([x.id for x in config.years]==[space],409,"Keep this academic year. Use Start new academic year.")
    elif others:
        require({x.id for x in config.years}=={x["id"] for x in catalog(w) if not x["space"]},
                409,"Retain earlier years and use Start new academic year.")
    for y in config.years:
        for x in others:
            require(y.end<x["start"] or y.start>x["end"],409,"Academic years overlap.")
            require(y.name.casefold()!=x["name"].casefold(),409,"Academic year name already in use.")


def verify_spaces(w):
    seating.verify(w)
    names=set(sql(w,"SELECT name FROM sqlite_master WHERE type='table'").scalars())
    for key in sql(w,"SELECT id FROM academic_spaces").scalars():
        with within(w,key):
            require(all("y"+key+"_"+t in names for t in TABLES),503,"Incomplete academic year")
            from .studio import current
            check_calendar(w,key,validate(current(w)))
            seating.verify(w)


def create_tables(w,key):
    # Clone the installed migration's empty relational structure, including
    # indexes, foreign keys and history guards. No source rows are copied.
    prefix="y"+valid(key)+"_"
    schema=list(w.exec_driver_sql("""SELECT type,name,tbl_name,sql FROM sqlite_master
        WHERE sql IS NOT NULL ORDER BY type='table' DESC,rowid"""))
    for kind,name,table,ddl in schema:
        if table not in TABLES:continue
        require(kind in ("table","trigger","index") and re.fullmatch(r"\w+",name),503)
        statement=PATTERN.sub(lambda m:prefix+m[0],ddl)
        if kind!="table":
            statement=re.sub(r"\b"+name+r"\b",prefix+name,statement,count=1)
        w.exec_driver_sql(statement)


class Setup(Model):
    source:str
    name:str=Field(min_length=1,max_length=80)
    start:str
    end:str
    terms:list[Span]=Field(min_length=1,max_length=24)
    bells:bool=False
    layouts:bool=False
    timetable:bool=False
    classes:bool=False
    enrolments:bool=False
    columns:bool=False
    policies:bool=False
    tasks:bool=False


def periods(y):
    return [p for s in [y,*y.alternatives] for p in s.periods]


def build_year(source,d,timezone):
    require(all(t.id is None for t in d.terms),422,"Enter new term dates.")
    y=Year(name=d.name,start=d.start,end=d.end,anchor=d.start,terms=d.terms,
           days=[0,1,2,3,4],length=1,exceptions=[],
           periods=[dict(name="Period 1",start="09:00",end="10:00",kind="Lesson")])
    if d.bells:
        y.days=source.days
        y.length=source.length
        y.periods=[p.model_copy(deep=True) for p in source.periods]
        y.alternatives=[a.model_copy(deep=True) for a in source.alternatives]
        for item in [*periods(y),*y.alternatives]:item.id=None
    config=Calendar(years=[y],timezone=timezone)
    return bind(validate(config),Calendar())


def rollover(w,command,d,token):
    from .studio import current
    cfg=current(w)
    src=next((y for y in cfg.years if y.id==d.source),None)
    require(src,404,"Choose a source year in this workspace.")
    all_years=catalog(w)
    require(len(all_years)<30,422,"Thirty academic years already configured.")
    require(d.start>max(y["end"] for y in all_years),409,"Start after the last academic year.")
    require(d.name.casefold() not in {x["name"].casefold() for x in all_years},409,"Duplicate year name.")
    require(not (d.enrolments or d.columns or d.timetable) or d.classes,422,
            "Choose Classes to map enrolments, columns or timetable entries.")
    require(not d.timetable or d.bells,422,"Choose Bell schedules to map timetable periods.")
    config=build_year(src,d,cfg.timezone)
    y=config.years[0]
    rev=command.revision+1
    rows=lambda statement,**kw:list(sql(w,statement,**kw).mappings())
    courses=rows("SELECT * FROM classes WHERE status='Active' ORDER BY name") if d.classes else []
    course={c['id']:uid() for c in courses}
    links=[(c,r) for c,r in sql(w,"SELECT course,room FROM class_rooms WHERE active") if c in course]
    rooms=rows("SELECT * FROM rooms ORDER BY normalized")
    layouts={r:json.loads(items) for r,items in sql(w,"""SELECT room,items FROM layouts l WHERE
             version=(SELECT max(version) FROM layouts WHERE room=l.room)""")} if d.layouts else {}
    room={r['id']:uid() for r in rooms if r['id'] in layouts or any(v==r['id'] for _,v in links)}
    members=[(c,s) for c,s in sql(w,"""SELECT course,student FROM enrolments JOIN membership
        ON enrolment=id WHERE start<=:day AND (end IS NULL OR end>:day)""",day=src.end)
        if c in course] if d.enrolments else []
    groups=[r for r in rows("SELECT * FROM assessments WHERE year=:y ORDER BY position",y=src.id)
            if r["course"] in course and not json.loads(r["definition"])["archived"]] if d.columns else []
    terms={t.id:u.id for t,u in zip(src.terms,y.terms)}
    require(all(g["term"] in terms for g in groups),422,"Provide a target term for every assessment term in order.")
    policies=rows("SELECT * FROM report_templates") if d.policies else []
    slots=timetable.templates(w).get(src.id,[]) if d.timetable else []
    bell={p.id:q.id for p,q in zip(periods(src),periods(y))}
    for slot in slots:
        require(slot["period"] in bell,409,"Unmapped timetable period.")
        slot["period"]=bell[slot["period"]]
        if slot["kind"]=="Class":
            require((slot["course"],slot["room"]) in links,409,"Resolve inactive class or room links first.")
            slot.update(course=course[slot["course"]],room=room[slot["room"]])
    allowed=dict(timetable.valid_slots(y))
    require(all(timetable.key(s) in allowed for s in slots),422,
            "A timetable slot uses an exceptional teaching day. Resolve it before reusing assignments.")
    week=planner.monday(src.end)
    tasks=[r for r in planner.tasks(w,week,week) if not r["completed"] and
           (src.id in json.loads(r["years"]) or (not json.loads(r["years"]) and r["monday"]>=planner.monday(src.start)))] if d.tasks else []
    require(len(tasks)<=500,422,"Review the source task list before carrying it forward.")
    summary=dict(classes=len(course),rooms=len(room),links=len(links),enrolments=len(members),
        layouts=len(layouts),periods=len(periods(y)),assignments=len(slots),columns=len(groups),
        policies=len(policies),tasks=len(tasks),terms=len(y.terms))
    mappings=[c["name"]+" → new class" for c in courses]
    mappings.extend(r["name"]+(" → layout only" if r["id"] in layouts else " → room name only")
                    for r in rooms if r["id"] in room)
    if d.bells:
        mappings.append(f"{src.length}-week cycle · {len(src.alternatives)} alternative schedules · anchor {y.start}")
    if d.timetable:mappings.append("Each slot keeps its cycle, weekday and corresponding period in the new schedule.")
    if d.enrolments:mappings.append(f"Enrolled on {src.end} → new membership from {y.start}")
    if d.tasks:mappings.append(f"Unfinished through {src.end} → week of {planner.monday(y.start)}")
    if d.columns:mappings.extend(a.name+" → "+b.name for a,b in zip(src.terms,y.terms))
    proof=hmac.digest(token.encode(),json.dumps([command.space,command.revision,command.data,summary,
        timetable.clock(cfg).date().isoformat()],sort_keys=True).encode(),"sha256").hex()
    if not command.confirm:return dict(preview=summary,mappings=mappings,ticket=proof)
    require(hmac.compare_digest(command.confirm,proof),409,"Review the current year again.")
    sql(w,"INSERT INTO academic_spaces VALUES(:y,:s,:r,:d,:p)",y=y.id,s=src.id,r=rev,d=d.model_dump_json(),p=proof)
    create_tables(w,y.id)
    select(w,y.id)
    sql(w,"INSERT INTO calendars VALUES(:i,:v,:t,:cid)",i=uid(),v=rev,t=now(),cid=config.model_dump_json())
    for c in courses:
        sql(w,"INSERT INTO classes VALUES(:id,:name,:subject,:year,:colour,:status)",**dict(c,id=course[c["id"]]))
    for r in rooms:
        if r["id"] not in room:continue
        rid=room[r["id"]]
        sql(w,"INSERT INTO rooms VALUES(:i,:n,:k)",i=rid,n=r["name"],k=r["normalized"])
        if r["id"] in layouts:
            items=layouts[r["id"]]
            for item in items:
                item.update(id=uid(),seats=[uid() for _ in item["seats"]])
            seating.layout(w,seating.Layout(course=uid(),room=rid,items=items),dict(layouts=[],plans=[]),rev)
    for c,r in links:
        sql(w,"INSERT INTO class_rooms VALUES(:cid,:r,1)",cid=course[c],r=room[r])
    for c,s in members:roster.join(w,course[c],s,y.start)
    for g in groups:
        obj=json.loads(g["definition"])
        obj.update(id=uid(),year=y.id,term=terms[g["term"]],course=course[g["course"]])
        for f in obj["fields"]:
            new=uid()
            if f["id"]==obj["source"]:obj["source"]=new
            f["id"]=new
        sql(w,"INSERT INTO assessments VALUES(:i,:cid,:y,:t,:p,:d)",i=obj["id"],cid=obj["course"],y=y.id,
            t=obj["term"],p=g["position"],d=json.dumps(obj))
    for r in policies:
        sql(w,"INSERT INTO report_templates VALUES(:i,:n,:p)",i=uid(),n=r["name"],p=r["policy"])
    for r in tasks:
        sql(w,"INSERT INTO task_versions VALUES(:i,:r,:m,:b,:p,NULL,0,:y)",i=r["task"],r=rev,
            m=planner.monday(y.start),b=r["body"],p=r["position"],y=json.dumps([y.id]))
    if slots:
        template=timetable.Template(year=y.id,slots=slots)
        edit=command.model_copy(update=dict(op="timetable",confirm="",data=template.model_dump()))
        review=timetable.regenerate(w,Calendar(),config,edit,template,token)
        edit.confirm=review["review"]["ticket"]
        timetable.regenerate(w,Calendar(),config,edit,template,token)
    sql(w,"UPDATE studio SET revision=:r",r=rev)
    return dict(space=y.id,revision=rev,created=summary)
