import hashlib
import hmac
import io
import json
import multiprocessing as mp
import os
import secrets
import shutil
import tarfile
import tempfile
from pathlib import Path
import pytest

from api.auth import csrf
from api.store import Problem,db,sql,migrate,revision,uid,durable
from api.recovery import sha, Maintenance
from conftest import keys

def bindings(a):
    with a.identity() as c:
        return dict(sql(c,"SELECT owner,store FROM registry").all())

def logical(a):
    with a.identity() as c:
        digest=hashlib.sha256()
        for query in ["SELECT * FROM users ORDER BY id","SELECT * FROM registry ORDER BY owner","SELECT * FROM sessions ORDER BY digest","SELECT * FROM jobs ORDER BY id"]:
            digest.update(repr(sql(c,query).all()).encode())
        for k in sql(c,"SELECT store FROM registry ORDER BY owner").scalars():
            with db(a.workspace(k),write=False) as w:
                digest.update(repr(sql(w,"SELECT * FROM preferences").all()).encode())
        return a.pointer.read_text(),digest.hexdigest()

def state(a):
    result={}
    with a.identity() as c:
        assert revision(c)=="i1"
        for row in sql(c,"SELECT id,login,password,role,state,epoch,store FROM users JOIN registry ON owner=id").mappings():
            owner=row["id"]
            with db(a.workspace(row["store"]),write=False) as w:
                content=hashlib.sha256(repr((revision(w),sql(w,"SELECT * FROM preferences").all())).encode()).digest()
            result[owner]=dict(store=row["store"],epoch=row["epoch"],content=content,
                user=(row["login"],row["role"],row["state"],hashlib.sha256(row["password"].encode()).digest()),
                sessions=sql(c,"SELECT * FROM sessions WHERE owner=:o ORDER BY digest",o=owner).all(),
                jobs=sql(c,"SELECT * FROM jobs WHERE owner=:o ORDER BY id",o=owner).all())
    return result

def change(a,t):
    a.profile(t,csrf(t),dict(theme="Ember",mode="light",revision=0))

def test_key_failure(app):
    a=app
    b=a.backup()
    before=logical(a)
    k=a.key.parent.parent/"k2"
    keys(k)
    orig=a.key,a.mac,a.recipient
    for key,mac in [(None,a.mac),(k/"key",a.mac),(orig[0],k/"absent"),(orig[0],k/"mac")]:
        a.key,a.mac=key,mac
        with pytest.raises(Problem):a.restore(b)
        assert logical(a)==before
    a.key,a.mac,a.recipient=k/"key",k/"mac",k/"pub"
    rotated=a.backup()
    a.restore(rotated)
    escrow=k.parent/"escrow"
    shutil.copytree(orig[0].parent,escrow)
    a.key,a.mac,a.recipient=escrow/"key",escrow/"mac",escrow/"pub"
    a.restore(b)
    a.verify()

@pytest.mark.parametrize("attack",["flip","truncate","manifest","payload","path","extra",
 "duplicate_json","symlink","hardlink","sparse","oversize","missing_json","missing_mac","recipient"])
def test_manifest_tamper(app,attack):
    a=app
    ident=a.backup()
    before=logical(a)
    path=a.archives/(ident+".age")
    if attack in ("flip","truncate"):
        data=bytearray(path.read_bytes())
        data[-3]^=1
        path.write_bytes(data if attack=="flip" else data[:-15])
    else:
        with tempfile.TemporaryDirectory(dir=a.root) as tmp:
            plain=Path(tmp)/"plain"
            a.age("-d","-i",a.key,"-o",plain,path)
            with tarfile.open(plain) as f:
                files={m.name:f.extractfile(m).read() for m in f}
            if attack=="manifest":
                m=json.loads(files["manifest.json"])
                m["members"][0]["id"]=uid()
                files["manifest.json"]=json.dumps(m).encode()
            if attack=="payload":
                files["identity.db"]=files["identity.db"][:-1]+b"x"
            if attack=="path":files["../outside.db"]=b"x"
            if attack=="extra":files[uid()+".db"]=b"x"
            if attack=="missing_json": del files["manifest.json"]
            if attack=="missing_mac": del files["manifest.mac"]
            if attack=="duplicate_json":
                files["manifest.json"]=b'{"format":1,'+files["manifest.json"][1:]
                files["manifest.mac"]=hmac.digest(a.secret(),files["manifest.json"],"sha256")
            with tarfile.open(plain,"w") as f:
                if attack in ("symlink","hardlink","sparse","oversize"):
                    item=tarfile.TarInfo(uid()+".db")
                    if attack=="oversize":
                        item.size=256*1024*1024+1
                        f.fileobj.write(item.tobuf())
                        f.offset+=512
                    elif attack=="sparse":
                        item.type=tarfile.GNUTYPE_SPARSE
                        f.addfile(item)
                    else:
                        item.type=tarfile.SYMTYPE if attack=="symlink" else tarfile.LNKTYPE
                        item.linkname="identity.db"
                        f.addfile(item)
                for n,b in files.items():
                    item=tarfile.TarInfo(n)
                    item.size=len(b)
                    f.addfile(item,io.BytesIO(b))
            path.unlink()
            a.age("-R",a.recipient,"-o",path,plain)
    if attack=="recipient":
        a.recipient=a.root.parent/"different.pub"
        a.recipient.write_bytes(b"different recipient")
    # Simulate access to the outer digest so that inner verification is exercised.
    entry=a.catalog/ident
    entry.write_text(json.dumps(dict(json.loads(entry.read_bytes()),digest=sha(path))))
    with pytest.raises(Problem,match={"duplicate_json":"Duplicate field","manifest":"MAC","payload":"Snapshot","flip":"decryption","truncate":"decryption"}.get(attack,"denied")):
        a.restore(ident)
    assert logical(a)==before
    assert not (a.root/"outside.db").exists()

def test_individual_restore(app):
    a=app
    task=a.job(a.ta,csrf(a.ta))
    other=a.job(a.tb,csrf(a.tb))
    original=state(a)
    b=a.backup(a.alice)
    old=bindings(a)
    change(a,a.ta);change(a,a.tb)
    before=logical(a)
    for o,p in [(a.bob,a.pw),(a.alice,"bad"),(None,None)]:
        with pytest.raises(Problem):a.restore(b,o,p)
        assert logical(a)==before
    before_cutover=state(a)
    a.restore(b,a.alice,a.pw)
    after=state(a)
    assert set(before_cutover)==set(after)==set(original)
    for o in (a.admin,a.bob,a.arch):assert before_cutover[o]==after[o]
    assert after[a.alice]["content"]==original[a.alice]["content"]
    assert after[a.alice]["user"]==original[a.alice]["user"]
    assert not after[a.alice]["jobs"] and not after[a.alice]["sessions"]
    with pytest.raises(Problem,match="Stale target binding"):
        a.restore(b,a.alice,a.pw,expected_store=old[a.alice])
    assert state(a)==after
    new=bindings(a)
    assert {i for i in old if old[i]!=new[i]}=={a.alice}
    with pytest.raises(Problem):a.job(a.ta,csrf(a.ta),task)
    assert a.job(a.tb,csrf(a.tb),other)==new[a.bob]
    assert a.profile(a.tb)["theme"]=="Ember"
    assert a.profile(a.login("alice",a.pw))["theme"]=="Graphite"
    a.verify()

def test_full_restore(app):
    a=app
    b=a.backup()
    old=bindings(a)
    for t in (a.ta,a.tb,a.token):change(a,t)
    with db(a.workspace(old[a.arch])) as c:sql(c,"UPDATE preferences SET theme='Lagoon'")
    reset=secrets.token_urlsafe()
    a.manage(a.access,a.alice,"reset",reset)
    a.manage(a.access,a.bob,"disabled")
    a.job(a.token,csrf(a.token))
    undo=a.restore(b)
    assert (a.catalog/undo).is_file()
    assert bindings(a)==old
    for t in (a.ta,a.tb,a.token):
        with pytest.raises(Problem):a.profile(t)
    assert a.profile(a.login("alice",reset))["theme"]=="Graphite"
    for n in ["bravo","charlie"]:
        with pytest.raises(Problem):a.login(n,a.pw)
    with a.identity() as c:assert not sql(c,"SELECT 1 FROM jobs").first()
    for key in old.values():
        with db(a.workspace(key)) as w:assert sql(w,"SELECT theme FROM preferences").scalar_one()=="Graphite"
    a.verify()

def test_full_restore_wrong_installation(app):
    a=app
    b=a.backup()
    foreign=Maintenance(a.root.parent/"other","dev",a.archives,a.catalog,a.recipient,a.mac,a.key)
    foreign.init()
    with pytest.raises(Problem):foreign.restore(b)
    with db(a.gen()/"identity.db") as c:
        sql(c,"UPDATE registry SET store=:k WHERE owner=:o",k=uid(),o=a.arch)
    with pytest.raises(Problem):a.backup()

def stop_process(a,b,owner,point):
    def stop(step):
        if step==point:os._exit(71)
    a.restore(b,owner,a.pw,hook=stop)

@pytest.mark.parametrize("single",[True,False])
@pytest.mark.parametrize("point",["before","after","revoking","revoked","committed"])
def test_restore_crash(app,single,point):
    a=app
    who=a.alice if single else None
    for token in [a.token,a.ta,a.tb]:a.job(token,csrf(token))
    original=state(a)
    b=a.backup(who)
    change(a,a.ta)
    change(a,a.tb)
    with db(a.workspace(bindings(a)[a.arch])) as w:
        sql(w,"UPDATE preferences SET theme='Ember'")
    current=state(a)
    previous=a.pointer.read_text()
    proc=mp.get_context("spawn").Process(target=stop_process,args=(a,b,who,point))
    proc.start();proc.join(20)
    assert proc.exitcode==71
    with pytest.raises(Problem):a.profile(a.tb)
    journal=json.loads(a.marker.read_bytes())
    assert journal["phase"]==("committed" if point=="committed" else "switching")
    a.recover()
    observed=state(a)
    a.recover();a.verify()
    assert state(a)==observed and not a.marker.exists()
    assert not list(a.root.glob(".recovery-*"))
    assert a.pointer.read_text()==(previous if single or point=="before" else journal["new"])
    affected=set() if point=="before" else ({a.alice} if single else set(original))
    for owner in original:
        got=observed[owner]
        if owner not in affected:
            assert got==current[owner]
        else:
            assert got["store"]==(journal["new"] if single else original[owner]["store"])
            assert got["content"]==original[owner]["content"]
            assert got["user"]==original[owner]["user"]
            assert got["epoch"]==current[owner]["epoch"]+1
            assert got["sessions"]==got["jobs"]==[]
    assert a.profile(a.login("alice",a.pw))["theme"]==("Ember" if point=="before" else "Graphite")
    if point!="before":
        with pytest.raises(Problem):a.profile(a.ta)

def test_restore_crash_ambiguous(app):
    a=app
    a.journal(dict(phase="switching",old=uid(),new=uid(),owner=None))
    with pytest.raises(Problem):a.recover()
    assert a.marker.exists()

def test_migration_recovery(app):
    a=app
    a.init()
    old=bindings(a)
    store=a.workspace(old[a.bob])
    store.unlink()
    migrate(store,"workspace","w1")
    with db(store) as c:sql(c,"INSERT INTO preferences(id,owner,theme) VALUES(1,:o,'Studio')",o=a.bob)
    baseline=logical(a)
    def full(name):
        if name==store.name:raise OSError(28,"simulated full disk")
    with pytest.raises(OSError):a.upgrade(full)
    assert logical(a)==baseline
    with pytest.raises(Problem):a.verify()
    for _ in range(2):
        a.upgrade()
        a.verify()
        with db(a.workspace(old[a.bob])) as c:
            assert revision(c)=="w8"
            assert sql(c,"SELECT theme,revision FROM preferences").one()==("Studio",0)
            assert "single_owner" in sql(c,"SELECT sql FROM sqlite_master WHERE name='preferences'").scalar_one()

def test_migration_recovery_busy(app):
    a=app
    with a.lock():
        with pytest.raises(Problem,match="Busy"):a.backup()
    assert not a.marker.exists()

@pytest.mark.parametrize("defect",["missing","bad_fk","mixed","duplicate"])
def test_full_restore_inner_validation(app, defect):
    """Even an authenticated package must satisfy the installation invariants."""
    import sqlite3,hmac
    a=app
    ident=a.backup()
    path=a.archives/(ident+".age")
    baseline=logical(a)
    with tempfile.TemporaryDirectory(dir=a.root) as tmp:
        plain=Path(tmp)/"archive"
        a.age("-d","-i",a.key,"-o",plain,path)
        with tarfile.open(plain) as tar:
            files={item.name:tar.extractfile(item).read() for item in tar}
        m=json.loads(files["manifest.json"])
        archived=bindings(a)[a.arch]+".db"
        if defect=="missing":
            del files[archived]
        elif defect=="mixed":
            files[archived]=files[bindings(a)[a.alice]+".db"]
        elif defect=="bad_fk":
            corrupt=Path(tmp)/"identity"
            corrupt.write_bytes(files["identity.db"])
            con=sqlite3.connect(corrupt)
            con.execute("PRAGMA foreign_keys=OFF")
            con.execute("INSERT INTO sessions VALUES('orphan','unknown',1,1)")
            con.commit();con.close()
            files["identity.db"]=corrupt.read_bytes()
        for name,payload in files.items():
            if name.endswith(".db"):
                m["files"][name].update(size=len(payload),sha256=hashlib.sha256(payload).hexdigest())
        raw=json.dumps(m).encode()
        files["manifest.json"]=raw
        files["manifest.mac"]=hmac.digest(a.secret(),raw,"sha256")
        with tarfile.open(plain,"w") as tar:
            for name,body in files.items():
                item=tarfile.TarInfo(name)
                item.size=len(body)
                tar.addfile(item,io.BytesIO(body))
                if defect=="duplicate" and name=="manifest.json":tar.addfile(item,io.BytesIO(body))
        path.unlink()
        a.age("-R",a.recipient,"-o",path,plain)
        entry=a.catalog/ident
        entry.write_text(json.dumps(dict(json.loads(entry.read_bytes()),digest=sha(path),
                                         manifest=hashlib.sha256(raw).hexdigest())))
    with pytest.raises(Problem):a.restore(ident)
    assert baseline==logical(a)
    a.verify()

def test_individual_restore_foreign_installation(app):
    a=app
    b=a.backup(a.alice)
    foreign=Maintenance(a.root.parent/"other","dev",a.archives,a.catalog,a.recipient,a.mac,a.key)
    foreign.init()
    identity=foreign.provision("alice",a.pw,"admin")
    baseline=state(foreign)
    with pytest.raises(Problem):foreign.restore(b,identity,a.pw)
    assert state(foreign)==baseline

def test_full_restore_account_changes(app):
    a=app
    before=state(a)
    ident=a.backup()
    added=a.provision("delta",a.pw,access=a.access)
    # Model a missing live registry entry without adding a deletion endpoint.
    with a.identity() as c:
        sql(c,"DELETE FROM registry WHERE owner=:o",o=a.arch)
        sql(c,"DELETE FROM users WHERE id=:o",o=a.arch)
        sql(c,"UPDATE users SET role='admin' WHERE id=:o",o=a.alice)
    current=state(a)
    undo=a.restore(ident)
    restored=state(a)
    assert restored.keys()==before.keys() and added not in restored
    assert restored[a.arch]["user"][2]=="disabled"
    assert restored[a.alice]["user"]==current[a.alice]["user"]
    assert all(not u["sessions"] and not u["jobs"] for u in restored.values())
    assert all(restored[k]["content"]==before[k]["content"] for k in restored)
    assert (a.catalog/undo).is_file()

@pytest.mark.parametrize("boundary",["capture","cutover"])
def test_full_restore_ownership_race_writer(app,monkeypatch,boundary):
    import threading,concurrent.futures
    from api import auth
    a=app
    original=auth.sql
    started=threading.Event()
    release=threading.Event()
    def pause(c,s,**kw):
        result=original(c,s,**kw)
        if s.startswith("UPDATE preferences"):
            started.set()
            assert release.wait(5)
        return result
    baseline=a.backup()
    monkeypatch.setattr(auth,"sql",pause)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        w=pool.submit(change,a,a.ta)
        assert started.wait(5)
        op=pool.submit(a.backup) if boundary=="capture" else pool.submit(a.restore,baseline)
        try:
            with pytest.raises(concurrent.futures.TimeoutError):op.result(.15)
        finally:release.set()
        w.result()
        undo=op.result()
    if boundary=="cutover":
        assert a.profile(a.login("alice",a.pw))["theme"]=="Graphite"
    a.restore(undo)
    assert a.profile(a.login("alice",a.pw))["theme"]=="Ember"

@pytest.mark.parametrize("point",["fsync","rename"])
def test_migration_recovery_storage_failure(app,point,monkeypatch):
    a=app
    old=logical(a)
    original=os.replace
    sync=os.fsync
    def fail_rename(src,dst):
        if dst==a.pointer:raise OSError(28,"storage full")
        original(src,dst)
    def fail_sync(fd):
        if any((os.fstat(fd).st_ino==f.stat().st_ino) for f in a.archives.glob("*.age")):
            raise OSError(28,"storage full")
        sync(fd)
    with monkeypatch.context() as patch:
        patch.setattr(os,"replace",fail_rename if point=="rename" else original)
        patch.setattr(os,"fsync",fail_sync if point=="fsync" else sync)
        with pytest.raises(OSError,match="storage full"):a.upgrade()
    if point=="rename":
        assert a.marker.exists()
        with pytest.raises(Problem):a.profile(a.ta)
    a.recover()
    assert logical(a)==old
    a.verify()

def test_migration_recovery_sqlite_ddl_and_http(app):
    import asyncio,httpx,sqlite3
    from sqlalchemy import event,Engine
    from sqlalchemy.exc import DatabaseError
    from api.main import create
    a=app
    old=bindings(a)
    store=a.workspace(old[a.bob])
    store.unlink()
    migrate(store,"workspace","w1")
    with db(store) as c:sql(c,"INSERT INTO preferences(id,owner) VALUES(1,:o)",o=a.bob)
    baseline=logical(a)
    origin="https://127.0.0.1:19441"
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create(a,origin)),base_url=origin) as c:
            res=await c.get("/api/me",headers={"Cookie":"__Host-daybook-dev="+a.tb})
            assert res.status_code==503
    asyncio.run(check())
    denied=[]
    def block(conn,_):
        def reject(action,table,*_):
            if action==sqlite3.SQLITE_DROP_TABLE and table=="preferences":
                denied.append(True)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(reject)
    event.listen(Engine,"connect",block)
    try:
        with pytest.raises(DatabaseError):a.upgrade()
    finally:event.remove(Engine,"connect",block)
    assert denied and logical(a)==baseline
    a.upgrade()
    a.verify()

def test_migration_recovery_empty_and_populated_identity(blank):
    a=blank
    for populated in (False, True):
        if populated:
            a.provision("owner",a.pw,"admin")
        baseline=state(a)
        for _ in range(2):
            a.upgrade()
            a.verify()
            with a.identity() as c:
                assert revision(c)=="i1"
                assert sql(c,"SELECT count(*) FROM users").scalar_one()==int(populated)
            for k,v in state(a).items():
                assert v["content"]==baseline[k]["content"] and v["user"]==baseline[k]["user"]

def test_restore_crash_inconsistent_committed_marker(app):
    def fail(phase):
        if phase=="committed":raise InterruptedError()
    with pytest.raises(InterruptedError):app.restore(app.backup(),hook=fail)
    with db(app.gen()/"identity.db") as c:
        sql(c,"DELETE FROM settings WHERE key='last_recovery'")
    with pytest.raises(Problem):app.recover()
    assert app.marker.exists()
