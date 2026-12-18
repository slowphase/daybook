import concurrent.futures as cf
import secrets
import threading
import time
import pytest
import httpx
from api import auth
from api.auth import csrf, digest, session, expire
from api.store import db, sql, Problem, uid
from api.main import create

def attempt(f,*args):
    try:
        return f(*args)
    except Problem:
        return None

def test_auth_race(blank):
    a=blank
    def cut(_):
        raise RuntimeError()
    with pytest.raises(RuntimeError):
        a.provision("alpha",a.pw,"admin",hook=cut)
    with cf.ThreadPoolExecutor(2) as pool:
        res=list(pool.map(lambda name:attempt(a.provision,name,a.pw,"admin"),["alpha","beta"]))
    assert sum(bool(v) for v in res)==1
    with pytest.raises(Problem):
        a.provision("third",a.pw,"admin")
    login="alpha" if res[0] else "beta"
    t=a.login(login,a.pw)
    other=a.provision("gamma",a.pw,"admin",(t,csrf(t)))
    u=a.login("gamma",a.pw)
    with cf.ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda pair:attempt(a.manage,(pair[0],csrf(pair[0])),pair[1],"disabled"),
                      [(t,next(filter(bool,res))),(u,other)]))
    with a.identity() as c:
        assert sql(c,"SELECT count(*) FROM users WHERE state='active' AND role='admin'").scalar_one()==1

def test_auth_race_rotation_and_rate(app,monkeypatch):
    a=app
    fresh=a.login("alice",a.pw,a.ta)
    assert fresh!=a.ta and not attempt(a.profile,a.ta)
    with a.identity() as c:
        assert sql(c,"SELECT digest FROM sessions WHERE owner=:o",o=a.alice).scalar_one()==digest(fresh)
    before=auth.now()
    monkeypatch.setattr(auth,"now",lambda:before+1801)
    assert not attempt(a.profile,fresh)
    monkeypatch.setattr(auth,"now",lambda:before+8)
    for i in range(6):
        with pytest.raises(Problem) as err:a.login("bravo","incorrect")
        assert err.value.status==401
    with pytest.raises(Problem) as err:a.login("bravo",a.pw)
    assert err.value.status==429
    with a.identity() as c:
        sql(c,"UPDATE sessions SET created=0 WHERE owner=:o",o=a.bob)
    assert not attempt(a.profile,a.tb)

@pytest.mark.parametrize("action",["disabled","reset","switch"])
def test_ownership_race(app,action):
    a=app
    tok=a.ta
    task=a.job(tok,csrf(tok))
    ready=threading.Event()
    resume=threading.Event()
    def pending():
        p=a.profile(tok)
        assert a.job(tok,csrf(tok),task)
        ready.set()
        assert resume.wait(10)
        with pytest.raises(Problem):a.profile(tok,csrf(tok),dict(theme="Studio",mode="light",revision=p["revision"]))
        with pytest.raises(Problem):a.job(tok,csrf(tok),task)
    with cf.ThreadPoolExecutor(1) as pool:
        f=pool.submit(pending)
        assert ready.wait(10)
        if action=="switch":a.login("bravo",a.pw,tok)
        else:a.manage(a.access,a.alice,action,secrets.token_urlsafe(22))
        resume.set()
        f.result()
    assert a.profile(a.tb)["theme"]=="Graphite"

def test_ownership_race_foreign(app):
    a=app
    assert not attempt(a.workspace,"../outside")
    x=a.profile(a.ta,csrf(a.ta),dict(theme="Studio",mode="system",revision=0))
    assert x["revision"]==1 and a.profile(a.tb)["theme"]=="Graphite"
    assert a.profile(a.token)["theme"]=="Graphite"
    with pytest.raises(Problem):a.profile(a.ta,csrf(a.ta),dict(theme="Ember",mode="light",revision=0))
    with pytest.raises(Problem):a.manage((a.ta,csrf(a.ta)),a.bob,"disabled")
    job=a.job(a.ta,csrf(a.ta))
    assert not attempt(a.job,a.tb,csrf(a.tb),job)
    with a.identity() as c:
        rows=dict(sql(c,"SELECT owner,store FROM registry").all())
    dest=a.workspace(rows[a.alice])
    dest.rename(dest.with_suffix(".held"))
    dest.symlink_to(a.workspace(rows[a.bob]))
    assert not attempt(a.profile,a.ta)
    dest.unlink()
    dest.write_bytes(a.workspace(rows[a.bob]).read_bytes())
    assert not attempt(a.profile,a.ta)

@pytest.mark.parametrize("point",["pending","migrated","active"])
def test_pool_and_provision(app,point):
    a=app
    def crash(s):
        if s==point:raise InterruptedError()
    with pytest.raises(InterruptedError):a.provision("delta",a.pw,access=a.access,hook=crash)
    with a.identity() as c:
        owner=sql(c,"SELECT id FROM users WHERE login='delta'").scalar_one()
    if point!="active":
        assert not attempt(a.login,"delta",a.pw)
        a.resume(owner,a.access)
    assert a.profile(a.login("delta",a.pw))["id"]==owner
    with a.identity() as c:
        assert sql(c,"SELECT count(*) FROM registry WHERE owner=:o",o=owner).scalar_one()==1

def test_pool_and_provision_bound(app):
    a=app
    with cf.ThreadPoolExecutor(12) as pool:
        people=[a.ta,a.tb]*12
        assert [p["id"] for p in pool.map(a.profile,people)]==[a.alice,a.bob]*12
    with a.identity() as c:
        assert sql(c,"PRAGMA foreign_keys").scalar_one()==1
        assert sql(c,"PRAGMA busy_timeout").scalar_one()==1000
        key=sql(c,"SELECT store FROM registry WHERE owner=:o",o=a.alice).scalar_one()
    from sqlalchemy.exc import OperationalError
    with db(a.workspace(key)):
        start=time.monotonic()
        with pytest.raises(OperationalError):a.profile(a.ta,csrf(a.ta),dict(theme="Studio",mode="dark",revision=0))
        assert time.monotonic()-start<3
        assert a.profile(a.tb)["theme"]=="Graphite"

def test_http_auth(app):
    import asyncio
    a=app
    async def run():
        origin="https://127.0.0.1:19441"
        transport=httpx.ASGITransport(app=create(a,origin))
        async with httpx.AsyncClient(transport=transport,base_url=origin) as c:
            assert (await c.get("/api/me")).status_code==401
            assert (await c.get("/api/accounts")).status_code==401
            assert (await c.get("/api/me",headers={"Host":"wrong.invalid"})).status_code==400
            values=dict(login="alice",password=a.pw)
            for headers in [{},{"origin":"https://wrong.invalid"}]:
                assert (await c.post("/api/login",json=values,headers=headers)).status_code==403
            c.headers["origin"]=origin
            r=await c.post("/api/login",json=values)
            assert r.status_code==200
            cookie=r.headers["set-cookie"].lower()
            assert all(k in cookie for k in ["__host-daybook-dev=","httponly","secure","samesite=lax","path=/"]) and "domain" not in cookie
            assert r.headers["cache-control"]=="no-store" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
            assert (await c.get("/api/accounts")).status_code==403
            data=dict(theme="Lagoon",mode="light",revision=0)
            assert (await c.post("/api/preferences",json=data)).status_code==403
            c.headers["X-CSRF-Token"]=r.json()["csrf"]
            assert (await c.post("/api/preferences",json={**data,"owner":a.bob})).status_code==422
            assert (await c.post("/api/preferences",json=data)).status_code==200
            assert (await c.get("/api/me")).json()["theme"]=="Lagoon"
            assert (await c.post("/api/logout",json={})).status_code==200
            assert (await c.get("/api/me")).status_code==401
            c.cookies.set("__Host-daybook-qa",a.ta)
            assert (await c.get("/api/me")).status_code==401
            r=await c.post("/api/login",json=values)
            c.headers["X-CSRF-Token"]=r.json()["csrf"]
            assert (await c.post("/api/password",json=dict(current=a.pw,replacement=secrets.token_urlsafe()))).status_code==200
            assert not attempt(a.profile,a.ta)
    asyncio.run(run())

def test_auth_race_bootstrap_operator_tty(blank,monkeypatch):
    from api import operator
    import sys
    monkeypatch.setenv("APP_ENV","dev")
    monkeypatch.setenv("DATA_ROOT",str(blank.root))
    monkeypatch.setattr(sys,"argv",["operator","bootstrap","--login","first"])
    monkeypatch.setattr(sys.stdin,"isatty",lambda:False)
    with pytest.raises(Problem):operator.main()
    monkeypatch.setattr(sys.stdin,"isatty",lambda:True)
    monkeypatch.setattr(sys.stderr,"isatty",lambda:True)
    monkeypatch.setattr("builtins.input",lambda msg:"dev")
    monkeypatch.setattr(operator.getpass,"getpass",lambda msg:blank.pw)
    operator.main()
    with pytest.raises(Problem):operator.main()
    assert blank.profile(blank.login("first",blank.pw))["role"]=="admin"

def test_http_private_defaults(app):
    import asyncio
    from pathlib import Path
    async def check():
        origin="https://127.0.0.1:19441"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create(app,origin,Path("dist"))),base_url=origin) as c:
            assert (await c.get("/")).status_code==200
            assert (await c.get("/sw.js")).status_code==200
            for path in ["/.local/audit","/api/store.py","/docs","/openapi.json","/identity.db"]:
                assert (await c.get(path)).status_code==404
            assert (await c.get("/api/me",headers={"Sec-Fetch-Site":"cross-site"})).status_code==403
            assert (await c.post("/api/signup",json={},headers={"Origin":origin})).status_code in (404,405)
            assert (await c.post("/api/login",json={"password":"x"*9000},headers={"Origin":origin})).status_code==413
            r=await c.post("/api/login",json={"login":"operator","password":app.pw},headers={"Origin":origin})
            assert r.status_code==200
            assert (await c.get("/api/accounts")).status_code==200
            hdr={"Origin":origin,"X-CSRF-Token":r.json()["csrf"]}
            bad=await c.post("/api/accounts",headers=hdr,json={"login":"<script>","role":"teacher","password":app.pw})
            assert bad.status_code==422 and app.pw not in bad.text
            assert (await c.post("/api/login",json={},headers={"Origin":origin,"Host":"other.invalid"})).status_code==400
    asyncio.run(check())

def test_ownership_race_concurrent_writes(app):
    a=app
    gate=threading.Barrier(2)
    def update(theme):
        gate.wait(timeout=5)
        return attempt(a.profile,a.ta,csrf(a.ta),dict(theme=theme,mode="light",revision=0))
    with cf.ThreadPoolExecutor(2) as pool:
        results=list(pool.map(update,["Studio","Ember"]))
    assert sum(bool(r) for r in results)==1
    assert a.profile(a.ta)["revision"]==1 and a.profile(a.tb)["revision"]==0

def test_pool_and_provision_duplicate(app):
    def create_account(login):
        return attempt(app.provision,login,app.pw,"teacher",app.access)
    with cf.ThreadPoolExecutor(2) as pool:
        ids=list(pool.map(create_account,["Echo","echo"]))
    assert sum(bool(v) for v in ids)==1
    with app.identity() as c:
        assert sql(c,"SELECT count(*) FROM users JOIN registry ON owner=id WHERE login='echo' AND state='active'").scalar_one()==1
