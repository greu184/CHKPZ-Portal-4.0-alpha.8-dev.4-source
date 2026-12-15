"""Bounded Unix client for the independent host key service."""
import http.client
import json
import os
import socket
from app.auth.keyring import KeyLocked


class Connection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(os.getenv('CHKPZ_VAULT_SOCKET', '/run/chkpz/vault/vault.sock'))


def call(operation, **data):
    raw = json.dumps({'operation': operation, **data}, separators=(',', ':')).encode()
    if len(raw) > 32768:
        raise ValueError('vault_request_too_large')
    conn = Connection('localhost', timeout=5)
    try:
        conn.request('POST', '/v1/crypto', raw, {'Content-Type': 'application/json'})
        response = conn.getresponse()
        payload = response.read(32769)
        if response.status != 200 or len(payload) > 32768:
            raise KeyLocked('vault_unavailable')
        return json.loads(payload)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise KeyLocked('vault_unavailable') from exc
    finally:
        conn.close()
