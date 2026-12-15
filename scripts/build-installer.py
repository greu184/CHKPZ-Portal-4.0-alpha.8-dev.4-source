#!/usr/bin/env python3
"""CHKPZ linker: create a checksum-verified shell + tar.gz installer."""
from pathlib import Path
import argparse, hashlib, os, platform, shutil, subprocess, sys, tarfile, tempfile

ALLOW = ("AGENTS.md","app","agent","infra","migrations","contracts","scripts","docs","build","tests","fixtures","changes","wheelhouse","install.sh","Dockerfile","Dockerfile.wheels","compose.yaml","compose.agent.yaml","alembic.ini","pyproject.toml","requirements.in","requirements.lock","README.md",".dockerignore",".gitignore")
HEADER = r'''#!/bin/bash
set -Eeuo pipefail
umask 077
mode="@MODE@"
sha="@SHA@"
n="@LINE@"
usage() { echo "sudo bash $0 | bash $0 --check | bash $0 --extract DIR"; }
case "${1:-}" in
    --help|-h) usage; exit 0;;
    --check) [[ $# == 1 ]] || exit 2;;
    --extract) [[ $# == 2 ]] || exit 2;;
    "") [[ $# == 0 && $EUID == 0 ]] || { usage; exit 1; };;
    *) usage; exit 2;;
esac
[[ "$(uname -m)" == x86_64 ]] || { echo "Installer requires x86_64"; exit 1; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
tail -n +"$n" "$0" > "$tmp/payload.tar.gz"
printf '%s  %s\n' "$sha" "$tmp/payload.tar.gz" | sha256sum -c -
if [[ "${1:-}" == --check ]]; then echo "Payload OK ($mode)"; exit 0; fi
mkdir "$tmp/tree"
# Payload is trusted application code, not secrets. Containers run as non-root.
chmod 755 "$tmp/tree"
(umask 022; tar --no-same-owner --no-same-permissions -xzf "$tmp/payload.tar.gz" -C "$tmp/tree")
find "$tmp/tree" -type d -exec chmod 755 {} +
find "$tmp/tree" -type f -exec chmod a+r,u+w,go-w {} +
if [[ "${1:-}" == --extract ]]; then
    [[ ! -e "$2" ]] || { echo "Destination must not exist"; exit 1; }
    mkdir -p -- "$2"
    cp -a "$tmp/tree/." "$2/"
    echo "Extracted: $2"; exit 0
fi
dest=/opt/chkpz-portal
[[ ! -L "$dest" ]] || { echo "Unexpected destination symlink"; exit 1; }
mkdir -p "$dest"
# Retain .env, secrets, backups, DB volumes; no state is present in payload.
# Reject symlinks in managed destinations instead of following them as root.
while IFS= read -r -d '' f; do
    rel=${f#"$tmp/tree/"}
    [[ ! -L "$dest/$rel" ]] || { echo "Symlink at managed path: $rel"; exit 1; }
done < <(find "$tmp/tree" -mindepth 1 -print0)
# Copy only validated payload; never delete data or config.
cp -a "$tmp/tree/." "$dest/"
cd "$dest"
bash install.sh "--$mode"
exit 0
'''
def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()
def files(root):
    for p in sorted(root.rglob("*")):
        if p.is_symlink(): raise SystemExit(f"Symlink not allowed: {p}")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix!=".pyc":yield p
def main():
    arg=argparse.ArgumentParser()
    arg.add_argument("--source",type=Path,default=Path(__file__).resolve().parents[1])
    arg.add_argument("--output",type=Path,required=True)
    arg.add_argument("--offline",action="store_true",help="Source contains offline/ from prepare-offline.sh")
    a=arg.parse_args(); root=a.source.resolve(); out=a.output.resolve()
    if out.exists():raise SystemExit("Output exists")
    if not (sys.version_info[:2]==(3,12) and sys.platform=="linux" and platform.machine()=="x86_64"):
        raise SystemExit("Build on Linux amd64 with Python 3.12")
    with tempfile.TemporaryDirectory() as td:
        t=Path(td);stage=t/"tree";stage.mkdir()
        for key in (*ALLOW,*(p.name for p in root.glob("CHKPZ-*-REPORT.md"))):
            src=root/key
            if src.is_dir():
                shutil.copytree(src,stage/key,symlinks=True,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
            elif src.is_file():shutil.copy2(src,stage/key,follow_symlinks=False)
        subprocess.run([sys.executable,str(stage/"scripts/check-file-limits.py"),str(stage)],check=True)
        if not (stage/"wheelhouse").is_dir():
            subprocess.run([sys.executable,"-m","pip","download","--only-binary=:all:","-r",str(stage/"requirements.lock"),"-d",str(stage/"wheelhouse")],check=True)
        subprocess.run([sys.executable,"-m","pip","install","--dry-run","--ignore-installed","--no-index","--find-links",str(stage/"wheelhouse"),"--only-binary=:all:","-r",str(stage/"requirements.lock")],check=True)
        if a.offline:
            old=root/"offline"
            subprocess.run(["sha256sum","-c","offline/SHA256SUMS"],cwd=root,check=True)
            (stage/"offline").mkdir()
            for key in ("images.tar","image-ids.txt","platform.txt"):
                shutil.copy2(old/key,stage/"offline"/key)
            if (stage/"offline/platform.txt").read_text().strip()!="linux/amd64":raise SystemExit("Wrong image architecture")
            manifest=stage/"offline/SHA256SUMS"
            manifest.write_text("".join(f"{digest(p)}  {p.relative_to(stage)}\n" for p in files(stage)))
        archive=t/"payload.tar.gz"
        with tarfile.open(archive,"w:gz",compresslevel=6) as tar:
            for p in files(stage):
                info=tar.gettarinfo(p,arcname=p.relative_to(stage))
                info.mode=0o755 if info.mode & 0o111 else 0o644
                with p.open("rb") as f:tar.addfile(info,f)
        mode="offline" if a.offline else "online"
        header=HEADER.replace("@MODE@",mode).replace("@SHA@",digest(archive)).replace("@LINE@",str(HEADER.count("\n")+1))
        out.parent.mkdir(parents=True,exist_ok=True)
        with out.open("xb") as f:
            f.write(header.encode()); 
            with archive.open("rb") as source:shutil.copyfileobj(source,f)
        out.chmod(0o755)
        print(f"{out}\nSHA256 {digest(out)}")
if __name__=="__main__": main()
