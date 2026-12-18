import hashlib
import hmac
import re
import secrets
import time
from functools import lru_cache
from threading import BoundedSemaphore
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from .store import Store, HEAD, db, migrate, one, require, revision, sql, uid

passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
IDLE, LIFETIME = 1800, 43200

def now():
    return int(time.time())

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def csrf(token):
    return digest("daybook:csrf:"+token)

# Bound Argon2 memory per API process, independently of database slots.
hash_slots = BoundedSemaphore(2)

def bounded_hash(operation,*args):
    require(hash_slots.acquire(blocking=False),503,"Password service busy")
    try:
        return operation(*args)
    finally:
        hash_slots.release()

def password_hash(password):
    require(14 <= len(password) <= 128, 422, "Use 14 to 128 characters")
    return bounded_hash(passwords.hash,password)

@lru_cache(maxsize=1)
def decoy():
    return bounded_hash(passwords.hash,secrets.token_urlsafe())

def matches(encoded, value):
    try:
        return bounded_hash(passwords.verify,encoded,value)
    except VerificationError:
        return False

def audit(c, kind, actor):
    sql(c,"INSERT INTO audit(kind,actor,stamp) VALUES(:k,:a,:t)", k=kind,a=actor,t=now())

def revoke(c, owner):
    sql(c,"DELETE FROM sessions WHERE owner=:o",o=owner)
    sql(c,"DELETE FROM jobs WHERE owner=:o",o=owner)
    sql(c,"UPDATE users SET epoch=epoch+1 WHERE id=:o",o=owner)

def expire(c, token):
    sql(c,"DELETE FROM jobs WHERE session=:d",d=digest(token))
    sql(c,"DELETE FROM sessions WHERE digest=:d",d=digest(token))

def session(c, token, proof=None, admin=False):
    u=one(c,"""SELECT u.*,r.store FROM users u JOIN sessions s ON u.id=s.owner
               JOIN registry r ON r.owner=u.id WHERE digest=:d AND state='active'
               AND seen>:idle AND created>:start""",d=digest(token),idle=now()-IDLE,start=now()-LIFETIME)
    require(u,401,"Sign in again")
    if proof is not None:
        require(proof.isascii() and hmac.compare_digest(csrf(token),proof))
    require(not admin or u["role"]=="admin")
    return u

def normal(login):
    value=login.strip().lower()
    require(re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,47}", value),422,"Use 3–48 letters, digits, dots, dashes or underscores")
    return value

class Accounts(Store):
    def provision(self, login, password, role="teacher", access=None, hook=lambda _:None):
        login=normal(login)
        require(role in ("teacher","admin"),422)
        # Only the interactive bootstrap has no access tuple. Never hold
        # the central write transaction over the provisioning hash.
        if access is not None:
            with self.identity() as c:
                session(c,*access,admin=True)
        encoded=password_hash(password)
        owner,store=uid(),uid()
        with self.identity() as c:
            if access is None:
                require(role=="admin" and not sql(c,"SELECT 1 FROM users UNION SELECT 1 FROM settings WHERE key='bootstrap'").first(),409,"Bootstrap closed")
                sql(c,"INSERT INTO settings VALUES ('bootstrap','closed')")
                # The bootstrap marker and active administrator commit together.
                self._workspace(owner,store)
                hook("bootstrap")
                state="active"
                actor=owner
            else:
                actor=session(c,*access,admin=True)["id"]
                state="pending"
            require(not one(c,"SELECT id FROM users WHERE login=:l",l=login),409,"Login unavailable")
            sql(c,"INSERT INTO users(id,login,password,role,state) VALUES(:o,:l,:p,:r,:s)",
                o=owner,l=login,p=encoded,r=role,s=state)
            sql(c,"INSERT INTO registry VALUES(:o,:s)",o=owner,s=store)
            audit(c,"created",actor)
        if access:
            hook("pending")
            self.resume(owner,access,hook)
        return owner

    def _workspace(self,owner,store):
        path=self.workspace(store)
        migrate(path,"workspace")
        with db(path) as w:
            sql(w,"INSERT OR IGNORE INTO preferences(id,owner,theme) VALUES(1,:o,'Graphite')",o=owner)
            require(sql(w,"SELECT owner FROM preferences").scalar_one()==owner)

    def resume(self,owner,access,hook=lambda _:None):
        with self.identity() as c:
            session(c,*access,admin=True)
            row=one(c,"SELECT store,state FROM registry JOIN users ON id=owner WHERE owner=:o",o=owner)
            require(row and row["state"] in ("pending","migrated"),409)
            self._workspace(owner,row["store"])
            sql(c,"UPDATE users SET state='migrated' WHERE id=:o",o=owner)
        hook("migrated")
        with self.identity() as c:
            session(c,*access,admin=True)
            require(sql(c,"UPDATE users SET state='active' WHERE id=:o AND state='migrated'",o=owner).rowcount==1,409)
            audit(c,"activated",owner)
        hook("active")

    def login(self,login,password,previous="",peer="local"):
        login=login.strip().lower()
        keys=[(digest("login:"+login),6),(digest("source:"+peer),35)]
        with self.identity() as c:
            sql(c,"DELETE FROM throttle WHERE until<=:t",t=now())
            for k,limit in keys:
                sql(c,"""INSERT INTO throttle VALUES(:k,1,:t)
                         ON CONFLICT(bucket) DO UPDATE SET count=count+1""",k=k,t=now()+300)
                require(sql(c,"SELECT count FROM throttle WHERE bucket=:k",k=k).scalar_one()<=limit,429,"Try later")
            row=one(c,"SELECT * FROM users WHERE login=:l AND state='active'",l=login)
        ok=matches(row["password"] if row else decoy(), password)
        require(ok and row,401,"Invalid login or password")
        token=secrets.token_urlsafe(32)
        with self.identity() as c:
            require(one(c,"SELECT id FROM users WHERE id=:o AND state='active' AND epoch=:e AND password=:p",
                        o=row["id"],e=row["epoch"],p=row["password"]),401)
            expire(c,previous)
            sql(c,"DELETE FROM sessions WHERE seen<=:i OR created<=:a",i=now()-IDLE,a=now()-LIFETIME)
            sql(c,"DELETE FROM jobs WHERE session NOT IN (SELECT digest FROM sessions)")
            sql(c,"DELETE FROM throttle WHERE bucket=:k",k=keys[0][0])
            sql(c,"INSERT INTO sessions VALUES(:d,:o,:t,:t)",d=digest(token),o=row["id"],t=now())
            audit(c,"login",row["id"])
        return token

    def manage(self,access,owner,action,value=None):
        if action=="resume":
            return self.resume(owner,access)
        with self.identity() as c:
            actor=session(c,*access,admin=True)
            target=one(c,"SELECT * FROM users WHERE id=:o",o=owner)
            require(target and target["state"] in ("active","disabled","archived"),404)
            if action=="reset":
                require(actor["id"]!=owner)
                sql(c,"UPDATE users SET password=:p WHERE id=:o",p=password_hash(value or ""),o=owner)
            else:
                require(action in ("disabled","active","archived"),422)
                if target["role"]=="admin" and action!="active":
                    require(sql(c,"SELECT 1 FROM users WHERE role='admin' AND state='active' AND id!=:o",o=owner).first(),409,"Keep an active administrator")
                sql(c,"UPDATE users SET state=:s WHERE id=:o",s=action,o=owner)
            revoke(c,owner)
            audit(c,action,actor["id"])

    def profile(self,token,proof=None,changes=None):
        def preferences(w,u):
            if changes:
                require(proof is not None)
                require(sql(w,"""UPDATE preferences SET theme=:theme,mode=:mode,revision=revision+1
                              WHERE id=1 AND owner=:owner AND revision=:revision""",
                            owner=u["id"],**changes).rowcount==1,409,"Settings changed. Reload and retry.")
            prefs=one(w,"SELECT theme,mode,revision FROM preferences WHERE owner=:o",o=u["id"])
            require(prefs)
            from .studio import current
            return dict(timezone=current(w).timezone,login=u["login"],role=u["role"],csrf=csrf(token),**prefs)
        return self.teaching(token,proof,bool(changes),preferences)

    def teaching(self,token,proof,write,operation):
        # Keep the installation generation pinned, but do not hold the central
        # writer while waiting for a busy teacher store. Recheck inside commit.
        with self.lock():
            identity=self.gen()/"identity.db"
            with db(identity,write=False) as lookup:
                require(revision(lookup)==HEAD["identity"] and
                        sql(lookup,"SELECT value FROM settings WHERE key='environment'").scalar_one()==self.env,503)
                u=session(lookup,token,proof)
            with db(self.workspace(u["store"]),write=write) as w:
                require(revision(w)==HEAD["workspace"],503)
                require(one(w,"SELECT owner FROM preferences WHERE owner=:o",o=u["id"]))
                result=operation(w,u)
                with db(identity) as c:
                    active=session(c,token,proof)
                    require((active["id"], active["store"])==(u["id"],u["store"]))
                    sql(c,"UPDATE sessions SET seen=:t WHERE digest=:d",t=now(),d=digest(token))
                    w.commit()
                    return dict(id=active["id"],**result)

    def deliver(self,token,proof,job_id,prepare):
        """Private job boundary. Never release work from a revoked context."""
        store=self.job(token,proof,job_id)
        result=prepare(store)
        require(self.job(token,proof,job_id)==store)
        return result

    def job(self,token,proof,job_id=None):
        with self.identity() as c:
            u=session(c,token,proof)
            if job_id is None:
                job_id=uid()
                sql(c,"INSERT INTO jobs VALUES(:i,:o,:d)",i=job_id,o=u["id"],d=digest(token))
                return job_id
            require(one(c,"SELECT id FROM jobs WHERE id=:i AND session=:d AND owner=:o",
                        i=job_id,d=digest(token),o=u["id"]))
            return u["store"]
