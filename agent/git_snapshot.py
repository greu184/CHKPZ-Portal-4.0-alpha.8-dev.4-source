"""Local bare Git CAS primitive, not a production Forgejo adapter.

Caller must hold the trusted registry lock and provide a preapproved bare repo
and private validated tree. No user commands, hooks, custom Git config or remote.
"""
import os
import re
import subprocess
from pathlib import Path
from app.releases.archive import safe_path
from app.releases.materialize import sha_file

ZERO="0"*40
SHA=re.compile(r"^[0-9a-f]{40}$")


class Conflict(Exception):
    pass


def commit_snapshot(git,repo,tree,files,expected):
    repo=Path(repo).resolve()
    tree=Path(tree).resolve()
    if not SHA.fullmatch(expected) or not (repo/"HEAD").is_file() or not (repo/"objects").is_dir():
        raise ValueError("invalid repo or expected HEAD")
    # Isolated index, no working-tree checkout or execution of source files.
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        index=str(Path(td)/"index")
        env={"PATH":"/usr/bin:/bin","HOME":td,"GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null",
             "GIT_INDEX_FILE":index,"GIT_AUTHOR_NAME":"CHKPZ","GIT_AUTHOR_EMAIL":"portal@localhost",
             "GIT_COMMITTER_NAME":"CHKPZ","GIT_COMMITTER_EMAIL":"portal@localhost"}
        def run(*args,data=None,check=True):
            return subprocess.run([git,"--git-dir",str(repo),"-c","core.hooksPath=/dev/null",*args],input=data,
                                  env=env,capture_output=True,timeout=60,check=check)
        current=run("rev-parse","--verify","refs/heads/main",check=False)
        head=current.stdout.decode().strip() if current.returncode==0 else ZERO
        if head!=expected:
            raise Conflict("head_conflict")
        for name,meta in sorted(files.items()):
            safe_path(name)
            p=tree/name
            if p.is_symlink() or not p.is_file() or sha_file(p)!=meta["sha256"]:
                raise ValueError("content changed")
            with p.open("rb") as source:
                result=subprocess.run([git,"--git-dir",str(repo),"hash-object","-w","--stdin"],stdin=source,
                                      env=env,capture_output=True,timeout=60,check=True)
            blob=result.stdout.decode().strip()
            run("update-index","--add","--cacheinfo","100644",blob,name)
        t=run("write-tree").stdout.decode().strip()
        args=["commit-tree",t]
        if head!=ZERO:
            args+=["-p",head]
        commit=run(*args,data=b"CHKPZ validated full snapshot\n").stdout.decode().strip()
        if run("update-ref","refs/heads/main",commit,head,check=False).returncode:
            raise Conflict("head_conflict")
        return commit
