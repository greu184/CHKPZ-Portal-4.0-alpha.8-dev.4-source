"""Authenticated, bounded quarantine and immutable release plans.

No commit/build worker is enabled until the actual Forgejo/Runner/registry and
admission controls are verified. A plan never claims to be a release image.
"""
import asyncio
import hashlib
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Header
from pydantic import Field
from sqlalchemy import select, insert
from sqlalchemy.exc import IntegrityError
from app.auth.security import uid, log
from app.storage.api import project, fail, head, manifest
from app.storage.schema import paths
from app.storage.settings import Strict
from app.releases.archive import MAX_UPLOAD, MIB, ArchiveError, scan, diff, context_digest
from app.releases.materialize import sha_file
from app.releases.manifest import load_manifest, preview, SourceManifest
from app.releases.schema import imports, releases, reservations

QUOTA=2*1024**3
RESERVE=256*MIB
upload_lock=threading.Lock()


class Plan(Strict):
    import_id:str
    version:str=Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
    checksum:str=Field(pattern=r"^[a-f0-9]{64}$")
    notes:str=Field(default="",max_length=4000)
    confirm_diff:Literal[True]


def root():
    p=Path(os.getenv("CHKPZ_IMPORT_ROOT","data/imports"))
    p.mkdir(mode=0o700,parents=True,exist_ok=True)
    if p.is_symlink() or not p.is_dir():
        fail(503,"quarantine_unavailable")
    return p


def used(p):
    return sum(f.stat().st_size for f in p.iterdir() if f.is_file() and not f.is_symlink())


def check_space(p,size):
    if used(p)+size>QUOTA:
        fail(429,"quarantine_quota")
    if shutil.disk_usage(p).free < (size*12+9)//10+RESERVE or os.statvfs(p).f_favail<1024:
        fail(503,"insufficient_space")


def get_import(c,p,i):
    row=c.execute(select(imports).where(imports.c.project_id==p,imports.c.id==i)).mappings().first()
    if not row:
        fail(404,"import_not_found")
    return dict(row)


def public(row):
    return {k:v for k,v in row.items() if k not in ("files_json","blobs_json")}


def router(engine,require):
    r=APIRouter(prefix="/api/v1")
    reader=Depends(require("release.read"))
    admin=Depends(require("release.manage"))

    @r.get("/release-infrastructure")
    def infrastructure(user=reader):
        return {"forgejo":"not_configured","registry":"not_configured","runner":"not_verified",
                "build_allowed":False,"reason":"forgejo_runner_registry_and_admission_gate_required",
                "max_upload_bytes":MAX_UPLOAD,"quarantine_quota":QUOTA}

    @r.get("/projects/{p}/imports")
    def list_imports(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            return [public(dict(x)) for x in c.execute(select(imports).where(imports.c.project_id==p).order_by(imports.c.created_at.desc(),imports.c.id.desc()).limit(100)).mappings()]

    @r.post("/projects/{p}/imports",status_code=201)
    async def upload(p:str,kind:Literal["zip","tar.gz"],request:Request,user=admin):
        with engine.connect() as c:
            project(c,p)
        if request.headers.get("content-encoding","identity")!="identity":
            fail(400,"unsupported_encoding")
        try:
            declared=int(request.headers.get("content-length","0"))
        except ValueError:
            fail(400,"invalid_length")
        if not 0<declared<=MAX_UPLOAD:
            fail(413,"upload_length_required_or_too_large")
        if not upload_lock.acquire(blocking=False):
            fail(429,"upload_busy")
        part=None
        final=None
        recorded=False
        try:
            directory=root()
            check_space(directory,declared)
            i=uid()
            part=directory/(i+".partial")
            final=directory/(i+".archive")
            h=hashlib.sha256()
            size=0
            with part.open("xb") as fp:
                async with asyncio.timeout(300):
                    async for chunk in request.stream():
                        size+=len(chunk)
                        if size>declared or size>MAX_UPLOAD:
                            fail(413,"upload_too_large")
                        h.update(chunk)
                        fp.write(chunk)
                fp.flush()
                os.fsync(fp.fileno())
            if size!=declared:
                fail(400,"upload_length_mismatch")
            result=await asyncio.to_thread(scan,part,kind)
            typed=load_manifest(result["manifest"])
            files=result["files"]
            blobs={k:v for k,v in files.items() if k.lower().endswith(".epf")}
            ctx=context_digest(files,blobs,typed.profile_rev,typed.base_digest)
            with engine.begin() as c:
                project(c,p)
                # Imported manifest is a proposal; it does not mutate stage 4.
                prev=c.scalar(select(imports.c.id).where(imports.c.project_id==p,imports.c.file_sha256==h.hexdigest()).limit(1))
                if prev:
                    return {"id":prev,"duplicate":True}
                os.replace(part,final)
                fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                c.execute(insert(imports).values(id=i,project_id=p,file_sha256=h.hexdigest(),file_size=size,kind=kind,state="validated",
                    manifest_json=typed.model_dump(),files_json=files,blobs_json=blobs,context_digest=ctx,uploaded_by=user["id"],created_at=int(time.time())))
                log(c,user["id"],"release.import.validated",i)
            recorded=True
            return {"id":i,"file_sha256":h.hexdigest(),"file_size":size,"context_digest":ctx,"state":"validated"}
        except ArchiveError as e:
            fail(422,str(e))
        except (ValueError,TimeoutError):
            fail(422,"invalid_or_timed_out_archive")
        except OSError:
            fail(503,"quarantine_unavailable")
        finally:
            if part:
                part.unlink(missing_ok=True)
            # If DB commit outcome is uncertain retain the immutable archive for
            # reconciliation rather than remove an acknowledged source.
            upload_lock.release()

    @r.get("/projects/{p}/imports/{i}")
    def inspect(p:str,i:str,base:str|None=None,user=reader):
        with engine.connect() as c:
            project(c,p)
            row=get_import(c,p,i)
            previous=get_import(c,p,base)["files_json"] if base else {}
            m=SourceManifest.model_validate(row["manifest_json"])
            h=head(c,p)
            current=manifest(c,p,h["schema_rev"])
            keys=set(c.scalars(select(paths.c.mount_key).where(paths.c.project_id==p)))
            conflicts=[]
            for port in m.ports:
                if port.host and c.scalar(select(reservations.c.project_id).where(reservations.c.port==port.host,reservations.c.protocol==port.protocol,reservations.c.project_id!=p)):
                    conflicts.append(port.host)
            env_port=int(os.getenv("CHKPZ_PORT","8501"))
            conflicts.extend(x.host for x in m.ports if x.host==env_port and x.protocol=="tcp")
            return {**public(row),"file_count":len(row["files_json"]),"blob_count":len(row["blobs_json"]),
                    "diff":diff(previous,row["files_json"]),"preview":preview(m),"settings_match":current.model_dump()==m.settings.model_dump(),
                    "missing_path_plans":sorted(set(m.volumes)-keys),"port_conflicts":sorted(set(conflicts)),
                    "host_ports_checked":False,"build_allowed":False}

    @r.post("/projects/{p}/releases",status_code=201)
    def plan(p:str,body:Plan,user=admin):
        try:
            with engine.begin() as c:
                project(c,p)
                row=get_import(c,p,body.import_id)
                if row["file_sha256"]!=body.checksum:
                    fail(409,"checksum_conflict")
                archive=root()/(row["id"]+".archive")
                try:
                    if not archive.is_file() or archive.is_symlink() or sha_file(archive)!=body.checksum:
                        fail(409,"archive_checksum_conflict")
                except OSError:
                    fail(503,"quarantine_unavailable")
                past=c.execute(select(releases).where(releases.c.project_id==p,releases.c.version==body.version)).mappings().first()
                if past:
                    if past["context_digest"]!=row["context_digest"]:
                        fail(409,"version_conflict")
                    return dict(past)
                m=SourceManifest.model_validate(row["manifest_json"])
                h=head(c,p)
                if manifest(c,p,h["schema_rev"]).model_dump()!=m.settings.model_dump():
                    fail(409,"settings_schema_mismatch")
                keys=set(c.scalars(select(paths.c.mount_key).where(paths.c.project_id==p)))
                if set(m.volumes)-keys:
                    fail(409,"path_plan_required")
                for port in m.ports:
                    if port.host:
                        if port.host==int(os.getenv("CHKPZ_PORT","8501")) and port.protocol=="tcp":
                            fail(409,"portal_port_reserved")
                        owner=c.scalar(select(reservations.c.project_id).where(reservations.c.port==port.host,reservations.c.protocol==port.protocol))
                        if owner and owner!=p:
                            fail(409,"port_reserved")
                        if not owner:
                            c.execute(insert(reservations).values(port=port.host,protocol=port.protocol,project_id=p))
                i=uid()
                data=dict(id=i,project_id=p,import_id=row["id"],version=body.version,context_digest=row["context_digest"],state="blocked",
                          reason="forgejo_runner_registry_and_admission_gate_required",notes=body.notes,created_by=user["id"],created_at=int(time.time()))
                c.execute(insert(releases).values(**data))
                log(c,user["id"],"release.plan.blocked",i)
            return data
        except IntegrityError:
            fail(409,"version_or_port_conflict")

    @r.get("/projects/{p}/releases")
    def list_releases(p:str,user=reader):
        with engine.connect() as c:
            project(c,p)
            return [dict(x) for x in c.execute(select(releases).where(releases.c.project_id==p).order_by(releases.c.created_at.desc()).limit(100)).mappings()]

    @r.post("/projects/{p}/releases/{i}/build")
    def build(p:str,i:str,user=admin):
        with engine.begin() as c:
            project(c,p)
            if not c.scalar(select(releases.c.id).where(releases.c.id==i,releases.c.project_id==p)):
                fail(404,"release_not_found")
            log(c,user["id"],"release.build.denied",i,"denied")
        fail(503,"forgejo_runner_registry_and_admission_gate_required")
    return r
