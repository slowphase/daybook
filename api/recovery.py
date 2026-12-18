"""Offline operator actions. Only this coordinator may switch a live generation."""
import hashlib
import hmac
import json
import os
import subprocess
import shutil
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .auth import Accounts, matches, revoke
from .store import (HEAD, check, db, durable, migrate, one, require, revision,
                    safe, sql, sync_dir, uid, valid)

LIMIT=256*1024*1024
def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def unique(pairs):
    obj=dict(pairs)
    require(len(pairs)==len(obj),422,"Duplicate field")
    return obj

def checked_json(b):
    return json.loads(b,object_pairs_hook=unique)

def no_op(_):
    pass

def snapshot(source,target):
    require(source.is_file() and not target.exists())
    with db(source,write=False) as src, db(target,create=True,write=False) as dst:
        # sqlite3 backup requires the destination outside a transaction.
        dst.exec_driver_sql("ROLLBACK")
        deadline=time.monotonic()+10
        def progress(*_):
            require(time.monotonic()<deadline,503,"Backup timed out")
        src.connection.driver_connection.backup(dst.connection.driver_connection,pages=128,progress=progress)
        check(dst)
        return revision(dst)

def inventory(c):
    return [dict(r) for r in sql(c,"""SELECT id,store,state FROM users
        LEFT JOIN registry ON owner=id ORDER BY id""").mappings()]

def validate_owner(path,owner,expected):
    with db(path,write=False) as w:
        check(w)
        require(revision(w)==expected)
        if expected=="w8":
            from .years import verify_spaces
            verify_spaces(w)
        if expected=="w7":
            from .seating import verify
            verify(w)
        require(sql(w,"SELECT owner FROM preferences").scalar_one()==owner)

class Maintenance(Accounts):
    def __init__(self,root,env,archives,catalog,recipient,mac,identity=None):
        super().__init__(root,env)
        self.archives=safe(Path(archives).absolute())
        self.catalog=safe(Path(catalog).absolute())
        for d in [self.archives,self.catalog]:
            d.mkdir(mode=0o700,parents=True,exist_ok=True)
            require(not d.stat().st_mode & 0o077)
        roots=[self.root,self.archives,self.catalog]
        require(len(set(roots))==3 and all(x not in y.parents for x in roots for y in roots))
        self.recipient=safe(Path(recipient).absolute())
        self.mac=safe(Path(mac).absolute())
        self.key=safe(Path(identity).absolute()) if identity else None
        for secret in (self.mac,self.key):
            require(not secret or all(x not in secret.parents for x in roots))

    def secret(self):
        require(self.mac.is_file() and not self.mac.stat().st_mode & 0o077)
        key=self.mac.read_bytes()
        require(len(key)==32)
        return key

    def age(self,*args):
        result=subprocess.run(["age",*args],stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
        require(result.returncode==0,422,"Encryption or decryption failed")

    def journal(self,state):
        durable(self.marker,json.dumps(state,sort_keys=True))

    def cleanup(self):
        # Only under the installation lock. Recover scratch left by process death.
        for path in self.root.glob(".recovery-*"):
            if path.is_dir() and not path.is_symlink() and path.parent==self.root:
                shutil.rmtree(path)

    def done(self):
        self.marker.unlink()
        sync_dir(self.root)

    @contextmanager
    def freeze(self):
        with self.lock(True):
            old=valid(self.pointer.read_text())
            self.journal(dict(phase="preparing",old=old))
            try:
                yield old
            finally:
                # Failures before cutover cannot have changed live stores.
                if self.marker.exists() and checked_json(self.marker.read_bytes())["phase"]=="preparing":
                    self.done()

    def describe(self):
        with db(self.gen()/"identity.db",write=False) as c:
            rows=inventory(c)
            require(all(u["state"] in {"active","disabled","archived"} for u in rows),409,"Finish pending accounts first")
            require(sql(c,"SELECT value FROM settings WHERE key='environment'").scalar_one()==self.env)
            return sql(c,"SELECT value FROM settings WHERE key='installation'").scalar_one(),rows

    def backup(self,owner=None):
        with self.freeze():
            return self.capture(owner)

    def capture(self,owner=None):
        install,rows=self.describe()
        ident=uid()
        key=self.secret()
        if owner:
            rows=[r for r in rows if r["id"]==valid(owner)]
            require(len(rows)==1)
        manifest=dict(format=1,release="0.1.0-alpha.1",backup=ident,environment=self.env,
            installation=install,scope=owner or "full",created=int(time.time()),members=rows,
            recipient=sha(self.recipient),mac_id=hashlib.sha256(key).hexdigest(),files={})
        with tempfile.TemporaryDirectory(prefix=".recovery-",dir=self.root) as tmp:
            scratch=Path(tmp)
            names=[] if owner else ["identity.db"]
            names.extend(valid(r["store"])+".db" for r in rows)
            for name in names:
                dest=scratch/name
                rev=snapshot(safe(self.gen()/name),dest)
                if name!="identity.db":
                    validate_owner(dest,next(r["id"] for r in rows if r["store"]+".db"==name),rev)
                manifest["files"][name]=dict(size=dest.stat().st_size,sha256=sha(dest),revision=rev)
            raw=json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()
            (scratch/"manifest.json").write_bytes(raw)
            (scratch/"manifest.mac").write_bytes(hmac.digest(key,raw,"sha256"))
            tar=scratch/"package.tar"
            with tarfile.open(tar,"w",format=tarfile.USTAR_FORMAT) as archive:
                for name in [*names,"manifest.json","manifest.mac"]:
                    archive.add(scratch/name,arcname=name,recursive=False)
            require(tar.stat().st_size<LIMIT-65536,413)
            output=self.archives/(ident+".age")
            self.age("-R",self.recipient,"-o",output,tar)
            with output.open("rb") as f:
                os.fsync(f.fileno())
            sync_dir(self.archives)
            record={k:manifest[k] for k in ("backup","scope","installation","recipient","mac_id","created")}
            record.update(digest=sha(output),manifest=hashlib.sha256(raw).hexdigest())
            durable(self.catalog/ident,json.dumps(record))
            return ident

    def unpack(self,ident,owner,scratch,allow_old=False,*,cold_install=None):
        record=checked_json(safe(self.catalog/valid(ident)).read_bytes())
        package=safe(self.archives/(ident+".age"))
        require(package.stat().st_size<=LIMIT and sha(package)==record["digest"],422,"Ciphertext mismatch")
        require(self.key and self.key.is_file() and not self.key.stat().st_mode & 0o077)
        tar=scratch/"staged.tar"
        self.age("-d","-i",self.key,"-o",tar,package)
        files={}
        with tarfile.open(tar,"r:") as archive:
            for member in archive:
                n=member.name
                require(member.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and member.sparse is None and n not in files and len(files)<1024)
                if n not in ("identity.db","manifest.mac","manifest.json"):
                    require(n.endswith(".db"))
                    valid(n[:-3])
                require(0<member.size<=LIMIT and sum(map(len,files.values()))+member.size<=LIMIT)
                files[n]=archive.extractfile(member).read()
        require({"manifest.mac","manifest.json"}<=files.keys())
        raw=files.pop("manifest.json")
        key=self.secret()
        require(hmac.compare_digest(files.pop("manifest.mac"),hmac.digest(key,raw,"sha256")),422,"Manifest MAC failure")
        m=checked_json(raw)
        if cold_install is None:
            install,live=self.describe()
        else:
            require(owner is None and not self.pointer.exists())
            install=valid(cold_install)
        require(m["backup"]==ident and m["scope"]==(owner or "full") and m["format"]==1)
        require(m["installation"]==install and m["environment"]==self.env)
        require(m["mac_id"]==hashlib.sha256(key).hexdigest() and m["recipient"]==sha(self.recipient))
        require(all(m[k]==record[k] for k in ("backup","scope","installation","recipient","mac_id","created")))
        require(hashlib.sha256(raw).hexdigest()==record["manifest"])
        rows=m["members"]
        if owner:
            require(len(rows)==1 and rows[0]["id"]==owner)
            require(rows[0]["state"]=="active" and any(
                u["id"]==owner and u["state"]=="active" for u in live))
        expected={valid(u["store"])+".db" for u in rows}
        require(len(expected)==len(rows))
        if not owner:
            expected.add("identity.db")
        require(set(files)==set(m["files"])==expected)
        for n,data in files.items():
            attr=m["files"][n]
            require(attr["size"]==len(data) and hashlib.sha256(data).hexdigest()==attr["sha256"],422,"Snapshot mismatch")
            (scratch/n).write_bytes(data)
        for u in rows:
            name=u["store"]+".db"
            rev=m["files"][name]["revision"]
            require(rev==HEAD["workspace"] or (allow_old and rev in ("w1","w2","w3","w4","w5","w6","w7")))
            validate_owner(scratch/name,u["id"],rev)
        if not owner:
            with db(scratch/"identity.db",write=False) as c:
                check(c)
                require(revision(c)==m["files"]["identity.db"]["revision"]==HEAD["identity"] and inventory(c)==rows)
                require(sql(c,"SELECT value FROM settings WHERE key='installation'").scalar_one()==install)
        return m,record["manifest"]

    def restore(self,ident,owner=None,password=None,hook=no_op,*,expected_store=None):
        # The expected target is captured before operator confirmation. The
        # historical source store may legitimately differ after another restore.
        if owner and expected_store is None:
            with self.identity() as c:
                expected_store=sql(c,"SELECT store FROM registry WHERE owner=:o",o=owner).scalar()

        with self.freeze() as old, tempfile.TemporaryDirectory(prefix=".recovery-",dir=self.root) as tmp:
            scratch=Path(tmp)
            m,manifest=self.unpack(ident,owner,scratch)
            if owner:
                with db(self.gen()/"identity.db",write=False) as c:
                    row=one(c,"SELECT password,store FROM users JOIN registry ON owner=id WHERE id=:o AND state='active'",o=owner)
                    require(row and row["store"]==expected_store,409,"Stale target binding")
                    require(row and matches(row["password"],password or ""))
                    old=row["store"]
            if not owner:
                _,live=self.describe()
                restored={u["id"] for u in m["members"] if u["state"]=="active"}
                with db(self.gen()/"identity.db",write=False) as c:
                    admins=set(sql(c,"SELECT id FROM users WHERE state='active' AND role='admin'").scalars())
                require(not live or admins & restored,409,"No matching enabled administrator")
            undo=self.capture(owner)
            new=uid()
            if owner:
                snapshot(scratch/(m["members"][0]["store"]+".db"),self.workspace(new))
                sync_dir(self.gen())
            else:
                self.gen(new).mkdir(mode=0o700)
                for name in m["files"]:
                    snapshot(scratch/name,self.gen(new)/name)
                self.verify(new)
                sync_dir(self.gen(new))
            self.switch(dict(old=old,new=new,owner=owner,undo=undo,manifest=manifest),hook)
            return undo

    def cold(self,ident,installation,login,password,hook=no_op):
        """Recover to an empty peer using an independently escrowed identity."""
        with self.lock(True):
            require(not self.pointer.exists() and all(p.name=="lock" for p in self.root.iterdir()),
                    409,"Use an empty private recovery directory.")
            new=uid()
            state=dict(phase="cold-preparing",new=new,backup=valid(ident))
            self.journal(state)
            try:
                with tempfile.TemporaryDirectory(prefix=".recovery-",dir=self.root) as tmp:
                    scratch=Path(tmp)
                    manifest,_=self.unpack(ident,None,scratch,cold_install=valid(installation))
                    require(manifest["release"]=="0.1.0-alpha.1",409,"Use the matching release.")
                    with db(scratch/"identity.db") as c:
                        admin=one(c,"""SELECT id,password FROM users WHERE login=:login
                            AND state='active' AND role='admin'""",login=login)
                        require(admin and matches(admin["password"],password))
                        require(sql(c,"SELECT value FROM settings WHERE key='environment'").scalar_one()==self.env)
                        for user in inventory(c):
                            require(user["state"] in ("active","disabled","archived"))
                            revoke(c,user["id"])
                        sql(c,"DELETE FROM jobs")
                        sql(c,"DELETE FROM sessions")
                        sql(c,"INSERT OR REPLACE INTO settings VALUES ('last_recovery',:i)",i=ident)
                    dest=self.gen(new)
                    dest.mkdir(mode=0o700)
                    for name in manifest["files"]:
                        snapshot(scratch/name,dest/name)
                    self.verify(new)
                    sync_dir(dest)
                    state.update(phase="cold-ready",prepared={n:sha(dest/n) for n in manifest["files"]})
                    self.journal(state)
                hook("before")
                durable(self.pointer,new)
                hook("after")
                self.cold_reconcile(state)
            except Exception:
                if not self.pointer.exists():
                    self.cold_reconcile(state)
                raise

    def cold_reconcile(self,state):
        dest=self.gen(valid(state["new"]))
        if not self.pointer.exists():
            # No installation was published. Remove only this staged generation.
            if dest.exists():
                shutil.rmtree(dest)
        else:
            require(self.gen()==dest and state["phase"]=="cold-ready",503)
            require(set(state["prepared"])=={p.name for p in dest.iterdir()},503)
            for path in dest.iterdir():
                require(sha(safe(path))==state["prepared"][path.name],503)
            self.verify()
            with db(dest/"identity.db",write=False) as c:
                require(sql(c,"SELECT value FROM settings WHERE key='last_recovery'").scalar()==state["backup"]
                        and not sql(c,"SELECT 1 FROM sessions").first() and not sql(c,"SELECT 1 FROM jobs").first(),503)
        self.done()

    def upgrade(self,hook=no_op):
        with self.freeze() as old, tempfile.TemporaryDirectory(prefix=".recovery-",dir=self.root) as tmp:
            ident=self.capture()
            scratch=Path(tmp)
            m,manifest=self.unpack(ident,None,scratch,True)
            new=uid()
            self.gen(new).mkdir(mode=0o700)
            for n in ["identity.db"]+[r["store"]+".db" for r in m["members"]]:
                path=self.gen(new)/n
                snapshot(scratch/n,path)
                migrate(path,"identity" if n=="identity.db" else "workspace")
                hook(n)
            self.verify(new)
            sync_dir(self.gen(new))
            self.switch(dict(old=old,new=new,owner=None,undo=ident,manifest=manifest),hook)
            return ident

    def switch(self,state,hook):
        # Pin the prepared files independently of the live pointer.
        targets=([self.workspace(state["new"])] if state["owner"] else
                 sorted(self.gen(state["new"]).glob("*.db")))
        state.update(phase="switching",prepared={p.name:sha(p) for p in targets})
        self.journal(state)
        hook("before")
        if state["owner"]:
            with db(self.gen()/"identity.db") as c:
                require(sql(c,"UPDATE registry SET store=:n WHERE owner=:o AND store=:s",
                    n=state["new"],o=state["owner"],s=state["old"]).rowcount==1)
        else:
            durable(self.pointer,state["new"])
        hook("after")
        self.reconcile(state,hook)

    def recover(self):
        with self.lock(True,recover=True):
            self.cleanup()
            if self.marker.exists():
                self.reconcile(checked_json(self.marker.read_bytes()),no_op)

    def reconcile(self,state,hook):
        if state["phase"] in ("cold-preparing","cold-ready"):
            return self.cold_reconcile(state)
        owner=state.get("owner")
        active=self.pointer.read_text()
        if owner:
            with db(self.gen()/"identity.db",write=False) as c:
                active=sql(c,"SELECT store FROM registry WHERE owner=:o",o=owner).scalar_one()
        if active==state["old"]:
            self.verify(current=False)
            self.done()
            return
        require(active==state.get("new"),503,"Unknown generation")
        self.verify()
        for name,expected in state["prepared"].items():
            if name!="identity.db":
                require(sha(safe(self.gen()/name))==expected,503,"Changed workspace")
        if state["phase"]=="committed":
            with db(self.gen()/"identity.db",write=False) as c:
                require(sql(c,"SELECT value FROM settings WHERE key='last_recovery'").scalar()==state["undo"],
                        503,"Recovery marker mismatch")
            self.done()
            return
        with db(self.gen()/"identity.db") as c:
            if sql(c,"SELECT value FROM settings WHERE key='last_recovery'").scalar()==state["undo"]:
                self.done()
                return
            if owner:
                revoke(c,owner)
            else:
                # Never resurrect an obsolete credential, removed account or role.
                with db(self.gen(state["old"])/"identity.db",write=False) as old:
                    for u in inventory(c):
                        prior=one(old,"SELECT * FROM users WHERE id=:o",o=u["id"])
                        if prior:
                            sql(c,"UPDATE users SET state=:s,password=:p,role=:r WHERE id=:o",
                                s=prior["state"] if prior["state"]!="active" else u["state"],
                                p=prior["password"],r=prior["role"],o=u["id"])
                        else:
                            sql(c,"UPDATE users SET state='disabled' WHERE id=:o",o=u["id"])
                        revoke(c,u["id"])
                    if sql(old,"SELECT 1 FROM users").first():
                        require(sql(c,"SELECT 1 FROM users WHERE role='admin' AND state='active'").first(),
                                409,"Recovery requires an active administrator")
            hook("revoking")
            sql(c,"INSERT OR REPLACE INTO settings VALUES ('last_recovery',:i)",i=state["undo"])
        hook("revoked")
        self.verify()
        state["phase"]="committed"
        self.journal(state)
        hook("committed")
        self.done()
