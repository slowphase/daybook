"""Validate a dedicated offline Linux runner immediately before a single launch."""
import os
import platform
import subprocess
import sys
import json
from pathlib import Path
from shutil import which

def require(ok,why):
    if not ok:raise SystemExit(why)

def output(*args):
    return subprocess.check_output(args,text=True).strip()

env=os.environ.get("APP_ENV")
require(platform.system()=="Linux" and platform.machine()=="x86_64","Linux amd64 runner required")
require(env in ("dev","qa"),"Only dev or qa")
host,port=("127.0.0.1",19441) if env=="dev" else ("127.0.0.2",19442)
origin=f"https://{host}:{port}"
require(os.environ.get("PUBLIC_ORIGIN")==origin,"Wrong origin")
require(os.environ.get("RUNNER_ALLOCATION_CONFIRMED")==origin,"First confirm isolated runner allocations and dormant service configurations")
require(sys.version_info[:3]==(3,13,18) and sys.prefix!=sys.base_prefix,"Use the locked virtual environment")
for cmd,version in [(("node","-v"),"v24.24.0"),(("npm","-v"),"11.21.3"),(("openssl","version"),"OpenSSL 3."),(("age","--version"),"v1.4.0"),(("age-keygen","--version"),"v1.4.0"),(("git","--version"),"git version")]:
    require(output(*cmd).startswith(version),"Check "+cmd[0])
require(Path("dist/sw.js").is_file() and Path("node_modules/@playwright/test/package.json").is_file(),"Build and install first")
require(json.loads(Path("node_modules/@playwright/test/package.json").read_text())["version"]=="1.66.0","Wrong browser runner")
key=os.environ["TLS_KEY"]
cert=os.environ["TLS_CERT"]
require(not Path(key).stat().st_mode & 0o077,"Protect the TLS key")
output("openssl","verify","-CAfile",os.environ["TEST_CA"],"-purpose","sslserver","-verify_ip",host,cert)
require(output("openssl","x509","-in",cert,"-pubkey","-noout")==output("openssl","pkey","-in",key,"-pubout"),"Key mismatch")
require(output("openssl","x509","-in",cert,"-noout","-ext","subjectAltName").splitlines()[-1].strip()=="IP Address:"+host,"Wrong SAN")
require("dev lo" in output("ip","route","get",host),"Loopback unavailable")
require("UP" in output("ip","addr","show","dev","lo"),"Loopback down")
for service in ("docker","podman"):
    if which(service):
        ids=output(service,"ps","-aq").split()
        if ids:
            for x in json.loads(output(service,"inspect",*ids)):
                conf=x["HostConfig"]
                require(conf["NetworkMode"]!="host","Review host networking separately")
                for ports in (conf.get("PortBindings") or {}).values():
                    for item in ports or []:
                        require(item["HostPort"].isdigit() and int(item["HostPort"])!=port,"Published or ambiguous port")
if Path("/run/systemd/system").exists():
    require(":"+str(port) not in output("systemctl","list-sockets","--all","--no-pager"),"Reserved socket")
for line in Path("/etc/services").read_text().splitlines():
    fields=line.partition("#")[0].split()
    require(len(fields)<2 or fields[1].split("/")[0]!=str(port),"Listed service")
low,high=map(int,Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split())
require(not low<=port<=high,"Dynamic port")
for r in Path("/proc/sys/net/ipv4/ip_local_reserved_ports").read_text().strip().split(","):
    if r:
        bounds=r.split("-")
        require(not int(bounds[0])<=port<=int(bounds[-1]),"Reserved port")
for family in ("-4","-6"):
    require(not output("ss","-H",family,"-antu","sport","=",":"+str(port)),"Port occupied")
print("Preflight complete",origin,flush=True)
if sys.argv[1:]==["--serve"]:
    os.execv(sys.executable,[sys.executable,"-m","uvicorn","api.main:app","--host",host,"--port",str(port),
        "--ssl-certfile",cert,"--ssl-keyfile",key,"--no-proxy-headers","--no-access-log"])
