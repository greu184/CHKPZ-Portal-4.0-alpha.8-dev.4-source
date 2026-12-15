import io
import json
import tempfile
import tarfile
import unittest
import zipfile
import hashlib
import shutil
import subprocess
from pathlib import Path
from app.releases.archive import scan,ArchiveError,context_digest,diff
from app.releases.manifest import load_manifest
from app.releases.materialize import materialize,sha_file

MANIFEST=b"version: 1\ntemplate: static\nbase_digest: sha256:"+b"a"*64+b"\n"
def zipped(items):
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as z:
        for name,data in items:
            z.writestr(name,data)
    return f.getvalue()

def tarred(items,mtime=0):
    f=io.BytesIO()
    with tarfile.open(fileobj=f,mode="w:gz",format=tarfile.USTAR_FORMAT) as t:
        for name,raw in items:
            ent=tarfile.TarInfo(name)
            ent.size=len(raw)
            ent.mtime=mtime
            t.addfile(ent,io.BytesIO(raw))
    return f.getvalue()


class Archive(unittest.TestCase):
    def test_determinism_and_materialize(self):
        entries=[("chkpz-project.yaml",MANIFEST),("index.html",b"demo"),("bin/test.epf",b"abc")]
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            a=p/"a.zip";a.write_bytes(zipped(entries))
            b=p/"b.tar.gz";b.write_bytes(tarred(list(reversed(entries)),100))
            x,y=scan(a,"zip"),scan(b,"tar.gz")
            self.assertEqual(x["files"],y["files"])
            m=load_manifest(x["manifest"])
            blobs={k:v for k,v in x["files"].items() if k.endswith(".epf")}
            d=context_digest(x["files"],blobs,1,m.base_digest)
            self.assertEqual(d,context_digest(y["files"],blobs,1,m.base_digest))
            self.assertNotEqual(d,context_digest(y["files"],blobs,1,"sha256:"+"b"*64))
            dest=p/"tree"
            materialize(a,"zip",dest,sha_file(a))
            self.assertEqual((dest/"bin/test.epf").read_bytes(),b"abc")
            self.assertEqual(diff(x["files"],{"index.html":x["files"]["index.html"]})["deleted"],["bin/test.epf","chkpz-project.yaml"])
    def test_bad_archives(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"bad.zip"
            for name,data in (("../escape",b"x"),("/tmp/escape",b"x"),(".env",b"x"),(".git/config",b"x"),("key.pem",b"x"),
                              ("src.txt",b"-----BEGIN RSA PRIVATE KEY-----"),("folder//x",b"x"),("a/../x",b"x")):
                p.write_bytes(zipped([("chkpz-project.yaml",MANIFEST),(name,data)]))
                with self.assertRaises(ArchiveError):
                    scan(p,"zip")
            p.write_bytes(zipped([("chkpz-project.yaml",MANIFEST),("A.txt",b"x"),("a.txt",b"x")]))
            with self.assertRaises(ArchiveError):
                scan(p,"zip")
            with zipfile.ZipFile(p,"w") as z:
                z.writestr("chkpz-project.yaml",MANIFEST)
                info=zipfile.ZipInfo("symlink");info.create_system=3;info.external_attr=0o120777<<16
                z.writestr(info,"/etc/passwd")
            with self.assertRaises(ArchiveError):
                scan(p,"zip")
            with tarfile.open(p,"w:gz") as t:
                info=tarfile.TarInfo("link");info.type=tarfile.LNKTYPE;info.linkname="x";t.addfile(info)
            with self.assertRaises(ArchiveError):
                scan(p,"tar.gz")
    def test_yaml(self):
        for raw in (b"version: 1\nversion: 1",b"x: &a [1]\ny: *a",b"template: custom\nprivileged: true"):
            with self.assertRaises(ValueError):
                load_manifest(raw)
    def test_local_git_cas(self):
        git=shutil.which("git")
        if not git:
            self.skipTest("git unavailable")
        from agent.git_snapshot import commit_snapshot,Conflict,ZERO
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);repo=p/"repo"
            subprocess.run([git,"init","--bare",str(repo)],check=True,capture_output=True)
            a=p/"a.zip";a.write_bytes(zipped([("chkpz-project.yaml",MANIFEST),("a.txt",b"x")]))
            files=materialize(a,"zip",p/"work",sha_file(a))
            commit=commit_snapshot(git,repo,p/"work",files,ZERO)
            with self.assertRaises(Conflict):
                commit_snapshot(git,repo,p/"work",files,ZERO)
            b=p/"b.zip";b.write_bytes(zipped([("chkpz-project.yaml",MANIFEST),("b.txt",b"y")]))
            files=materialize(b,"zip",p/"work2",sha_file(b))
            commit2=commit_snapshot(git,repo,p/"work2",files,commit)
            listing=subprocess.check_output([git,"--git-dir",str(repo),"ls-tree","--name-only",commit2]).decode()
            self.assertNotIn("a.txt",listing)
            self.assertIn("b.txt",listing)
