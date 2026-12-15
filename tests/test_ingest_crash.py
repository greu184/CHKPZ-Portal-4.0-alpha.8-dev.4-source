"""Crash during a batch and after import commit without ACK; persistent local DB surrogate."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from app.ingest.spool import Spool
from tests.test_ingest import event,config
import json
import uuid


class Crash(unittest.TestCase):
    def test_crash_after_six(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"spool.sqlite"
            source=str(uuid.uuid4())
            cfg=config()
            items=[event() for _ in range(20)]
            setup=Path(tmp)/"setup.json"
            setup.write_text(json.dumps([source,cfg,items]))
            code="""
import json, os, sys
from app.ingest.spool import Spool
source,config,events=json.load(open(sys.argv[2]))
spool=Spool(sys.argv[1])
spool.configure(source,config,0)
for item in events[:6]:
    assert spool.accept(source,config,item)[0]==202
os._exit(73)
"""
            result=subprocess.run([sys.executable,"-c",code,str(path),str(setup)])
            self.assertEqual(result.returncode,73)
            spool=Spool(path)
            try:
                self.assertEqual(spool.diagnostics()["depth"],6)
                self.assertEqual([spool.accept(source,cfg,e)[0] for e in items],[200]*6+[202]*14)
                self.assertEqual(spool.diagnostics()["depth"],20)
            finally:
                spool.db.close()
