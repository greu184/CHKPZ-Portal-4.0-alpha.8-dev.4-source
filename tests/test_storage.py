import unittest
from app.storage.settings import Manifest, validate_values, checksum
from app.storage.sql_policy import parse


class Storage(unittest.TestCase):
    def test_settings(self):
        m=Manifest.model_validate({"settings":[{"key":"count","type":"int","label":"Count","minimum":1,"maximum":10,"default":3},
            {"key":"flag","type":"bool","label":"Flag","default":False},{"key":"password","type":"secret","label":"Password","required":False}]})
        v=validate_values(m,{})
        self.assertEqual(v,{"count":3,"flag":False,"password":None})
        self.assertEqual(checksum(v),checksum(dict(reversed(list(v.items())))))
        for bad in ({"count":True},{"count":11},{"flag":"false"},{"password":"plaintext"},{"unknown":1}):
            with self.assertRaises(ValueError):
                validate_values(m,bad)
    def test_sql(self):
        ast=parse("SELECT id, name FROM items LIMIT 10")
        self.assertEqual(ast.render("chkpz_prj_test"),"SELECT `id`,`name` FROM `chkpz_prj_test`.`items` LIMIT 10")
        for q in ("SELECT * FROM a","SELECT LOAD_FILE('x') FROM a","SELECT id FROM a; DROP TABLE a","SELECT id FROM a INTO OUTFILE 'x'",
                  "SELECT (SELECT GET_LOCK('x',1)) FROM a","SELECT id FROM mysql.user","SHOW DATABASES","SELECT id FROM a LIMIT 999"):
            with self.assertRaises(ValueError):
                parse(q)
    def test_aead(self):
        try:
            from cryptography.exceptions import InvalidTag
        except ImportError:
            self.skipTest("optional root-vault crypto dependency unavailable")
        from app.storage.vault import encrypt,decrypt
        key=b"x"*32
        n,c=encrypt(key,"p","s","v",1,b"test")
        self.assertNotEqual(n,encrypt(key,"p","s","v",1,b"test")[0])
        self.assertEqual(decrypt(key,"p","s","v",1,n,c),b"test")
        with self.assertRaises(InvalidTag):
            decrypt(key,"other","s","v",1,n,c)
    def test_fd_roots(self):
        import os,tempfile,hashlib
        from pathlib import Path
        from agent.files import Root
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/"a.json").write_bytes(b"{}")
            (p/"link").symlink_to("/etc/passwd")
            os.link(p/"a.json",p/"hard")
            fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
            try:
                root=Root(fd,"mutable-data")
                for path in ("../etc/passwd","link","hard","a.json"):
                    with self.assertRaises((ValueError,OSError)):
                        root.read(path)
                (p/"hard").unlink()
                self.assertEqual(root.read("a.json"),b"{}")
                root.replace_json("a.json",b'{"ok":true}',hashlib.sha256(b"{}").hexdigest(),100)
                self.assertEqual(root.read("a.json"),b'{"ok":true}')
                with self.assertRaises(PermissionError):
                    Root(fd,"release-owned").replace_json("a.json",b"{}",hashlib.sha256(b"{}").hexdigest(),100)
            finally:
                os.close(fd)
