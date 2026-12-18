"""Fictional, in-memory roster input. No tracked CSV or external data."""
import asyncio
import base64
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import httpx
import pytest
from api.calendar import Calendar, describe, validate
from api.auth import csrf
from api.store import Problem,db,sql,revision,migrate,check
from api.main import create
from api import studio,roster

START="2027-01-25"
COURSE=dict(name="7P",year="Year 7",subject="Science",status="Active",colour="#DCE8F1",rooms=["Lab 1","Lab 2"])
LESSON=dict(name="One",start="09:00",end="09:50",kind="Lesson")
YEAR=dict(name="2027",start="2027-01-01",end="2027-12-31",days=[0,1,2,3,4],anchor=START,length=2,
          terms=[dict(name="Term 1",start=START,end="2027-03-26"),dict(name="Term 2",start="2027-04-12",end="2027-06-18")],
          periods=[LESSON,dict(name="Tea",kind="Break",start="09:50",end="10:00")],
          exceptions=[dict(day="2027-01-26",kind="Holiday",label="Closed"),
                      dict(day="2027-02-01",kind="Pupil-free",label="Staff"),
                      dict(day="2027-02-02",kind="Cycle",label="Change",cycle=1),
                      dict(day="2027-02-06",kind="Teaching",label="Open",cycle=1)])
ALT=dict(name="Late",days=[2],cycle=0,periods=[dict(LESSON,start="09:30")])
B=dict(name="Assembly",days=[2],cycle=2,periods=[dict(LESSON,start="08:30",end="09:15"),
    dict(kind="Break",name="Break",start="09:20",end="09:40"),dict(LESSON,start="09:40",end="11:00")])

def command(a,op=None,data=None,token=None,rev=None):
    token=token or a.ta
    def work(w,u):
        if not op:return studio.snapshot(w)
        version=sql(w,"SELECT revision FROM studio").scalar()
        return studio.execute(w,studio.Command(op=op,revision=version if rev is None else rev,data=data),token)
    return a.teaching(token,csrf(token),bool(op and op not in studio.reads),work)


@pytest.mark.parametrize("length,expected",[(1,"AAAA"),(2,"ABAB"),(3,"ABCA"),(4,"ABCD")])
def test_anchor_and_holidays(length,expected):
    cfg=validate(Calendar(years=[dict(YEAR,length=length)]))
    assert "".join(describe(cfg,(date.fromisoformat(START)+timedelta(days=7*i)).isoformat())["cycle"] for i in range(4))==expected
    assert not describe(cfg,"2027-01-26")["teaching"]
    assert not describe(cfg,"2027-02-01")["teaching"]
    assert describe(cfg,"2027-02-02")["cycle"]=="A"
    assert describe(cfg,"2027-02-03")["cycle"]==expected[1]
    assert describe(cfg,"2027-02-06")["teaching"]
    assert not describe(cfg,"2027-02-07")["teaching"]
    assert describe(cfg,"2027-03-26")["week"]==9
    assert describe(cfg,"2027-03-27")["term"]==""
    assert describe(cfg,"2027-04-12")["week"]==1
    assert describe(cfg,"2027-04-12")["cycle"]==chr(65+11%length)
    assert describe(cfg,"2027-01-24")["cycle"] is None
    assert describe(cfg,"2028-01-01")["year"]==""


@pytest.mark.parametrize("change",[
    dict(start="2027-02-29"),dict(terms=YEAR["terms"]*2),dict(days=[]),dict(days=[1,1]),dict(days=[7]),
    dict(exceptions=YEAR["exceptions"]*2),dict(anchor="bad"),dict(periods=[LESSON,LESSON]),
    dict(periods=[dict(LESSON,start="25:00")]),dict(periods=[dict(LESSON,end="08:30")]),
    dict(alternatives=[ALT,dict(ALT,name="Other")]),dict(alternatives=[dict(B,cycle=3)]),
    dict(alternatives=[dict(ALT,days=[])]),dict(alternatives=[dict(ALT,periods=[LESSON,LESSON])]),
    dict(terms=[dict(name="T",start=START,end="2028-02-01")])])
def test_calendar_conflicts(change):
    with pytest.raises(Problem):validate(Calendar(years=[dict(YEAR,**change)]))


def test_calendar_versions_bells_and_isolation(app):
    a=app
    assert command(a)["calendar"]==dict(timezone="Australia/Brisbane",years=[])
    cfg=dict(timezone="Pacific/Auckland",years=[dict(YEAR,alternatives=[ALT,B])])
    first=command(a,"calendar",cfg)
    assert a.profile(a.ta)["timezone"]=="Pacific/Auckland"
    assert command(a,token=a.tb)["calendar"]["years"]==[]
    assert command(a,token=a.token)["calendar"]["years"]==[]
    saved=command(a)["calendar"]
    y=saved["years"][0]
    ids=[p["id"] for v in [y,*y["alternatives"]] for p in v["periods"]]
    assert len(set(ids))==6 and all(len(i)==32 for i in ids)
    for day,schedule,count in [("2027-01-25","Standard",2),("2027-01-27","Late",1),("2027-02-03","Assembly",3)]:
        d=command(a,"preview",dict(config=saved,day=day))["days"][int(day[-2:])-1]
        assert d["schedule"]==schedule and len(d["periods"])==count
    y["periods"][0]["start"]="08:40"
    y["alternatives"][1]["periods"][1]["end"]="09:35"
    y["exceptions"].append(dict(day="2027-02-03",kind="Cycle",cycle=1,label="Override"))
    next_cfg=command(a,"calendar",saved)["calendar"]
    assert next_cfg==saved and command(a)["calendar"]==saved
    assert describe(Calendar(**saved),"2027-02-03")["schedule"]=="Late"
    old=dict(id=first["history"][0]["id"])
    assert command(a,"history",old)["config"]==first["calendar"]
    with pytest.raises(Problem):command(a,"history",old,a.tb)
    with pytest.raises(Problem):command(a,"calendar",saved,a.tb)
    with pytest.raises(Problem):command(a,"calendar",saved,rev=1)
    for invalid in [dict(years=[YEAR,YEAR]),dict(timezone="../wrong"),dict(years=[dict(YEAR,periods=[dict(LESSON,id=ids[0])])])]:
        with pytest.raises(Problem):command(a,"calendar",invalid)
    assert command(a)["calendar"]==saved


def encoded(text):
    return base64.b64encode(text.encode() if isinstance(text,str) else text).decode()


@pytest.mark.parametrize("text",["",b"\xff", "a,b\nno", 'a,b\n"x,y', 'a,b\nq"x,y', 'a,b\n"x"x,y',
    "a,b\nx,y,z","a,a\nx,y","a,b\nx,\0", "a,b\n"+"x,y\n"*301, "x"*65537])
def test_malformed_csv(text):
    with pytest.raises(Problem):roster.parse(encoded(text))


def upload(a,c,text,day=START,choices=None,end=None):
    args=dict(course=c,content=encoded(text),first=1,surname=0,identifier=2,day=day)
    rev=command(a)["revision"]
    preview=command(a,"review",args)
    assert command(a)["revision"]==rev
    return command(a,"commit",dict(**args,ticket=preview["ticket"],choices=choices or [x["choice"] for x in preview["rows"]],end=end or []))


ROSTER='\ufeffLast,First,ID\r\n"Vale, West","Zoë ""Z""",001\r\nHill,Quinn,002\r\nHill,Arlo,003'


def test_reimport_intervals_future_reference_and_recovery(app):
    a=app
    c=command(a,"class",COURSE)["changed"]
    first=upload(a,c,ROSTER)
    assert [p["first"] for p in first["students"]]==["Arlo","Quinn",'Zoë "Z"']
    assert first["students"][-1]["surname"]=="Vale, West"
    before={m["student"]:m["id"] for m in first["spans"]}
    sid=first["students"][0]["id"]
    with a.identity() as conn:path=a.workspace(sql(conn,"SELECT store FROM registry WHERE owner=:o",o=a.alice).scalar())
    with db(path) as w:
        sql(w,"CREATE TABLE synthetic_reference (link TEXT REFERENCES enrolments(id) NOT NULL)")
        sql(w,"INSERT INTO synthetic_reference VALUES(:i)",i=before[sid])
    again=upload(a,c,ROSTER)
    assert len(again["students"])==3 and again["spans"]==first["spans"]
    changed=upload(a,c,"Last,First,ID\nHill,Quinn,002\nBell,Fin,004","2027-02-01",end=[before[sid]])
    assert len(changed["students"])==4 and len(changed["spans"])==4
    assert sum(m["end"] is not None for m in changed["spans"])==1
    returned=upload(a,c,ROSTER,"2027-03-01")
    assert sum(m["id"]==before[sid] for m in returned["spans"])==2
    assert all(m["id"]==before[m["student"]] for m in returned["spans"] if m["student"] in before)
    with db(path,write=False) as w:
        assert sql(w,"SELECT link FROM synthetic_reference JOIN enrolments ON id=link").scalar_one()==before[sid]
        check(w)
    backup=a.backup()
    command(a,"class",dict(COURSE,id=c,status="Archived"))
    a.restore(backup)
    a.ta=a.login("alice",a.pw)
    assert command(a)["spans"]==returned["spans"]


def test_manual_ambiguous_and_room_history(app):
    a=app
    course=command(a,"class",COURSE)
    c=course["changed"]
    p=dict(first="River",surname="Testing",course=c,day=START)
    first=command(a,"student",p)
    with pytest.raises(Problem):command(a,"student",p)
    second=command(a,"student",dict(p,distinct=True))
    args=dict(course=c,day=START,content=encoded("Surname,Given\nTesting,River\nTesting,River"),first=1,surname=0)
    result=command(a,"review",args)
    assert all(not r["choice"] and len(r["options"])==2 for r in result["rows"])
    commit=dict(**args,ticket=result["ticket"],choices=[first["changed"],"skip"])
    for bad in [dict(commit,choices=["",""]),dict(commit,ticket="wrong"),dict(commit,choices=[first["changed"]]*2)]:
        with pytest.raises(Problem):command(a,"commit",bad)
    assert len(command(a,"commit",commit)["students"])==2
    edited=command(a,"student",dict(first="North",surname="Example",id=first["changed"]))
    assert edited["spans"]==second["spans"]
    assert len(command(a,"review",args)["rows"][0]["options"])==2
    c2=command(a,"class",dict(COURSE,name="7Q",rooms=["LAB 1"]))
    assert len(c2["rooms"])==2 and len(c2["links"])==3
    joined=command(a,"join",dict(id=first["changed"],course=c2["changed"],day=START))
    assert len(joined["students"])==2 and len(joined["spans"])==3
    archived=command(a,"class",dict(COURSE,id=c,name="Former",colour="#010203",status="Archived"))
    assert archived["spans"]==joined["spans"]
    with pytest.raises(Problem):command(a,"review",args)


def test_duplicate_identifier_atomic_rollback(app):
    a=app
    c=command(a,"class",COURSE)["changed"]
    before=command(a)
    with pytest.raises(Problem,match="Identifier already"):
        upload(a,c,"Last,First,ID\nSample,Alex,A\nStudent,Robin,A",choices=["new","new"])
    assert command(a)==before
    with pytest.raises(Problem):upload(a,c,"Last,First,ID\nExample,,X")
    new=upload(a,c,"Last,First,ID\nExample,Ari,01")
    with pytest.raises(Problem):upload(a,c,"Last,First,ID\nExample,Lee,01")
    assert command(a)==new


def test_stage2_http_owner_csrf_cache_and_foreign_ids(app):
    a=app
    c=command(a,"class",COURSE)["changed"]
    obj=upload(a,c,ROSTER)
    sid=obj["students"][0]["id"]
    origin="https://127.0.0.1:19441"
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create(a,origin)),base_url=origin) as client:
            path="/api/studio"
            assert (await client.get(path)).status_code==401
            for login in ("operator","bravo"):
                login_response=await client.post("/api/login",json=dict(login=login,password=a.pw),headers={"Origin":origin})
                proof=login_response.json()["csrf"]
                read=await client.get(path)
                assert read.headers["cache-control"]=="no-store" and read.headers["x-daybook-owner"]==login_response.json()["id"]
                assert read.json()["classes"]==[] and read.json()["students"]==[]
                for op,data in [("class",dict(COURSE,id=c)),("student",dict(id=sid,first="XX",surname="YY")),
                        ("join",dict(id=sid,course=c,day=START)),("review",dict(course=c,day=START,content=encoded(ROSTER),first=1,surname=0))]:
                    args=dict(op=op,data=data,revision=0)
                    headers={"Origin":origin}
                    assert (await client.post(path,json=args,headers=headers)).status_code==403
                    headers["X-CSRF-Token"]=proof
                    result=await client.post(path,json=args,headers=headers)
                    assert result.status_code==404 and "Hill" not in result.text
                assert (await client.post(path,json=dict(args,owner=a.alice),headers=headers)).status_code==422
                assert (await client.post(path,json=dict(args,data={"large":"Z"*196608}),headers=headers)).status_code==413
    asyncio.run(run())
    assert command(a)==obj


def test_migration_recovery_w2_upgrade(app):
    a=app
    with a.identity() as conn:stores=list(sql(conn,"SELECT owner,store FROM registry"))
    for owner,key in stores:
        path=a.workspace(key)
        path.unlink()
        migrate(path,"workspace","w2")
        with db(path) as w:sql(w,"INSERT INTO preferences VALUES(1,:o,'Studio','light',7)",o=owner)
    old=a.pointer.read_text()
    def fault(n):
        if n==stores[1][1]+".db":raise OSError("synthetic migration interruption")
    with pytest.raises(OSError):a.upgrade(fault)
    assert a.pointer.read_text()==old
    for _,key in stores:
        with db(a.workspace(key),write=False) as w:assert revision(w)=="w2"
    for _ in range(2):a.upgrade()
    for _,key in stores:
        with db(a.workspace(key),write=False) as w:
            assert revision(w)=="w8"
            assert sql(w,"SELECT theme,mode,revision FROM preferences").one()==("Studio","light",7)
            check(w)
    assert command(a,token=a.login("alice",a.pw))["today"]


def test_whole_holiday_week_midweek_anchor_and_years():
    previous=dict(YEAR,name="2026",start="2026-01-01",end="2026-12-31",length=1,anchor="2026-01-01",
                  terms=[dict(name="Previous",start="2026-10-01",end="2026-12-10")],exceptions=[])
    excluded=[dict(day="2027-02-0"+str(i),kind="Holiday",label="Break") for i in range(1,6)]
    cfg=validate(Calendar(years=[dict(YEAR,length=3,anchor="2027-01-27",exceptions=excluded,days=[0,1,2,3]),previous]))
    assert describe(cfg,"2026-12-10")["term"]=="Previous"
    assert describe(cfg,START)["cycle"]=="A"
    assert describe(cfg,"2027-01-29")["teaching"] is False
    assert not any(describe(cfg,e["day"])["teaching"] for e in excluded)
    assert describe(cfg,"2027-02-08")["cycle"]=="C"


def test_date_timezone_and_moved_period(app):
    from zoneinfo import ZoneInfo
    from datetime import datetime
    a=app
    a_cfg=command(a,"calendar",dict(years=[dict(YEAR,alternatives=[ALT])],timezone="Pacific/Auckland"))
    b_cfg=command(a,"calendar",dict(years=[dict(YEAR,length=3)],timezone="America/Los_Angeles"),a.tb)
    for data in (a_cfg,b_cfg):
        assert data["today"]==datetime.now(ZoneInfo(data["calendar"]["timezone"])).date().isoformat()
    assert command(a)["calendar"]!=command(a,token=a.tb)["calendar"]
    cfg=deepcopy(a_cfg["calendar"])
    y=cfg["years"][0]
    y["alternatives"][0]["periods"][0]["id"]=y["periods"][0]["id"]
    with pytest.raises(Problem):command(a,"calendar",cfg)
    assert command(a)["calendar"]==a_cfg["calendar"]


def test_import_optional_id_and_token_binding(app):
    a=app
    c=command(a,"class",COURSE)["changed"]
    fields=dict(course=c,day=START,content=encoded('ignored,F,S\n"two\nlines",Élio,Example'),first=1,surname=2)
    review=command(a,"review",fields)
    assert review["rows"][0]["choice"]=="new"
    commit=dict(fields,ticket=review["ticket"],choices=["new"])
    for change in [dict(day="2027-01-26"),dict(first=2,surname=1),dict(content=encoded("x,F,S\n1,T,R"))]:
        with pytest.raises(Problem):command(a,"commit",dict(commit,**change))
    other=a.login("alice",a.pw)
    with pytest.raises(Problem):command(a,"commit",commit,other)
    state=command(a,"commit",commit)
    second=command(a,"review",fields)
    assert second["rows"][0]["choice"]==""
    sid=state["students"][0]["id"]
    again=command(a,"commit",dict(commit,ticket=second["ticket"],choices=[sid]))
    assert again["spans"]==state["spans"]
    assert len(again["students"])==1
    for field in (dict(first=0,surname=0),dict(identifier=9),dict(first=-1)):
        with pytest.raises(Problem):command(a,"review",dict(fields,**field))


def test_cross_workspace_commit_and_stale_mutation(app):
    a=app
    c=command(a,"class",COURSE)["changed"]
    c2=command(a,"class",COURSE,a.tb)["changed"]
    data=dict(course=c,day=START,first=1,surname=0,identifier=2,content=encoded(ROSTER))
    r=command(a,"review",data)
    with pytest.raises(Problem):command(a,"commit",dict(data,course=c2,ticket=r["ticket"],choices=["new"]*3),a.tb)
    assert not command(a,token=a.tb)["students"]
    command(a,"class",dict(COURSE,id=c,name="Edited",rooms=[]))
    with pytest.raises(Problem):command(a,"commit",dict(data,ticket=r["ticket"],choices=["new"]*3),rev=1)
    assert not command(a)["students"]
    ids=[x["id"] for x in command(a)["rooms"]]
    revived=command(a,"class",dict(COURSE,id=c))
    assert [x["id"] for x in revived["rooms"]]==ids and len(revived["links"])==2


def test_import_name_mismatch_and_inert_text(app):
    c=command(app,"class",COURSE)["changed"]
    first=upload(app,c,'S,F,I\nExample,"=1+1",0004\nTest,<b>Text</b>,0005')
    assert [p["first"] for p in first["students"]]==["=1+1","<b>Text</b>"]
    student=first["students"][0]
    r=upload(app,c,"S,F,I\nExample,Other,0004",choices=[student["id"]])
    assert r["students"]==first["students"] and r["spans"]==first["spans"]


def test_forward_revocation_rolls_back_roster_write(app,monkeypatch):
    a=app
    c=command(a,"class",COURSE)["changed"]
    original=roster.join
    def revoke(*args):
        result=original(*args)
        a.manage(a.access,a.alice,"disabled")
        return result
    monkeypatch.setattr(roster,"join",revoke)
    with pytest.raises(Problem):upload(a,c,ROSTER)
    a.manage(a.access,a.alice,"active")
    a.ta=a.login("alice",a.pw)
    assert not command(a)["students"] and not command(a)["spans"]
