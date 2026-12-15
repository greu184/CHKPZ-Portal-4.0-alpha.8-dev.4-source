import os, tempfile, unittest, subprocess, sys
from pathlib import Path
tmp=tempfile.TemporaryDirectory()
os.environ["CHKPZ_SQLITE_PATH"]=str(Path(tmp.name)/"test.sqlite")
os.environ["CHKPZ_DB_MODE"]="sqlite"
os.environ["CHKPZ_ENV"]="development"
os.environ["CHKPZ_SECURE_COOKIE"]="0"
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update
from app.main import app,engine
from app.db.schema import users,sessions
from app.auth.security import seed_roles, grant, uid, PH
class CoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable,"-m","alembic","upgrade","head"],check=True)
        with engine.begin() as c:
            seed_roles(c)
            cls.admin=uid()
            c.execute(insert(users).values(id=cls.admin,login="admin",display_name="Admin",password_hash=PH.hash("testing-only-pass123"),status="active",mfa_required=False,auth_provider="local"))
            grant(c,cls.admin,"admin")
    def test_workflow(self):
        a=TestClient(app); b=TestClient(app)
        self.assertEqual(a.get("/health").status_code,200)
        self.assertIn("Корпоративный портал 4.0",a.get("/").text)
        self.assertEqual(a.get("/static/core.js").status_code,200)
        self.assertEqual(a.get("/static/design.css").status_code,200)
        docs=a.get("/docs")
        self.assertEqual(docs.status_code,200)
        self.assertNotIn("https://",docs.text)
        self.assertIn("/static/vendor/swagger/swagger-ui-bundle.js",docs.text)
        self.assertEqual(a.get("/static/vendor/swagger/swagger-ui-bundle.js").status_code,200)
        self.assertEqual(a.get("/ready").status_code,200)
        self.assertEqual(a.get("/api/v1/projects").status_code,401)
        self.assertEqual(a.post("/api/v1/auth/login",json={"login":"admin","password":"wrong"}).status_code,401)
        r=a.post("/api/v1/auth/login",json={"login":"admin","password":"testing-only-pass123"})
        self.assertEqual(r.status_code,200,r.text); h={"X-CSRF-Token":r.json()["csrf_token"]}
        self.assertEqual(a.get("/api/v1/me").json()["login"],"admin")
        p={"slug":"pilot-one","name":"Pilot"}
        self.assertEqual(a.post("/api/v1/projects",json=p).status_code,403)
        r=a.post("/api/v1/projects",json=p,headers=h); self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(a.post("/api/v1/projects",json=p,headers=h).status_code,409)
        self.assertEqual(a.get("/api/v1/projects/"+r.json()["id"]).status_code,200)
        project_id=r.json()["id"]
        self.assertEqual(a.post("/api/v1/admin/users",json={"login":"denied","display_name":"Denied","password":"reader-testing-123","role":"reader"},headers=h).status_code,403)
        import time
        with engine.begin() as c:
            c.execute(update(sessions).where(sessions.c.user_id==self.admin).values(mfa_at=int(time.time())))
        r=a.post("/api/v1/admin/users",json={"login":"reader","display_name":"Reader","password":"reader-testing-123","role":"reader"},headers=h)
        self.assertEqual(r.status_code,201,r.text); reader=r.json()["id"]
        r=b.post("/api/v1/auth/login",json={"login":"reader","password":"reader-testing-123"})
        self.assertEqual(r.status_code,200); bh={"X-CSRF-Token":r.json()["csrf_token"]}
        self.assertEqual(b.get("/api/v1/projects").status_code,200)
        self.assertEqual(b.post("/api/v1/projects",json=p,headers=bh).status_code,403)
        self.assertEqual(b.get("/api/v1/admin/ingest/diagnostics").status_code,403)
        self.assertEqual(a.post("/api/v1/admin/ingest/sources",json={"project_id":"x","event_code_schemas":{}}).status_code,403)
        from unittest.mock import patch
        with patch("app.ingest.admin.call",side_effect=OSError("socket unavailable")):
            self.assertEqual(a.get("/api/v1/admin/ingest/diagnostics").status_code,503)
        from app.ingest.spool import Spool
        with tempfile.TemporaryDirectory() as ingest_tmp:
            spool=Spool(Path(ingest_tmp)/"spool.sqlite")
            def direct(path,op,**data):
                if op=="config":
                    spool.configure(data["source"],data["config"],data["expected"])
                    result={}
                elif op=="get_config":
                    result=spool.configs().get(data["source"])
                else:
                    result=spool.diagnostics()
                return {"ok":True,"result":result}
            with patch("app.ingest.admin.call",side_effect=direct):
                api="/api/v1/admin/ingest"
                response=a.post(api+"/sources",json={"project_id":project_id,"event_code_schemas":{"test.event":{"type":"object"}}},headers=h)
                self.assertEqual(response.status_code,201,response.text)
                result=response.json()
                sid=result["source_id"]
                self.assertEqual(spool.authenticate(result["token"])[0],sid)
                self.assertNotIn(result["token"],a.get(api+"/diagnostics").text)
                response=a.post(api+"/sources/"+sid,json={"revision":1,"action":"rotate","window_seconds":90},headers=h)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(spool.authenticate(response.json()["token"])[0],sid)
                self.assertEqual(a.post(api+"/sources/"+sid,json={"revision":1,"action":"disable"},headers=h).status_code,409)
                self.assertEqual(a.post(api+"/sources/"+sid,json={"revision":2,"action":"test-quota","quota_bytes":1},headers=h).status_code,403)
                self.assertEqual(a.post(api+"/sources/"+sid,json={"revision":2,"action":"revoke"},headers=h).status_code,200)
                self.assertNotIn(result["token"],a.get("/api/v1/admin/audit").text)
            spool.db.close()

        prefix="/api/v1/projects/"+project_id
        self.assertEqual(b.get(prefix+"/settings").status_code,200)
        schema={"settings":[{"key":"count","type":"int","label":"Count","default":3}]}
        self.assertEqual(b.put(prefix+"/settings/schema",json=schema,headers={**bh,"If-Match":'"0"'}).status_code,403)
        self.assertEqual(a.put(prefix+"/settings/schema",json=schema,headers=h).status_code,428)
        self.assertEqual(a.put(prefix+"/settings/schema",json=schema,headers={**h,"If-Match":'"0"'}).status_code,200)
        self.assertEqual(a.put(prefix+"/settings",json={"values":{"count":4}},headers={**h,"If-Match":'"1"'}).status_code,200)
        self.assertEqual(a.put(prefix+"/settings",json={"values":{"count":5}},headers={**h,"If-Match":'"1"'}).status_code,409)
        self.assertEqual(a.get(prefix+"/settings").json()["desired"]["values_json"],{"count":4})
        self.assertEqual(a.get(prefix+"/settings").json()["head"]["installed_rev"],None)
        self.assertEqual(a.post(prefix+"/protected/provision",headers=h).status_code,403)
        self.assertEqual(a.post(prefix+"/database/sql-preview",json={"query":"SELECT id FROM items"},headers=h).json()["executed"],False)
        from tests.test_releases import zipped
        raw=b"version: 1\ntemplate: static\nbase_digest: sha256:"+b"a"*64+b"\nsettings:\n  settings:\n    - key: count\n      type: int\n      label: Count\n      default: 3\n"
        with tempfile.TemporaryDirectory() as qdir:
            with patch.dict(os.environ,{"CHKPZ_IMPORT_ROOT":qdir}):
                archive=zipped([("chkpz-project.yaml",raw),("index.html",b"demo")])
                route=prefix+"/imports?kind=zip"
                self.assertEqual(b.post(route,content=archive,headers=bh).status_code,403)
                self.assertEqual(a.post(route,content=archive).status_code,403)
                response=a.post(route,content=archive,headers=h)
                self.assertEqual(response.status_code,201,response.text)
                data=response.json()
                detail=a.get(prefix+"/imports/"+data["id"]).json()
                self.assertEqual(detail["file_count"],2)
                self.assertTrue(detail["settings_match"])
                request={"import_id":data["id"],"version":"1.0","checksum":data["file_sha256"],"confirm_diff":True}
                response=a.post(prefix+"/releases",json=request,headers=h)
                self.assertEqual(response.status_code,201,response.text)
                self.assertEqual(response.json()["state"],"blocked")
                self.assertEqual(a.post(prefix+"/releases/"+response.json()["id"]+"/build",headers=h).status_code,503)
                self.assertEqual(a.post(route,content=archive,headers=h).json()["id"],data["id"])
                self.assertEqual(len(list(Path(qdir).glob("*.archive"))),1)
        self.assertEqual(b.get("/api/v1/admin/users").status_code,403)
        self.assertEqual(a.post("/api/v1/admin/users/"+self.admin+"/block",headers=h).status_code,409)
        self.assertEqual(a.post("/api/v1/admin/users/"+reader+"/block",headers=h).status_code,200)
        self.assertEqual(b.get("/api/v1/me").status_code,401)
        self.assertTrue(a.get("/api/v1/admin/audit").json())
        self.assertEqual(a.post("/api/v1/auth/logout",headers=h).status_code,200)
        self.assertEqual(a.get("/api/v1/me").status_code,401)
        subprocess.run([sys.executable,"-m","alembic","upgrade","head"],check=True)
        self.assertEqual(a.get("/ready").status_code,200)
        r=a.post("/api/v1/auth/login",json={"login":"admin","password":"testing-only-pass123"})
        self.assertEqual(r.status_code,200)
        self.assertEqual(len(a.get("/api/v1/projects").json()),1)
    def test_rate_limit(self):
        with TestClient(app) as c:
            for _ in range(5):
                self.assertEqual(c.post("/api/v1/auth/login",json={"login":"nonexistent","password":"wrong"}).status_code,401)
            self.assertEqual(c.post("/api/v1/auth/login",json={"login":"nonexistent","password":"wrong"}).status_code,429)
if __name__=="__main__": unittest.main()
