"""Existing portal RBAC/CSRF protects source administration; receiver is authoritative."""
import os
import re
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from jsonschema import Draft202012Validator
from sqlalchemy import select, insert, update
from app.auth.security import uid, log
from app.db.schema import projects, platform_settings
from app.ingest.registry import registry
from app.ingest.ipc import call
from app.ingest.spool import token_hash, MIB


class SourceInput(BaseModel):
    model_config=ConfigDict(extra="forbid")
    project_id:str
    quota_bytes:int=Field(default=100*MIB,ge=1,le=300*MIB)
    event_code_schemas:dict


class Change(BaseModel):
    model_config=ConfigDict(extra="forbid")
    revision:int=Field(ge=1)
    action:Literal["rotate","disable","enable","revoke","schemas","quota","test-quota"]
    window_seconds:int=Field(default=3600,ge=1,le=86400)
    event_code_schemas:dict|None=None
    quota_bytes:int|None=Field(default=None,ge=1,le=300*MIB)


def schemas_valid(schemas):
    def local(node):
        if isinstance(node,dict):
            return all(not k.startswith("$") and local(v) for k,v in node.items())
        if isinstance(node,list):
            return all(local(v) for v in node)
        return True
    try:
        if not 0<len(schemas)<=100:
            raise ValueError()
        for code,schema in schemas.items():
            if not re.fullmatch(r"[a-z][a-z0-9_.-]{0,95}",code) or not isinstance(schema,dict) or not local(schema):
                raise ValueError()
            Draft202012Validator.check_schema(schema)
    except Exception:
        raise HTTPException(422,"schema_violation") from None


def router(engine,require):
    r=APIRouter(prefix="/api/v1/admin/ingest")
    admin=Depends(require("security.manage"))
    def ipc(op,**args):
        try:
            result=call(os.getenv("CHKPZ_INGEST_ADMIN_SOCKET","/ipc-admin/receiver.sock"),op,**args)
        except (OSError,ValueError):
            raise HTTPException(503,"not_applied_on_receiver") from None
        if not result["ok"]:
            raise HTTPException(result["status"],result["code"])
        return result["result"]
    def apply(source,config,expected,user):
        # Audit intent before crossing the service boundary; no token or schema is logged.
        with engine.begin() as conn:
            log(conn,user["id"],"ingest.change.requested",source)
        try:
            ipc("config",source=source,config=config,expected=expected)
        except HTTPException:
            with engine.begin() as conn:
                log(conn,user["id"],"ingest.change.unconfirmed",source,"denied")
            raise
        # Record only public metadata. Reconcile from receiver if the DB commit is lost.
        persist(source,config,user)
    def persist(source,config,user):
        values=dict(project_id=config["project_id"],revision=config["revision"],enabled=config["enabled"])
        with engine.begin() as conn:
            previous=conn.scalar(select(registry.c.revision).where(registry.c.id==source))
            if previous is None:
                conn.execute(insert(registry).values(id=source,**values))
            elif previous<=config["revision"]:
                conn.execute(update(registry).where(registry.c.id==source,registry.c.revision<=config["revision"]).values(**values))
            log(conn,user["id"],"ingest.change.applied",source)
    @r.get("/diagnostics")
    def diagnostics(user=admin):
        return ipc("diagnostics")
    @r.post("/sources",status_code=201)
    def register(body:SourceInput,user=admin):
        schemas_valid(body.event_code_schemas)
        with engine.connect() as conn:
            if not conn.scalar(select(projects.c.id).where(projects.c.id==body.project_id)):
                raise HTTPException(404,"project_not_found")
        source=uid()
        token=secrets.token_urlsafe(32)
        config=dict(project_id=body.project_id,quota_bytes=body.quota_bytes,event_code_schemas=body.event_code_schemas,
                    token_hash=token_hash(token),token_hash_next=None,next_valid_from=None,current_expires_at=None,
                    enabled=True,revoked_at=None,revision=1,complete=True)
        apply(source,config,0,user)
        return dict(source_id=source,revision=1,token=token)
    @r.post("/sources/{source}/reconcile")
    def reconcile(source:str,user=admin):
        config=ipc("get_config",source=source)
        if not config:
            raise HTTPException(404,"source_not_found")
        persist(source,config,user)
        return dict(source_id=source,revision=config["revision"],enabled=config["enabled"])
    @r.post("/sources/{source}")
    def change(source:str,body:Change,user=admin):
        config=ipc("get_config",source=source)
        if not config:
            raise HTTPException(404,"source_not_found")
        if body.revision!=config["revision"]:
            raise HTTPException(409,"revision_conflict")
        now=int(time.time())
        response={}
        if body.action=="rotate":
            if config["token_hash_next"]:
                if now<config["current_expires_at"]:
                    raise HTTPException(409,"rotation_in_progress")
                config["token_hash"]=config["token_hash_next"]
            token=secrets.token_urlsafe(32)
            config.update(token_hash_next=token_hash(token),next_valid_from=now,current_expires_at=now+body.window_seconds)
            if config["revoked_at"]:
                # Revoked old token must never become valid again.
                config.update(token_hash=token_hash(secrets.token_urlsafe(32)),current_expires_at=now,revoked_at=None)
            response["token"]=token
        elif body.action=="revoke":
            config["revoked_at"]=now
        elif body.action in ("disable","enable"):
            config["enabled"]=body.action=="enable"
        elif body.action=="schemas":
            schemas_valid(body.event_code_schemas or {})
            config["event_code_schemas"]=body.event_code_schemas
        elif body.action in ("quota","test-quota"):
            if body.quota_bytes is None:
                raise HTTPException(422,"schema_violation")
            if body.action=="test-quota":
                if os.getenv("CHKPZ_INGEST_TEST_MODE")!="1":
                    raise HTTPException(403,"test_override_disabled")
                key="ingest.source_quota_override"
                with engine.begin() as conn:
                    prev=conn.scalar(select(platform_settings.c.revision).where(platform_settings.c.key==key).with_for_update())
                    values=dict(value_json={"source_id":source,"quota_bytes":body.quota_bytes},changed_by=user["id"])
                    if prev is None:
                        conn.execute(insert(platform_settings).values(key=key,revision=1,**values))
                    else:
                        conn.execute(update(platform_settings).where(platform_settings.c.key==key).values(revision=prev+1,**values))
                    log(conn,user["id"],"ingest.test_quota.requested",source)
            config["quota_bytes"]=body.quota_bytes
        config["revision"]+=1
        apply(source,config,body.revision,user)
        return dict(source_id=source,revision=config["revision"],**response)
    return r
