"""Run in an activated Stage 7 environment with the accepted Stage 6 ZIP."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import zipfile

BASELINE="b48816e2b1145b095b15af3bc4583a6e7ce8af5cd5a5f462f66b51d898f3be05"
ROOT=Path(__file__).resolve().parents[1]


def extract(archive,folder):
    fingerprint=hashlib.sha256()
    with zipfile.ZipFile(archive) as source:
        for path in sorted(source.namelist()):
            if path.endswith("/") or not path.startswith("daybook/"):continue
            name=path[len("daybook/"):]
            if not (name.startswith(("api/","migrations/")) or name=="requirements.lock"):continue
            assert ".." not in Path(name).parts and not Path(name).is_absolute()
            data=source.read(path)
            fingerprint.update(name.encode()+b"\0"+hashlib.sha256(data).digest())
            file=folder/name
            file.parent.mkdir(exist_ok=True,parents=True)
            file.write_bytes(data)
    assert fingerprint.hexdigest()==BASELINE
    assert (folder/"requirements.lock").read_bytes()==(ROOT/"requirements.lock").read_bytes()


def step(root,phase):
    from api.auth import csrf
    from api.recovery import Maintenance
    from api.store import HEAD,Problem,db,revision,sql,check
    head="w7" if phase in ("populate","rollback") else "w8"
    assert HEAD["workspace"]==head
    pw=(root/"password").read_text()
    a=Maintenance(root/"data","dev",root/"archives",root/"catalog",root/"pub",root/"mac",root/"key")
    if phase=="populate":
        a.init()
        a.provision("operator",pw,"admin")
        admin=a.login("operator",pw)
        a.profile(admin,csrf(admin),dict(theme="Lagoon",mode="light",revision=0))
        access=(admin,csrf(admin))
        appearances={}
        for theme in ("Graphite","Lagoon","Midnight","Studio","Ember","Lavender"):
            for mode in ("dark","light","system"):
                login=theme.lower()+mode
                owner=a.provision(login,pw,access=access)
                user=a.login(login,pw)
                a.profile(user,csrf(user),dict(theme=theme,mode=mode,revision=0))
                appearances[owner]=[theme,mode,1]
        (root/"choices").write_text(json.dumps(appearances))
        a.provision("fixture",pw,access=access)
        a.manage(access,a.provision("former",pw,access=access),"archived")
        t=a.login("fixture",pw)
        a.profile(t,csrf(t),dict(theme="Graphite",mode="system",revision=0))
        from api import studio
        sample=dict(name="Fiction",year="7",subject="Science",status="Active",colour="#abcdef",rooms=["Lab"])
        state=a.teaching(t,csrf(t),True,lambda w,u:studio.execute(w,studio.Command(op="class",revision=0,data=sample),t))
        (root/"course").write_text(state["changed"])
        def run(op,data,ticket=""):
            cmd=studio.Command(op=op,data=data,revision=state["revision"],confirm=ticket)
            return a.teaching(t,csrf(t),True,lambda w,u:studio.execute(w,cmd,t))
        day="2040-01-02"
        state=run("calendar",dict(years=[dict(name="Future",days=[0],start=day,end="2040-02-01",
            anchor=day,length=1,terms=[dict(name="One",start=day,end="2040-02-01")],
            periods=[dict(name="One",kind="Lesson",start="08:00",end="09:00")],exceptions=[])]))
        y=state["calendar"]["years"][0]
        data=dict(year=y["id"],slots=[dict(cycle=1,weekday=0,period=y["periods"][0]["id"],
            kind="Class",course=state["classes"][0]["id"],room=state["rooms"][0]["id"])])
        state=run("timetable",data,run("timetable",data)["review"]["ticket"])
        (root/"event").write_text(run("agenda",dict(day=day))["entries"][0]["id"])
        state=run("write",dict(day=day,edits=[dict(kind="lesson",target=(root/"event").read_text(),body="Fieldwork")]))
        course=(root/"course").read_text()
        state=run("student",dict(course=course,first="Kit",surname="Reed",day=day))
        scope=dict(course=course,year=y["id"])
        state=run("assessment",dict(**scope,term=y["terms"][0]["id"],name="Investigation",source=0,fields=[dict(name="Score",kind="Marks")]))
        g=state["book"]["groups"][0]
        state=run("marks",dict(**scope,cells=[dict(row=state["book"]["rows"][0]["id"],field=g["fields"][0]["id"],value="7.125")]))
        (root/"group").write_text(g["id"])

    elif phase=="rollback":
        a.restore((root/"backup").read_text())
    else:
        if phase=="upgrade":
            try:a.verify()
            except Problem:pass
            else:raise AssertionError("Mixed revision admitted")
        a.upgrade()
    a.verify()
    appearances=json.loads((root/"choices").read_text())
    assert len(appearances)==18
    with a.identity() as c:
        rows=sql(c,"SELECT owner,store,state FROM registry JOIN users ON owner=id ORDER BY owner").all()
        assert len(rows)==21 and set(appearances)<={r.owner for r in rows} and sum(r.state=="archived" for r in rows)==1
        if phase!="populate":assert sql(c,"SELECT count(*) FROM sessions").scalar()==0
        for owner,store,state in rows:
            with db(a.workspace(store),write=False) as w:
                check(w)
                if owner in appearances:
                    assert list(sql(w,"SELECT theme,mode,revision FROM preferences").one())==appearances[owner]
                assert revision(w)==head and sql(w,"SELECT owner FROM preferences").scalar_one()==owner
    state=json.dumps([list(r) for r in rows])
    if phase=="populate":(root/"expected").write_text(state)
    else:assert state==(root/"expected").read_text()
    account=a.profile(a.login("fixture",pw))
    assert (account["theme"],account["mode"],account["revision"])==("Graphite","system",1)
    from api import studio
    token=a.login("fixture",pw)
    snapshot=a.teaching(token,csrf(token),False,lambda w,u:studio.snapshot(w))
    assert snapshot["classes"][0]["id"]==(root/"course").read_text()
    assert snapshot["links"][0]["course"]==snapshot["classes"][0]["id"]
    assert snapshot["templates"]
    day="2040-01-02"
    def request(op,**extra):
        cmd=studio.Command(op=op,data=dict(day=day,**extra),revision=snapshot["revision"])
        return a.teaching(token,csrf(token),op=="write",lambda w,u:studio.execute(w,cmd,token))
    eid=(root/"event").read_text()
    assert request("agenda")["entries"][0]["id"]==eid
    note,=request("plan")["plan"]["notes"]
    assert note["occurrence"]==eid and note["body"]=="Fieldwork"
    admin=a.profile(a.login("operator",pw))
    assert (admin["theme"],admin["mode"])==("Lagoon","light")
    y=snapshot["calendar"]["years"][0]
    course=snapshot["classes"][0]["id"]
    def action(op,**data):
        cmd=studio.Command(op=op,data=data,revision=snapshot["revision"])
        return a.teaching(token,csrf(token),op not in studio.reads,lambda w,u:studio.execute(w,cmd,token))
    book=action("book",year=y["id"],course=course)["book"]
    assert book["groups"][0]["id"]==(root/"group").read_text()
    assert "7.125" in book["rows"][0]["cells"].values()
    if head in ("w7","w8"):
        pair=dict(course=course,room=snapshot["rooms"][0]["id"])
        if phase=="populate":
            assert not action("seating",**pair)["plans"]
            snapshot=action("layout",**pair,items=[dict(id="a"*32,kind="Single desk",label="Desk",x=5,y=5,width=125,height=90,seats=["b"*32],angle=0)])
            snapshot=action("saveSeating",**pair,day=day,year=y["id"],layout=snapshot["revision"],name="Trial",
                places=[dict(seat="b"*32,member=book["rows"][0]["id"],locked=True)])
        plan,=action("seating",**pair)["plans"]
        assert plan["selected"] and plan["versions"][0]["places"][0]["locked"]
    if phase=="populate":(root/"backup").write_text(a.backup())
    print(phase,head,"PASS · 21 matching stores including 18 scheme/mode combinations, integrity, bindings and preferences",flush=True)


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions required")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp).resolve()
        extract(sys.argv[1],root/"baseline")
        (root/"password").write_text(secrets.token_urlsafe(28))
        subprocess.run(["age-keygen","-o",root/"key"],capture_output=True,check=True)
        (root/"pub").write_bytes(subprocess.check_output(["age-keygen","-y",root/"key"]))
        (root/"mac").write_bytes(secrets.token_bytes(32))
        for phase in ("populate","upgrade","rollback","retry","repeat"):
            folder=root/"baseline" if phase in ("populate","rollback") else ROOT
            subprocess.run([sys.executable,"-I","-B","-c",
                "import sys,runpy,pathlib;sys.path.insert(0,sys.argv[1]);runpy.run_path(sys.argv[2])['step'](pathlib.Path(sys.argv[3]),sys.argv[4])",
                str(folder),str(Path(__file__).resolve()),str(root),phase],cwd=folder,check=True)
