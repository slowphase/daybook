"""Exercise the real ASGI protocol over TLS on a connected socket pair, no listener."""
import asyncio
import json
import os
import socket
import ssl
import subprocess
from pathlib import Path

import pytest
import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.server import ServerState
from api.main import create

@pytest.mark.parametrize("env,host,port",[("dev","127.0.0.1",19441),("qa","127.0.0.2",19442)])
def test_https_transport(blank,tmp_path,env,host,port):
    from api.auth import Accounts
    a=Accounts(tmp_path.resolve()/env,env)
    a.init()
    a.provision("operator",blank.pw,"admin")
    tls=tmp_path/"tls"
    subprocess.run(["sh","scripts/cert.sh",tls],env=dict(os.environ,APP_ENV=env),check=True)
    origin=f"https://{host}:{port}"
    cfg=uvicorn.Config(create(a,origin,Path("dist")),ssl_keyfile=str(tls/"leaf.key"),
        ssl_certfile=str(tls/"leaf.pem"),proxy_headers=False,access_log=False,log_config=None)
    cfg.load()
    client=ssl.create_default_context(cafile=tls/"ca.pem")
    async def send(path,payload=None,auth="",source=origin):
        loop=asyncio.get_running_loop()
        left,right=socket.socketpair()
        left.setblocking(False);right.setblocking(False)
        (transport,_),(reader,writer)=await asyncio.gather(
            loop.connect_accepted_socket(lambda:H11Protocol(cfg,ServerState(),{},loop),left,ssl=cfg.ssl),
            asyncio.open_connection(sock=right,ssl=client,server_hostname=host))
        try:
            data=json.dumps(payload).encode() if payload is not None else b""
            prefix=(("POST" if data else "GET")+f" {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                f"Origin: {source}\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\n"
                f"{auth}Connection: close\r\n\r\n").encode()
            writer.write(prefix+data);await writer.drain()
            response=await asyncio.wait_for(reader.read(),4)
            return response.split(b"\r\n\r\n",1)
        finally:
            writer.close()
            transport.close()
    async def run():
        hdr,body=await send("/api/login",dict(login="operator",password=blank.pw))
        assert b" 200 " in hdr
        cookie=next(line for line in hdr.decode().splitlines() if line.lower().startswith("set-cookie:"))
        assert f"__Host-daybook-{env}=" in cookie and "Secure" in cookie and "HttpOnly" in cookie
        auth="Cookie: "+cookie.split(": ",1)[1].split(";")[0]+"\r\n"
        assert b" 200 " in (await send("/api/me",auth=auth))[0]
        assert b" 403 " in (await send("/api/logout",{},auth))[0]
        auth+="X-CSRF-Token: "+json.loads(body)["csrf"]+"\r\n"
        assert b" 403 " in (await send("/api/logout",{},auth,"https://other.invalid"))[0]
        logout,_=await send("/api/logout",{},auth)
        assert b" 200 " in logout
        assert [h.split(b":",1)[1].strip() for h in logout.splitlines()
                if h.lower().startswith(b"clear-site-data:")]==[b'"cache"']
        assert b" 401 " in (await send("/api/me",auth=auth))[0]
    asyncio.run(run())
