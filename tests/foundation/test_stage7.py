"""Fictional rollover and complete loss rehearsals, including authenticated cutover."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import shutil

import pytest

from api import studio,years
from api.auth import csrf
from api.recovery import Maintenance
from api.store import Problem,db,sql,uid
from test_stage2 import command,START
from test_stage3 import school,apply,items
from test_stage5 import book

ALL=dict.fromkeys("bells layouts timetable classes enrolments columns policies tasks".split(),True)
FIRST="2028-01-01"


def snap(a,key="",token=None):
    return a.teaching(token or a.ta,None,False,lambda w,u:studio.snapshot(w,key))


def send(a,key,op,data,ticket="",revision=None,token=None):
    token=token or a.ta
    v=snap(a,key,token)["revision"] if revision is None else revision
    cmd=studio.Command(space=key,op=op,revision=v,data=data,confirm=ticket)
    return a.teaching(token,csrf(token),True,lambda w,u:studio.execute(w,cmd,token))


def setup(a,**flags):
    return dict(source=a.year["id"],start=FIRST,end="2028-12-31",name="2028",terms=[
        dict(name="First",start=FIRST,end="2028-06-30"),
        dict(name="Second",start="2028-07-01",end="2028-12-31")],**flags)


def commit(a,d):
    review=send(a,"","rollover",d)
    return send(a,"","rollover",d,review["ticket"])["space"]


@pytest.fixture
def populated(book):
    a=book
    apply(a)
    a.event=items(a)[0]["id"]
    command(a,"write",dict(day=START,edits=[dict(kind="lesson",target=a.event,body="Fieldwork"),
        dict(kind="pad",target=START,body="Scratch")]))
    command(a,"task",dict(day="2027-12-31",action="add",body="Carry me"))
    command(a,"task",dict(day="2027-12-31",action="add",body="Completed"))
    task=command(a,"plan",dict(day="2027-12-31"))["plan"]["tasks"][-1]
    command(a,"task",dict(day="2027-12-31",action="complete",task=task["task"]))
    report=a.post("report",**a.config,template="Points")["changed"]
    a.frozen=a.post("submit",report=report)["changed"]
    a.pair=dict(room=a.room,course=a.cid)
    item=dict(id=uid(),kind="Single desk",label="North",x=100,y=200,width=150,height=110,angle=0,seats=[uid()])
    layout=command(a,"layout",dict(**a.pair,items=[item]))["revision"]
    command(a,"saveSeating",dict(**a.pair,year=a.year["id"],day=START,layout=layout,name="First",
        places=[dict(member=a.row,seat=item["seats"][0],locked=True)]))
    return a


def test_combined_and_boundary(populated):
    a=populated
    old=snap(a)
    history=a.post("gradeView",snapshot=a.frozen)
    d=setup(a,**ALL)
    preview=send(a,"","rollover",d)
    assert snap(a)==old
    assert preview["preview"]["tasks"]==1
    key=commit(a,d)
    new=snap(a,key)
    assert len(new["classes"])==1 and new["students"]==old["students"]
    assert len(new["spans"])==2 and {x["id"] for x in old["spans"]}.isdisjoint(x["id"] for x in new["spans"])
    course=new["classes"][0]["id"]
    room=new["templates"][key][0]["room"]
    assert new["templates"][key][0]["period"]!=a.slot["period"]
    assert send(a,key,"agenda",dict(day="2028-01-03"))["entries"]
    seats=send(a,key,"seating",dict(course=course,room=room))
    assert seats["layouts"] and not seats["plans"]
    marks=send(a,key,"book",dict(course=course,year=key))["book"]
    assert len(marks["groups"])==3 and not marks["reports"] and not marks["history"] and marks["templates"]
    assert all(not any(r["cells"].values()) for r in marks["rows"])
    for _ in range(2):
        plan=send(a,key,"plan",dict(day=FIRST))["plan"]
        assert not plan["notes"] and [r["body"] for r in plan["tasks"]]==["Carry me"]
    assert a.post("gradeView",snapshot=a.frozen)==history
    assert command(a,"seating",a.pair)["plans"][0]["versions"][0]["places"][0]["locked"]
    assert command(a,"plan",dict(day=START))["plan"]["notes"]
    with pytest.raises(Problem):send(a,key,"seating",a.pair)
    with pytest.raises(Problem):snap(a,key,a.tb)
    a.verify()


@pytest.mark.parametrize("option",["",*ALL])
def test_choice(populated,option):
    a=populated
    flags={option:True} if option else {}
    if option in ("enrolments","columns","timetable"):
        with pytest.raises(Problem):send(a,"","rollover",setup(a,**flags))
        flags["classes"]=True
    if option=="timetable":
        with pytest.raises(Problem):send(a,"","rollover",setup(a,**flags))
        flags["bells"]=True
    key=commit(a,setup(a,**flags))
    new=snap(a,key)
    assert bool(new["classes"])==bool(flags.get("classes"))
    assert bool(new["templates"])==bool(flags.get("timetable"))
    assert bool(new["spans"])==bool(flags.get("enrolments"))
    assert bool(new["calendar"]["years"][0]["alternatives"])==bool(flags.get("bells"))
    def counts(w,u):
        years.select(w,key)
        return {k:sql(w,"SELECT count(*) FROM "+t).scalar() for k,t in dict(
            layouts="layouts",policies="report_templates",columns="assessments",tasks="task_versions",
            marks="scores",notes="writing",plans="seating_plans",snapshots="submissions").items()}
    result=a.teaching(a.ta,None,False,counts)
    result.pop("id")
    assert all(bool(count)==bool(flags.get(k)) for k,count in result.items())


def test_race_rollback_and_replay(populated,monkeypatch):
    a=populated
    d=setup(a,**ALL)
    before=snap(a)
    ticket=send(a,"","rollover",d)["ticket"]
    version=before["revision"]
    def create():
        try:return send(a,"","rollover",d,ticket,version)["space"]
        except Problem as e:return e.status
    with monkeypatch.context() as m:
        def crash(*args):raise RuntimeError("simulated interruption")
        m.setattr(years.roster,"join",crash)
        with pytest.raises(RuntimeError):create()
    assert snap(a)==before
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:create(),range(2)))
    assert results.count(409)==1 and create()==409
    assert len(snap(a)["spaces"])==2
    with pytest.raises(Problem):send(a,"","rollover",d)
    with pytest.raises(Problem):send(a,"","rollover",d,token=a.tb)


def content(a):
    install,users=a.describe()
    result={}
    for r in users:
        with db(a.workspace(r["store"]),write=False) as w:
            names=sql(w,"SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").scalars()
            result[r["id"]]={t:hashlib.sha256(repr(sql(w,'SELECT * FROM "' +t+'" ORDER BY rowid').all()).encode()).hexdigest() for t in names}
    return users,result


@pytest.mark.parametrize("phase",["before","after"])
def test_cold_loss(populated,tmp_path,phase):
    a=populated
    key=commit(a,setup(a,**ALL))
    a.profile(a.ta,csrf(a.ta),dict(theme="Lagoon",mode="light",revision=0))
    job=a.job(a.ta,csrf(a.ta))
    before=content(a)
    installation=a.describe()[0]
    archive=a.backup()
    # Only remove the test fixture. Neither the API nor source installation survives.
    assert a.root==tmp_path.resolve()/"db"
    shutil.rmtree(a.root)
    def fresh():
        return Maintenance(tmp_path.resolve()/"clean","dev",a.archives,a.catalog,a.recipient,a.mac,a.key)
    m=fresh()
    for account,pw in [("alice",a.pw),("operator","invalid")]:
        with pytest.raises(Problem):m.cold(archive,installation,account,pw)
        assert not m.pointer.exists()
    class Interrupted(BaseException):pass
    def interrupt(point):
        if point==phase:raise Interrupted
    with pytest.raises(Interrupted):m.cold(archive,installation,"operator",a.pw,interrupt)
    assert m.marker.exists()
    m=fresh()
    m.recover()
    if phase=="before":
        assert not m.pointer.exists()
        m.cold(archive,installation,"operator",a.pw)
    m.recover()
    m.verify()
    assert not a.root.exists() and content(m)==before
    with m.identity() as c:
        assert not sql(c,"SELECT * FROM sessions").first() and not sql(c,"SELECT * FROM jobs").first()
    with pytest.raises(Problem):m.job(a.ta,csrf(a.ta),job)
    m.ta=m.login("alice",a.pw)
    assert m.profile(m.ta)["theme"]=="Lagoon" and snap(m,key)["templates"]
    assert send(m,"","gradeView",dict(**a.scope,snapshot=a.frozen))["view"]["report"]
    assert send(m,"","seating",a.pair)["plans"]
    with pytest.raises(Problem):m.cold(archive,installation,"operator",a.pw)

@pytest.mark.parametrize("fault",["missing","mac","ciphertext","manifest","release","schema","installation","partial"])
def test_cold_refusal(app,tmp_path,fault):
    import io,hmac,tarfile
    from api.recovery import sha
    a=app
    ident=a.backup(a.alice if fault=="partial" else None)
    installation=a.describe()[0]
    m=Maintenance(tmp_path.resolve()/"new","dev",a.archives,a.catalog,a.recipient,a.mac,a.key)
    if fault=="installation":installation=uid()
    if fault=="missing":m.key=None
    if fault=="mac":m.mac.write_bytes(bytes(32))
    path=a.archives/(ident+".age")
    if fault=="ciphertext":path.write_bytes(path.read_bytes()[:-1])
    if fault in ("manifest","schema","release"):
        plain=tmp_path.resolve()/"plain"
        a.age("-d","-i",a.key,"-o",plain,path)
        with tarfile.open(plain) as f:files={x.name:f.extractfile(x).read() for x in f}
        manifest=json.loads(files["manifest.json"])
        if fault=="schema":
            store=manifest["members"][0]["store"]
            manifest["files"][store+".db"]["revision"]="w999"
        else:manifest["release"]="incompatible"
        raw=files["manifest.json"]=json.dumps(manifest).encode()
        if fault!="manifest":files["manifest.mac"]=hmac.digest(a.secret(),raw,"sha256")
        with tarfile.open(plain,"w") as f:
            for name,value in files.items():
                info=tarfile.TarInfo(name)
                info.size=len(value)
                f.addfile(info,io.BytesIO(value))
        path.unlink()
        a.age("-R",a.recipient,"-o",path,plain)
        record=a.catalog/ident
        record.write_text(json.dumps(dict(json.loads(record.read_bytes()),digest=sha(path),
                                          manifest=hashlib.sha256(raw).hexdigest())))
    with pytest.raises(Problem):m.cold(ident,installation,"operator",a.pw)
    assert not m.pointer.exists() and not m.marker.exists()


def test_revoked_preview_and_conflicts(school):
    a=school
    d=setup(a)
    for change in [dict(start="2027-12-31"),dict(name="2027"),dict(source=uid())]:
        with pytest.raises(Problem):send(a,"","rollover",dict(d,**change))
    ticket=send(a,"","rollover",d)["ticket"]
    with pytest.raises(Problem):send(a,"","rollover",dict(d,bells=True),ticket)
    a.manage(a.access,a.alice,"disabled")
    with pytest.raises(Problem):send(a,"","rollover",d,ticket,revision=2)


def test_next_generation(populated):
    a=populated
    key=commit(a,setup(a,**ALL))
    second=snap(a,key)
    cmd=json.loads(json.dumps(setup(a,**ALL)).replace("2028","2029"))
    cmd.update(source=key)
    review=send(a,key,"rollover",cmd)
    assert review["preview"]["tasks"]==1
    target=send(a,key,"rollover",cmd,review["ticket"])["space"]
    third=snap(a,target)
    assert len(third["spaces"])==3
    assert third["students"]==second["students"]
    assert third["classes"][0]["id"]!=second["classes"][0]["id"]
    assert len(third["spans"])==2
    origin=send(a,key,"plan",dict(day=FIRST))["plan"]["tasks"]
    dest=send(a,target,"plan",dict(day="2029-01-01"))["plan"]["tasks"]
    assert len(dest)==1 and dest[0]["task"]==origin[0]["task"]
    assert send(a,target,"agenda",dict(day="2029-01-01"))["entries"]
    a.verify()


def test_unattended_backup(app,monkeypatch):
    from api.operator import main
    import sys
    a=app
    for key,path in dict(DATA_ROOT=a.root,APP_ENV=a.env,ARCHIVE_ROOT=a.archives,CATALOG_ROOT=a.catalog,
                         BACKUP_RECIPIENTS_FILE=a.recipient,BACKUP_MAC_SECRET_FILE=a.mac).items():
        monkeypatch.setenv(key,str(path))
    monkeypatch.setattr(sys,"argv",["operator","scheduled-backup"])
    monkeypatch.setenv("RECOVERY_IDENTITY_FILE",str(a.key))
    with pytest.raises(Problem):main()
    monkeypatch.delenv("RECOVERY_IDENTITY_FILE")
    before=set(a.catalog.iterdir())
    main()
    new,=set(a.catalog.iterdir())-before
    assert json.loads(new.read_text())["scope"]=="full"
    assert (a.archives/(new.name+".age")).stat().st_size>0
