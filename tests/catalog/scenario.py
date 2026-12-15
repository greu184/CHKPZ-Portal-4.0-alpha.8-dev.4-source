import sys, subprocess,time
from fastapi.testclient import TestClient
from sqlalchemy import insert
from app.main import app,engine
from app.auth.security import uid,PH,seed_roles,grant
from app.db.schema import users,projects
subprocess.run([sys.executable,"-m","alembic","upgrade","0001_foundation"],check=True)
with engine.begin() as c:
    seed_roles(c)
    for role in ("admin","reader"):
        i=uid();c.execute(insert(users).values(id=i,login=role,display_name=role,password_hash=PH.hash("testing-pass-123"),status="active",mfa_required=False,auth_provider="local"));grant(c,i,role)
    p=uid();c.execute(insert(projects).values(id=p,slug="old",name="Old",description="",status="registered",compose_name="old"))
subprocess.run([sys.executable,"-m","alembic","upgrade","head"],check=True)
import os
if os.getenv("CHKPZ_TEST_DIRECT")=="1":
    from agent.store import Store
    from tests.agent.test_ipc import Fake
    from app.agent_client.client import AgentError
    from agent.protocol import Error
    from app.api.v1 import catalog
    from urllib.parse import urlsplit,parse_qs
    store=Store(os.path.join(os.path.dirname(os.environ["CHKPZ_SQLITE_PATH"]),"agent.sqlite"),Fake());store.collect()
    def direct(path,method="GET",data=None):
        u=urlsplit(path); q=parse_qs(u.query); p=u.path
        try:
            if method=="POST":
                _,a=store.accept(data);store.work();store.collect();return a
            if p=="/v1/host/monitoring":return store.host_monitor.get(q["window"][0])
            if p=="/v1/inventory":return store.inventory(0,200)
            if p.startswith("/v1/commands/"):return store.get(p.split("/")[-1])
            if p=="/v1/observations/latest":return store.latest(q["project_id"][0])
            if p=="/v1/logs":return {"items":store.adapter.logs()}
            raise Error(404,"unknown")
        except Error as e:raise AgentError(e.status,e.code)
    catalog.call=direct
a=TestClient(app);b=TestClient(app)
def login(client,role): return {"X-CSRF-Token":client.post("/api/v1/auth/login",json={"login":role,"password":"testing-pass-123"}).json()["csrf_token"],"Idempotency-Key":"attempt"}
h=login(a,"admin");bh=login(b,"reader")
assert a.get("/ready").status_code==200
assert a.get("/api/v1/projects/"+p).json()["name"]=="Old"
assert a.post("/api/v1/projects/discover").status_code==403
assert b.post("/api/v1/projects/discover",headers=bh).status_code==403
assert b.get("/api/v1/admin/resources").status_code==403
assert b.get("/api/v1/admin/monitoring").status_code==403
assert TestClient(app).get("/api/v1/admin/monitoring").status_code==401
assert a.get("/api/v1/admin/monitoring?window=invalid").status_code==422
monitor=a.get("/api/v1/admin/monitoring?window=1h")
assert monitor.status_code==200,monitor.text
assert len(monitor.json()["points"])==120
assert monitor.json()["latest"] is not None
r=a.post("/api/v1/projects/discover",headers=h);assert r.status_code==202,r.text
assert a.post("/api/v1/projects/discover",headers=h).json()["command_id"]==r.json()["command_id"]
def wait(r):
    assert r.status_code==202,r.text
    for _ in range(100):
        d=a.get(r.json()["status_url"]);assert d.status_code==200,d.text
        if d.json()["state"]=="succeeded":return
        time.sleep(.05)
    raise AssertionError(d.text)
wait(r)
inv=a.get("/api/v1/discovery").json()
target=dict(candidate_id=inv["items"][0]["candidate_id"],expected_compose_name="pilot",inventory_revision=inv["inventory_revision"])
r=a.post("/api/v1/projects/"+p+"/adopt",headers=h,json=target);wait(r)
assert a.get("/api/v1/projects/"+p).json()["compose_name"]=="pilot"
assert b.get("/api/v1/projects/"+p+"/health").json()["status"]=="running"
assert b.get("/api/v1/projects/"+p+"/logs?service_key=web").status_code==403
assert a.get("/api/v1/projects/"+p+"/logs?service_key=web").status_code==200
