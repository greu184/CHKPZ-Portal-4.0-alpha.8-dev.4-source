"""Authenticated project execution requests, persisted before agent IPC."""
import time
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select,insert
from app.projects.schema import requests
from app.releases.schema import imports
from app.auth.security import uid,log
from app.auth.access import step_up
from app.agent_client.client import call,AgentError

class Control(BaseModel):
    model_config=ConfigDict(extra='forbid')
    release:str|None=None
    schema_compatible_confirmed:bool=False

class Launch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    import_id:str
    port:int=Field(ge=1024,le=65535)
    container_port:int=Field(ge=1,le=65535)
    dockerfile:str=Field(default='Dockerfile',max_length=128)

def router(engine,require):
    r=APIRouter(prefix='/api/v1/projects/{p}/execution')
    admin=Depends(require('release.manage'))
    def ipc(path,method='GET',body=None):
        try:return call(path,method,body)
        except AgentError as e:raise HTTPException(e.status,e.code)
    @r.post('/deploy',status_code=202)
    def launch(p:str,body:Launch,user=admin):
        step_up(user);ident=uid()
        import os
        if body.port==int(os.getenv('CHKPZ_PORT','8501')):raise HTTPException(409,'portal_port_reserved')
        with engine.begin() as c:
            record=c.execute(select(imports.c.id).where(imports.c.id==body.import_id,imports.c.project_id==p)).first()
            if not record:raise HTTPException(404,'import_not_found')
            payload=dict(id=ident,project=p,action='deploy',archive=body.import_id,port=body.port,container_port=body.container_port,dockerfile=body.dockerfile,mfa_at=user['mfa_at'])
            c.execute(insert(requests).values(id=ident,actor=user['id'],scope=p,idem=ident,body=payload,state='requested'))
            log(c,user['id'],'project.deploy.request',ident)
        try:result=ipc('/v1/project-runtime','POST',payload)
        except HTTPException:return {'id':ident,'state':'requested','reason':'agent_unavailable','retry_url':f'/api/v1/projects/{p}/execution/{ident}/retry'}
        return result
    @r.get('')
    def history(p:str,user=admin):
        with engine.connect() as c:
            return [dict(id=x['id'],state=x['state']) for x in c.execute(select(requests).where(requests.c.scope==p).order_by(requests.c.id.desc()).limit(100)).mappings() if 'action' in x['body']]
    @r.post('/control/{action}',status_code=202)
    def control(p:str,action:str,body:Control,user=admin):
        step_up(user)
        if action not in ('start','stop','restart','rollback'):raise HTTPException(422,'unknown_action')
        ident=uid();payload=dict(id=ident,project=p,action=action,archive='',port=18000,container_port=8000,dockerfile='Dockerfile',mfa_at=user['mfa_at'],**body.model_dump())
        with engine.begin() as c:
            c.execute(insert(requests).values(id=ident,actor=user['id'],scope=p,idem=ident,body=payload,state='requested'))
            log(c,user['id'],'project.'+action+'.request',ident)
        return ipc('/v1/project-runtime','POST',payload)
    @r.get('/{ident}')
    def status(p:str,ident:str,user=admin):
        with engine.connect() as c:
            row=c.execute(select(requests).where(requests.c.id==ident,requests.c.scope==p)).mappings().first()
            if not row:raise HTTPException(404,'operation_not_found')
        return ipc('/v1/project-runtime/'+ident)
    @r.post('/{ident}/retry')
    def retry(p:str,ident:str,user=admin):
        step_up(user)
        with engine.connect() as c:
            row=c.execute(select(requests).where(requests.c.id==ident,requests.c.scope==p)).mappings().first()
            if not row:raise HTTPException(404,'operation_not_found')
        return ipc('/v1/project-runtime','POST',{**row['body'],'mfa_at':user['mfa_at']})
    return r
