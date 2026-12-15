"""File operations on pre-opened, approved project roots.

Not wired to the privileged agent: per-project UID isolation and socket activation
must be validated before mounting a real root. Never accepts arbitrary host roots.
"""
import hashlib
import json
import os
import stat
import uuid
from contextlib import contextmanager

MAX_FILE=16*1024*1024


def components(path):
    if not isinstance(path,str) or len(path)>1024 or "\\" in path or "\x00" in path:
        raise ValueError("invalid path")
    parts=path.split("/") if path else []
    if len(parts)>16 or any(not p or p in (".","..") or len(p.encode())>255 for p in parts):
        raise ValueError("invalid path")
    return parts


class Root:
    def __init__(self,fd,ownership):
        self.fd=fd
        self.device=os.fstat(fd).st_dev
        self.ownership=ownership
    @contextmanager
    def directory(self,parts):
        fd=os.dup(self.fd)
        try:
            for p in parts:
                nxt=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                os.close(fd)
                fd=nxt
                if os.fstat(fd).st_dev!=self.device:
                    raise ValueError("device escape")
            yield fd
        finally:
            os.close(fd)
    def read(self,path):
        parts=components(path)
        if not parts:
            raise ValueError("not a file")
        with self.directory(parts[:-1]) as d:
            fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d)
            try:
                st=os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_dev!=self.device or st.st_size>MAX_FILE:
                    raise ValueError("unsafe file")
                with os.fdopen(os.dup(fd),"rb") as f:
                    data=f.read(MAX_FILE+1)
                    if len(data)>MAX_FILE:
                        raise ValueError("file too large")
                    return data
            finally:
                os.close(fd)
    def list(self,path=""):
        with self.directory(components(path)) as d:
            result=[]
            with os.scandir(d) as items:
                for ent in items:
                    if len(result)>=200:
                        break
                    st=ent.stat(follow_symlinks=False)
                    if st.st_dev!=self.device or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode) and st.st_nlink==1):
                        continue
                    result.append({"name":ent.name,"directory":stat.S_ISDIR(st.st_mode),"size":st.st_size})
            return sorted(result,key=lambda x:(not x["directory"],x["name"]))
    def replace_json(self,path,raw,expected_hash,quota_remaining):
        if self.ownership!="mutable-data":
            raise PermissionError("immutable root")
        if not path.endswith(".json") or len(raw)>min(MAX_FILE,quota_remaining):
            raise ValueError("invalid write")
        def pairs(items):
            result={}
            for k,v in items:
                if k in result:
                    raise ValueError("duplicate json key")
                result[k]=v
            return result
        json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid JSON")))
        current=self.read(path)
        if hashlib.sha256(current).hexdigest()!=expected_hash:
            raise ValueError("revision conflict")
        parts=components(path)
        with self.directory(parts[:-1]) as d:
            temp=".chkpz-"+uuid.uuid4().hex
            try:
                fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=d)
                with os.fdopen(fd,"wb") as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                # The production worker must serialize writes to this root and
                # reject foreign writers before exposing this operation.
                if hashlib.sha256(self.read(path)).hexdigest()!=expected_hash:
                    raise ValueError("revision conflict")
                os.replace(temp,parts[-1],src_dir_fd=d,dst_dir_fd=d)
                os.fsync(d)
            finally:
                try:
                    os.unlink(temp,dir_fd=d)
                except FileNotFoundError:
                    pass
