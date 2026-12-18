"""Synthetic dated schedules. The domain clock is separate from authentication."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from copy import deepcopy
import asyncio
import httpx
import pytest

from api import planner
from api.auth import csrf
from api.main import create
from api.store import sql, Problem
from test_stage2 import command, COURSE, START
from test_stage3 import school, apply, items

LATER="2027-02-08"


def week(a,day=START,token=None):
    return command(a,"plan",dict(day=day),token)["plan"]


def note(kind,target,body,done=False):
    return dict(kind=kind,target=target,body=body,done=done)


def write(a,*edits,**kw):
    return command(a,"write",dict(day=START,edits=list(edits)),**kw)["plan"]


def task(a,action,ident="",body="",day=START,**kw):
    return command(a,"task",dict(day=day,task=ident,action=action,body=body),**kw)["plan"]["tasks"]


def find(a,q="",token=None):
    return command(a,"find",dict(query=q),token)["matches"]


def transfer(a,source,dest,action="copy",confirmed=True,overwrite=False,**kw):
    return command(a,"transfer",dict(day=START,source=source,target=dest,
                   action=action,confirmed=confirmed,overwrite=overwrite),**kw)


@pytest.fixture
def journal(school):
    a=school
    apply(a)
    a.eid=items(a)[0]["id"]
    a.next=items(a,LATER)[0]["id"]
    a.body="  **Fictional**\nÉarth <b>safe</b>  "
    write(a,note("lesson",a.eid,a.body,True))
    a.nid=find(a)[0]["id"]
    return a


def test_day_week_and_search(journal):
    a=journal
    state=write(a,note("day",START,"General"),note("pad",START,"Meeting"))
    assert state==week(a)
    assert [x["info"]["day"] for x in state["days"]]==["2027-01-"+str(i) for i in range(25,32)]
    assert state["days"][0]["entries"][0]["id"]==a.eid
    assert state["days"][0]["entries"][1]["kind"]=="Break"
    assert week(a,"2027-01-26")["nextDay"]=="2027-01-27"
    assert not find(a,"General") and not find(a,"Meeting")
    n,=find(a,"éARTH")
    assert n["done"] and n["body"]==a.body and n["id"]==a.nid
    assert find(a,"Lab 1")==[n]
    assert all(a.year["id"] in row["years"] for row in state["notes"])
    assert not week(a,LATER)["notes"]


def test_time_room_and_cancel(journal):
    a=journal
    command(a,"dated",dict(id=a.eid,action="Change",start="13:00",end="13:45",
                           entry=dict(kind="Class",course=a.cid,room=a.second)))
    a.instant=START+"T11:00"
    other=command(a,"class",dict(COURSE,name="Other"))["changed"]
    command(a,"class",dict(COURSE,id=other,name="Renamed"))
    n,=find(a,"Lab 2")
    assert n["occurrence"]==a.eid and n["id"]==a.nid and n["context"]["start"]=="13:00"
    assert not n["detached"] and not n["context"]["retired"]
    command(a,"dated",dict(id=a.eid,action="Cancel"))
    assert find(a)[0]["context"]["cancelled"] and find(a)[0]["body"]==a.body


@pytest.mark.parametrize("reason",["class","archive","calendar","clear","dated","swap"])
def test_preserve_then_resolve(journal,reason):
    a=journal
    other=command(a,"class",dict(COURSE,name="Other"))["changed"]
    if reason=="class":
        apply(a,data=dict(a.plan,slots=[dict(a.slot,course=other)]))
    elif reason=="dated":
        command(a,"dated",dict(id=a.eid,action="Change",entry=dict(kind="Class",course=other,room=a.room),
                              start="09:00",end="09:50"))
    elif reason=="archive":
        apply(a,"class",dict(COURSE,id=a.cid,status="Archived"))
    elif reason=="calendar":
        y=deepcopy(a.year)
        y["exceptions"].append(dict(day=START,kind="Holiday",label="Closed"))
        apply(a,"calendar",dict(years=[y]))
    elif reason=="swap":
        r=dict(kind="Meeting",label="Review",cycle=1,weekday=3,period=a.slot["period"])
        apply(a,data=dict(a.plan,slots=[a.slot,r]))
        apply(a,data=dict(a.plan,slots=[dict(a.slot,weekday=3),dict(r,weekday=0)]))
    else:
        apply(a,data=dict(a.plan,slots=[]))
    n,=find(a)
    assert n["detached"] and n["context"]["course"]==a.cid and n["body"]==a.body
    assert not [v for v in week(a)["notes"] if not v["detached"]]
    if reason in ("class","dated","swap"):
        with pytest.raises(Problem):transfer(a,a.nid,a.eid,"move",False)
        assert find(a)==[n]
        transfer(a,a.nid,a.eid,"move")
        new,=find(a)
        assert new["id"]!=a.nid and not new["detached"] and new["body"]==a.body
        assert not new["done"]


def test_copy_move_and_overwrite(journal):
    a=journal
    transfer(a,a.nid,a.next)
    assert len(find(a))==2
    write(a,note("lesson",a.next,"Keep me"))
    before=find(a)
    for dest in (a.eid,a.next,"foreign"):
        with pytest.raises(Problem):transfer(a,a.nid,dest,"move")
        assert find(a)==before
    transfer(a,a.nid,a.next,"move",overwrite=True)
    n,=find(a)
    assert n["occurrence"]==a.next and n["body"]==a.body
    assert week(a)["notes"][0]["done"]


def test_scratch_copy_forward(school):
    a=school
    p,=write(a,note("pad",START,"Original"))["notes"]
    write(a,note("pad",LATER,"Next"))
    for dest in (START,LATER,"2027-02-09"):
        with pytest.raises(Problem):transfer(a,p["id"],dest)
    with pytest.raises(Problem):transfer(a,p["id"],LATER,"move",overwrite=True)
    assert week(a,LATER)["notes"][0]["body"]=="Next"
    transfer(a,p["id"],LATER,overwrite=True)
    assert week(a,LATER)["notes"][0]["body"]=="Original" and week(a)["notes"]==[p]


def test_weekly_projection_and_history(school):
    a=school
    a.instant=START+"T12:00"
    t,=task(a,"add",body="First")
    first=t["task"]
    second=task(a,"add",body="Second")[1]["task"]
    task(a,"edit",second,"Revised")
    rows=task(a,"up",second)
    assert [r["body"] for r in rows]==["Revised","First"]
    task(a,"down",second)
    assert task(a,"complete",second)[1]["completed"]==START
    task(a,"reopen",second)
    prior=task(a,"complete",second)
    for day in ["2027-02-01","2027-02-08","2027-04-05","2027-12-27","2028-01-03"]:
        a.instant=day+"T01:00"
        for _ in range(2):
            active,=week(a,day)["tasks"]
            assert active["task"]==first and not active["completed"]
    assert week(a)["tasks"]==prior
    assert task(a,"delete",first,day=day)[0]["deleted"]
    a.instant="2028-01-17T08:30"
    assert not week(a,"2028-01-17")["tasks"]
    assert week(a,LATER)["tasks"]==[prior[0]]
    with pytest.raises(Problem):task(a,"edit",first,"Rewrite past")


def test_cross_year_week(school):
    a=school
    y=deepcopy(a.year)
    later=dict(name="2028",start="2028-01-01",end="2028-03-31",days=[0],length=1,
               anchor="2028-01-01",terms=[dict(name="One",start="2028-01-03",end="2028-02-04")],
               periods=[dict(kind="Lesson",name="P1",start="08:00",end="09:00")],exceptions=[])
    years=command(a,"calendar",dict(years=[y,later]))["calendar"]["years"]
    day="2027-12-27"
    a.instant="2027-12-31T15:00"
    task(a,"add",body="Weekly",day=day)
    write(a,note("pad",day,"Same week"))
    a.instant="2028-01-01T01:30"
    p=week(a,"2028-01-01")
    assert p["start"]==day and len(p["tasks"])==len(p["notes"])==1
    assert all(y["id"] in row["years"] for row in p["tasks"]+p["notes"] for y in years)


def test_concurrent_rollover_and_stale_save(school):
    a=school
    task(a,"add",body="One")
    a.instant=LATER+"T09:00"
    rev=command(a)["revision"]
    tokens=[a.ta,a.login("alice",a.pw)]
    barrier=Barrier(2)
    def write_one(t):
        row,=week(a,LATER,t)["tasks"]
        barrier.wait(timeout=5)
        try:task(a,"complete",row["task"],day=LATER,token=t,rev=rev)
        except Problem as e:return e.status
        return 200
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(write_one,tokens))==[200,409]
    assert len(week(a,LATER)["tasks"])==1
    with pytest.raises(Problem):write(a,note("day",START,"stale"),rev=rev)


@pytest.mark.parametrize("who",["tb","token"])
def test_foreign_owner(journal,who):
    a=journal
    other=getattr(a,who)
    t,=task(a,"add",body="Secret")
    assert not week(a,token=other)["tasks"] and not find(a,token=other)
    with pytest.raises(Problem):task(a,"delete",t["task"],token=other)
    with pytest.raises(Problem):write(a,note("lesson",a.eid,"Wrong"),token=other)
    with pytest.raises(Problem):transfer(a,a.nid,a.next,token=other)
    assert find(a)[0]["body"]==a.body


def test_revocation_and_atomic_failure(journal,monkeypatch):
    a=journal
    before=week(a)
    with pytest.raises(Problem):write(a,note("pad",START,"First"),note("lesson","missing","Other"))
    assert week(a)==before
    orig=planner.save_version
    def revoke(*args):
        orig(*args)
        a.manage(a.access,a.alice,"disabled")
    monkeypatch.setattr(planner,"save_version",revoke)
    with pytest.raises(Problem):write(a,note("lesson",a.eid,"Not allowed"))
    a.manage(a.access,a.alice,"active")
    a.ta=a.login("alice",a.pw)
    assert week(a)==before


@pytest.mark.parametrize("single",[True,False])
def test_backup_restore_planner(journal,single):
    a=journal
    task(a,"add",body="Return")
    before=write(a,note("day",START,"Today"),note("pad",START,"Week"))
    ident=a.backup(a.alice) if single else a.backup()
    write(a,note("lesson",a.eid,"Changed"))
    if single:a.restore(ident,a.alice,a.pw)
    else:a.restore(ident)
    a.ta=a.login("alice",a.pw)
    assert week(a)==before and find(a)[0]["id"]==a.nid


def test_http_protections(journal):
    a=journal
    origin="https://127.0.0.1:19441"
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create(a,origin)),base_url=origin) as c:
            login=await c.post("/api/login",json=dict(login="alice",password=a.pw),headers={"Origin":origin})
            proof=login.json()["csrf"]
            for op,data in [("plan",dict(day=START)),("find",dict(query="")),("write",dict(day=START,edits=[note("pad",START,"x")]))]:
                body=dict(op=op,data=data,revision=command(a)["revision"])
                assert (await c.post("/api/studio",json=body,headers={"Origin":origin})).status_code==403
                res=await c.post("/api/studio",json=body,headers={"Origin":origin,"X-CSRF-Token":proof})
                assert res.status_code==200 and res.headers["cache-control"]=="no-store"
                assert res.headers["x-daybook-owner"]==a.alice
    asyncio.run(run())


def test_stale_destination_and_pad_retry(journal):
    a=journal
    original=command(a)["revision"]
    write(a,note("lesson",a.next,"Changed"),note("pad",START,"Latest"))
    before=week(a)
    with pytest.raises(Problem) as caught:
        transfer(a,a.nid,a.next,"move",overwrite=True,rev=original)
    assert caught.value.status==409
    with pytest.raises(Problem):write(a,note("pad",START,"Old"),rev=original)
    assert week(a)==before and find(a,"Changed")[0]["occurrence"]==a.next
