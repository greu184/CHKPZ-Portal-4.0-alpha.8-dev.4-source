"""Import durable events and outbox in a transaction, then ACK through IPC."""
import os
import json
import time

from pathlib import Path
from sqlalchemy import text, MetaData, Table, Column, String, Text, Float, select, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.mysql import LONGTEXT
from app.db.runtime import engine_from_env
from app.ingest.ipc import call

metadata=MetaData()
events=Table("events",metadata,Column("source_id",String(36),primary_key=True),
             Column("event_id",String(36),primary_key=True),Column("project_id",String(36),nullable=False),
             Column("payload_hash",String(64),nullable=False),Column("payload",Text().with_variant(LONGTEXT(),"mysql"),nullable=False),
             Column("received",Float,nullable=False),
             Column("occurred_at",String(64),nullable=False),Column("severity",String(8),nullable=False),
             Column("code",String(96),nullable=False),Column("correlation_id",String(128)))
outbox=Table("event_outbox",metadata,Column("source_id",String(36),primary_key=True),
             Column("event_id",String(36),primary_key=True),Column("state",String(20),nullable=False))


def import_event(engine,item):
    key=dict(source_id=item["source"],event_id=item["event"])
    predicate=(events.c.source_id==key["source_id"]) & (events.c.event_id==key["event_id"])
    try:
        with engine.begin() as conn:
            old=conn.scalar(select(events.c.payload_hash).where(predicate))
            if old is not None:
                return old!=item["hash"]
            payload=json.loads(item["payload"])
            conn.execute(insert(events).values(**key,project_id=item["project"],payload_hash=item["hash"],
                                               payload=item["payload"],received=item["received"],occurred_at=payload["occurred_at"],
                                               severity=payload["severity"],code=payload["code"],correlation_id=payload.get("correlation_id")))
            conn.execute(insert(outbox).values(**key,state="pending"))
        return False
    except IntegrityError:
        with engine.connect() as conn:
            old=conn.scalar(select(events.c.payload_hash).where(predicate))
        if old is None:
            raise
        return old!=item["hash"]


def run():
    engine=engine_from_env()
    path=os.getenv("CHKPZ_WORKER_SOCKET","/ipc-worker/receiver.sock")
    while True:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            result=call(path,"lease")
            if not result["ok"]:
                raise RuntimeError()
            items=result["result"]
            for item in items:
                conflict=import_event(engine,item)
                result=call(path,"ack",source=item["source"],event=item["event"],lease=item["lease"],conflict=conflict)
                if not result["ok"]:
                    raise RuntimeError()
            call(path,"status",ok=True)
            Path("/tmp/worker-ready").touch()
            time.sleep(0.2 if items else 1)
        except Exception:
            # Do not expose payload/credentials/DB messages. Lease expiry permits retry.
            try:
                call(path,"status",ok=False)
            except Exception:
                pass
            Path("/tmp/worker-ready").unlink(missing_ok=True)
            print("worker dependency unavailable; retry",flush=True)
            time.sleep(5)


if __name__=="__main__":
    run()
