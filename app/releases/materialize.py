"""Safe materialization of already validated snapshot into a fresh private tree.

No extraction API from web; used by future isolated Git/CI operator.
"""
import hashlib
import os
import tarfile
import zipfile
from pathlib import Path
from app.releases.archive import scan, safe_path, ArchiveError, MIB


def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        while data:=f.read(MIB):
            h.update(data)
    return h.hexdigest()


def materialize(archive,kind,destination,expected_archive_hash):
    archive=Path(archive)
    destination=Path(destination)
    if sha_file(archive)!=expected_archive_hash:
        raise ArchiveError("archive_checksum_conflict")
    verified=scan(archive,kind)["files"]
    destination.mkdir(mode=0o700,parents=False,exist_ok=False)
    seen=set()
    def copy(name,fp):
        name=safe_path(name)
        if name not in verified or name in seen:
            raise ArchiveError("archive_changed")
        seen.add(name)
        dest=destination/name
        dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        h=hashlib.sha256()
        size=0
        with dest.open("xb") as out:
            while data:=fp.read(MIB):
                size+=len(data)
                if size>verified[name]["size"]:
                    raise ArchiveError("archive_changed")
                h.update(data)
                out.write(data)
        if size!=verified[name]["size"] or h.hexdigest()!=verified[name]["sha256"]:
            raise ArchiveError("archive_changed")
    if kind=="zip":
        with zipfile.ZipFile(archive) as z:
            for ent in z.infolist():
                if not ent.is_dir():
                    with z.open(ent) as fp:
                        copy(ent.filename,fp)
    else:
        with tarfile.open(archive,"r|gz") as t:
            for ent in t:
                if ent.isfile():
                    with t.extractfile(ent) as fp:
                        copy(ent.name,fp)
    if seen!=set(verified) or sha_file(archive)!=expected_archive_hash:
        raise ArchiveError("archive_changed")
    return verified
