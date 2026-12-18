"""Same origin only. No proxy trust, CORS, public accounts or data routes."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import OperationalError
from starlette.concurrency import run_in_threadpool
from .auth import Accounts, LIFETIME, audit, expire, matches, password_hash, revoke, session
from . import studio
from .store import Problem, require, sql

class Input(BaseModel):
    model_config=ConfigDict(extra="forbid", strict=True)

class Login(Input):
    login: str=Field(max_length=48)
    password: str=Field(max_length=128)

class Account(Login):
    role: Literal["admin","teacher"]

class Update(Input):
    id: str=Field(pattern=r"^[0-9a-f]{32}$")
    action: Literal["active","disabled","archived","reset","resume"]
    password: str|None=Field(default=None,max_length=128)

class Change(Input):
    current: str=Field(max_length=128)
    replacement: str=Field(max_length=128)

class Preferences(Input):
    theme: Literal["Lagoon","Studio","Midnight","Lavender","Ember","Graphite"]
    mode: Literal["light","dark","system"]
    revision: int=Field(ge=0,le=2147483647)

def create(store,origin,static=None):
    url=urlsplit(origin)
    require(url.scheme=="https" and url.hostname and not url.username and origin=="https://"+url.netloc)
    cookie="__Host-daybook-"+store.env
    @asynccontextmanager
    async def lifespan(app):
        def ready():
            with store.lock():
                store.verify()
        await run_in_threadpool(ready)
        yield
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

    @app.exception_handler(Problem)
    async def issue(_,e):
        return JSONResponse({"detail":e.message},status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_,e):
        return JSONResponse({"detail":"Invalid request"},status_code=422)

    @app.exception_handler(OperationalError)
    async def busy(_,e):
        return JSONResponse({"detail":"Store unavailable"},status_code=503)

    @app.middleware("http")
    async def policy(r:Request,call_next):
        h=r.headers
        if r.url.scheme!="https" or h.get("host")!=url.netloc:
            return Response(status_code=400,headers={"Cache-Control":"no-store"})
        if r.url.path.startswith("/api/") and r.method=="GET" and h.get("sec-fetch-site","same-origin") not in {"same-origin","none"}:
            return Response(status_code=403,headers={"Cache-Control":"no-store"})
        if r.method not in {"GET","HEAD"}:
            if len(h.getlist("origin"))!=1 or len(h.getlist("x-csrf-token"))>1 or len(h.getlist("content-type"))!=1 or h.get("origin")!=origin or h.get("content-type","").split(";")[0]!="application/json":
                return Response(status_code=403,headers={"Cache-Control":"no-store"})
            limit=196608 if r.url.path=="/api/studio" else 8192
            if len(h.getlist("content-length"))!=1 or not h["content-length"].isascii() or not h["content-length"].isdigit() or len(h["content-length"])>6 or int(h["content-length"])>limit or "transfer-encoding" in h:
                return Response(status_code=413,headers={"Cache-Control":"no-store"})
        r.state.token=r.cookies.get(cookie,"")
        r.state.proof=h.get("x-csrf-token","")
        response=await call_next(r)
        response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
          "Referrer-Policy":"no-referrer","Permissions-Policy":"camera=(), microphone=(), geolocation=()",
          "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self'"})
        return response

    @app.get("/health")
    def health():
        return {"ready":not store.marker.exists()}

    @app.post("/api/login")
    def login(r:Request,data:Login,response:Response):
        value=store.login(data.login,data.password,r.state.token,r.client.host if r.client else "local")
        result=store.profile(value)
        response.set_cookie(cookie,value,max_age=LIFETIME,secure=True,httponly=True,samesite="lax",path="/")
        return result

    @app.get("/api/me")
    def me(r:Request):
        return store.profile(r.state.token)

    @app.post("/api/preferences")
    def prefs(r:Request,data:Preferences):
        return store.profile(r.state.token,r.state.proof,data.model_dump())

    @app.get("/api/studio")
    def workspace(r:Request,response:Response):
        result=store.teaching(r.state.token,None,False,lambda w,u:studio.snapshot(w,r.headers.get("X-Daybook-Year","")))
        response.headers["X-Daybook-Owner"]=result.pop("id")
        return result

    @app.post("/api/studio")
    def action(r:Request,data:studio.Command,response:Response):
        result=store.teaching(r.state.token,r.state.proof,data.op not in studio.reads,
                              lambda w,u:studio.execute(w,data,r.state.token))
        response.headers["X-Daybook-Owner"]=result.pop("id")
        return result

    @app.get("/api/accounts")
    def accounts(r:Request,response:Response):
        with store.identity() as c:
            response.headers["X-Daybook-Owner"]=session(c,r.state.token,admin=True)["id"]
            return [dict(x) for x in sql(c,"SELECT id,login,role,state FROM users ORDER BY login").mappings()]

    @app.post("/api/accounts")
    def add(r:Request,data:Account):
        store.provision(data.login,data.password,data.role,(r.state.token,r.state.proof))
        return {}

    @app.post("/api/manage")
    def manage(r:Request,data:Update):
        store.manage((r.state.token,r.state.proof),data.id,data.action,data.password)
        return {}

    def clear(response):
        response.delete_cookie(cookie,secure=True,httponly=True,samesite="lax",path="/")
        response.headers["Clear-Site-Data"]='"cache"'

    @app.post("/api/logout")
    def logout(r:Request,response:Response):
        with store.identity() as c:
            session(c,r.state.token,r.state.proof)
            expire(c,r.state.token)
        clear(response)
        return {}

    @app.post("/api/password")
    def change(r:Request,data:Change,response:Response):
        with store.identity() as c:
            u=session(c,r.state.token,r.state.proof)
            require(matches(u["password"],data.current))
            sql(c,"UPDATE users SET password=:p WHERE id=:o",p=password_hash(data.replacement),o=u["id"])
            revoke(c,u["id"])
            audit(c,"password",u["id"])
        clear(response)
        return {}

    if static:
        app.mount("/",StaticFiles(directory=static,html=True))
    return app

def factory():
    return create(Accounts(os.environ["DATA_ROOT"],os.environ["APP_ENV"]),os.environ["PUBLIC_ORIGIN"],
                  Path(__file__).resolve().parent.parent/"dist")

def __getattr__(name):
    if name=="app":
        return factory()
    raise AttributeError(name)
