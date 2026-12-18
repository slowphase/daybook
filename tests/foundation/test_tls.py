"""In-memory handshake supplements the live browser suite without opening ports."""
import ssl
import os
import subprocess
import pytest

@pytest.mark.parametrize("profile,ip,other",[("dev","127.0.0.1","127.0.0.2"),("qa","127.0.0.2","127.0.0.1")])
def test_tls(profile,ip,other,tmp_path):
    for p in ("dev","qa"):
        subprocess.run(["sh","scripts/cert.sh",tmp_path/p],check=True,env=dict(os.environ,APP_ENV=p))
    server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    folder=tmp_path/profile
    assert (folder/"leaf.key").stat().st_mode & 0o077==0
    server.load_cert_chain(folder/"leaf.pem",folder/"leaf.key")
    def handshake(ca,host):
        client=ssl.create_default_context(cafile=tmp_path/ca/"ca.pem")
        ci,co,si,so=(ssl.MemoryBIO() for _ in range(4))
        c=client.wrap_bio(ci,co,server_hostname=host)
        s=server.wrap_bio(si,so,server_side=True)
        for _ in range(10):
            for side,out,into in [(c,co,si),(s,so,ci)]:
                try:side.do_handshake()
                except ssl.SSLWantReadError:pass
                into.write(out.read())
            if c.version() and s.version():
                assert c.getpeercert()["subjectAltName"]==(("IP Address",host),)
                return
        pytest.fail("TLS did not complete")
    handshake(profile,ip)
    with pytest.raises(ssl.SSLCertVerificationError) as mismatch:handshake(profile,other)
    assert mismatch.value.verify_code==64
    with pytest.raises(ssl.SSLCertVerificationError):handshake("qa" if profile=="dev" else "dev",ip)
