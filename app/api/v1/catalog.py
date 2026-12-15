from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, insert, update, delete
from sqlalchemy.exc import IntegrityError
from app.domain.canonical import payload_hash
from app.auth.security import uid, log
from app.db.schema import projects
from app.projects.schema import bindings, requests
from app.agent_client.client import call, AgentError

class Target(BaseModel):
    model_config=ConfigDict(extra="forbid")
    candidate_id:str=Field(pattern="^[0-9a-f]{64}$")
    expected_compose_name:str=Field(pattern="^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
    inventory_revision:str=Field(pattern="^[0-9a-f]{64}$")

def router(engine,require):
    r=APIRouter(prefix="/api/v1"); admin=Depends(require("project.manage")); reader=Depends(require("project.read"))
    def fail(status,code): raise HTTPException(status,code)
    def ipc(path,method="GET",data=None):
        try: return call(path,method,data)
        except AgentError as e: fail(e.status if e.status in (404,409,422,429) else 503,e.code)
    def project(c,p):
        row=c.execute(select(projects).where(projects.c.id==p)).mappings().first()
        if not row: fail(404,"project_not_found")
        return row
    def request_row(c,i):
        row=c.execute(select(requests).where(requests.c.id==i)).mappings().first()
        if not row: fail(404,"operation_not_found")
        return row
    def confirmed(p):
        with engine.connect() as c:
            project(c,p)
            return c.scalar(select(bindings.c.state).where(bindings.c.project_id==p))=="observed"
    def submit(user,p,kind,target,key):
        scope=p or "-"; key=key or uid()
        if not 1<=len(key)<=128: fail(422,"validation_error")
        try:
            with engine.begin() as c:
                if p: project(c,p)
                old=c.execute(select(requests).where(requests.c.actor==user["id"],requests.c.scope==scope,requests.c.idem==key)).mappings().first()
                if old:
                    body=old["body"]
                    if body["target"]!=target or body["command_type"]!=kind: fail(409,"conflict")
                else:
                    t=datetime.now(timezone.utc)
                    body=dict(command_id=uid(),actor_id=user["id"],project_id=p,kind="task",command_type=kind,issued_at=t.isoformat(),expires_at=(t+timedelta(minutes=5)).isoformat(),idempotency_key=key,target=target)
                    body["payload_hash"]=payload_hash(body)
                    if p:
                        name=target["expected_compose_name"]
                        if c.scalar(select(projects.c.id).where(projects.c.compose_name==name,projects.c.id!=p)): fail(409,"conflict")
                        c.execute(insert(bindings).values(project_id=p,compose_name=name,state="pending",command_id=body["command_id"]))
                    c.execute(insert(requests).values(id=body["command_id"],actor=user["id"],scope=scope,idem=key,body=body,state="requested"))
                    log(c,user["id"],kind,p)
        except IntegrityError: fail(409,"conflict")
        try: call("/v1/commands","POST",body)
        except AgentError as e:
            if e.status in (409,422):
                with engine.begin() as c:
                    c.execute(update(requests).where(requests.c.id==body["command_id"]).values(state="failed",result={"error":{"code":e.code}}))
                    c.execute(delete(bindings).where(bindings.c.command_id==body["command_id"],bindings.c.state=="pending"))
                    log(c,user["id"],kind,p,"denied")
                fail(e.status,e.code)
        return dict(command_id=body["command_id"],state="requested",status_url="/api/v1/operations/"+body["command_id"])
    @r.post("/projects/discover",status_code=202)
    def discover(user=admin,key:str|None=Header(None,alias="Idempotency-Key")): return submit(user,None,"inventory.refresh",{},key)
    @r.get("/discovery")
    def inventory(user=admin,cursor:str="",limit:int=Query(50,ge=1,le=200)):
        return ipc("/v1/inventory?"+urlencode(dict(cursor=cursor,limit=limit)))
    @r.post("/projects/{p}/adopt",status_code=202)
    def adopt(p:str,body:Target,user=admin,key:str|None=Header(None,alias="Idempotency-Key")): return submit(user,p,"registry.bind",body.model_dump(),key)
    @r.get("/operations/{i}")
    def operation(i:str,user=reader):
        with engine.connect() as c:
            row=request_row(c,i); body=row["body"]
            from app.auth.access import enforce
            enforce(c,user,"project.read",body["project_id"])
        if body["project_id"] is None and "project.manage" not in user["permissions"]: fail(403,"permission_denied")
        if row["state"] in ("failed","succeeded","expired","cancelled","reconciliation_required"): return dict(command_id=i,state=row["state"],result=row["result"])
        try:
            try: result=call("/v1/commands/"+i)
            except AgentError as e:
                if e.status!=404: raise
                if datetime.now(timezone.utc)>datetime.fromisoformat(body["expires_at"]): return dict(command_id=i,state="reconciliation_required")
                call("/v1/commands","POST",body); return dict(command_id=i,state="requested")
        except AgentError: return dict(command_id=i,state="requested",reason="dependency_unavailable")
        state=result.get("state")
        if result.get("command_id")!=i or result.get("project_id")!=body["project_id"]: fail(503,"dependency_unavailable")
        if state in ("succeeded","failed","expired","cancelled"):
            try:
                with engine.begin() as c:
                    current=request_row(c,i)
                    if current["state"] not in ("succeeded","failed","expired","cancelled"):
                        if state=="succeeded" and body["project_id"]:
                            expected=body["target"]["expected_compose_name"]
                            if result.get("result")!={"compose_name":expected,"project_id":body["project_id"]}: fail(503,"dependency_unavailable")
                            c.execute(update(projects).where(projects.c.id==body["project_id"]).values(compose_name=expected))
                            c.execute(update(bindings).where(bindings.c.command_id==i).values(state="observed"))
                        elif body["project_id"]: c.execute(delete(bindings).where(bindings.c.command_id==i,bindings.c.state=="pending"))
                        c.execute(update(requests).where(requests.c.id==i).values(state=state,result=result))
                        log(c,body["actor_id"],"catalog.outcome",i,state)
            except IntegrityError:
                with engine.begin() as c: c.execute(update(requests).where(requests.c.id==i).values(state="reconciliation_required",result=result))
                return dict(command_id=i,state="reconciliation_required")
        return result
    @r.get("/operations/{i}/steps")
    def steps(i:str,user=reader,after_seq:int=0,limit:int=Query(50,ge=1,le=200)):
        with engine.connect() as c:
            row=request_row(c,i)
            from app.auth.access import enforce
            enforce(c,user,"project.read",row["body"]["project_id"])
        if row["scope"]=="-" and "project.manage" not in user["permissions"]: fail(403,"permission_denied")
        return ipc("/v1/commands/"+row["id"]+"/steps?"+urlencode(dict(after_seq=after_seq,limit=limit)))
    @r.get("/projects/{p}/operations")
    def operations(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            return [dict(command_id=x["id"],state=x["state"]) for x in c.execute(select(requests).where(requests.c.scope==p).order_by(requests.c.id.desc()).limit(200)).mappings()]
    @r.get("/projects/{p}/health")
    def health(p:str,user=reader):
        if not confirmed(p): return dict(status="unknown",observed_at=None,services=[],reason="unbound")
        try:
            data=call("/v1/observations/latest?"+urlencode(dict(project_id=p)))
            if data.get("project_id")!=p: raise AgentError(503,"invalid_response")
            return data
        except AgentError: return dict(status="unknown",observed_at=None,services=[],reason="dependency_unavailable")
    @r.get("/projects/{p}/metrics")
    def metrics(p:str,window:Literal["1h","24h","7d","30d"]="1h",user=reader):
        if not confirmed(p): return dict(window=window,coverage=0,items=[],observed_at=None)
        return ipc("/v1/metrics?"+urlencode(dict(project_id=p,window=window)))
    @r.get("/projects/{p}/logs")
    def logs(p:str,service_key:str,user=admin,cursor:str="",limit:int=Query(100,ge=1,le=200)):
        if not confirmed(p): fail(404,"unbound")
        with engine.begin() as c: log(c,user["id"],"catalog.logs",p)
        return ipc("/v1/logs?"+urlencode(dict(project_id=p,service_key=service_key,cursor=cursor,limit=limit)))
    @r.get("/admin/resources")
    def host(user=admin): return ipc("/v1/host/status")
    @r.get("/admin/monitoring")
    def monitoring(window:Literal["1h","6h","24h","7d","30d"]="1h",user=admin):
        return ipc("/v1/host/monitoring?"+urlencode(dict(window=window)))
    return r
