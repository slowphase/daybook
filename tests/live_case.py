"""One explicitly supervised future Linux case. Never called by Playwright."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from api.auth import Accounts

def check(ok,message):
    if not ok:
        raise SystemExit(message)

def fresh(data,env):
    check(env in {"dev","qa"} and not data.exists(),"New synthetic root required")
    secret=secrets.token_urlsafe(32)
    store=Accounts(data,env)
    store.init()
    owner=store.provision("operator",secret,"admin")
    store.verify()
    return owner,secret

def expect_certificate(url,ca,mode):
    trusted=ssl.create_default_context(cafile=ca)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=trusted))
    try:
        with opener.open(url+"/health",timeout=2) as response:
            check(not mode and json.load(response)=={"ready":True},"Unexpected response")
    except urllib.error.URLError as e:
        if not isinstance(e.reason,ssl.SSLCertVerificationError):raise
        allowed={"issuer":{18,19,20,21},"san":{64}}
        check(e.reason.verify_code in allowed.get(mode,set()),"Wrong TLS failure")

def negative_pair(mode,env,work):
    # Negative witnesses never load the app. Require purpose-specific test
    # material, independently prepared inside the disposable runner.
    cert=Path(os.environ["NEGATIVE_CERT"]).resolve(strict=True)
    key=Path(os.environ["NEGATIVE_KEY"]).resolve(strict=True)
    ca=Path(os.environ["NEGATIVE_CA"]).resolve(strict=True)
    check(not key.stat().st_mode & 0o077,"Protect witness key")
    check((ca.read_bytes()==Path(env["TEST_CA"]).read_bytes())==(mode=="san"),"Incorrect issuer")
    ip={"dev":"127.0.0.1","qa":"127.0.0.2"}[env["APP_ENV"]]
    target=ip if mode=="issuer" else "192.0.2.1"
    subprocess.run(["openssl","verify","-CAfile",ca,"-purpose","sslserver","-verify_ip",target,cert],check=True)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert,key)
    (work/"witness.py").write_text(
        "async def app(scope,receive,send):\n"
        "    await send({'type':'http.response.start','status':418,'headers':[]})\n"
        "    await send({'type':'http.response.body','body':b'witness'})\n")
    return [sys.executable,"-m","uvicorn","witness:app","--lifespan","off","--no-access-log",
            "--no-proxy-headers","--host",ip,"--port",env["PUBLIC_ORIGIN"].rsplit(":",1)[1],
            "--ssl-certfile",str(cert),"--ssl-keyfile",str(key)]

def report_summary(path):
    # Never copy messages, snippets, paths, attachments, stdout or arbitrary JSON.
    summary={}
    try:
        report=json.loads(path.read_bytes())
        counts=report.get("stats",{})
        summary["counts"]={k:counts[k] for k in ("expected","unexpected","skipped","flaky")
                           if type(counts.get(k)) is int and 0<=counts[k]<=10000}
        def specs(suite):
            yield from suite.get("specs",[])
            for child in suite.get("suites",[]):yield from specs(child)
        for spec in specs(report):
            for test in spec["tests"]:
                for result in test["results"]:
                    if result.get("status") not in ("failed","timedOut","interrupted","skipped"):continue
                    summary["status"]=result["status"]
                    error=result.get("error") or {}
                    message=str(error.get("message",""))
                    for token,category in (("Timeout","timeout"),("CERT_","certificate"),
                                           ("SSL_ERROR_","tls"),("expect(","assertion"),
                                           ("browserType.launch","browser-launch")):
                        if token in message:
                            summary["category"]=category
                            break
                    match=re.search(r"shell\.spec\.ts:(\d{1,5}):(\d{1,5})\b",str(error.get("stack","")))
                    if match:summary["assertion_line"]=int(match[1])
                    if type(spec.get("line")) is int:summary["test_line"]=spec["line"]
                    return summary
    except (OSError,ValueError,AttributeError,KeyError,TypeError,RecursionError):
        summary["report"]="missing-or-invalid"
    return summary

@contextmanager
def diagnostics(work,engine,title):
    record={"engine":engine,"case_sha256":hashlib.sha256(title.encode()).hexdigest(),"phase":"fixture"}
    try:
        yield record
    except BaseException as exc:
        record.update(report_summary(work/"results.json"))
        record["failure"]=type(exc).__name__
        # Unique 0600 sibling in the private runner root survives case cleanup.
        try:
            with tempfile.NamedTemporaryFile("w",dir=work.parent,prefix="live-failure-",suffix=".json",
                                             delete=False) as out:
                json.dump(record,out,sort_keys=True)
                print("Private diagnostic:",Path(out.name).name,file=sys.stderr)
        except OSError:
            print("Cannot persist diagnostic",json.dumps(record),file=sys.stderr)
        raise

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("engine",choices=["chromium","webkit","firefox"])
    parser.add_argument("title",help="Full literal title of exactly one Playwright test")
    args=parser.parse_args()
    env=os.environ.copy()
    check(platform.system()=="Linux" and platform.machine()=="x86_64","Linux amd64 only")
    check(env.get("DAYBOOK_LIVE_AUTHORIZED")=="isolated-synthetic" and not env.get("DAYBOOK_BRIDGE"),
          "Separate runner authorisation required")
    check(env.get("APP_ENV") in ("dev","qa"),"Select dev or qa")
    check(env.get("RUNNER_ALLOCATION_CONFIRMED")==env.get("PUBLIC_ORIGIN") and env.get("PUBLIC_ORIGIN"),
          "Operator preflight required")
    mode={"reject untrusted issuer":"issuer","reject wrong IP SAN":"san"}.get(args.title)
    cookie_probe=args.engine=="webkit" and args.title=="same non-loopback host withholds Secure cookies over HTTP"
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=Path(env["RUN"]).resolve(strict=True)) as tmp, diagnostics(
            Path(tmp),args.engine,args.title) as record:
        work=Path(tmp)
        data=work/"state"
        owner,secret=fresh(data,env["APP_ENV"])
        env.update(DATA_ROOT=str(data),PYTHONPATH=str(work),DAYBOOK_CASE_CLAIM=str(work/"claim"),
                   DAYBOOK_CASE_DIST=str(work/"dist"),DAYBOOK_OWNER=owner)
        for folder in ["api","migrations","dist"]:
            shutil.copytree(ROOT/folder,work/folder,ignore=shutil.ignore_patterns("__pycache__"))
        server_args=[sys.executable,"-m","uvicorn","api.main:app","--host",env["PUBLIC_ORIGIN"].split("//")[1].split(":")[0],
                     "--port",env["PUBLIC_ORIGIN"].rsplit(":",1)[1],"--ssl-certfile",env["TLS_CERT"],
                     "--ssl-keyfile",env["TLS_KEY"],"--no-proxy-headers","--no-access-log"]
        if mode:server_args=negative_pair(mode,env,work)
        san=mode in ("san","issuer") and args.engine=="webkit"
        if san:
            (work/"phase").write_text("python")
            env["DAYBOOK_SAN_DIR"]=str(work)
            server_args=[sys.executable,str(ROOT/"tests/san_witness.py")]
        if cookie_probe:
            # Use the one preflighted slot in place of the app. No TLS downgrade
            # for Daybook, no forwarding, credentials or actual account traffic.
            shutil.copyfile(ROOT/"tests/cookie_witness.py",work/"cookie_witness.py")
            env["DAYBOOK_COOKIE_WITNESS"]=env["PUBLIC_ORIGIN"].replace("https://","http://",1)
            server_args=[sys.executable,"-m","uvicorn","cookie_witness:app","--lifespan","off",
                         "--host",env["PUBLIC_ORIGIN"].split("//")[1].split(":")[0],
                         "--port",env["PUBLIC_ORIGIN"].rsplit(":",1)[1],"--no-proxy-headers","--no-access-log"]
        check(not any(k.startswith("FICTIONAL_TEST_PASSWORD") for k in env),"Do not reuse credentials")
        record["phase"]="preflight"
        subprocess.run([sys.executable,"scripts/preflight.py"],env=env,cwd=ROOT,check=True)
        record["phase"]="readiness"
        server=subprocess.Popen(server_args,env=env,cwd=work)
        try:
            for _ in range(100):
                check(server.poll() is None,"Owned child exited")
                try:
                    if cookie_probe:
                        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                        with opener.open(env["DAYBOOK_COOKIE_WITNESS"]+"/health",timeout=2) as response:
                            check(response.read()==b"ready","Cookie witness unavailable")
                    else:
                        expect_certificate(env["PUBLIC_ORIGIN"],env["TEST_CA"],mode)
                    break
                except urllib.error.URLError as e:
                    if not isinstance(e.reason,ConnectionRefusedError):raise
                    time.sleep(.1)
            else:raise SystemExit("Readiness timeout")
            check(server.poll() is None,"Owned child lost")
            record["phase"]="playwright"
            result=work/"results.json"
            command=["./node_modules/.bin/playwright","test","--workers=1","--project="+args.engine,
                     "--grep",re.escape(args.title)+"$","--reporter=json","--output="+str(work/"artifacts")]
            # Keep raw reports (including failure contexts) inside this private case.
            with result.open("wb") as output:
                done=subprocess.run(command,env=dict(env,FICTIONAL_TEST_PASSWORD=secret),
                    cwd=ROOT,stdout=output,timeout=100)
            record["exit_code"]=done.returncode
            stats=json.loads(result.read_bytes())["stats"]
            print(args.engine,record["case_sha256"],report_summary(result).get("counts",{}))
            check(done.returncode==0 and stats["expected"]==1 and
                  not any(stats[k] for k in ["skipped","unexpected","flaky"]) and
                  (work/"claim").exists() and server.poll() is None,"Case failed or not unique")
            record["phase"]="teardown"
        finally:
            if san:
                for filename in ("handshakes","categories"):
                    if (work/filename).exists():
                        print(mode.upper(),filename,(work/filename).read_text().splitlines(),flush=True)
            if server.poll() is None:
                server.terminate()
                try:server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
            port=env["PUBLIC_ORIGIN"].rsplit(":",1)[1]
            for family in ("-4","-6"):
                check(not subprocess.check_output(["ss","-H",family,"-lntu","sport","=",":"+port]).strip(),
                      "Listener remains. Stop verification.")

if __name__=="__main__":
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(143))
    main()
