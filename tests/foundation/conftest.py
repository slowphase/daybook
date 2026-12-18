import os
import secrets
import subprocess
import pytest
from api.recovery import Maintenance
from api.auth import csrf

def keys(p):
    p.mkdir(mode=0o700)
    subprocess.run(["age-keygen","-o",p/"key"],capture_output=True,check=True)
    (p/"pub").write_bytes(subprocess.check_output(["age-keygen","-y",p/"key"]))
    (p/"mac").write_bytes(secrets.token_bytes(32))
    (p/"mac").chmod(0o600)

@pytest.fixture
def blank(tmp_path):
    p=tmp_path.resolve()
    k=p/"vault"
    keys(k)
    a=Maintenance(p/"db","dev",p/"archives",p/"catalog",k/"pub",k/"mac",k/"key")
    a.init()
    a.pw=secrets.token_urlsafe(22)
    return a

@pytest.fixture
def app(blank):
    a=blank
    a.admin=a.provision("operator",a.pw,"admin")
    a.token=a.login("operator",a.pw)
    a.access=(a.token,csrf(a.token))
    a.alice=a.provision("alice",a.pw,access=a.access)
    a.bob=a.provision("bravo",a.pw,access=a.access)
    a.arch=a.provision("charlie",a.pw,access=a.access)
    a.manage(a.access,a.arch,"archived")
    a.ta=a.login("alice",a.pw)
    a.tb=a.login("bravo",a.pw)
    return a
