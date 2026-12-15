"""Validate untrusted complete snapshots without extracting/executing paths."""
import hashlib
import io
import gzip
import struct
from contextlib import nullcontext
import re
import stat
import tarfile
import unicodedata
import zipfile
from pathlib import PurePosixPath
from app.domain.canonical import payload_hash

MIB=1024**2
MAX_UPLOAD=512*MIB
MAX_EXPANDED=1024*MIB
MAX_ENTRIES=10000
MAX_MANIFEST=65536
FORBIDDEN={".git",".github",".forgejo",".gitea",".env","node_modules","__pycache__",".venv","vendor","credentials","secrets"}
SECRET_SUFFIX={".pem",".key",".p12",".pfx",".kdbx",".sql",".sqlite",".sqlite3",".db",".dump",".bak"}
SECRET_BYTES=re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[A-Z0-9]{16}|(?i:password|passwd|api[_-]?key|access[_-]?token|client[_-]?secret)\s*[:=]\s*['\"][^'\"]{8,}",re.ASCII)


class ArchiveError(ValueError):
    pass


def safe_path(name):
    if not isinstance(name,str) or not name or len(name.encode("utf-8"))>1024 or "\\" in name or ":" in name or name.startswith("/") or any(ord(c)<32 for c in name):
        raise ArchiveError("unsafe_path")
    parts=name.rstrip("/").split("/")
    if len(parts)>16 or any(not p or p in (".","..") or p.endswith((" ",".")) or len(p.encode())>255 for p in parts):
        raise ArchiveError("unsafe_path")
    if any(unicodedata.normalize("NFC",p)!=p for p in parts):
        raise ArchiveError("ambiguous_path")
    lower=[p.casefold() for p in parts]
    if any(p in FORBIDDEN or p.startswith(".env.") or p.startswith("id_rsa") or p.startswith("id_ed25519") for p in lower):
        raise ArchiveError("forbidden_path")
    if PurePosixPath(lower[-1]).suffix in SECRET_SUFFIX:
        raise ArchiveError("forbidden_path")
    return "/".join(parts)


def read_entry(fp,size,path):
    h=hashlib.sha256()
    total=0
    manifest=bytearray()
    tail=b""
    while chunk:=fp.read(65536):
        total+=len(chunk)
        if total>size:
            raise ArchiveError("size_mismatch")
        h.update(chunk)
        # A bounded heuristic, not proof of absence of secrets.
        if SECRET_BYTES.search(tail+chunk):
            raise ArchiveError("suspected_secret")
        tail=chunk[-1024:]
        if path=="chkpz-project.yaml":
            if total>MAX_MANIFEST:
                raise ArchiveError("manifest_too_large")
            manifest+=chunk
    if total!=size:
        raise ArchiveError("size_mismatch")
    return h.hexdigest(),bytes(manifest)


def zip_guard(file):
    # Read only EOCD window before ZipFile can allocate a huge central directory.
    with file.open("rb") as f:
        f.seek(max(0,file.stat().st_size-65557))
        raw=f.read()
    pos=raw.rfind(b"PK\x05\x06")
    if pos<0 or len(raw)-pos<22:
        raise ArchiveError("invalid_archive")
    _,disk,cddisk,entries,total,cd_size,offset,comment=struct.unpack("<4s4H2LH",raw[pos:pos+22])
    if disk or cddisk or entries!=total or total>MAX_ENTRIES or cd_size>16*MIB or pos+22+comment!=len(raw):
        raise ArchiveError("zip_directory_limit")


class Limited:
    def __init__(self,fp,size):
        self.fp=fp
        self.left=size
    def read(self,n):
        data=self.fp.read(min(n,self.left))
        self.left-=len(data)
        return data


def scan(file,kind):
    files={}
    dirs=set()
    names={}
    explicit=set()
    manifest=None
    total=0
    count=0
    def add(name,size,directory,opener):
        nonlocal total,count,manifest
        count+=1
        if count>MAX_ENTRIES:
            raise ArchiveError("too_many_entries")
        name=safe_path(name)
        fold=name.casefold()
        if fold in explicit:
            raise ArchiveError("duplicate_path")
        explicit.add(fold)
        parts=name.split("/")
        for i in range(1,len(parts)+1):
            prefix="/".join(parts[:i])
            old=names.setdefault(prefix.casefold(),prefix)
            if old!=prefix:
                raise ArchiveError("ambiguous_path")
        ancestors={"/".join(parts[:i]) for i in range(1,len(parts))}
        if ancestors.intersection(files) or (name in dirs and not directory):
            raise ArchiveError("path_type_conflict")
        dirs.update(ancestors)
        if directory:
            if name in files:
                raise ArchiveError("path_type_conflict")
            dirs.add(name)
            return
        if size<0 or total+size>MAX_EXPANDED:
            raise ArchiveError("expanded_quota")
        total+=size
        with opener() as fp:
            digest,raw=read_entry(fp,size,name)
        files[name]={"sha256":digest,"size":size}
        if name=="chkpz-project.yaml":
            manifest=raw
    try:
        if kind=="zip":
            zip_guard(file)
            with zipfile.ZipFile(file) as z:
                for ent in z.infolist():
                    mode=(ent.external_attr>>16)&0xffff
                    typ=stat.S_IFMT(mode)
                    if typ not in (0,stat.S_IFREG,stat.S_IFDIR) or ent.flag_bits&1:
                        raise ArchiveError("link_or_special")
                    if ent.file_size>MAX_EXPANDED or (ent.file_size>16*MIB and ent.file_size>max(1,ent.compress_size)*200):
                        raise ArchiveError("compression_ratio")
                    add(ent.filename,ent.file_size,ent.is_dir(),lambda ent=ent:z.open(ent))
        elif kind=="tar.gz":
            with gzip.open(file,"rb") as t:
                while True:
                    block=t.read(512)
                    if block==b"\x00"*512:
                        if t.read(512)!=b"\x00"*512:
                            raise ArchiveError("invalid_tar_end")
                        trailing=t.read(10241)
                        if len(trailing)>10240 or any(trailing):
                            raise ArchiveError("invalid_tar_end")
                        break
                    if len(block)!=512:
                        raise ArchiveError("invalid_archive")
                    ent=tarfile.TarInfo.frombuf(block,"utf-8","strict")
                    if ent.type not in (tarfile.REGTYPE,tarfile.AREGTYPE,tarfile.DIRTYPE) or (ent.isdir() and ent.size):
                        raise ArchiveError("link_or_special")
                    limited=Limited(t,ent.size)
                    add(ent.name,ent.size,ent.isdir(),lambda:nullcontext(limited))
                    if limited.left:
                        raise ArchiveError("size_mismatch")
                    padding=(-ent.size)%512
                    if len(t.read(padding))!=padding:
                        raise ArchiveError("invalid_archive")
        else:
            raise ArchiveError("unsupported_archive")
    except (OSError,EOFError,zipfile.BadZipFile,tarfile.TarError,RuntimeError,UnicodeError) as exc:
        raise ArchiveError("invalid_archive") from None
    if not files:
        raise ArchiveError("empty_archive")
    if not manifest:
        manifest=b'version: 1\ntemplate: custom\nbase_digest: sha256:'+b'0'*64+b'\n'
    if total>16*MIB and total>max(1,file.stat().st_size)*200:
        raise ArchiveError("compression_ratio")
    return {"files":files,"expanded_bytes":total,"manifest":manifest}


def diff(previous,current):
    a,b=previous,current
    return {"added":sorted(b.keys()-a.keys()),"deleted":sorted(a.keys()-b.keys()),
            "changed":sorted(k for k in a.keys()&b.keys() if a[k]!=b[k])}


def context_digest(files,blobs,profile_rev,base_digest):
    return payload_hash({"files":[[p,files[p]["sha256"]] for p in sorted(files)],
                         "blobs_manifest_digest":payload_hash([[p,blobs[p]["sha256"]] for p in sorted(blobs)]),"profile_rev":profile_rev,"base_digest":base_digest})
