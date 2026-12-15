import tempfile
import unittest
import time
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI,Depends,HTTPException,Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,insert
from app.db.schema import metadata,projects
from app.storage.schema import paths
from app.storage.runtime_api import router


class RuntimeApiTest(unittest.TestCase):
    def test_mfa_and_project_scope_before_ipc(self):
        with tempfile.TemporaryDirectory() as td:
            engine=create_engine('sqlite:///'+str(Path(td)/'db.sqlite'))
            metadata.create_all(engine)
            with engine.begin() as c:
                c.execute(insert(projects).values(id='p',slug='one',name='One',description='',status='registered',compose_name='one'))
                c.execute(insert(paths).values(id='path1',project_id='p',mount_key='files',container_path='/data',ownership_class='mutable-data',quota_bytes=100,status='planned'))
            app=FastAPI()
            def require(right):
                def dep(request:Request):
                    if request.headers.get('X-Test-Scope')!='p' or request.path_params.get('p')!='p': raise HTTPException(403,'scope')
                    return {'id':'actor','mfa_at':int(time.time()) if request.headers.get('X-Test-MFA')=='yes' else None}
                return dep
            app.include_router(router(engine,require));client=TestClient(app)
            path='/api/v1/projects/p/runtime/files/path1/list'
            with patch('app.storage.runtime_api.invoke',return_value={'items':[]}) as invoke:
                self.assertEqual(client.post(path,json={},headers={'X-Test-Scope':'p'}).status_code,403)
                self.assertEqual(client.post(path.replace('/p/','/other/'),json={},headers={'X-Test-Scope':'p','X-Test-MFA':'yes'}).status_code,403)
                invoke.assert_not_called()
                self.assertEqual(client.post(path,json={},headers={'X-Test-Scope':'p','X-Test-MFA':'yes'}).status_code,200)
                self.assertEqual(invoke.call_args.args[0]['action'],'files.list')
            engine.dispose()
