"""Additive migration of populated Alpha 5 DB on local SQLite."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from sqlalchemy import create_engine, select, insert, text
from app.db.schema import projects
from app.auth.security import uid
from app.ingest.registry import registry


class Upgrade(unittest.TestCase):
    def test_preserve_alpha5(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"portal.sqlite"
            env=dict(os.environ,CHKPZ_DB_MODE="sqlite",CHKPZ_SQLITE_PATH=str(path),CHKPZ_ENV="development")
            def upgrade(target):
                subprocess.run([sys.executable,"-m","alembic","upgrade",target],env=env,check=True)
            upgrade("0002_catalog")
            db=create_engine("sqlite:///"+str(path))
            project=uid()
            with db.begin() as conn:
                conn.execute(insert(projects).values(id=project,slug="alpha5",name="Keep",description="data",
                                                     status="active",compose_name="alpha5"))
            upgrade("0003_ingest")
            upgrade("0003_ingest")
            with db.connect() as conn:
                self.assertEqual(conn.scalar(select(projects.c.name).where(projects.c.id==project)),"Keep")
                self.assertEqual(conn.scalar(text("SELECT version_num FROM alembic_version")),"0003_ingest")
                self.assertIsNone(conn.scalar(select(registry.c.id)))
            db.dispose()
