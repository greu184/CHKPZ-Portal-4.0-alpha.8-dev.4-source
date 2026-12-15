"""Stage 4 runtime endpoints: scoped MFA, explicit target IDs, no raw host paths."""
import http.client
import json
import os
import socket
import time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, insert, update
from app.auth.access import step_up
from app.auth.security import uid, log
from app.storage.api import project
from app.storage.schema import bindings, paths, backups, secret_versions, secret_records
from app.storage.sql_policy import parse

MAX=24*1024*1024


class Connection(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(180)
        self.sock.connect(os.getenv('CHKPZ_STORAGE_SOCKET','/run/chkpz/storage/storage.sock'))


def invoke(body):
    conn=Connection('localhost',timeout=180)
    try:
        raw=json.dumps(body,separators=(',',':')).encode()
        if len(raw)>MAX: raise HTTPException(413,'storage_request_too_large')
        conn.request('POST','/v1/storage',raw,{'Content-Type':'application/json'})
        response=conn.getresponse(); data=response.read(MAX+1)
        if len(data)>MAX: raise HTTPException(503,'storage_response_too_large')
        result=json.loads(data)
        if response.status!=200: raise HTTPException(response.status,result.get('code','storage_failed'))
        return result
    except (OSError,ValueError,http.client.HTTPException):
        raise HTTPException(503,'storage_agent_unavailable')
    finally: conn.close()


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')


class Credentials(Strict):
    runtime_version:str=Field(max_length=36)
    reader_version:str=Field(max_length=36)


class Reader(Strict):
    reader_version:str=Field(max_length=36)
    query:str|None=Field(default=None,max_length=4096)


class FileRequest(Strict):
    path:str=Field(default='',max_length=1024)
    data:str|None=Field(default=None,max_length=22369624)
    destination:str|None=Field(default=None,max_length=1024)
    expected_hash:str|None=Field(default=None,pattern='^[a-f0-9]{64}$')


def secret(conn,p,version):
    row=conn.execute(select(secret_versions.c.id,secret_versions.c.secret_id,secret_versions.c.key_version,
        secret_versions.c.nonce,secret_versions.c.ciphertext).select_from(secret_versions.join(secret_records)).where(
        secret_versions.c.id==version,secret_records.c.project_id==p,secret_versions.c.revoked_at.is_(None))).mappings().first()
    if not row: raise HTTPException(409,'secret_version_revoked_or_invalid')
    return dict(row)


def router(engine,require):
    r=APIRouter(prefix='/api/v1/projects/{p}/runtime'); admin=Depends(require('storage.manage'))
    def call(user,p,target,action,params,schema=None):
        step_up(user)
        with engine.begin() as c: log(c,user['id'],'storage.runtime.'+action,target,'requested')
        try:
            result=invoke(dict(action=action,project=p,target=target,schema=schema,parameters=params,mfa_at=user['mfa_at']))
        except HTTPException:
            with engine.begin() as c: log(c,user['id'],'storage.runtime.'+action,target,'failed')
            raise
        with engine.begin() as c: log(c,user['id'],'storage.runtime.'+action,target,'ok')
        return result
    def binding(c,p,b):
        project(c,p)
        row=c.execute(select(bindings).where(bindings.c.id==b,bindings.c.project_id==p)).mappings().first()
        if not row: raise HTTPException(404,'binding_not_found')
        return row
    @r.get('/status')
    def status(p:str,user=admin):
        step_up(user)
        with engine.connect() as c: project(c,p)
        return invoke(dict(action='status',project=p,target=p,parameters={},mfa_at=user['mfa_at']))
    @r.post('/database/{b}/provision')
    def provision(p:str,b:str,body:Credentials,user=admin):
        step_up(user)
        with engine.begin() as c:
            row=binding(c,p,b)
            if row['status']!='planned': raise HTTPException(409,'binding_not_planned')
            refs={'runtime':secret(c,p,body.runtime_version),'reader':secret(c,p,body.reader_version)}
            if body.runtime_version==body.reader_version: raise HTTPException(422,'separate_credentials_required')
            updated=c.execute(update(bindings).where(bindings.c.id==b,bindings.c.status=='planned').values(status='provisioning'))
            if updated.rowcount!=1: raise HTTPException(409,'binding_busy')
        try: result=call(user,p,b,'db.provision',refs,row['schema_name'])
        except HTTPException:
            with engine.begin() as c: c.execute(update(bindings).where(bindings.c.id==b).values(status='reconcile_required'))
            raise
        with engine.begin() as c: c.execute(update(bindings).where(bindings.c.id==b).values(status='provisioned'))
        return result
    @r.post('/database/{b}/{action}')
    def query(p:str,b:str,action:str,body:Reader,user=admin):
        if action not in ('test','select'): raise HTTPException(404,'unknown_action')
        step_up(user)
        with engine.connect() as c:
            row=binding(c,p,b)
            if row['status']!='provisioned': raise HTTPException(409,'binding_not_provisioned')
            params={'reader':secret(c,p,body.reader_version)}
        if action=='select':
            try: parse(body.query or '')
            except ValueError: raise HTTPException(422,'sql_unsupported')
            params['query']=body.query
        return call(user,p,b,'db.'+action,params,row['schema_name'])
    @r.post('/files/{path_id}/{action}')
    def files(p:str,path_id:str,action:str,body:FileRequest,user=admin):
        if action not in ('list','read','write','mkdir','delete','rename'): raise HTTPException(404,'unknown_action')
        step_up(user)
        with engine.connect() as c:
            project(c,p)
            row=c.execute(select(paths).where(paths.c.id==path_id,paths.c.project_id==p)).mappings().first()
            if not row: raise HTTPException(404,'path_not_found')
            if action in ('write','mkdir','delete','rename') and row['ownership_class']!='mutable-data': raise HTTPException(403,'immutable_root')
        return call(user,p,path_id,'files.'+action,body.model_dump())
    @r.post('/database/{b}/backup/create')
    def backup(p:str,b:str,user=admin):
        step_up(user); ident=uid()
        with engine.begin() as c:
            row=binding(c,p,b)
            if row['status']!='provisioned': raise HTTPException(409,'binding_not_provisioned')
            c.execute(insert(backups).values(id=ident,project_id=p,state='creating',created_at=int(time.time()),manifest_json={'binding_id':b}))
        try: result=call(user,p,b,'db.backup',{'backup_id':ident},row['schema_name'])
        except HTTPException:
            with engine.begin() as c: c.execute(update(backups).where(backups.c.id==ident).values(state='failed'))
            raise
        with engine.begin() as c: c.execute(update(backups).where(backups.c.id==ident).values(state='created',checksum=result['checksum'],size_bytes=result['size_bytes'],manifest_json={**result,'binding_id':b}))
        return {'id':ident,**result}
    @r.post('/backups/{ident}/rehearse')
    def restore(p:str,ident:str,user=admin):
        step_up(user)
        with engine.connect() as c:
            row=c.execute(select(backups).where(backups.c.project_id==p,backups.c.id==ident)).mappings().first()
            if not row or row['state'] not in ('created','verified'): raise HTTPException(409,'backup_not_ready')
            b=row['manifest_json']['binding_id']; db=binding(c,p,b)
        result=call(user,p,b,'db.rehearse',{'backup_id':ident,'checksum':row['checksum']},db['schema_name'])
        with engine.begin() as c: c.execute(update(backups).where(backups.c.id==ident).values(state='verified',manifest_json={**row['manifest_json'],'rehearsal':result}))
        return result
    return r
