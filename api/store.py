"""Every connection belongs to one synchronous operation, with no idle pools."""
import fcntl
import os
import re
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, text, URL
from sqlalchemy.pool import NullPool

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
HEAD = {"identity": "i1", "workspace": "w8"}
slots = BoundedSemaphore(8)

class Problem(Exception):
    def __init__(self, status=403, message="Access denied"):
        self.status, self.message = status, message
        super().__init__(message)

def require(ok, status=403, message="Access denied"):
    if not ok:
        raise Problem(status, message)

def uid():
    return secrets.token_hex(16)

def valid(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{32}", value))
    return value

def safe(path):
    require(path.is_absolute() and path.resolve() == path and not path.is_symlink())
    return path

def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def durable(path, value):
    tmp = path.with_name(uid())
    with tmp.open("x") as f:
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    sync_dir(path.parent)

def sql(c, statement, **kw):
    translate=c.info.get("academic_tables")
    return c.execute(text(translate(statement) if translate else statement), kw)

def one(c, statement, **kw):
    return sql(c, statement, **kw).mappings().one_or_none()

@contextmanager
def db(path, create=False, write=True):
    safe(path)
    require(create or path.is_file(), 503, "Store unavailable")
    engine = create_engine(URL.create("sqlite+pysqlite", database=str(path)),
                           poolclass=NullPool, hide_parameters=True,
                           connect_args={"timeout": 1})
    @event.listens_for(engine, "connect")
    def configure(raw, _):
        raw.isolation_level = None
        raw.execute("PRAGMA foreign_keys=ON")
        raw.execute("PRAGMA busy_timeout=1000")
        raw.execute("PRAGMA trusted_schema=OFF")
        require(raw.execute("PRAGMA foreign_keys").fetchone()[0] == 1, 503)
    try:
        with engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            yield c
    finally:
        engine.dispose()

def revision(c):
    return sql(c, "SELECT version_num FROM alembic_version").scalar_one()

def migrate(path, kind, target="head"):
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS / kind))
    with db(path, create=True) as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, target)
        require(revision(c) == (HEAD[kind] if target == "head" else target), 503)
        check(c)

def check(c):
    require(sql(c, "PRAGMA integrity_check").scalars().all() == ["ok"]
            and not sql(c, "PRAGMA foreign_key_check").first(), 503, "Integrity failure")

class Store:
    def __init__(self, root, env):
        require(env in {"dev","qa","prod"})
        self.env = env
        self.root = safe(Path(root).absolute())
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not self.root.stat().st_mode & 0o077, 503, "Private data directory required")
        self.marker = self.root / "MAINTENANCE"
        self.pointer = self.root / "CURRENT"

    @contextmanager
    def lock(self, exclusive=False, recover=False):
        require(slots.acquire(timeout=1), 503, "Busy")
        try:
            with safe(self.root / "lock").open("a") as f:
                end = time.monotonic()+3
                while True:
                    try:
                        fcntl.flock(f, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        require(time.monotonic()<end, 503, "Busy")
                        time.sleep(.02)
                require(recover or not self.marker.exists(), 503, "Maintenance")
                yield
        finally:
            slots.release()

    def init(self):
        with self.lock(True):
            if self.pointer.exists():
                self.verify()
                return
            name = uid()
            directory = self.gen(name)
            directory.mkdir(mode=0o700)
            migrate(directory/"identity.db","identity")
            with db(directory/"identity.db") as c:
                sql(c,"INSERT INTO settings VALUES ('installation',:i),('environment',:e)", i=uid(),e=self.env)
            sync_dir(directory)
            durable(self.pointer, name)

    def gen(self, name=None):
        return safe(self.root / valid(name or safe(self.pointer).read_text()))

    def workspace(self, key, gen=None):
        return safe(self.gen(gen) / (valid(key)+".db"))

    @contextmanager
    def identity(self):
        with self.lock(), db(self.gen()/"identity.db") as c:
            require(revision(c)==HEAD["identity"] and
                    sql(c,"SELECT value FROM settings WHERE key='environment'").scalar_one()==self.env,503)
            yield c

    def verify(self, gen=None, current=True):
        with db(self.gen(gen)/"identity.db",write=False) as c:
            check(c)
            require(not current or revision(c)==HEAD["identity"],503)
            require(sql(c,"SELECT value FROM settings WHERE key='environment'").scalar_one()==self.env)
            rows=sql(c,"SELECT id,store,state FROM users LEFT JOIN registry ON owner=id").mappings().all()
            for u in rows:
                valid(u["store"])
                if u["state"] in ("pending","migrated"):
                    continue
                with db(self.workspace(u["store"],gen),write=False) as w:
                    check(w)
                    if revision(w)=="w8":
                        from .years import verify_spaces
                        verify_spaces(w)
                    if revision(w)=="w7":
                        from .seating import verify
                        verify(w)
                    require(not current or revision(w)==HEAD["workspace"],503)
                    require(sql(w,"SELECT owner FROM preferences").scalar_one()==u["id"])
