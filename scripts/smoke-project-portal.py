#!/usr/bin/env python3
"""Real API→agent→Docker→HTTP smoke on an isolated user VM; no mock success."""
import argparse,getpass,io,time,uuid,zipfile
from pathlib import Path
import httpx

def main():
    p=argparse.ArgumentParser();p.add_argument('--portal',required=True);p.add_argument('--application',required=True);p.add_argument('--port',type=int,required=True);a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    with httpx.Client(base_url=a.portal.rstrip('/'),timeout=30) as c:
        login=c.post('/api/v1/auth/login',json={'login':input('Login: '),'password':getpass.getpass(),'otp':getpass.getpass('MFA/recovery: ')})
        login.raise_for_status();c.headers['X-CSRF-Token']=login.json()['csrf_token']
        project=c.post('/api/v1/projects',json={'slug':'smoke-'+uuid.uuid4().hex[:12],'name':'Synthetic deployment smoke','description':'Disposable isolated smoke project'})
        project.raise_for_status();pid=project.json()['id'];print('Project',pid)
        content=io.BytesIO()
        with zipfile.ZipFile(content,'w') as archive:
            for f in (root/'tests/fixtures/demo-projects/http').iterdir():
                if f.is_file():archive.write(f,f.name)
        upload=c.post('/api/v1/projects/'+pid+'/imports?kind=zip',content=content.getvalue(),headers={'Content-Type':'application/octet-stream'})
        upload.raise_for_status()
        launch=c.post('/api/v1/projects/'+pid+'/execution/deploy',json={'import_id':upload.json()['id'],'port':a.port,'container_port':8000,'dockerfile':'Dockerfile'})
        launch.raise_for_status();operation=launch.json()['id'];print('Operation',operation)
        deadline=time.monotonic()+1900
        while time.monotonic()<deadline:
            r=c.get('/api/v1/projects/'+pid+'/execution/'+operation);r.raise_for_status();result=r.json();print(result['state'])
            if result['state']=='succeeded':break
            if result['state'] in ('failed','interrupted'):raise SystemExit(str(result))
            time.sleep(3)
        else:raise SystemExit('Operation timed out; inspect actual state before retry')
        response=httpx.get(a.application,timeout=10);response.raise_for_status()
        if 'CHKPZ synthetic demo version 1' not in response.text:raise SystemExit('Unexpected application response')
        print('PASS: real portal upload → Docker build/deploy → HTTP 200')
        print('Project retained for inspection; no volumes deleted.')
if __name__=='__main__':main()
