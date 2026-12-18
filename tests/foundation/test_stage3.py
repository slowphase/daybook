"""Fictional schedules. Freeze the civil clock independently of authentication."""
from datetime import datetime
from copy import deepcopy
import pytest
from api import studio,timetable as tt
from api.auth import csrf
from api.store import Problem,sql
from test_stage2 import YEAR,COURSE,B,START,command


@pytest.fixture
def school(app,monkeypatch):
    a=app
    a.instant="2027-01-24T13:00"
    monkeypatch.setattr(tt,"clock",lambda c:datetime.fromisoformat(a.instant))
    monkeypatch.setattr(studio,"today",lambda c:a.instant[:10])
    a.cid=command(a,"class",COURSE)["changed"]
    state=command(a,"calendar",dict(years=[dict(YEAR,alternatives=[B])]))
    a.year=state["calendar"]["years"][0]
    a.room,a.second=[x["id"] for x in state["rooms"]]
    a.slot=dict(cycle=1,weekday=0,period=a.year["periods"][0]["id"],kind="Class",course=a.cid,room=a.room)
    a.plan=dict(year=a.year["id"],slots=[a.slot])
    return a


def post(a,op,data,proof="",token=None,rev=None):
    token=token or a.ta
    rev=command(a,token=token)["revision"] if rev is None else rev
    return a.teaching(token,csrf(token),True,lambda w,u:studio.execute(w,
        studio.Command(op=op,revision=rev,data=data,confirm=proof),token))


def apply(a,op="timetable",data=None):
    data=data or a.plan
    state=command(a)
    review=post(a,op,data)["review"]
    assert state==command(a)
    return post(a,op,data,review["ticket"])


def items(a,d=START):
    return [x for x in command(a,"agenda",dict(day=d))["entries"] if "id" in x]


@pytest.mark.parametrize("n",[1,2,3])
def test_cycles(school,n):
    a=school
    y=dict(a.year,length=n,alternatives=[] if n==1 else a.year["alternatives"])
    command(a,"calendar",dict(years=[y]))
    slots=[dict(a.slot,cycle=i+1,weekday=1) for i in range(n)]
    apply(a,data=dict(a.plan,slots=slots))
    assert not items(a,"2027-01-26")
    assert items(a,"2027-02-02")[0]["cycle"]==1
    assert items(a,"2027-02-09")[0]["cycle"]==2%n+1
    assert not items(a,"2027-03-30")
    assert items(a,"2027-04-13")[0]["cycle"]==11%n+1


def test_alternate_and_room(school):
    a=school
    p=a.year["alternatives"][0]["periods"]
    slots=[a.slot,dict(a.slot,weekday=2,cycle=2,period=p[0]["id"],room=a.second),
           dict(kind="Duty",label="Oval",weekday=2,cycle=2,period=p[2]["id"])]
    state=apply(a,data=dict(a.plan,slots=slots))
    assert state["nextDay"]==START and state["agenda"]["entries"][0]["room"]==a.room
    assert [(e["label"],e["start"]) for e in command(a,"agenda",dict(day="2027-02-03"))["entries"]]==[
        ("7P","08:30"),("Break","09:20"),("Oval","09:40")]
    assert items(a,"2027-02-03")[0]["room"]==a.second
    for slot in (a.slot,dict(a.slot,cycle=3),dict(a.slot,weekday=2,cycle=2),
                 dict(a.slot,period=p[1]["id"]),dict(a.slot,room="absent")):
        with pytest.raises(Problem):post(a,"timetable",dict(a.plan,slots=slots+[slot]))


def test_dated_priority(school):
    a=school
    apply(a)
    orig=items(a)[0]
    other=items(a,"2027-02-08")
    d=dict(id=orig["id"],action="Change",entry=dict(kind="Class",course=a.cid,room=a.second),
           start="08:00",end="09:20")
    for bad in (dict(end="09:55"),dict(start="09:40"),dict(end="24:00")):
        with pytest.raises(Problem):command(a,"dated",dict(d,**bad))
    command(a,"dated",d)
    assert items(a)[0]["room"]==a.second and items(a,"2027-02-08")==other
    assert command(a)["templates"][a.year["id"]][0]["room"]==a.room
    new=command(a,"class",dict(COURSE,name="8X"))["changed"]
    command(a,"dated",dict(d,entry=dict(d["entry"],course=new)))
    assert items(a)[0]["label"]=="8X"
    command(a,"dated",dict(id=d["id"],action="Cancel"))
    apply(a)
    assert items(a)[0]["cancelled"]
    command(a,"dated",dict(id=d["id"],action="Reset"))
    assert items(a)==[orig]


def test_history_and_reconcile(school):
    a=school
    apply(a)
    orig=items(a)
    later=items(a,"2027-02-08")[0]
    a.instant="2027-01-26T09:00"
    y=deepcopy(a.year)
    y["periods"][0]["start"]="08:15"
    apply(a,"calendar",dict(years=[y]))
    assert items(a,"2027-02-08")[0]["id"]==later["id"]
    apply(a,"class",dict(COURSE,id=a.cid,name="New"))
    assert items(a,"2027-02-08")[0]["label"]=="New"
    del y["periods"][0]["id"]
    config=dict(years=[y])
    result=post(a,"calendar",config)["review"]
    assert result["removed"] and "retired" in result["changes"][0][-1]
    apply(a,"calendar",config)
    assert items(a)==orig
    assert items(a,"2027-02-08")[0]["retired"]
    with pytest.raises(Problem):command(a,"dated",dict(id=orig[0]["id"],action="Cancel"))


def test_ownership_and_review(school):
    a=school
    ticket=post(a,"timetable",a.plan)["review"]["ticket"]
    for token in (a.tb,a.token,a.login("alice",a.pw)):
        with pytest.raises(Problem):post(a,"timetable",a.plan,ticket,token)
    with pytest.raises(Problem):post(a,"timetable",dict(a.plan,slots=[]),ticket)
    revision=command(a)["revision"]
    apply(a)
    with pytest.raises(Problem):post(a,"timetable",a.plan,ticket,rev=revision)
    for token in (a.tb,a.token):
        assert not command(a,token=token)["templates"]
        with pytest.raises(Problem):command(a,"dated",dict(id=items(a)[0]["id"],action="Cancel"),token)


def test_rollback(school,monkeypatch):
    a=school
    before=command(a)
    real=tt.persist
    def fail(*args):
        real(*args)
        raise OSError("simulated storage fault")
    monkeypatch.setattr(tt,"persist",fail)
    with pytest.raises(OSError):apply(a)
    assert command(a)==before and not items(a)


def test_restore(school):
    a=school
    apply(a)
    orig=items(a)
    archive=a.backup()
    apply(a,data=dict(a.plan,slots=[]))
    assert items(a)[0]["retired"]
    a.restore(archive)
    a.ta=a.login("alice",a.pw)
    assert items(a)==orig


def test_room_removal_override_review_and_cancel_reappearance(school):
    a=school
    apply(a)
    orig=items(a)[0]
    command(a,"dated",dict(id=orig["id"],action="Change",
        entry=dict(kind="Class",course=a.cid,room=a.second),start="08:00",end="09:20"))
    data=dict(COURSE,id=a.cid,rooms=["Lab 1"])
    assert post(a,"class",data)["review"]["removed"]
    assert items(a)[0]["room"]==a.second
    apply(a,"class",data)
    assert items(a)[0]==orig
    command(a,"dated",dict(id=orig["id"],action="Cancel"))
    apply(a,data=dict(a.plan,slots=[]))
    apply(a)
    e=items(a)[0]
    assert e["cancelled"] and not e["retired"] and e["id"]==orig["id"]


def test_started_lesson_watermark_and_room_history(school):
    a=school
    apply(a)
    orig=items(a)
    a.instant=START+"T09:05"
    apply(a,"class",dict(COURSE,id=a.cid,rooms=["Lab 2"]))
    a.instant=START+"T08:05"
    with pytest.raises(Problem):command(a,"dated",dict(id=orig[0]["id"],action="Cancel"))
    assert items(a)==orig


def test_independent_teachers_and_individual_restore(school):
    a=school
    apply(a)
    b=command(a,"class",dict(COURSE,name="Other"),a.tb)
    y=command(a,"calendar",dict(years=[YEAR]),a.tb)["calendar"]["years"][0]
    plan=dict(year=y["id"],slots=[dict(a.slot,course=b["changed"],period=y["periods"][0]["id"],room=b["rooms"][0]["id"])])
    proof=post(a,"timetable",plan,token=a.tb)["review"]["ticket"]
    before=post(a,"timetable",plan,proof,a.tb)
    assert before["agenda"]["entries"][0]["label"]=="Other"
    orig=items(a)
    backup=a.backup(a.alice)
    apply(a,data=dict(a.plan,slots=[]))
    a.restore(backup,a.alice,a.pw)
    a.ta=a.login("alice",a.pw)
    assert items(a)==orig and command(a,token=a.tb)==before


def test_regeneration_rollback_on_session_revocation(school,monkeypatch):
    a=school
    real=tt.persist
    def revoke(*args):
        real(*args)
        a.manage(a.access,a.alice,"disabled")
    monkeypatch.setattr(tt,"persist",revoke)
    with pytest.raises(Problem):apply(a)
    a.manage(a.access,a.alice,"active")
    a.ta=a.login("alice",a.pw)
    assert not items(a) and not command(a)["templates"]


def test_holiday_reversal_and_changed_bells(school):
    a=school
    apply(a)
    orig=items(a)[0]
    y=deepcopy(a.year)
    y["exceptions"].append(dict(day=START,kind="Holiday",label="Closed"))
    apply(a,"calendar",dict(years=[y]))
    assert items(a)[0]["retired"] and command(a)["nextDay"]=="2027-01-27"
    apply(a,"calendar",dict(years=[a.year]))
    assert items(a)==[orig]
    command(a,"dated",dict(id=orig["id"],action="Change",entry=dict(kind="Meeting",label="Group"),
                            start="10:00",end="11:00"))
    y=deepcopy(a.year)
    y["periods"][1]["end"]="10:30"
    with pytest.raises(Problem,match="Overlapping"):post(a,"calendar",dict(years=[y]))
    assert items(a)[0]["label"]=="Group" and command(a)["calendar"]["years"][0]==a.year


def test_overlapping_dated_entries(school):
    a=school
    y=deepcopy(a.year)
    y["periods"].append(dict(name="Two",kind="Lesson",start="10:00",end="11:00"))
    y=command(a,"calendar",dict(years=[y]))["calendar"]["years"][0]
    apply(a,data=dict(a.plan,slots=[a.slot,dict(a.slot,period=y["periods"][-1]["id"])]))
    before=items(a)
    with pytest.raises(Problem,match="Overlapping"):
        command(a,"dated",dict(id=before[0]["id"],action="Change",entry=dict(kind="Duty",label="Gate"),
                               start="10:05",end="10:30"))
    assert items(a)==before
