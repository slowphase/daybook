"""Offline, disposable matching-binary rehearsal. No service, external state or listener."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import py_compile
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile

PRIOR="a6a6bf7d9903b7e8d7a839acbbe4d33bd44ed926"
SOURCE={"previous":"8c376e68309f7782c8008b06b6aa9db7d3e984f11addbb49dc5558af793a6ddd",
        "current":"bbe959423a46300c9d19f4dadd1c5803170eff3463ae7830e781a520cf8052c1"}
ROOT=Path(__file__).resolve().parents[1]

def digest(files):
    h=hashlib.sha256()
    for name,data in sorted(files.items()):
        h.update(name.encode()+b"\0"+hashlib.sha256(data).digest())
    return h.hexdigest()

def binary(root):
    return digest({str(p.relative_to(root)):p.read_bytes() for p in root.rglob("*") if p.is_file()})

def compile_release(dest,previous_zip):
    paths=["requirements.lock"]+[str(p.relative_to(ROOT)) for d in ["api","migrations"]
                                for p in (ROOT/d).rglob("*.py")]
    with zipfile.ZipFile(previous_zip) as z:
        releases={"previous":{p:z.read("daybook/"+p) for p in paths},
                  "current":{p:(ROOT/p).read_bytes() for p in paths}}
    output={}
    for label,files in releases.items():
        assert digest(files)==SOURCE[label],"Release input mismatch"
        for path,data in files.items():
            file=dest/label/path
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_bytes(data)
            if path.startswith("api/"):
                py_compile.compile(str(file),cfile=str(file)+"c",dfile=path,doraise=True,
                    invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
                file.unlink()
        output[label]=binary(dest/label)
        print(label,"artifact SHA256",output[label],flush=True)
    assert output["previous"]!=output["current"]
    return output

def check_pair(pair,key,signature,artifact,archive):
    assert hmac.compare_digest(hmac.digest(key,pair,"sha256"),signature)
    record=json.loads(pair)
    assert record["artifact"]==artifact and record["archive"]==archive

def run(previous_zip):
    assert sys.version_info[:3]==(3,13,18) and sys.flags.optimize==0
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        artifacts=compile_release(root,previous_zip)
        def execute(label,phase):
            folder=root/label
            assert binary(folder)==artifacts[label]
            subprocess.run([sys.executable,"-I","-B","-c",
                "import sys,runpy;sys.path.insert(0,sys.argv[1]);runpy.run_path(sys.argv[2])['exercise'](sys.argv[3])",
                str(folder),str(Path(__file__).resolve()),phase],cwd=folder,check=True)
            assert binary(folder)==artifacts[label]
        execute("previous","capture")
        archive,=list((root/"archives").glob("*.age"))
        key=secrets.token_bytes(32)
        pair=json.dumps(dict(artifact=artifacts["previous"],archive=hashlib.sha256(archive.read_bytes()).hexdigest(),
                             source=PRIOR,backup=archive.stem),sort_keys=True).encode()
        signature=hmac.digest(key,pair,"sha256")
        execute("current","upgrade")
        for artifact,cipher,tag in [(artifacts["current"],archive.read_bytes(),signature),
                                    (artifacts["previous"],b"altered",signature),
                                    (artifacts["previous"],archive.read_bytes(),bytes(32))]:
            try:check_pair(pair,key,tag,artifact,hashlib.sha256(cipher).hexdigest())
            except AssertionError:continue
            raise AssertionError("Accepted mismatched release, snapshot or tag")
        assert json.loads(pair)["backup"]==(root/"backup").read_text()==archive.stem
        check_pair(pair,key,signature,binary(root/"previous"),hashlib.sha256(archive.read_bytes()).hexdigest())
        execute("previous","restore")
        execute("previous","restart")
        execute("current","retry")
        print("PASS previous capture, current upgrade/write, three pairing refusals, previous restore/restart and current retry")

def exercise(phase):
    import api.auth
    from api.auth import csrf
    from api.recovery import Maintenance
    from api.store import db,sql,revision,check
    assert Path(api.auth.__file__)==Path.cwd()/"api/auth.pyc"
    p=Path.cwd().parent
    if phase=="capture":
        subprocess.run(["age-keygen","-o",p/"identity"],capture_output=True,check=True)
        (p/"pub").write_bytes(subprocess.check_output(["age-keygen","-y",p/"identity"]))
        (p/"mac").write_bytes(secrets.token_bytes(32))
        (p/"pw").write_text(secrets.token_urlsafe(30))
    a=Maintenance(p/"data","qa",p/"archives",p/"catalog",p/"pub",p/"mac",p/"identity")
    pw=(p/"pw").read_text()
    def state():
        a.verify()
        rows=[]
        with a.identity() as c:
            check(c)
            assert revision(c)=="i1"
            for owner,store,login,role,status in sql(c,"SELECT id,store,login,role,state FROM users JOIN registry ON id=owner ORDER BY login"):
                with db(a.workspace(store),write=False) as w:
                    check(w)
                    assert revision(w)=="w2"
                    prefs=sql(w,"SELECT owner,theme,mode,revision FROM preferences").one()
                    assert prefs[0]==owner
                    rows.append([owner,store,login,role,status,*prefs[1:]])
        assert len(rows)==3 and rows[0][4]=="archived"
        return rows
    if phase=="capture":
        a.init()
        a.provision("operator",pw,"admin")
        admin=a.login("operator",pw)
        auth=(admin,csrf(admin))
        a.provision("teacher",pw,access=auth)
        a.manage(auth,a.provision("archived",pw,access=auth),"archived")
        token=a.login("teacher",pw)
        a.profile(token,csrf(token),dict(theme="Studio",mode="light",revision=0))
        a.job(token,csrf(token))
        (p/"expected").write_text(json.dumps(state()))
        (p/"backup").write_text(a.backup())
        return
    expected=json.loads((p/"expected").read_text())
    if phase in ("upgrade","retry"):
        a.upgrade()
        assert state()==expected
        if phase=="upgrade":
            token=a.login("teacher",pw)
            a.profile(token,csrf(token),dict(theme="Ember",mode="dark",revision=1))
            assert state()[-1][-3:]==["Ember","dark",2]
            return
    if phase=="restore":
        assert state()!=expected
        original=a.pointer.read_text()
        a.restore((p/"backup").read_text())
        assert a.pointer.read_text()!=original
    assert state()==expected
    with a.identity() as c:
        assert not sql(c,"SELECT 1 FROM sessions").first() and not sql(c,"SELECT 1 FROM jobs").first()
    if phase=="restart":
        assert a.profile(a.login("teacher",pw))["theme"]=="Studio"
        assert a.login("operator",pw)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("previous_zip",type=Path,help="Sanitised original Stage 1B review ZIP")
    run(parser.parse_args().previous_zip)
