"""MFA, scoped roles and account maintenance; every mutation is CSRF-protected."""
import secrets
import time
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, insert, update, delete, func
from app.auth import mfa
from app.auth.access import step_up
from app.auth.keyring import KeyLocked
from app.auth.security import PH, verify, uid, log, digest
from app.auth.schema import profiles, confirmations
from app.db.schema import users, sessions, roles, permissions, role_permissions, user_grants, projects


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Proof(Strict):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(default='', max_length=64)


class Role(Strict):
    code: str = Field(pattern=r'^[a-z][a-z0-9_.-]{2,31}$')
    name: str = Field(min_length=1, max_length=100)
    permissions: list[str] = Field(max_length=100)
    revision: int = Field(ge=0)


class Grant(Strict):
    role_id: str
    project_id: str | None = None


class Profile(Strict):
    surname: str = Field(default='', max_length=80)
    first_name: str = Field(default='', max_length=80)
    patronymic: str = Field(default='', max_length=80)
    email: str | None = Field(default=None, max_length=254)


class Password(Strict):
    password: str = Field(min_length=12, max_length=256)


class Confirmation(Strict):
    action: str = Field(pattern=r'^(start|restart|stop|deploy|rollback|apply_config)$')
    project_id: str
    payload_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


def router(engine, principal, require):
    r = APIRouter(prefix='/api/v1')
    auth = Depends(principal)
    admin = Depends(require('security.manage'))

    def password_ok(conn, user, password):
        hashed = conn.scalar(select(users.c.password_hash).where(users.c.id == user['id']))
        from app.main import rate
        if not rate(conn, 'stepup:' + user['id'], 5):
            raise HTTPException(429, 'rate_limited')
        return verify(hashed, password)

    @r.get('/auth/mfa')
    def status(user=auth):
        with engine.connect() as c:
            enabled = c.scalar(select(users.c.mfa_required).where(users.c.id == user['id']))
        return {'enabled': bool(enabled), 'recent': user.get('mfa_at')}

    @r.post('/auth/mfa/enroll')
    def enroll(body: Proof, user=auth):
        # Commit rate-limit attempts even on failure.
        with engine.begin() as c:
            ok = password_ok(c, user, body.password)
        if not ok:
            raise HTTPException(401, 'invalid_credentials')
        try:
            with engine.begin() as c:
                secret = mfa.enroll(c, user['id'])
                log(c, user['id'], 'mfa.enroll')
        except KeyLocked:
            raise HTTPException(503, 'key_locked')
        except ValueError:
            raise HTTPException(409, 'mfa_already_enrolled')
        return {'secret': secret, 'uri': 'otpauth://totp/' + quote('CHKPZ:' + user['login']) +
                '?secret=' + secret + '&issuer=CHKPZ&algorithm=SHA1&digits=6&period=30'}

    @r.post('/auth/mfa/confirm')
    def confirm(body: Proof, user=auth):
        with engine.begin() as c:
            ok = password_ok(c, user, body.password)
        if not ok:
            raise HTTPException(401, 'invalid_credentials')
        try:
            with engine.begin() as c:
                row = c.execute(select(mfa.mfa).where(mfa.mfa.c.user_id == user['id']).with_for_update()).mappings().first()
                if not row or row['confirmed_at'] is not None:
                    raise HTTPException(409, 'mfa_enrollment_required')
                if not mfa.consume(c, user['id'], body.code, confirming=True):
                    raise HTTPException(401, 'mfa_invalid')
                codes = mfa.recovery_codes(c, user['id'])
                now = int(time.time())
                c.execute(update(users).where(users.c.id == user['id']).values(mfa_required=True))
                c.execute(update(sessions).where(sessions.c.user_id == user['id'],
                    sessions.c.token_hash != user['session']).values(revoked_at=now))
                c.execute(update(sessions).where(sessions.c.token_hash == user['session']).values(mfa_at=now))
                log(c, user['id'], 'mfa.confirm')
        except KeyLocked:
            raise HTTPException(503, 'key_locked')
        return {'recovery_codes': codes}

    @r.post('/auth/step-up')
    def reauth(body: Proof, user=auth):
        with engine.begin() as c:
            ok = password_ok(c, user, body.password)
        if not ok:
            raise HTTPException(401, 'invalid_credentials')
        try:
            with engine.begin() as c:
                if not mfa.consume(c, user['id'], body.code):
                    raise HTTPException(401, 'mfa_invalid')
                now = int(time.time())
                c.execute(update(sessions).where(sessions.c.token_hash == user['session']).values(mfa_at=now))
                log(c, user['id'], 'mfa.step_up')
        except KeyLocked:
            raise HTTPException(503, 'key_locked')
        return {'mfa_at': now}

    @r.get('/admin/permissions')
    def permission_list(user=admin):
        with engine.connect() as c:
            return [dict(x) for x in c.execute(select(permissions).order_by(permissions.c.code)).mappings()]

    @r.put('/admin/roles/{role_id}')
    def save_role(role_id: str, body: Role, user=admin):
        step_up(user)
        with engine.begin() as c:
            existing = c.execute(select(roles).where(roles.c.id == role_id).with_for_update()).mappings().first()
            if existing and existing['system']:
                raise HTTPException(409, 'system_role_protected')
            if (existing['revision'] if existing else 0) != body.revision:
                raise HTTPException(409, 'revision_conflict')
            ids = c.scalars(select(permissions.c.id).where(permissions.c.code.in_(set(body.permissions)))).all()
            if len(ids) != len(set(body.permissions)):
                raise HTTPException(422, 'unknown_permission')
            if existing:
                c.execute(update(roles).where(roles.c.id == role_id).values(code=body.code, name=body.name, revision=body.revision+1))
                c.execute(delete(role_permissions).where(role_permissions.c.role_id == role_id))
                affected = select(user_grants.c.user_id).where(user_grants.c.role_id == role_id)
                c.execute(update(sessions).where(sessions.c.user_id.in_(affected)).values(revoked_at=int(time.time())))
            else:
                # Caller-provided identifiers are UUIDs, never names or SQL identifiers.
                import uuid
                try:
                    uuid.UUID(role_id)
                except ValueError:
                    raise HTTPException(422, 'invalid_id')
                c.execute(insert(roles).values(id=role_id, code=body.code, name=body.name, system=False, revision=1))
            if ids:
                c.execute(insert(role_permissions), [dict(role_id=role_id, permission_id=x) for x in ids])
            log(c, user['id'], 'role.save', role_id)
        return {'id': role_id, 'revision': body.revision + 1}

    @r.get('/admin/users/{user_id}/grants')
    def grants(user_id: str, user=admin):
        with engine.connect() as c:
            return [dict(x) for x in c.execute(select(user_grants).where(user_grants.c.user_id == user_id)).mappings()]

    @r.post('/admin/users/{user_id}/grants')
    def add_grant(user_id: str, body: Grant, user=admin):
        step_up(user)
        with engine.begin() as c:
            role = c.execute(select(roles).where(roles.c.id == body.role_id)).mappings().first()
            if not role or not c.scalar(select(users.c.id).where(users.c.id == user_id)):
                raise HTTPException(404, 'not_found')
            if body.project_id and not c.scalar(select(projects.c.id).where(projects.c.id == body.project_id)):
                raise HTTPException(404, 'project_not_found')
            if body.project_id and role['code'] == 'admin':
                raise HTTPException(422, 'admin_requires_global_scope')
            ident = uid()
            c.execute(insert(user_grants).values(id=ident, user_id=user_id, role_id=body.role_id,
                scope_type='project' if body.project_id else 'global', scope_id=body.project_id or '*'))
            log(c, user['id'], 'grant.create', ident)
        return {'id': ident}

    @r.delete('/admin/users/{user_id}/grants/{grant_id}')
    def remove_grant(user_id: str, grant_id: str, user=admin):
        step_up(user)
        with engine.begin() as c:
            c.execute(select(roles.c.id).where(roles.c.code == 'admin').with_for_update()).first()
            row = c.execute(select(user_grants, roles.c.code).join(roles).where(
                user_grants.c.id == grant_id, user_grants.c.user_id == user_id)).mappings().first()
            if not row:
                raise HTTPException(404, 'grant_not_found')
            if row['code'] == 'admin' and row['scope_type'] == 'global':
                count = c.scalar(select(func.count(func.distinct(users.c.id))).select_from(
                    users.join(user_grants).join(roles)).where(users.c.status == 'active',
                    roles.c.code == 'admin', user_grants.c.scope_type == 'global'))
                if count <= 1:
                    raise HTTPException(409, 'last_admin')
            c.execute(delete(user_grants).where(user_grants.c.id == grant_id))
            c.execute(update(sessions).where(sessions.c.user_id == user_id).values(revoked_at=int(time.time())))
            log(c, user['id'], 'grant.delete', grant_id)
        return {'status': 'removed'}

    @r.put('/admin/users/{user_id}/profile')
    def profile(user_id: str, body: Profile, user=admin):
        step_up(user)
        with engine.begin() as c:
            if not c.scalar(select(users.c.id).where(users.c.id == user_id)):
                raise HTTPException(404, 'user_not_found')
            c.execute(delete(profiles).where(profiles.c.user_id == user_id))
            c.execute(insert(profiles).values(user_id=user_id, **body.model_dump(exclude={'email'})))
            name = ' '.join(x for x in (body.surname, body.first_name, body.patronymic) if x).strip()
            c.execute(update(users).where(users.c.id == user_id).values(email=body.email,
                **({'display_name': name[:160]} if name else {})))
            log(c, user['id'], 'user.profile', user_id)
        return {'status': 'saved'}

    @r.post('/admin/users/{user_id}/password')
    def change_password(user_id: str, body: Password, user=admin):
        step_up(user)
        with engine.begin() as c:
            result = c.execute(update(users).where(users.c.id == user_id).values(password_hash=PH.hash(body.password)))
            if not result.rowcount:
                raise HTTPException(404, 'user_not_found')
            c.execute(update(sessions).where(sessions.c.user_id == user_id).values(revoked_at=int(time.time())))
            log(c, user['id'], 'user.password', user_id)
        return {'status': 'changed', 'sessions_revoked': True}

    @r.post('/admin/users/{user_id}/unblock')
    def unblock(user_id: str, user=admin):
        step_up(user)
        with engine.begin() as c:
            changed = c.execute(update(users).where(users.c.id == user_id, users.c.status == 'blocked').values(status='active'))
            if not changed.rowcount:
                raise HTTPException(409, 'user_not_blocked')
            log(c, user['id'], 'user.unblock', user_id)
        return {'status': 'active'}

    @r.post('/mobile/confirmations')
    def confirm_action(body: Confirmation, user=auth):
        from app.auth.access import enforce
        step_up(user)
        with engine.begin() as c:
            enforce(c, user, 'project.manage', body.project_id)
            token = secrets.token_urlsafe(32)
            c.execute(insert(confirmations).values(token_hash=digest(token), user_id=user['id'],
                session_hash=user['session'], action=body.action, project_id=body.project_id,
                payload_hash=body.payload_hash, expires_at=int(time.time()) + 60))
        return {'token': token, 'expires_in': 60}

    return r


def consume_confirmation(conn, user, token, project, action, payload_hash):
    now = int(time.time())
    result = conn.execute(update(confirmations).where(confirmations.c.token_hash == digest(token),
        confirmations.c.user_id == user['id'], confirmations.c.session_hash == user['session'],
        confirmations.c.project_id == project, confirmations.c.action == action,
        confirmations.c.payload_hash == payload_hash, confirmations.c.expires_at > now,
        confirmations.c.used_at.is_(None)).values(used_at=now))
    if result.rowcount != 1:
        raise HTTPException(409, 'confirmation_expired_or_used')
