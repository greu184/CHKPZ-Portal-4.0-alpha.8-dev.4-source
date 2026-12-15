"""RFC 6238 TOTP with a transactional anti-replay counter and one-use recovery."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from sqlalchemy import select, insert, update, delete
from app.auth.schema import mfa, recovery
from app.auth.security import digest
from app.auth.crypto_client import call as crypto
from app.storage.vault import encrypt, decrypt


def totp(secret, counter):
    key = base64.b32decode(secret, casefold=False)
    value = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = value[-1] & 15
    return f'{(struct.unpack(">I", value[offset:offset+4])[0] & 0x7fffffff) % 1000000:06d}'


def enroll(conn, user):
    row = conn.execute(select(mfa).where(mfa.c.user_id == user).with_for_update()).mappings().first()
    if row and row['confirmed_at'] is not None:
        raise ValueError('mfa_already_enrolled')
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    sealed = crypto('seal', project=user, secret='totp', version=user, key_version=1,
                    data=base64.b64encode(secret.encode()).decode())
    nonce, cipher = sealed['nonce'], sealed['ciphertext']
    values = dict(nonce=nonce, ciphertext=cipher, key_version=1, confirmed_at=None,
                  last_counter=-1, revision=(row['revision'] + 1 if row else 1))
    if row:
        conn.execute(update(mfa).where(mfa.c.user_id == user).values(**values))
    else:
        conn.execute(insert(mfa).values(user_id=user, **values))
    return secret


def consume(conn, user, code, confirming=False, now=None):
    now = int(time.time()) if now is None else now
    row = conn.execute(select(mfa).where(mfa.c.user_id == user).with_for_update()).mappings().first()
    if not row or (not confirming and row['confirmed_at'] is None):
        return False
    if not confirming and len(code) > 6:
        result = conn.execute(update(recovery).where(recovery.c.user_id == user,
            recovery.c.code_hash == digest(user + ':' + code), recovery.c.used_at.is_(None)).values(used_at=now))
        return result.rowcount == 1
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return False
    for counter in (now // 30 - 1, now // 30, now // 30 + 1):
        if counter > row['last_counter'] and crypto('totp', project=user, secret='totp', version=user,
                key_version=row['key_version'], data=dict(nonce=row['nonce'], ciphertext=row['ciphertext'],
                counter=counter, code=code))['valid']:
            changed = conn.execute(update(mfa).where(mfa.c.user_id == user,
                mfa.c.revision == row['revision'], mfa.c.last_counter < counter).values(
                last_counter=counter, revision=row['revision'] + 1,
                confirmed_at=row['confirmed_at'] or now))
            return changed.rowcount == 1
    return False


def recovery_codes(conn, user):
    conn.execute(delete(recovery).where(recovery.c.user_id == user))
    codes = [secrets.token_hex(12) for _ in range(10)]
    conn.execute(insert(recovery), [dict(user_id=user, code_hash=digest(user + ':' + code)) for code in codes])
    return codes
