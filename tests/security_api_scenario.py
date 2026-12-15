"""Isolated API integration scenario; crypto transport replaced, crypto itself is real."""
import base64
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def run():
    with tempfile.TemporaryDirectory() as td:
        os.environ.update(CHKPZ_SQLITE_PATH=str(Path(td)/'db.sqlite'), CHKPZ_DB_MODE='sqlite', CHKPZ_ENV='development')
        from fastapi.testclient import TestClient
        from sqlalchemy import insert, select
        from app.main import app, engine
        from app.db.schema import users, projects, roles, user_grants
        from app.auth.security import PH, seed_roles, uid, grant
        from app.auth.mfa import totp
        from app.storage.vault import encrypt, decrypt
        from app.auth.keyring import KeyLocked
        subprocess.run([sys.executable,'-m','alembic','upgrade','head'],check=True)
        admin=uid()
        with engine.begin() as c:
            seed_roles(c)
            c.execute(insert(users).values(id=admin,login='admin',display_name='Synthetic Admin',
                password_hash=PH.hash('synthetic-password123'), status='active', mfa_required=False,auth_provider='local'))
            grant(c,admin,'admin')
        def crypto(op, **body):
            if op=='seal':
                nonce,cipher=encrypt(b'k'*32,body['project'],body['secret'],body['version'],body['key_version'],base64.b64decode(body['data']))
                return dict(nonce=nonce,ciphertext=cipher)
            data=body['data']
            secret=decrypt(b'k'*32,body['project'],body['secret'],body['version'],body['key_version'],data['nonce'],data['ciphertext'])
            return dict(valid=totp(secret.decode(),data['counter'])==data['code'])
        a=TestClient(app)
        login=a.post('/api/v1/auth/login',json=dict(login='admin',password='synthetic-password123'))
        assert login.status_code==200,login.text
        headers={'X-CSRF-Token':login.json()['csrf_token']}
        proof=dict(password='synthetic-password123',code='')
        with patch('app.auth.mfa.crypto',side_effect=KeyLocked()):
            assert a.post('/api/v1/auth/mfa/enroll',json=proof,headers=headers).status_code==503
        with patch('app.auth.mfa.crypto',side_effect=crypto),patch('app.storage.secret_api.call',side_effect=crypto):
            result=a.post('/api/v1/auth/mfa/enroll',json=proof,headers=headers)
            assert result.status_code==200,result.text
            secret=result.json()['secret']
            code=totp(secret,int(time.time())//30)
            result=a.post('/api/v1/auth/mfa/confirm',json={**proof,'code':code},headers=headers)
            assert result.status_code==200,result.text
            codes=result.json()['recovery_codes']
            assert secret not in a.get('/api/v1/admin/audit').text
            assert a.post('/api/v1/auth/step-up',json={**proof,'code':code},headers=headers).status_code==401
            p=[]
            for slug in ('synthetic-one','synthetic-two'):
                result=a.post('/api/v1/projects',json=dict(slug=slug,name=slug),headers=headers)
                assert result.status_code==201,result.text
                p.append(result.json()['id'])
            result=a.put('/api/v1/projects/'+p[0]+'/vault/db_password',json=dict(material='synthetic-not-real',expected_version=0),headers=headers)
            assert result.status_code==200,result.text
            vid=result.json()['secret_version_id']
            listing=a.get('/api/v1/projects/'+p[0]+'/vault')
            assert listing.status_code==200 and 'synthetic-not-real' not in listing.text
            assert a.post('/api/v1/projects/'+p[1]+'/vault/versions/'+vid+'/revoke',headers=headers).status_code==404
            assert a.post('/api/v1/projects/'+p[0]+'/vault/versions/'+vid+'/revoke',headers=headers).status_code==200
            body=dict(title='Synthetic Wiki',body='<script>alert(1)</script>',project_id=p[0],revision=0)
            result=a.post('/api/v1/wiki',json=body,headers=headers)
            assert result.status_code==201,result.text
            article=result.json()['id']
            assert a.put('/api/v1/wiki/'+article,json={**body,'revision':1,'body':'updated'},headers=headers).status_code==200
            assert a.put('/api/v1/wiki/'+article,json={**body,'revision':1},headers=headers).status_code==409
            assert len(a.get('/api/v1/wiki/'+article+'/history').json())==2
            assert '<script>' in a.get('/api/v1/wiki/'+article+'/diff?old=1&new=2').json()['diff']
            scoped=uid()
            with engine.begin() as c:
                c.execute(insert(users).values(id=scoped,login='scoped',display_name='Scoped',password_hash=PH.hash('synthetic-reader123'),status='active',mfa_required=False,auth_provider='local'))
                rid=c.scalar(select(roles.c.id).where(roles.c.code=='reader'))
                c.execute(insert(user_grants).values(id=uid(),user_id=scoped,role_id=rid,scope_type='project',scope_id=p[0]))
            b=TestClient(app)
            result=b.post('/api/v1/auth/login',json=dict(login='scoped',password='synthetic-reader123'))
            assert result.status_code==200,result.text
            assert len(b.get('/api/v1/projects').json())==1
            assert b.get('/api/v1/projects/'+p[0]+'/settings').status_code==200
            assert b.get('/api/v1/projects/'+p[1]+'/settings').status_code==403
            assert b.get('/api/v1/projects/'+p[1]).status_code==403
            assert b.get('/api/v1/wiki/'+article).status_code==200
            assert b.get('/api/v1/wiki?project_id='+p[1]).status_code==403
            from app.ingest.worker import events, import_event
            import json
            with engine.begin() as c:
                events.create(c,checkfirst=True)
            event_id,source_id=uid(),uid()
            payload=dict(code='synthetic.event',severity='INFO',occurred_at='2026-12-14T00:00:00Z')
            import_event.__globals__['outbox'].create(engine,checkfirst=True)
            import_event(engine,dict(source=source_id,event=event_id,project=p[0],hash='a'*64,
                payload=json.dumps(payload),received=100.0))
            assert b.get('/api/v1/events?project_id='+p[0]+'&code=synthetic.event').json()[0]['event_id']==event_id
            assert b.get('/api/v1/events?project_id='+p[1]).status_code==403
            assert b.get('/api/v1/events/'+source_id+'/'+event_id).status_code==200
            assert b.get('/api/v1/events').status_code==403
            a.post('/api/v1/auth/logout',headers=headers)
            result=a.post('/api/v1/auth/login',json=dict(login='admin',password='synthetic-password123',otp=code))
            assert result.status_code==401,result.text
            result=a.post('/api/v1/auth/login',json=dict(login='admin',password='synthetic-password123',otp=codes[0]))
            assert result.status_code==200,result.text
            assert a.get('/api/v1/me').json()['mfa_at']
            assert a.post('/api/v1/auth/step-up',json={**proof,'code':codes[0]},headers={'X-CSRF-Token':result.json()['csrf_token']}).status_code==401
        engine.dispose()
    print('Security API scenario: PASS (real API/SQLite/AES-GCM; substituted UDS crypto transport)')


if __name__=='__main__':
    run()
