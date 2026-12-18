"""S7-01. Independent cross-week cases extended with conflicts and forward checks."""
import pytest
from api import planner,weekly,years
from api.auth import csrf
from api.store import sql,Problem
from test_stage7 import FIRST,commit,populated,send,setup,snap
from test_stage3 import school
from test_stage5 import book

MON="2027-12-27"


def read(a,key,day=FIRST):
    return send(a,key,"plan",dict(day=day))["plan"]


def pad(a,key,text):
    return send(a,key,"write",dict(day=FIRST,edits=[dict(kind="pad",target=MON,body=text)]))


@pytest.mark.parametrize("carry",[True,False])
def test_single_ledger(populated,carry):
    a=populated
    pad(a,"","source")
    key=commit(a,setup(a,tasks=carry))
    initial=read(a,"")
    assert initial["weekTasks"]==read(a,key)["weekTasks"]
    assert any(t["completed"] for t in initial["weekTasks"])
    t=next(t for t in initial["weekTasks"] if t["body"]=="Carry me")
    pad(a,key,"new")
    assert read(a,"")["notes"]==read(a,key)["notes"]
    assert read(a,key)["notes"][0]["id"]==initial["notes"][0]["id"]
    old=snap(a)["revision"]
    data=dict(action="edit",task=t["task"],day=FIRST,body="edited")
    send(a,key,"task",data)
    with pytest.raises(Problem):send(a,"","task",data,revision=old)
    assert read(a,key)["weekTasks"]==read(a,"")["weekTasks"]
    def projected(w,u):
        years.select(w,key)
        return dict(items=planner.tasks(w,"2028-01-03","2028-01-03"))
    future=a.teaching(a.ta,None,False,projected)["items"]
    assert [r["body"] for r in future]==(["edited"] if carry else [])
    send(a,"","task",dict(action="delete",day=FIRST,task=t["task"]))
    assert read(a,key)["weekTasks"]==read(a,"")["weekTasks"]
    assert any(r["deleted"] for r in read(a,key)["weekTasks"])
    assert not a.teaching(a.ta,None,False,projected)["items"]
    with pytest.raises(Problem):send(a,key,"plan",dict(day=FIRST),token=a.tb)


def test_existing_divergence(populated):
    a=populated
    pad(a,"","old text")
    key=commit(a,setup(a,tasks=True))
    task=read(a,key)["tasks"][0]
    def legacy(w,u):
        from api.studio import current
        n=sql(w,"SELECT revision FROM studio").scalar_one()
        with years.within(w,key):
            planner.write_local(w,current(w),planner.Edit(kind="pad",target=MON,body="second text"),n+1)
        weekly.insert(w,dict(task,body="prior edit",revision=n+2))
        sql(w,"UPDATE studio SET revision=:r",r=n+2)
        return {}
    a.teaching(a.ta,csrf(a.ta),True,legacy)
    p=read(a,key)
    assert [n["body"] for n in p["padChoices"]]==["old text","second text"]
    assert len(p["taskChoices"][0])==2
    with pytest.raises(Problem):pad(a,"","overwrite")
    opts=dict(day=FIRST,choice=p["padChoices"][1]["id"],confirmed=True)
    with pytest.raises(Problem):send(a,key,"resolveWeek",dict(opts,confirmed=False))
    send(a,"","resolveWeek",opts)
    assert read(a,"")["notes"][0]["body"]=="second text"
    chosen=p["taskChoices"][0][0]
    send(a,key,"resolveWeek",dict(opts,task=chosen["task"],choice=str(chosen["revision"])))
    assert read(a,"")["weekTasks"]==read(a,key)["weekTasks"]
    assert any(t["body"]=="prior edit" for t in read(a,key)["weekTasks"])
    assert not read(a,key)["taskChoices"]
    def history(w,u):
        return dict(text=sql(w,"SELECT body FROM writing_versions WHERE body='old text'").scalar())
    assert a.teaching(a.ta,None,False,history)["text"]=="old text"
    a.verify()


def test_next_monday_new_year_and_copy_forward(populated):
    a=populated
    pad(a,"","December")
    info=setup(a)
    info["start"]=info["terms"][0]["start"]="2028-01-03"
    key=commit(a,info)
    def projected(w,u):
        years.select(w,key)
        return dict(rows=planner.tasks(w,"2028-01-03","2028-01-03"))
    assert not a.teaching(a.ta,None,False,projected)["rows"]
    source=read(a,"")["notes"][0]
    transfer=dict(day=FIRST,action="copy",confirmed=True,source=source["id"],target="2028-01-03")
    send(a,key,"transfer",transfer)
    copied=read(a,"","2028-01-03")["notes"][0]
    assert copied["body"]=="December" and copied["id"]!=source["id"]
    with pytest.raises(Problem):send(a,"","transfer",transfer)


def test_reconciliation_failure_preserves_both_records(populated,monkeypatch):
    a=populated
    key=commit(a,setup(a,tasks=True))
    task=read(a,key)["tasks"][0]
    def diverge(w,u):
        n=sql(w,"SELECT revision FROM studio").scalar_one()
        weekly.insert(w,dict(task,body="Previous entry",revision=n+1))
        sql(w,"UPDATE studio SET revision=revision+1")
        return {}
    a.teaching(a.ta,csrf(a.ta),True,diverge)
    before=read(a,key)["taskChoices"]
    assert len(before[0])==2
    data=dict(day=FIRST,task=task["task"],choice=str(task["revision"]),confirmed=True)
    original=weekly.insert
    def interrupted(w,item):
        if item["revision"]>before[0][0]["revision"]:raise RuntimeError("Synthetic interruption")
        return original(w,item)
    with monkeypatch.context() as m:
        m.setattr(weekly,"insert",interrupted)
        with pytest.raises(RuntimeError):send(a,key,"resolveWeek",data)
    assert read(a,"")["taskChoices"]==before
    send(a,key,"resolveWeek",data)
    assert not read(a,key)["taskChoices"]
    with pytest.raises(Problem):send(a,"","resolveWeek",data)
