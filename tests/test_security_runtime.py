import os
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from sqlalchemy import create_engine, insert, select, update
from app.db.schema import metadata, users, sessions, user_grants, roles
from app.auth.schema import TABLES, mfa, recovery
from app.auth.security import PH, seed_roles, uid, grant, digest
from app.auth.mfa import enroll, consume, totp, recovery_codes
from app.auth.access import allowed, step_up
from app.auth.api import consume_confirmation
from app.auth.schema import confirmations
from fastapi import HTTPException


class SecurityRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = create_engine('sqlite:///' + str(Path(self.tmp.name)/'db'))
        metadata.create_all(self.engine)
        self.user = uid()
        def crypto(op, **body):
            from app.storage.vault import encrypt, decrypt
            import base64
            if op == 'seal':
                nonce, cipher = encrypt(b'k'*32, body['project'], body['secret'], body['version'], body['key_version'], base64.b64decode(body['data']))
                return dict(nonce=nonce, ciphertext=cipher)
            data = body['data']
            raw = decrypt(b'k'*32, body['project'], body['secret'], body['version'], body['key_version'], data['nonce'], data['ciphertext'])
            return dict(valid=totp(raw.decode(), data['counter']) == data['code'])
        self.key = patch('app.auth.mfa.crypto', side_effect=crypto)
        self.key.start()
        with self.engine.begin() as c:
            seed_roles(c)
            c.execute(insert(users).values(id=self.user, login='test', display_name='Test', password_hash='unused',
                status='active', mfa_required=False, auth_provider='local'))

    def tearDown(self):
        self.key.stop()
        self.engine.dispose()
        self.tmp.cleanup()

    def test_rfc_totp_and_transactional_anti_replay_recovery(self):
        # RFC 6238 SHA1 vector truncated to the configured six digits.
        self.assertEqual(totp('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 1), '287082')
        with self.engine.begin() as c:
            secret = enroll(c, self.user)
            self.assertFalse(consume(c, self.user, totp(secret, 100), now=3000))
            self.assertTrue(consume(c, self.user, totp(secret, 100), confirming=True, now=3000))
            self.assertFalse(consume(c, self.user, totp(secret, 100), now=3000))
            self.assertTrue(consume(c, self.user, totp(secret, 101), now=3030))
            codes = recovery_codes(c, self.user)
            self.assertTrue(consume(c, self.user, codes[0], now=3031))
            self.assertFalse(consume(c, self.user, codes[0], now=3032))
            row = c.execute(select(mfa)).mappings().one()
            self.assertNotIn(secret, row['ciphertext'])
            self.assertNotIn(codes[1], str(list(c.execute(select(recovery)))))

    def test_scoped_idor_and_mfa_age(self):
        user = dict(id=self.user, permissions=[])
        with self.engine.begin() as c:
            rid = c.scalar(select(roles.c.id).where(roles.c.code == 'operator'))
            c.execute(insert(user_grants).values(id=uid(), user_id=self.user, role_id=rid, scope_type='project', scope_id='one'))
            self.assertTrue(allowed(c, user, 'project.read', 'one'))
            self.assertFalse(allowed(c, user, 'project.read', 'two'))
            self.assertFalse(allowed(c, user, 'security.manage', 'one'))
            self.assertFalse(allowed(c, user, 'project.read'))
        for at in (None, int(time.time())-301, int(time.time())+20):
            with self.assertRaises(HTTPException):
                step_up({**user, 'mfa_at': at})
        step_up({**user, 'mfa_at': int(time.time())})

    def test_mobile_confirmation_is_bound_and_one_use(self):
        user = dict(id=self.user, session='session')
        with self.engine.begin() as c:
            c.execute(insert(confirmations).values(token_hash=digest('secret'), user_id=self.user,
                session_hash='session', action='restart', project_id='p', payload_hash='h', expires_at=int(time.time())+60))
            with self.assertRaises(HTTPException):
                consume_confirmation(c, user, 'secret', 'other-project', 'restart', 'h')
            consume_confirmation(c, user, 'secret', 'p', 'restart', 'h')
            with self.assertRaises(HTTPException):
                consume_confirmation(c, user, 'secret', 'p', 'restart', 'h')
