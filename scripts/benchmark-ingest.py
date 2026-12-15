#!/usr/bin/env python3
"""Accelerated local spool/import benchmark; not the timed G07 VM soak."""
import argparse
import json
import sys
import tempfile
import time
import uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, select, func
from app.ingest.spool import Spool
from app.ingest.worker import metadata, events, import_event
from app.domain.canonical import canonical_bytes
from tests.test_ingest import config,event

p=argparse.ArgumentParser()
p.add_argument("--count",type=int,default=3000)
a=p.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    spool=Spool(root/"queue.sqlite")
    database=create_engine("sqlite:///"+str(root/"import.sqlite"))
    metadata.create_all(database)
    source=str(uuid.uuid4())
    cfg=config()
    spool.configure(source,cfg,0)
    start=time.monotonic()
    total=0
    for _ in range(a.count):
        e=event()
        e["details"]={f"k{i}":"x"*200 for i in range(4)}
        total+=len(canonical_bytes(e))
        assert spool.accept(source,cfg,e)[0]==202
    accepted=time.monotonic()-start
    physical=spool.physical()
    start=time.monotonic()
    while items:=spool.lease():
        for item in items:
            conflict=import_event(database,item)
            assert not conflict
            spool.ack(item["source"],item["event"],item["lease"],False)
    elapsed=time.monotonic()-start
    with database.connect() as conn:
        count=conn.scalar(select(func.count()).select_from(events))
    assert count==a.count and spool.diagnostics()["depth"]==0
    print(json.dumps(dict(count=count,mean_payload_bytes=total/a.count,physical_peak_snapshot_bytes=physical,
                          physical_after_drain_bytes=spool.physical(),accept_seconds=accepted,drain_seconds=elapsed,
                          drain_per_second=count/elapsed,mode="accelerated_local_sqlite_no_arrival_not_G07"),indent=2))
    spool.db.close()
