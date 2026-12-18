"""Supplemental UI test transport. No listener. Binary bodies over private stdio."""
import asyncio
import base64
import json
import secrets
import sys
import tempfile
from pathlib import Path

import httpx

from api.main import create
from api.auth import Accounts

async def main():
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp).resolve()
        a=Accounts(root,"dev")
        pw=secrets.token_urlsafe(30)
        a.init()
        a.provision("operator",pw,"admin")
        origin="https://daybook.invalid"
        backend=create(a,origin,Path("dist"))
        print(json.dumps({"secret":pw}),flush=True)
        async with httpx.AsyncClient(base_url=origin,transport=httpx.ASGITransport(app=backend)) as client:
            for line in sys.stdin:
                q=json.loads(line)
                client.cookies.clear()
                headers={k:v for k,v in q["headers"].items() if k in ("cookie","origin","content-type","x-csrf-token","x-daybook-year")}
                res=await client.request(q["method"],q["url"],content=q["body"],headers=headers)
                print(json.dumps(dict(status=res.status_code,headers=dict(res.headers),
                    body=base64.b64encode(res.content).decode())),flush=True)
if __name__=="__main__":asyncio.run(main())
