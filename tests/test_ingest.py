import tempfile
import unittest
import uuid
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from app.domain.canonical import canonical_bytes
from app.ingest.spool import Spool, Refusal, token_hash, MIB, HORIZON
from app.ingest.receiver import create_app
from app.ingest.worker import metadata, events, outbox, import_event


def event():
    return dict(event_id=str(uuid.uuid4()),occurred_at="2026-12-14T00:00:00Z",kind="event",code="test.event",severity="INFO")


def config(quota=100*MIB, token="test-a"):
    return dict(project_id=str(uuid.uuid4()),quota_bytes=quota,event_code_schemas={"test.event":{"type":"object"}},
                token_hash=token_hash(token),token_hash_next=None,next_valid_from=None,current_expires_at=None,
                enabled=True,revoked_at=None,revision=1,complete=True)


class Ingest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"spool.sqlite"
        self.now=1800000000
        self.spool=Spool(self.path,lambda:self.now)
        self.source=str(uuid.uuid4())
        self.cfg=config()
        self.spool.configure(self.source,self.cfg,0)
        self.client=TestClient(create_app(self.spool))
        self.h={"Authorization":"Bearer test-a"}
    def tearDown(self):
        self.spool.db.close()
        self.tmp.cleanup()
    def post(self,e,h=None):
        return self.client.post("/ingest/v1/events",json=e,headers=h or self.h)
    def batch(self,items):
        return self.client.post("/ingest/v1/events/batch",json={"events":items},headers=self.h)
    def test_dedupe_conflict_restart(self):
        e=event()
        a=self.post(e); self.assertEqual(a.status_code,202)
        self.spool.db.close()
        self.spool=Spool(self.path,lambda:self.now)
        self.client=TestClient(create_app(self.spool))
        b=self.post(e); self.assertEqual(b.status_code,200)
        self.assertEqual(a.json()["receipt_id"],b.json()["receipt_id"])
        e["message"]="changed"
        self.assertEqual(self.post(e).status_code,409)
        self.assertEqual(self.client.get("/ingest/v1/receipts/"+e["event_id"],headers=self.h).json(),a.json())
    def test_partial_quota_and_replay(self):
        items=[event() for _ in range(20)]
        self.cfg=dict(self.cfg,quota_bytes=6*len(canonical_bytes(items[0])),revision=2)
        self.spool.configure(self.source,self.cfg,1)
        result=self.batch(items).json()["results"]
        self.assertEqual([r["status"] for r in result],[202]*6+[429]*14)
        engine=create_engine("sqlite://")
        metadata.create_all(engine)
        def drain():
            for item in self.spool.lease():
                conflict=import_event(engine,item)
                self.spool.ack(item["source"],item["event"],item["lease"],conflict)
        drain()
        self.now+=4
        remaining=items[6:]
        while remaining:
            result=self.batch(remaining).json()["results"]
            remaining=[e for e,r in zip(remaining,result) if r["status"]==429]
            drain()
            self.now+=4
        with engine.connect() as c:
            self.assertEqual(c.scalar(select(func.count()).select_from(events)),20)
            self.assertEqual(c.scalar(select(func.count()).select_from(outbox)),20)
        e=event()
        self.assertEqual(self.batch([e,e]).status_code,400)
        self.assertEqual(self.spool.diagnostics()["depth"],0)
    def test_isolation_quota(self):
        a=event()
        self.cfg=dict(self.cfg,quota_bytes=len(canonical_bytes(a)),revision=2)
        self.spool.configure(self.source,self.cfg,1)
        b=str(uuid.uuid4())
        self.spool.configure(b,config(100*MIB,"test-b"),0)
        with self.assertRaises(Refusal):
            self.spool.configure(str(uuid.uuid4()),config(201*MIB,"test-c"),0)
        self.assertEqual(self.post(a).status_code,202)
        self.assertEqual(self.post(event()).status_code,429)
        self.assertEqual(self.post(event(),{"Authorization":"Bearer test-b"}).status_code,202)
        self.assertLess(self.spool.physical(),400*MIB)
    def test_rotation_revocation_schema(self):
        self.cfg=dict(self.cfg,revision=2,token_hash_next=token_hash("new"),next_valid_from=self.now,current_expires_at=self.now+90)
        self.spool.configure(self.source,self.cfg,1)
        self.now+=61
        self.assertEqual(self.post(event()).status_code,202)
        new={"Authorization":"Bearer new"}
        self.assertEqual(self.post(event(),new).status_code,202)
        self.now+=31
        self.assertEqual(self.post(event()).status_code,401)
        self.assertEqual(self.post(event(),new).status_code,202)
        self.assertEqual(self.post(event(),{"Authorization":"Bearer unknown"}).status_code,401)
        changed=dict(self.cfg,revision=3,event_code_schemas={"other":{"type":"object"}})
        self.spool.configure(self.source,changed,2)
        self.assertEqual(self.post(event(),new).status_code,422)
        with self.assertRaises(Refusal):
            self.spool.configure(self.source,self.cfg,1)
        self.spool.configure(self.source,dict(changed,revision=4,enabled=False),3)
        self.assertEqual(self.post(event(),new).status_code,403)
        self.spool.configure(self.source,dict(changed,revision=5,revoked_at=self.now),4)
        self.assertEqual(self.post(event(),new).status_code,401)
    def test_ack_loss_horizon_conflict(self):
        e=event()
        self.assertEqual(self.post(e).status_code,202)
        engine=create_engine("sqlite://")
        metadata.create_all(engine)
        first=self.spool.lease()[0]
        self.assertFalse(import_event(engine,first))
        self.now+=61
        second=self.spool.lease()[0]
        self.assertFalse(import_event(engine,second))
        self.spool.ack(second["source"],second["event"],second["lease"],False)
        self.now+=HORIZON
        self.spool.cleanup()
        self.assertEqual(self.client.get("/ingest/v1/receipts/"+e["event_id"],headers=self.h).status_code,404)
        e["message"]="changed"
        self.assertEqual(self.post(e).status_code,202)
        third=self.spool.lease()[0]
        self.assertTrue(import_event(engine,third))
        self.spool.ack(third["source"],third["event"],third["lease"],True)
        self.assertEqual(self.spool.get(self.source,e["event_id"])["state"],"rejected")
        with engine.connect() as c:
            self.assertEqual(c.scalar(select(func.count()).select_from(events)),1)
            self.assertEqual(c.scalar(select(func.count()).select_from(outbox)),1)
    def test_invalid_and_rate(self):
        h=dict(self.h,**{"Content-Type":"application/json"})
        for raw in [b'{"a":1,"a":2}',b'{"a":1.5}',b'{"a":"\\ud800"}',b'{"a":9007199254740992}']:
            self.assertEqual(self.client.post("/ingest/v1/events",content=raw,headers=h).status_code,400)
        self.assertEqual(self.client.post("/ingest/v1/events",content=b"x"*65537,headers=h).status_code,413)
        self.assertEqual(self.batch([event() for _ in range(101)]).status_code,413)
        self.assertEqual(self.batch([event() for _ in range(20)]).status_code,200)
        self.assertEqual(self.post(event()).status_code,429)
        self.assertEqual(self.client.get("/agent/status").status_code,404)
        self.assertEqual(self.client.get("/docs").status_code,404)
    def test_cache_corruption_and_disk_full(self):
        self.spool.db.execute("UPDATE sources SET checksum='bad'")
        self.assertEqual(self.post(event()).status_code,503)
        import json
        raw=canonical_bytes(self.cfg).decode()
        self.spool.db.execute("UPDATE sources SET config=?,checksum=?",(raw,token_hash(raw)))
        pages=self.spool.db.execute("PRAGMA page_count").fetchone()[0]
        self.spool.db.execute(f"PRAGMA max_page_count={pages}")
        # Fill actual SQLite page budget, not a mocked failure.
        failed=False
        for _ in range(100):
            self.now+=1
            e=event()
            e["message"]="a"*512
            e["details"]={f"k{i}":"X"*256 for i in range(20)}
            response=self.post(e)
            if response.status_code==503:
                failed=True
                self.assertEqual(self.client.get("/ingest/v1/receipts/"+e["event_id"],headers=self.h).status_code,404)
                break
        self.assertTrue(failed)
    def test_worker_before_commit_rollback(self):
        e=event()
        self.assertEqual(self.post(e).status_code,202)
        engine=create_engine("sqlite://")
        metadata.create_all(engine)
        from sqlalchemy import event as sqla_event
        first=self.spool.lease()[0]
        def prevent(conn):
            raise RuntimeError("failure before commit")
        sqla_event.listen(engine,"commit",prevent)
        with self.assertRaises(RuntimeError):
            import_event(engine,first)
        sqla_event.remove(engine,"commit",prevent)
        with engine.connect() as conn:
            self.assertEqual(conn.scalar(select(func.count()).select_from(events)),0)
        self.now+=61
        second=self.spool.lease()[0]
        self.assertFalse(import_event(engine,second))
        self.spool.ack(second["source"],second["event"],second["lease"],False)
        self.assertEqual(self.spool.get(self.source,e["event_id"])["state"],"processed")
    def test_batch_wire_size_and_time(self):
        import json
        item=event()
        raw=b'{"events":['+json.dumps(item).encode()[:-1]+b' '*65536+b'}]}'
        result=self.client.post("/ingest/v1/events/batch",content=raw,headers=dict(self.h,**{"Content-Type":"application/json"}))
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["results"][0]["status"],413)
        invalid=event()
        invalid["occurred_at"]="not-a-date"
        self.assertEqual(self.post(invalid).status_code,422)
