import os, time, secrets, re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.openapi.docs import get_swagger_ui_html
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, insert, update, func, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from app.db.runtime import engine_from_env
from app.db.schema import users, sessions, roles, permissions, role_permissions, user_grants, projects, audit, login_limits
from app.auth.security import PH, verify, digest, uid, grant, log
from typing import Literal
engine=engine_from_env()
SECURE=os.getenv("CHKPZ_SECURE_COOKIE","0")=="1"
if os.getenv("CHKPZ_ENV","development")!="development" and not SECURE:
    raise RuntimeError("HTTPS secure cookies required outside development")
DUMMY=PH.hash(secrets.token_urlsafe(32))
app=FastAPI(title="CHKPZ Portal Core",version="4.0.0-alpha.8-dev.4",docs_url=None,redoc_url=None)
def fail(status,code): raise HTTPException(status,code)
@app.exception_handler(HTTPException)
async def http_error(request,exc):
    return JSONResponse({"code":str(exc.detail),"message":str(exc.detail),"request_id":uid()},status_code=exc.status_code,headers=exc.headers)
@app.exception_handler(RequestValidationError)
async def validation(request,exc):
    return JSONResponse({"code":"validation_error","message":"Invalid request","request_id":uid()},status_code=422)
@app.exception_handler(SQLAlchemyError)
async def database_error(request,exc):
    return JSONResponse({"code":"dependency_unavailable","message":"Database unavailable","request_id":uid()},status_code=503)
@app.middleware("http")
async def security_headers(request,call_next):
    response=await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    return response
@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            if conn.scalar(text("SELECT version_num FROM alembic_version"))!="0007_wiki" or not conn.scalar(select(users.c.id).limit(1)):
                raise RuntimeError()
        return {"status":"ok"}
    except Exception: return JSONResponse({"status":"unavailable"},503)
ROOT=Path(__file__).resolve().parent
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
@app.get("/docs", include_in_schema=False)
def swagger_docs():
    return get_swagger_ui_html(openapi_url="/openapi.json", title="CHKPZ Portal API", swagger_js_url="/static/vendor/swagger/swagger-ui-bundle.js", swagger_css_url="/static/vendor/swagger/swagger-ui.css", swagger_favicon_url="/static/vendor/swagger/favicon-32x32.png", swagger_ui_parameters={"validatorUrl": None})

@app.get("/",response_class=HTMLResponse)
def index():
    return (ROOT/"templates"/"index.html").read_text(encoding="utf-8")
class Input(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Login(Input):
    login:str=Field(min_length=3,max_length=64)
    password:str=Field(min_length=1,max_length=256)
    otp:str|None=Field(default=None,max_length=64)
class NewUser(Input):
    login:str=Field(pattern=r"^[a-z0-9_.-]{3,64}$")
    display_name:str=Field(min_length=1,max_length=160)
    password:str=Field(min_length=12,max_length=256)
    role:Literal["admin","operator","reader"]
class NewProject(Input):
    slug:str=Field(pattern=r"^[a-z][a-z0-9_-]{2,63}$")
    name:str=Field(min_length=1,max_length=160)
    description:str=Field(default="",max_length=4000)
def rate(conn,key,limit):
    now=int(time.time()); k=digest(key)
    row=conn.execute(select(login_limits).where(login_limits.c.key==k).with_for_update()).mappings().first()
    if not row:
        conn.execute(insert(login_limits).values(key=k,window=now,count=1)); return True
    if now-row["window"]>=60:
        conn.execute(update(login_limits).where(login_limits.c.key==k).values(window=now,count=1)); return True
    if row["count"]>=limit: return False
    conn.execute(update(login_limits).where(login_limits.c.key==k).values(count=row["count"]+1)); return True
@app.post("/api/v1/auth/login")
def login(body:Login,request:Request,response:Response):
    name=body.login.lower()
    try:
        with engine.begin() as conn:
            allowed_ip=rate(conn,"ip:"+(request.client.host if request.client else "unknown"),20)
            allowed_user=rate(conn,"user:"+name,5)
    except IntegrityError: fail(429,"rate_limited")
    if not allowed_ip or not allowed_user: fail(429,"rate_limited")
    with engine.begin() as conn:
        user=conn.execute(select(users).where(users.c.login==name)).mappings().first()
        ok=verify(user["password_hash"] if user else DUMMY,body.password)
        if not user or not ok or user["status"]!="active" :
            log(conn,None,"login",result="denied")
            token=None
        else:
            now=int(time.time())
            if user["mfa_required"]:
                from app.auth.mfa import consume
                from app.auth.keyring import KeyLocked
                try:
                    verified = body.otp and consume(conn, user["id"], body.otp)
                except KeyLocked:
                    fail(503,"key_locked")
                if not verified:
                    fail(401,"mfa_required_or_invalid")
            token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
            conn.execute(insert(sessions).values(token_hash=digest(token),csrf_hash=digest(csrf),user_id=user["id"],expires_at=now+28800,idle_at=now,mfa_at=now if user["mfa_required"] else None))
            log(conn,user["id"],"login")
    if not token: fail(401,"invalid_credentials")
    response.set_cookie("chkpz_session",token,httponly=True,samesite="strict",secure=SECURE,max_age=28800)
    return {"csrf_token":csrf,"user_id":user["id"]}
def principal(request:Request):
    token=request.cookies.get("chkpz_session")
    if not token: fail(401,"authentication_required")
    h=digest(token); now=int(time.time())
    with engine.begin() as conn:
        row=conn.execute(select(sessions,users.c.login,users.c.display_name,users.c.status).join(users,users.c.id==sessions.c.user_id).where(sessions.c.token_hash==h)).mappings().first()
        if not row or row["revoked_at"] is not None or row["expires_at"]<=now or row["idle_at"]+1800<=now or row["status"]!="active": fail(401,"session_invalid")
        if request.method not in ("GET","HEAD","OPTIONS"):
            if not secrets.compare_digest(digest(request.headers.get("X-CSRF-Token","")),row["csrf_hash"]): fail(403,"csrf_invalid")
        rights=conn.scalars(select(permissions.c.code).select_from(user_grants.join(role_permissions,user_grants.c.role_id==role_permissions.c.role_id).join(permissions,permissions.c.id==role_permissions.c.permission_id)).where(user_grants.c.user_id==row["user_id"],user_grants.c.scope_type=="global",user_grants.c.scope_id=="*")).all()
        scoped=conn.scalars(select(permissions.c.code).select_from(user_grants.join(role_permissions,user_grants.c.role_id==role_permissions.c.role_id).join(permissions,permissions.c.id==role_permissions.c.permission_id)).where(user_grants.c.user_id==row["user_id"],user_grants.c.scope_type=="project")).all()
        conn.execute(update(sessions).where(sessions.c.token_hash==h).values(idle_at=now))
    return {"id":row["user_id"],"login":row["login"],"display_name":row["display_name"],"permissions":sorted(set(rights)),"session":h,"mfa_at":row["mfa_at"],"scoped_permissions":sorted(set(scoped))}
def require(right):
    def dependency(request:Request,user=Depends(principal)):
        from app.auth.access import enforce
        with engine.connect() as conn:
            project_scope=request.path_params.get("p") or request.path_params.get("project_id")
            if project_scope is None and right == "project.read" and right not in user["permissions"]:
                any_scope=conn.scalar(select(user_grants.c.id).select_from(user_grants.join(role_permissions,user_grants.c.role_id==role_permissions.c.role_id).join(permissions,permissions.c.id==role_permissions.c.permission_id)).where(user_grants.c.user_id==user["id"],permissions.c.code==right,user_grants.c.scope_type=="project"))
                if not any_scope: fail(403,"permission_denied")
            else:
                enforce(conn,user,right,project_scope)
        return user
    return dependency
@app.get("/api/v1/me")
def me(user=Depends(principal)): return {k:v for k,v in user.items() if k!="session"}
@app.get("/api/v1/me/permissions")
def me_permissions(user=Depends(principal)): return user["permissions"]
@app.post("/api/v1/auth/logout")
def logout(response:Response,user=Depends(principal)):
    with engine.begin() as conn:
        conn.execute(update(sessions).where(sessions.c.token_hash==user["session"]).values(revoked_at=int(time.time())))
        log(conn,user["id"],"logout")
    response.delete_cookie("chkpz_session",secure=SECURE,httponly=True,samesite="strict")
    return {"status":"ok"}
@app.get("/api/v1/admin/roles")
def list_roles(user=Depends(require("security.manage"))):
    with engine.connect() as conn: return [dict(r) for r in conn.execute(select(roles)).mappings()]
@app.get("/api/v1/admin/users")
def list_users(user=Depends(require("security.manage"))):
    with engine.connect() as conn: return [dict(r) for r in conn.execute(select(users.c.id,users.c.login,users.c.display_name,users.c.status,roles.c.code.label("role")).join(user_grants,user_grants.c.user_id==users.c.id).join(roles,roles.c.id==user_grants.c.role_id).limit(200)).mappings()]
@app.post("/api/v1/admin/users",status_code=201)
def create_user(body:NewUser,user=Depends(require("security.manage"))):
    from app.auth.access import step_up
    step_up(user)
    new=uid()
    try:
        with engine.begin() as conn:
            conn.execute(insert(users).values(id=new,login=body.login,display_name=body.display_name,password_hash=PH.hash(body.password),status="active",mfa_required=False,auth_provider="local"))
            grant(conn,new,body.role); log(conn,user["id"],"user.create",new)
    except IntegrityError: fail(409,"login_exists")
    return {"id":new}
@app.post("/api/v1/admin/users/{user_id}/block")
def block_user(user_id:str,user=Depends(require("security.manage"))):
    from app.auth.access import step_up
    step_up(user)
    if user_id==user["id"]: fail(409,"cannot_block_self")
    with engine.begin() as conn:
        # Serialize account changes against the admin role row on MariaDB.
        conn.execute(select(roles.c.id).where(roles.c.code=="admin").with_for_update()).first()
        target=conn.execute(select(users.c.status).where(users.c.id==user_id).with_for_update()).first()
        if not target: fail(404,"user_not_found")
        admins=conn.scalars(select(users.c.id).join(user_grants,user_grants.c.user_id==users.c.id).join(roles,roles.c.id==user_grants.c.role_id).where(roles.c.code=="admin",users.c.status=="active")).all()
        if user_id in admins and len(set(admins))<=1: fail(409,"last_admin")
        conn.execute(update(users).where(users.c.id==user_id).values(status="blocked"))
        conn.execute(update(sessions).where(sessions.c.user_id==user_id,sessions.c.revoked_at.is_(None)).values(revoked_at=int(time.time())))
        log(conn,user["id"],"user.block",user_id)
    return {"status":"blocked"}
@app.get("/api/v1/projects")
def list_projects(user=Depends(require("project.read")),limit:int=50,offset:int=0):
    if not 1<=limit<=200 or offset<0: fail(422,"pagination_invalid")
    with engine.connect() as conn:
        query=select(projects)
        if "project.read" not in user["permissions"]:
            scopes=select(user_grants.c.scope_id).select_from(user_grants.join(role_permissions,user_grants.c.role_id==role_permissions.c.role_id).join(permissions,permissions.c.id==role_permissions.c.permission_id)).where(user_grants.c.user_id==user["id"],user_grants.c.scope_type=="project",permissions.c.code=="project.read")
            query=query.where(projects.c.id.in_(scopes))
        return [dict(r) for r in conn.execute(query.order_by(projects.c.id).limit(limit).offset(offset)).mappings()]
@app.get("/api/v1/projects/{project_id}")
def get_project(project_id:str,user=Depends(require("project.read"))):
    with engine.connect() as conn: row=conn.execute(select(projects).where(projects.c.id==project_id)).mappings().first()
    if not row: fail(404,"project_not_found")
    return dict(row)
@app.post("/api/v1/projects",status_code=201)
def create_project(body:NewProject,user=Depends(require("project.manage"))):
    p=uid()
    try:
        with engine.begin() as conn:
            conn.execute(insert(projects).values(id=p,slug=body.slug,name=body.name,description=body.description,status="registered",compose_name=body.slug))
            log(conn,user["id"],"project.register",p)
    except IntegrityError: fail(409,"project_exists")
    return {"id":p,"status":"registered"}
@app.get("/api/v1/dashboard")
def dashboard(user=Depends(require("project.read"))):
    from app.agent_client.client import call,AgentError
    try: agent=call("/v1/ready")["status"]
    except (AgentError,KeyError): agent="unavailable"
    with engine.connect() as conn: return {"projects":len(list_projects(user,200,0)),"agent":agent,"monitoring":"available" if agent=="ok" else "unknown"}
@app.get("/api/v1/admin/audit")
def read_audit(user=Depends(require("audit.read")),limit:int=50):
    if not 1<=limit<=200: fail(422,"pagination_invalid")
    with engine.connect() as conn: return [dict(r) for r in conn.execute(select(audit).order_by(audit.c.occurred_at.desc(),audit.c.id.desc()).limit(limit)).mappings()]

from app.api.v1.catalog import router as catalog_router
app.include_router(catalog_router(engine,require))

from app.ingest.admin import router as ingest_admin_router
app.include_router(ingest_admin_router(engine,require))

from app.storage.api import router as storage_router
app.include_router(storage_router(engine,require))

from app.releases.api import router as release_router
app.include_router(release_router(engine,require))

from app.auth.api import router as auth_router
app.include_router(auth_router(engine,principal,require))
from app.storage.secret_api import router as secret_router
app.include_router(secret_router(engine,require))
from app.wiki_api import router as wiki_router
app.include_router(wiki_router(engine,principal))
from app.events_api import router as events_router
app.include_router(events_router(engine,principal))
from app.storage.runtime_api import router as storage_runtime_router
app.include_router(storage_runtime_router(engine,require))
from app.releases.runtime_api import router as execution_router
app.include_router(execution_router(engine,require))
