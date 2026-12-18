"""R1 checks use the real transaction boundaries and disposable accounts."""
import asyncio
import concurrent.futures as cf
import secrets
import threading
import time
from pathlib import Path

import httpx
import pytest
from sqlalchemy.exc import OperationalError
from api import auth,store
from api.auth import csrf,expire
from api.store import Problem,db,sql,one
from api.main import create

ORIGIN="https://127.0.0.1:19441"

def http(a,fn):
    async def use():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create(a,ORIGIN,Path("dist"))),base_url=ORIGIN) as client:
            await fn(client)
    asyncio.run(use())

def snapshot(a):
    with a.identity() as c:
        return [sql(c,"SELECT * FROM "+n).all() for n in
                ("users","registry","audit","jobs","sessions","throttle")],sorted(a.gen().glob("*.db"))

def test_browser_notices_served(app):
    async def run(client):
        res=await client.get("/notices.txt")
        assert res.status_code==200 and res.headers["content-type"].startswith("text/plain")
        assert res.content==Path("dist/notices.txt").read_bytes()
        assert res.content.startswith(Path("docs/evidence/lucide-react-1.91.0-LICENSE.txt").read_bytes())
        for name in ("lucide-react","react","react-dom","scheduler"):
            assert Path("node_modules",name,"LICENSE").read_bytes() in res.content
    http(app,run)

def test_auth_race_provision_authorize_first(app,monkeypatch):
    before=snapshot(app)
    calls=[]
    real=auth.password_hash
    def counted(p):
        calls.append(1)
        return real(p)
    monkeypatch.setattr(auth,"password_hash",counted)
    async def run(client):
        payload=dict(login="fiction",password=secrets.token_urlsafe(),role="teacher")
        for token,proof,status in [("","",401),(app.ta,csrf(app.ta),403),(app.token,csrf(app.ta),403)]:
            h={"Origin":ORIGIN,"Cookie":"__Host-daybook-dev="+token,"X-CSRF-Token":proof}
            assert (await client.post("/api/accounts",headers=h,json=payload)).status_code==status
            assert not calls and before==snapshot(app)
        h["X-CSRF-Token"]=csrf(app.token)
        assert (await client.post("/api/accounts",headers=h,json=payload)).status_code==200
        assert calls==[1]
    http(app,run)

def test_auth_race_recheck_after_provision_hash(app,monkeypatch):
    original=auth.password_hash
    def revoke(p):
        result=original(p)
        with app.identity() as c:expire(c,app.token)
        return result
    monkeypatch.setattr(auth,"password_hash",revoke)
    before=snapshot(app)
    with pytest.raises(Problem):app.provision("delayed",app.pw,access=app.access)
    assert snapshot(app)[0][:3]==before[0][:3] and snapshot(app)[1]==before[1]

def test_pool_and_provision_hash_limit(app,monkeypatch):
    barrier=threading.Barrier(3,timeout=5)
    release=threading.Event()
    real=auth.passwords
    class Hold:
        def hash(self,p):
            barrier.wait()
            assert release.wait(5)
            return real.hash(p)
    monkeypatch.setattr(auth,"passwords",Hold())
    with cf.ThreadPoolExecutor(2) as pool:
        workers=[pool.submit(auth.password_hash,app.pw) for _ in range(2)]
        barrier.wait()
        try:
            with pytest.raises(Problem) as e:auth.password_hash(app.pw)
            assert e.value.status==503
            assert app.profile(app.tb)["id"]==app.bob
        finally:release.set()
        for worker in workers:assert worker.result()

def test_pool_and_provision_eight_slots(app):
    gate=threading.Barrier(9,timeout=6)
    release=threading.Event()
    def hold():
        with app.lock():
            gate.wait()
            assert release.wait(5)
    with cf.ThreadPoolExecutor(8) as pool:
        jobs=[pool.submit(hold) for _ in range(8)]
        gate.wait()
        try:
            with pytest.raises(Problem,match="Busy"):app.profile(app.ta)
        finally:release.set()
        for j in jobs:j.result()
    assert app.profile(app.ta)["id"]==app.alice

@pytest.mark.parametrize("action",["disabled","reset","switch"])
def test_ownership_race_admitted_write_and_delivery(app,action,monkeypatch):
    a=app
    barrier=threading.Barrier(3,timeout=6)
    release=threading.Event()
    job=a.job(a.ta,csrf(a.ta))
    def pause(_):
        barrier.wait()
        assert release.wait(5)
        return "private"
    original=auth.sql
    def hold(c,statement,**kw):
        result=original(c,statement,**kw)
        if statement.startswith("UPDATE preferences"):pause(None)
        return result
    monkeypatch.setattr(auth,"sql",hold)
    with cf.ThreadPoolExecutor(2) as pool:
        write=pool.submit(a.profile,a.ta,csrf(a.ta),dict(theme="Studio",mode="light",revision=0))
        delivery=pool.submit(a.deliver,a.ta,csrf(a.ta),job,pause)
        barrier.wait()
        try:
            assert a.profile(a.tb)["theme"]=="Graphite" and not write.done()
            if action=="switch":a.login("bravo",a.pw,a.ta)
            else:a.manage(a.access,a.alice,action,secrets.token_urlsafe())
        finally:release.set()
        for w in (write,delivery):
            with pytest.raises(Problem):w.result()
    with a.identity() as c:
        key=sql(c,"SELECT store FROM registry WHERE owner=:o",o=a.alice).scalar_one()
    with db(a.workspace(key)) as w:
        assert sql(w,"SELECT theme,revision FROM preferences").one()==("Graphite",0)

@pytest.mark.parametrize("action",["disabled","reset"])
def test_auth_race_login_verification(app,monkeypatch,action):
    started=threading.Event()
    release=threading.Event()
    original=auth.matches
    def held(*args):
        yes=original(*args)
        started.set()
        assert release.wait(5)
        return yes
    monkeypatch.setattr(auth,"matches",held)
    with cf.ThreadPoolExecutor(1) as pool:
        work=pool.submit(app.login,"alice",app.pw)
        assert started.wait(5)
        try:app.manage(app.access,app.alice,action,secrets.token_urlsafe())
        finally:release.set()
        with pytest.raises(Problem):work.result()

def test_auth_race_source_window(app,monkeypatch):
    t=auth.now()
    monkeypatch.setattr(auth,"now",lambda:t)
    monkeypatch.setattr(auth,"matches",lambda *_:False)
    for i in range(36):
        with pytest.raises(Problem) as e:app.login("fiction"+str(i),"invalid",peer="fixture")
        assert e.value.status==(429 if i==35 else 401)
    t+=301
    with pytest.raises(Problem) as e:app.login("fiction","invalid",peer="fixture")
    assert e.value.status==401

def test_auth_race_http_matrix(app):
    async def run(c):
        base={"Origin":ORIGIN,"X-CSRF-Token":csrf(app.token),"Cookie":"__Host-daybook-dev="+app.token}
        for url,payload in [
            ("manage",dict(action="disabled",id=app.bob)),
            ("accounts",dict(login="charles",password=app.pw,role="teacher")),
            ("preferences",dict(mode="light",theme="Studio",revision=0)),
            ("password",dict(current=app.pw,replacement=app.pw)),
            ("logout",{})
        ]:
            before=snapshot(app)
            for patch,status in [({"Origin":"null"},403),({"Origin":None},403),({"X-CSRF-Token":None},403),
                                 ({"X-CSRF-Token":csrf(app.ta)},403),({"Cookie":None},401),
                                 ({"Content-Type":"text/plain"},403),({"Cookie":"__Host-daybook-qa="+app.token},401),
                                 ({"Host":"invalid.test"},400)]:
                h={k:v for k,v in {**base,**patch}.items() if v is not None}
                r=await c.post("/api/"+url,json=payload,headers=h)
                assert r.status_code==status
            for key in ("Origin","X-CSRF-Token"):
                r=await c.post("/api/"+url,json=payload,headers=[*base.items(),(key,base[key])])
                assert r.status_code==403
            assert snapshot(app)==before
        with app.identity() as conn:sql(conn,"UPDATE sessions SET seen=0")
        assert (await c.get("/api/me",headers=base)).status_code==401
        assert (await c.post("/api/logout",headers=base,json={})).status_code==401
    http(app,run)

@pytest.mark.parametrize("action",["archived","reset"])
def test_auth_race_last_admin_concurrent(app,action):
    a=app
    other=a.provision("second",a.pw,"admin",a.access)
    t=a.login("second",a.pw)
    barrier=threading.Barrier(2,timeout=5)
    def change(pair):
        barrier.wait()
        try:
            a.manage(pair[0],pair[1],action,secrets.token_urlsafe())
            return True
        except Problem as exc:
            assert exc.status in (401,409)
            return False
    with cf.ThreadPoolExecutor(2) as pool:
        outcomes=list(pool.map(change,[(a.access,other),((t,csrf(t)),a.admin)]))
    assert sorted(outcomes)==[False,True]
    with a.identity() as c:
        assert sql(c,"SELECT count(*) FROM users WHERE role='admin' AND state='active'").scalar_one()==(1 if action=="archived" else 2)
        assert sql(c,"SELECT count(*) FROM sessions JOIN users ON users.id=sessions.owner WHERE role='admin'").scalar_one()==1

def test_ownership_race_queued_generation(app,monkeypatch):
    started=threading.Event()
    from contextlib import contextmanager
    lock=app.lock
    @contextmanager
    def observed(*args,**kw):
        if not args:started.set()
        with lock(*args,**kw):yield
    monkeypatch.setattr(app,"lock",observed)
    backup=app.backup()
    with cf.ThreadPoolExecutor(1) as pool:
        def queue(step):
            if step=="before":
                queued.append(pool.submit(app.profile,app.ta,csrf(app.ta),
                    dict(revision=0,theme="Ember",mode="light")))
                assert started.wait(2)
        queued=[]
        app.restore(backup,hook=queue)
        with pytest.raises(Problem):queued[0].result()
    assert app.profile(app.login("alice",app.pw))["theme"]=="Graphite"

def test_independent_browser_fixture_roots(tmp_path):
    import runpy
    fresh=runpy.run_path("tests/live_case.py")["fresh"]
    for env in ("dev","qa"):
        first=tmp_path.resolve()/(env+"-1")
        second=tmp_path.resolve()/(env+"-2")
        owner,pw=fresh(first,env)
        a=auth.Accounts(first,env)
        token=a.login("operator",pw)
        a.profile(token,csrf(token),dict(revision=0,theme="Studio",mode="system"))
        other,key=fresh(second,env)
        assert owner!=other and pw!=key
        b=auth.Accounts(second,env)
        with pytest.raises(Problem):b.profile(token)
        with pytest.raises(Problem):b.login("operator",pw)
        p=b.profile(b.login("operator",key))
        assert (p["theme"],p["mode"],p["revision"])==("Graphite","dark",0)
        assert a.profile(a.login("operator",pw))["theme"]=="Studio"
        with pytest.raises(SystemExit):fresh(first,env)

def test_pool_and_provision_busy_teacher_does_not_block_another(app,monkeypatch):
    with app.identity() as c:
        path=app.workspace(sql(c,"SELECT store FROM registry WHERE owner=:o",o=app.alice).scalar_one())
    from contextlib import contextmanager
    waiting=threading.Event()
    @contextmanager
    def instrument(target,*args,**kwargs):
        if target==path:waiting.set()
        with db(target,*args,**kwargs) as c:yield c
    monkeypatch.setattr(auth,"db",instrument)
    with cf.ThreadPoolExecutor(2) as pool,db(path):
        blocked=pool.submit(app.profile,app.ta,csrf(app.ta),dict(revision=0,mode="dark",theme="Studio"))
        assert waiting.wait(2)
        other=pool.submit(app.profile,app.tb)
        assert other.result(timeout=.8)["id"]==app.bob and not blocked.done()
        with pytest.raises(OperationalError):blocked.result(timeout=2)
