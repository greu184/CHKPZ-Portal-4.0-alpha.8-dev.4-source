import hashlib, secrets, time, uuid
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from sqlalchemy import select, insert
from app.db.schema import roles, permissions, role_permissions, user_grants, audit
PH = PasswordHasher(time_cost=3,memory_cost=32768,parallelism=2)
PERMISSIONS = {
    "admin": {"project.read","project.manage","security.manage","audit.read","storage.read","storage.manage","release.read","release.manage"},
    "operator": {"project.read","storage.read","release.read"},
    "reader": {"project.read","storage.read","release.read"},
}
def uid():
    # UUIDv7 layout with secure random bits, RFC 9562.
    value=(int(time.time()*1000)<<80)|(7<<76)|(secrets.randbits(12)<<64)|(2<<62)|secrets.randbits(62)
    return str(uuid.UUID(int=value))
def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def verify(hashed,password):
    try: return PH.verify(hashed,password)
    except (VerificationError,InvalidHashError): return False
def seed_roles(conn):
    ids={}
    for code in sorted(set.union(*PERMISSIONS.values())):
        pid=conn.scalar(select(permissions.c.id).where(permissions.c.code==code))
        if not pid:
            pid=uid(); conn.execute(insert(permissions).values(id=pid,code=code,description=code))
        ids[code]=pid
    for code, rights in PERMISSIONS.items():
        rid=conn.scalar(select(roles.c.id).where(roles.c.code==code))
        if not rid:
            rid=uid(); conn.execute(insert(roles).values(id=rid,code=code,name=code,system=True,revision=1))
        for right in rights:
            if not conn.scalar(select(role_permissions.c.role_id).where(role_permissions.c.role_id==rid,role_permissions.c.permission_id==ids[right])):
                conn.execute(insert(role_permissions).values(role_id=rid,permission_id=ids[right]))
def grant(conn,user_id,role):
    rid=conn.scalar(select(roles.c.id).where(roles.c.code==role))
    conn.execute(insert(user_grants).values(id=uid(),user_id=user_id,role_id=rid,scope_type="global",scope_id="*"))
def log(conn, actor, action, target=None, result="ok", request_id=None):
    conn.execute(insert(audit).values(id=uid(),actor_type="user" if actor else "system",actor_id=actor,action=action,target=target,request_id=request_id or uid(),result=result,safe_detail_json={},occurred_at=int(time.time())))
