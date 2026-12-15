"""Independent privileged storage agent; peer-checked IPC, host allowlist, bounded effects."""
import argparse
import base64
import hashlib
import json
import os
import re
import socket
import socketserver
import struct
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from http.server import BaseHTTPRequestHandler
from agent.storage_policy import trusted_json, approved_db, approved_root, PROTECTED
from agent.database_runtime import connection, provision, provision_reader, read_only_query
from agent.storage_backup import snapshot, rehearse
from app.auth.crypto_client import call as crypto

MAX=24*1024*1024
REGISTRY=Path('/etc/chkpz/storage-approved.json')
STATE=Path('/var/lib/chkpz-storage')


def material(project, ref):
    if set(ref)!= {'id','secret_id','key_version','nonce','ciphertext'}:
        raise ValueError('secret_ref')
    result=crypto('open',project=project,secret=ref['secret_id'],version=ref['id'],key_version=ref['key_version'],
        data={'nonce':ref['nonce'],'ciphertext':ref['ciphertext']})
    return base64.b64decode(result['material'],validate=True).decode()


def admin_once(project, binding, item, profile):
    # Root-only file in /run, provisioned by operator; unlink before use, never persist.
    path=Path('/run/chkpz/storage-input')/binding
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if st.st_uid!=0 or st.st_mode & 0o077 or st.st_nlink!=1:
            raise PermissionError('unsafe_admin_input')
        data=json.loads(f.read(16384))
        path.unlink()
    if data['project']!=project or not 0<=data['expires']-time.time()<=120:
        raise PermissionError('expired_admin_input')
    return connection(profile,data['username'],data['password'],timeout=10)


def execute(body, registry):
    action=body['action']; project=body['project']; target=body['target']
    for value in (project,target):
        if not isinstance(value,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,64}',value): raise ValueError('invalid_id')
    if action=='status':
        return {'database_bindings':[k for k,v in registry['databases'].items() if v['project']==project],
                'file_roots':[k for k,v in registry['roots'].items() if v['project']==project]}
    if action.startswith('files.'):
        fd, entry=approved_root(registry,project,target)
        try:
            request={**body['parameters'],'action':action.split('.')[1]}
            p=subprocess.run([sys.executable,'-B','-m','agent.storage_worker',str(fd),entry['ownership'],str(entry['quota_bytes'])],
                input=json.dumps(request).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                pass_fds=(fd,),user=entry['uid'],group=entry['gid'],extra_groups=[],umask=0o077,timeout=30,check=False)
            if p.returncode or len(p.stdout)>MAX: raise ValueError('file_operation_denied_or_failed')
            return json.loads(p.stdout)
        finally: os.close(fd)
    item, profile=approved_db(registry,project,target,body['schema'])
    params=body.get('parameters',{})
    schema=item['schema']; account=item['account']; reader=item['reader']; host=item['account_host']
    if action=='db.provision':
        if params['runtime']['id']!=item['runtime_version'] or params['reader']['id']!=item['reader_version'] or params['runtime']['id']==params['reader']['id']:
            raise PermissionError('secret_pin_mismatch')
        runtime_password=material(project,params['runtime']); reader_password=material(project,params['reader'])
        with closing(admin_once(project,target,item,profile)) as conn:
            result=provision(conn,schema,{schema},PROTECTED,account,host,runtime_password,adopt=item.get('adopt',False))
            provision_reader(conn,schema,reader,host,reader_password)
        with closing(connection(profile,account,runtime_password,schema)) as probe:
            with probe.cursor() as c:
                c.execute('SELECT DATABASE()')
                if c.fetchone()[0]!=schema: raise PermissionError('runtime_schema_mismatch')
        with closing(connection(profile,reader,reader_password,schema)) as probe:
            with probe.cursor() as c:
                c.execute('SELECT DATABASE()')
                if c.fetchone()[0]!=schema: raise PermissionError('reader_schema_mismatch')
        return {**result,'reader':reader,'connections_verified':True}
    if action in ('db.test','db.select'):
        if params['reader']['id']!=item['reader_version']: raise PermissionError('secret_pin_mismatch')
        with closing(connection(profile,reader,material(project,params['reader']),schema)) as conn:
            if action=='db.select': return read_only_query(conn,params['query'],schema)
            with conn.cursor() as c:
                c.execute('SELECT VERSION(), DATABASE()'); version,db=c.fetchone()
            return {'version':version,'schema':db,'status':'connected'}
    if action in ('db.backup','db.rehearse'):
        if not item.get('backup_ddl_fence_confirmed'): raise PermissionError('ddl_fence_required')
        ident=params['backup_id']
        if not re.fullmatch('[a-zA-Z0-9_-]{1,64}',ident): raise ValueError('invalid_backup_id')
        folder=STATE/project/target
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        file=folder/(ident+'.json.gz')
        if action=='db.backup':
            if file.exists(): raise ValueError('backup_exists')
            import shutil
            if shutil.disk_usage(folder).free<256*1024*1024: raise ValueError('backup_space')
            with closing(admin_once(project,target,item,profile)) as conn:
                return snapshot(conn,schema,file)
        with closing(admin_once(project,target,item,profile)) as conn:
            return rehearse(conn,file,params['checksum'],schema,lambda user,pw,db: connection(profile,user,pw,db,timeout=10))
    raise ValueError('unknown_action')


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        body=None
        status=503; result={'code':'storage_dependency_unavailable'}
        try:
            self.connection.settimeout(10)
            _,uid,_=struct.unpack('3i',self.connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid!=self.server.web_uid: raise PermissionError('peer_denied')
            if self.path!='/v1/storage' or self.headers.get('Transfer-Encoding'): raise ValueError('invalid_request')
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=MAX: raise ValueError('request_size')
            body=json.loads(self.rfile.read(size))
            if not 0<=int(time.time())-body['mfa_at']<=300: raise PermissionError('recent_mfa_required')
            result=execute(body,trusted_json(REGISTRY)); status=200
        except PermissionError: status,result=403,{'code':'storage_scope_or_permission_denied'}
        except (ValueError,KeyError,TypeError): status,result=409,{'code':'storage_policy_or_operation_conflict'}
        except Exception: pass
        if body is not None:
            # No request payload, query, secret, or file content in the host audit trail.
            try:
                record={'at':int(time.time()),'action':str(body.get('action',''))[:48],
                    'project':str(body.get('project',''))[:64],'target':str(body.get('target',''))[:64],'status':status}
                with (STATE/'audit.jsonl').open('a') as audit:
                    audit.write(json.dumps(record,separators=(',',':'))+'\n');audit.flush();os.fsync(audit.fileno())
            except OSError:
                status,result=503,{'code':'storage_audit_unavailable_reconcile'}
        raw=json.dumps(result,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--web-uid',type=int,required=True); p.add_argument('--gid',type=int,required=True); a=p.parse_args()
    os.umask(0o077)
    path='/run/chkpz/storage/storage.sock'
    if os.path.lexists(path):
        import stat
        if not stat.S_ISSOCK(os.lstat(path).st_mode): raise SystemExit('unsafe_socket')
        with socket.socket(socket.AF_UNIX) as probe:
            try: probe.connect(path)
            except ConnectionRefusedError: os.unlink(path)
            else: raise SystemExit('storage_agent_already_running')
    with socketserver.UnixStreamServer(path,Handler) as server:
        server.web_uid=a.web_uid; os.chown(path,0,a.gid); os.chmod(path,0o660)
        server.serve_forever()


if __name__=='__main__': main()
