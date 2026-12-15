"""Server-side project scopes shared by all project routers."""
import time
from fastapi import HTTPException
from sqlalchemy import select
from app.db.schema import user_grants, role_permissions, permissions


def allowed(conn, user, permission, project=None):
    if permission in user['permissions']:
        return True
    if project is None:
        return False
    query = select(user_grants.c.id).select_from(user_grants.join(role_permissions,
        user_grants.c.role_id == role_permissions.c.role_id).join(permissions,
        permissions.c.id == role_permissions.c.permission_id)).where(
        user_grants.c.user_id == user['id'], permissions.c.code == permission,
        user_grants.c.scope_type == 'project', user_grants.c.scope_id == project)
    return conn.scalar(query) is not None


def enforce(conn, user, permission, project=None):
    if not allowed(conn, user, permission, project):
        raise HTTPException(403, 'permission_denied')


def step_up(user, age=300):
    at = user.get('mfa_at')
    if at is None or not 0 <= int(time.time()) - at <= age:
        raise HTTPException(403, 'recent_mfa_required')
