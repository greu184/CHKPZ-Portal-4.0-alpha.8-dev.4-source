"""Versioned encrypted vault writes. Material is never returned to the browser."""
import base64
import time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, insert, update, func
from app.auth.access import step_up
from app.auth.crypto_client import call
from app.auth.keyring import KeyLocked
from app.auth.security import uid, log
from app.storage.api import project
from app.storage.schema import secret_records, secret_versions, secret_pins


class Secret(BaseModel):
    model_config = ConfigDict(extra='forbid')
    material: str = Field(min_length=1, max_length=8192)
    expected_version: int = Field(ge=0)


def router(engine, require):
    r = APIRouter(prefix='/api/v1/projects/{p}')
    admin = Depends(require('storage.manage'))

    @r.put('/vault/{name}')
    def write(p: str, name: str, body: Secret, user=admin):
        import re
        step_up(user)
        if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]{0,63}', name):
            raise HTTPException(422, 'invalid_secret_name')
        try:
            with engine.begin() as c:
                project(c, p)
                record = c.execute(select(secret_records).where(secret_records.c.project_id == p,
                    secret_records.c.key == name).with_for_update()).mappings().first()
                if record:
                    sid = record['id']
                    version = c.scalar(select(func.max(secret_versions.c.version)).where(secret_versions.c.secret_id == sid)) or 0
                else:
                    sid, version = uid(), 0
                    c.execute(insert(secret_records).values(id=sid, project_id=p, key=name))
                if version != body.expected_version:
                    raise HTTPException(409, 'secret_version_conflict')
                vid = uid()
                sealed = call('seal', project=p, secret=sid, version=vid, key_version=1,
                    data=base64.b64encode(body.material.encode()).decode())
                c.execute(insert(secret_versions).values(id=vid, secret_id=sid, version=version+1,
                    ciphertext=sealed['ciphertext'], nonce=sealed['nonce'], key_version=1, created_at=int(time.time())))
                log(c, user['id'], 'secret.version.create', vid)
            return {'secret_version_id': vid, 'version': version+1}
        except KeyLocked:
            raise HTTPException(503, 'key_locked')

    @r.get('/vault')
    def list_versions(p: str, user=admin):
        with engine.connect() as c:
            project(c, p)
            return [dict(row) for row in c.execute(select(secret_records.c.key, secret_versions.c.id,
                secret_versions.c.version, secret_versions.c.key_version, secret_versions.c.revoked_at,
                secret_versions.c.created_at).select_from(secret_records.join(secret_versions)).where(
                secret_records.c.project_id == p).order_by(secret_records.c.key, secret_versions.c.version.desc()).limit(200)).mappings()]

    @r.post('/vault/versions/{vid}/revoke')
    def revoke(p: str, vid: str, user=admin):
        step_up(user)
        with engine.begin() as c:
            project(c, p)
            exists = c.scalar(select(secret_versions.c.id).select_from(secret_versions.join(secret_records)).where(
                secret_versions.c.id == vid, secret_records.c.project_id == p))
            if not exists:
                raise HTTPException(404, 'secret_not_found')
            c.execute(update(secret_versions).where(secret_versions.c.id == vid).values(revoked_at=int(time.time())))
            log(c, user['id'], 'secret.version.revoke', vid)
        return {'status': 'revoked', 'existing_installations_unchanged': True}

    return r


def require_pinned_versions(conn, project_id, ids):
    """Must run again immediately before effect, including rollback."""
    found = set(conn.scalars(select(secret_versions.c.id).select_from(secret_versions.join(secret_records)).where(
        secret_records.c.project_id == project_id, secret_versions.c.id.in_(ids), secret_versions.c.revoked_at.is_(None))))
    if found != set(ids):
        raise HTTPException(409, 'secret_version_revoked_or_invalid')
