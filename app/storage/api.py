"""Stage 4 desired metadata API. Privileged effects are explicitly denied."""
import os
import re
from typing import Any, Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import Field
from sqlalchemy import select, insert, update
from sqlalchemy.exc import IntegrityError
from app.auth.security import uid, log
from app.db.schema import projects
from app.storage.schema import schemas, configs, heads, profiles, bindings, reservations, paths, backups, secret_records, secret_versions
from app.storage.settings import Strict, Manifest, validate_values, checksum, masked, KEY
from app.storage.sql_policy import parse


class Values(Strict):
    values:dict[str,Any]


class Profile(Strict):
    name:str=Field(min_length=1,max_length=80)
    host:str=Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9.:-]{0,252}$")
    port:int=Field(default=3306,ge=1,le=65535)
    tls_mode:Literal["verify_identity","internal"]="verify_identity"
    ca_ref:str|None=Field(default=None,pattern=r"^[a-f0-9]{64}$")
    provisioning_policy:Literal["manual","managed"]="manual"


class Binding(Strict):
    profile_id:str
    logical_key:str=Field(pattern=KEY)
    schema_name:str=Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")


class PathPlan(Strict):
    mount_key:str=Field(pattern=KEY)
    container_path:str=Field(pattern=r"^/[a-zA-Z0-9_./-]{1,250}$")
    ownership_class:Literal["mutable-data","release-owned","config-rendered"]
    quota_bytes:int=Field(ge=1,le=8*1024**3)


class SQLPreview(Strict):
    query:str=Field(max_length=4096)

def fail(status,code):
    raise HTTPException(status,code)


def project(conn,p):
    row=conn.execute(select(projects.c.id,projects.c.archived_at).where(projects.c.id==p)).first()
    if not row or row.archived_at is not None:
        fail(404,"project_not_found")


def expected(header):
    if not header or not re.fullmatch(r'"[0-9]{1,10}"',header):
        fail(428,"if_match_required")
    return int(header[1:-1])


def head(conn,p):
    row=conn.execute(select(heads).where(heads.c.project_id==p)).mappings().first()
    return dict(row) if row else dict(project_id=p,schema_rev=0,desired_rev=0,installed_rev=None,revision=0)


def advance(conn,p,h,**values):
    if h["revision"]==0:
        conn.execute(insert(heads).values(**{**h,**values,"revision":1}))
    else:
        result=conn.execute(update(heads).where(heads.c.project_id==p,heads.c.revision==h["revision"]).values(**values,revision=h["revision"]+1))
        if result.rowcount!=1:
            fail(409,"revision_conflict")


def manifest(conn,p,rev):
    data=conn.scalar(select(schemas.c.schema_json).where(schemas.c.project_id==p,schemas.c.rev==rev))
    return Manifest.model_validate(data) if data is not None else Manifest()


def safe_config(conn,p,row):
    if not row:
        return None
    return {**dict(row),"values_json":masked(row["values_json"],manifest(conn,p,row["schema_rev"]))}


def router(engine,require):
    r=APIRouter(prefix="/api/v1")
    reader=Depends(require("storage.read"))
    admin=Depends(require("storage.manage"))

    @r.get("/projects/{p}/settings")
    def settings(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            h=head(c,p)
            m=manifest(c,p,h["schema_rev"])
            row=c.execute(select(configs).where(configs.c.project_id==p,configs.c.rev==h["desired_rev"])).mappings().first()
            return {"head":h,"schema":m.model_dump(),"desired":safe_config(c,p,row),"apply_allowed":False,
                    "apply_reason":"deployment_stage_6_required",
                    "secret_refs":{f.key:row["values_json"][f.key]["secret_version_id"] for f in m.settings if f.type=="secret" and row and isinstance(row["values_json"].get(f.key),dict)} if "storage.manage" in user["permissions"] else {}}

    @r.put("/projects/{p}/settings/schema")
    def put_schema(p:str,body:Manifest,if_match:str|None=Header(None),user=admin):
        try:
            with engine.begin() as c:
                project(c,p)
                h=head(c,p)
                if expected(if_match)!=h["revision"]:
                    fail(409,"revision_conflict")
                rev=h["schema_rev"]+1
                obj=body.model_dump()
                advance(c,p,h,schema_rev=rev)
                c.execute(insert(schemas).values(id=uid(),project_id=p,rev=rev,schema_json=obj,checksum=checksum(obj),created_by=user["id"]))
                log(c,user["id"],"settings.schema",p)
            return {"schema_rev":rev,"revision":h["revision"]+1}
        except IntegrityError:
            fail(409,"revision_conflict")

    @r.put("/projects/{p}/settings")
    def save(p:str,body:Values,if_match:str|None=Header(None),user=admin):
        try:
            with engine.begin() as c:
                project(c,p)
                h=head(c,p)
                if expected(if_match)!=h["revision"]:
                    fail(409,"revision_conflict")
                if not h["schema_rev"]:
                    fail(409,"schema_required")
                m=manifest(c,p,h["schema_rev"])
                try:
                    values=validate_values(m,body.values)
                except (ValueError,TypeError):
                    fail(422,"settings_invalid")
                for f in m.settings:
                    if f.type=="secret" and values[f.key] is not None:
                        v=values[f.key]["secret_version_id"]
                        exists=c.scalar(select(secret_versions.c.id).select_from(secret_versions.join(secret_records)).where(secret_versions.c.id==v,secret_records.c.project_id==p,secret_versions.c.revoked_at.is_(None)))
                        if not exists:
                            fail(409,"secret_version_invalid")
                rev=h["desired_rev"]+1
                digest=checksum({"schema_rev":h["schema_rev"],"values":values})
                advance(c,p,h,desired_rev=rev)
                c.execute(insert(configs).values(id=uid(),project_id=p,rev=rev,schema_rev=h["schema_rev"],values_json=values,checksum=digest,created_by=user["id"]))
                log(c,user["id"],"settings.desired",p)
            return {"rev":rev,"revision":h["revision"]+1,"checksum":digest,"installed":False}
        except IntegrityError:
            fail(409,"revision_conflict")

    @r.get("/projects/{p}/settings/history")
    def history(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            rows=c.execute(select(configs).where(configs.c.project_id==p).order_by(configs.c.rev.desc()).limit(100)).mappings()
            return [safe_config(c,p,row) for row in rows]

    @r.get("/projects/{p}/settings/diff")
    def diff(p:str,old:int,new:int,user=reader):
        with engine.connect() as c:
            project(c,p)
            rows={x["rev"]:x for x in c.execute(select(configs).where(configs.c.project_id==p,configs.c.rev.in_([old,new]))).mappings()}
            if old not in rows or new not in rows:
                fail(404,"revision_not_found")
            a,b=rows[old]["values_json"],rows[new]["values_json"]
            aa=safe_config(c,p,rows[old])["values_json"]
            bb=safe_config(c,p,rows[new])["values_json"]
            return [{"key":k,"old":aa.get(k),"new":bb.get(k)} for k in sorted(set(a)|set(b)) if a.get(k)!=b.get(k)]

    @r.get("/storage/db-profiles")
    def db_profiles(user=reader):
        with engine.connect() as c:
            rows=[dict(x) for x in c.execute(select(profiles).limit(100)).mappings()]
        return {"portal_mode":os.getenv("CHKPZ_DB_MODE","sqlite"),"profiles":rows,
                "connection_status":"per_binding_test","provisioning_allowed":True,"reason":"host_approval_and_recent_mfa_required"}

    @r.post("/storage/db-profiles",status_code=201)
    def add_profile(body:Profile,user=admin):
        if body.tls_mode=="verify_identity" and not body.ca_ref:
            fail(422,"ca_reference_required")
        if body.tls_mode=="internal" and body.host!="db":
            fail(422,"internal_host_denied")
        try:
            with engine.begin() as c:
                i=uid()
                c.execute(insert(profiles).values(id=i,**body.model_dump(),revision=1,default_profile=False))
                log(c,user["id"],"database.profile.plan",i)
            return {"id":i,"revision":1,"status":"planned"}
        except IntegrityError:
            fail(409,"profile_conflict")

    @r.post("/projects/{p}/database-bindings",status_code=201)
    def bind(p:str,body:Binding,user=admin):
        if body.schema_name.lower() in ("chkpz_portal","chkpz_ingest","forgejo","mysql","information_schema","performance_schema","sys"):
            fail(422,"protected_schema")
        if not body.schema_name.startswith("chkpz_prj_"):
            from app.auth.access import step_up
            step_up(user)
        try:
            with engine.begin() as c:
                project(c,p)
                if not c.scalar(select(profiles.c.id).where(profiles.c.id==body.profile_id)):
                    fail(404,"profile_not_found")
                reservation=c.scalar(select(reservations.c.project_id).where(reservations.c.profile_id==body.profile_id,reservations.c.schema_name==body.schema_name))
                if reservation and reservation!=p:
                    fail(409,"schema_reserved")
                if not reservation:
                    c.execute(insert(reservations).values(profile_id=body.profile_id,schema_name=body.schema_name,project_id=p))
                rev=(c.scalar(select(bindings.c.rev).where(bindings.c.project_id==p,bindings.c.logical_key==body.logical_key).order_by(bindings.c.rev.desc()).limit(1)) or 0)+1
                i=uid()
                c.execute(insert(bindings).values(id=i,project_id=p,rev=rev,**body.model_dump(),status="planned"))
                log(c,user["id"],"database.binding.plan",p)
            return {"id":i,"rev":rev,"status":"planned"}
        except IntegrityError:
            fail(409,"revision_conflict")

    @r.get("/projects/{p}/database-bindings")
    def db_bindings(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            return [dict(x) for x in c.execute(select(bindings).where(bindings.c.project_id==p).order_by(bindings.c.rev.desc()).limit(100)).mappings()]

    @r.post("/projects/{p}/database/sql-preview")
    def preview_sql(p:str,body:SQLPreview,user=admin):
        with engine.connect() as c:
            project(c,p)
        try:
            ast=parse(body.query)
        except ValueError:
            fail(422,"sql_unsupported")
        return {"columns":ast.columns,"table":ast.table,"limit":ast.limit,"executed":False,"reason":"readonly_account_not_provisioned"}

    @r.get("/projects/{p}/paths")
    def list_paths(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            rows=[dict(x) for x in c.execute(select(paths).where(paths.c.project_id==p).limit(100)).mappings()]
        return {"paths":rows,"access_allowed":True,"reason":"host_approved_root_and_recent_mfa_required"}

    @r.post("/projects/{p}/paths",status_code=201)
    def add_path(p:str,body:PathPlan,user=admin):
        from pathlib import PurePosixPath
        path=PurePosixPath(body.container_path)
        if ".." in path.parts or str(path)!=body.container_path or body.container_path=="/" or path.parts[1] in ("etc","run","proc","sys","dev","var"):
            fail(422,"path_denied")
        try:
            with engine.begin() as c:
                project(c,p)
                i=uid()
                c.execute(insert(paths).values(id=i,project_id=p,**body.model_dump(),status="planned"))
                log(c,user["id"],"files.root.plan",p)
            return {"id":i,"status":"planned"}
        except IntegrityError:
            fail(409,"path_conflict")

    @r.get("/projects/{p}/backups")
    def backup_history(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            return {"items":[dict(x) for x in c.execute(select(backups).where(backups.c.project_id==p).limit(100)).mappings()],
                    "create_allowed":True,"reason":"host_approval_ddl_fence_and_recent_mfa_required"}

    @r.get("/projects/{p}/secrets")
    def vault_status(p:str,user=admin):
        with engine.connect() as c:
            project(c,p)
        from app.auth.crypto_client import call as vault_call
        from app.auth.keyring import KeyLocked
        try:
            state=vault_call('status',project='status',secret='status',version='status',key_version=1,data=None)
        except KeyLocked:
            state={"key_state":"locked"}
        return {**state,"write_allowed":state["key_state"]=="available" and user.get("mfa_at") is not None,
                "write_endpoint":"/api/v1/projects/"+p+"/vault/{name}"}

    @r.post("/projects/{p}/protected/{action}")
    def protected(p:str,action:Literal["provision","adopt","secret-write","secret-revoke","files-write","backup","restore","sql-execute"],user=admin):
        with engine.begin() as c:
            project(c,p)
            log(c,user["id"],"storage."+action,p,"denied")
        fail(403,"mfa_or_agent_gate_required")
    return r
