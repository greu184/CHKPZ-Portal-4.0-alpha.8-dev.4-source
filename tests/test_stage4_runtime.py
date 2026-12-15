import base64
import hashlib
import tempfile
import unittest
import os
from pathlib import Path
from agent.files import Root
from agent.storage_worker import run
from agent.storage_policy import approved_db
from agent.storage_backup import encode,decode,quote
from app.storage.sql_policy import parse


class FilesTest(unittest.TestCase):
    def test_real_file_operations_and_denials(self):
        with tempfile.TemporaryDirectory() as td:
            fd=os.open(td,os.O_RDONLY|os.O_DIRECTORY)
            try:
                root=Root(fd,'mutable-data')
                run(root,1000,{'action':'mkdir','path':'pair'})
                raw=b'{"rate":1.5}'
                result=run(root,1000,{'action':'write','path':'pair/data.json','data':base64.b64encode(raw).decode()})
                self.assertEqual(result['sha256'],hashlib.sha256(raw).hexdigest())
                self.assertEqual(base64.b64decode(run(root,1000,{'action':'read','path':'pair/data.json'})['data']),raw)
                with self.assertRaises(ValueError):
                    run(root,1000,{'action':'write','path':'pair/data.json','data':'e30=','expected_hash':'0'*64})
                with self.assertRaises(ValueError):
                    run(root,1,{'action':'write','path':'new.epf','data':'eA=='})
                os.symlink('/etc/passwd',Path(td)/'link.json')
                with self.assertRaises(OSError): run(root,1000,{'action':'read','path':'link.json'})
                with self.assertRaises(ValueError): run(root,1000,{'action':'read','path':'../other'})
                (Path(td)/'link.json').unlink()
                with self.assertRaises(PermissionError): run(Root(fd,'release-owned'),1000,{'action':'delete','path':'pair/data.json','expected_hash':result['sha256']})
                run(root,1000,{'action':'delete','path':'pair/data.json','expected_hash':result['sha256']})
                self.assertFalse((Path(td)/'pair/data.json').exists())
            finally: os.close(fd)

    def test_db_scope_and_sql(self):
        profile={'host':'db','port':3306,'tls_mode':'internal','internal_network_verified':True}
        item={'project':'p','schema':'chkpz_prj_x','profile':profile,'account':'chkpz_x','reader':'chkpz_rx'}
        registry={'databases':{'b':item}}
        self.assertEqual(approved_db(registry,'p','b','chkpz_prj_x')[0],item)
        for p,s in [('other','chkpz_prj_x'),('p','mysql')]:
            with self.assertRaises(PermissionError): approved_db(registry,p,'b',s)
        self.assertEqual(parse('SELECT id FROM items LIMIT 5').render('chkpz_prj_x'),'SELECT `id` FROM `chkpz_prj_x`.`items` LIMIT 5')
        for sql in ['SELECT LOAD_FILE(x) FROM items','SELECT id FROM other.items','SELECT id FROM items; DROP TABLE items']:
            with self.assertRaises(ValueError): parse(sql)
        self.assertEqual(decode(encode(b'\x00\xff')),b'\x00\xff')
        with self.assertRaises(ValueError): quote('a`; DROP DATABASE x')

class MigrationTest(unittest.TestCase):
    def test_copy_populated_portal_and_reject_nonempty_target(self):
        import importlib.util
        from sqlalchemy import create_engine,insert,select,text
        from app.db.schema import metadata,projects
        import subprocess,sys
        spec=importlib.util.spec_from_file_location('migration_script','scripts/migrate-sqlite-mariadb.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'source.sqlite';dst=Path(td)/'target.sqlite'
            env=dict(os.environ,CHKPZ_DB_MODE='sqlite',CHKPZ_SQLITE_PATH=str(src),CHKPZ_ENV='development')
            subprocess.run([sys.executable,'-m','alembic','upgrade','head'],env=env,check=True,capture_output=True)
            source=create_engine('sqlite:///'+str(src));target=create_engine('sqlite:///'+str(dst))
            with source.begin() as c:
                c.execute(insert(projects).values(id='p',slug='one',name='Сохранить',description='test',status='registered',compose_name='one'))
            rows=module.copy(source,target)
            self.assertEqual(rows['projects']['rows'],1)
            with target.connect() as c:
                self.assertEqual(c.scalar(select(projects.c.name)),'Сохранить')
                self.assertEqual(c.scalar(text('SELECT version_num FROM alembic_version')),'0007_wiki')
            with self.assertRaises(ValueError): module.copy(source,target)
            source.dispose();target.dispose()
