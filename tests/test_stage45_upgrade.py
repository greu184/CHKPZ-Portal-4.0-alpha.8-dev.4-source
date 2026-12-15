import os,sys,tempfile,subprocess,unittest
from pathlib import Path
from sqlalchemy import create_engine,insert,select,text
from app.db.schema import projects
from app.ingest.registry import registry
from app.auth.security import uid
from app.storage.schema import profiles
from app.releases.schema import imports

class Upgrade45(unittest.TestCase):
    def test_preserve_0003(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"db.sqlite"
            env=dict(os.environ,CHKPZ_DB_MODE="sqlite",CHKPZ_SQLITE_PATH=str(path),CHKPZ_ENV="development")
            def upgrade(target):
                subprocess.run([sys.executable,"-m","alembic","upgrade",target],env=env,check=True)
            upgrade("0003_ingest")
            engine=create_engine("sqlite:///"+str(path))
            p,s=uid(),uid()
            with engine.begin() as c:
                c.execute(insert(projects).values(id=p,slug="old",name="Keep",description="old",status="active",compose_name="old"))
                c.execute(insert(registry).values(id=s,project_id=p,revision=1,enabled=True))
            upgrade("head")
            upgrade("head")
            with engine.connect() as c:
                self.assertEqual(c.scalar(select(projects.c.name)),"Keep")
                self.assertEqual(c.scalar(select(registry.c.id)),s)
                self.assertEqual(c.scalar(select(profiles.c.name)),"Portal MariaDB")
                self.assertIsNone(c.scalar(select(imports.c.id)))
                self.assertEqual(c.scalar(text("SELECT version_num FROM alembic_version")),"0007_wiki")
            engine.dispose()
