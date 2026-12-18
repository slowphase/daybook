"""One logical weekly ledger across all academic partitions of this teacher."""
import json
from .store import sql, require
from . import planner as p


def spaces(w):
    return {"": 0, **dict(sql(w,"SELECT id,created FROM academic_spaces").all())}


def boundaries(w,week):
    from .years import catalog
    end=p.add(week,6)
    years=catalog(w)
    ids=[x["id"] for x in years if x["start"]<=end and x["end"]>=week]
    active=[x for x in years if x["space"] and x["start"]<=end]
    return ids,active[-1] if active else None


def pads(w,week):
    from .years import within
    out=[]
    for key in spaces(w):
        with within(w,key):
            row=p.latest(w,"pad",week)
            if row:out.append(dict(row,space=key))
    return out


def pad_owner(w,week):
    variants=pads(w,week)
    require(len(variants)<=1,409,"Review both scratchpads for "+week+" first.")
    return variants[0]["space"] if variants else ""


def source_pad(w,ident):
    from .years import within
    for key in spaces(w):
        with within(w,key):
            r=sql(w,p.LATEST+"WHERE n.id=:i AND n.kind='pad' AND n.detached=0",i=ident).mappings().first()
            if r:
                pad_owner(w,r["day"])
                return r


def ledger(w,week,current):
    from .years import within
    ids,active=boundaries(w,week)
    boundary=p.monday(active["start"]) if active else None
    scopes=spaces(w)
    by_task={}
    for key in scopes:
        with within(w,key):
            rows=sql(w,"""SELECT * FROM (
                SELECT *,row_number() OVER (PARTITION BY task ORDER BY monday DESC, revision DESC) AS rn
                FROM task_versions WHERE monday<=:m) WHERE rn=1""",m=week).mappings()
            for row in rows:
                item=dict(row,space=key)
                item.pop("rn")
                by_task.setdefault(row["task"],[]).append(item)
    result=[]
    conflicts=[]
    for variants in by_task.values():
        last=max(r["monday"] for r in variants)
        candidates=[r for r in variants if r["monday"]==last]
        # A reuse seed is a checkpoint of the source, never a second editable task.
        # Diverging pre-R1 copies need a teacher decision before further writes.
        candidates.sort(key=lambda r:(scopes[r["space"]],r["revision"]))
        winner=candidates[-1]
        if boundary and (week>boundary or len(ids)<2) and (last<boundary or
                last==boundary and winner["space"]!=active["space"]):
            continue
        if len(candidates)>1:
            seed=scopes[winner["space"]]
            if any(r["revision"]>seed for r in candidates[:-1]):
                conflicts.append(candidates)
                continue
        if last==week or (week<=current and not winner["deleted"] and not winner["completed"]):
            result.append(winner)
    return sorted(result,key=lambda r:(r["position"],r["task"])),conflicts


def resolve(w,data,rev):
    from .years import within
    week=p.monday(data.day)
    if not data.task:
        variants=pads(w,week)
        chosen=next((r for r in variants if r["id"]==data.choice),None)
        require(len(variants)>1 and chosen and data.confirmed,409,"Review the scratchpads again.")
        for row in variants:
            with within(w,row["space"]):
                if row!=chosen:
                    sql(w,"UPDATE writing SET detached=1 WHERE id=:i",i=row["id"])
                else:
                    p.save_version(w,row["id"],rev,row["body"],False,
                                   {"retained":[r["id"] for r in variants]})
        return
    _,issues=ledger(w,week,week)
    variants=next((rows for rows in issues if rows[0]["task"]==data.task),[])
    chosen=next((r for r in variants if str(r["revision"])==data.choice),None)
    require(chosen and data.confirmed,409,"Review the task versions again.")
    # Co-locate, without renumbering, every revision of the disputed Monday.
    # Any key collision rolls the whole relocation back.
    target=variants[-1]["space"]
    for row in variants[:-1]:
        with within(w,row["space"]):
            history=sql(w,"SELECT * FROM task_versions WHERE task=:i AND monday=:m",
                        i=data.task,m=row["monday"]).all()
        with within(w,target):
            for record in history:
                insert(w,dict(record._mapping))
        with within(w,row["space"]):
            sql(w,"DELETE FROM task_versions WHERE task=:i AND monday=:m",i=data.task,m=row["monday"])
    with within(w,target):
        insert(w,dict(chosen,revision=rev))


def insert(w,r):
    sql(w,"INSERT INTO task_versions VALUES(:task,:revision,:monday,:body,:position,:completed,:deleted,:years)",
        **{k:r[k] for k in ("task","revision","monday","body","position","completed","deleted","years")})
