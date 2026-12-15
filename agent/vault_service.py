"""Root-only key material stays in tmpfs; web can seal and verify TOTP, never open.

The socket ACL is not the only check: every call verifies Linux SO_PEERCRED.
Project plaintext is available only to the independently configured agent UID.
"""
import argparse
import base64
import json
import os
import socket
import socketserver
import struct
from http.server import BaseHTTPRequestHandler
from app.auth.keyring import load_key
from app.storage.vault import encrypt, decrypt
from app.auth.mfa import totp
import hmac


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        status, result = 503, {'code': 'key_locked'}
        try:
            self.connection.settimeout(5)
            _, uid, _ = struct.unpack('3i', self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid not in (self.server.web_uid, self.server.agent_uid):
                raise PermissionError()
            if self.path != '/v1/crypto' or self.headers.get('Transfer-Encoding'):
                raise ValueError()
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 32768:
                raise ValueError()
            from app.domain.canonical import parse_strict
            body = parse_strict(self.rfile.read(length))
            op = body.pop('operation')
            if set(body) != {'project', 'secret', 'version', 'key_version', 'data'}:
                raise ValueError()
            project, secret, version, kv, data = (body[x] for x in ('project','secret','version','key_version','data'))
            if not all(isinstance(v, str) and 1 <= len(v) <= 64 for v in (project, secret, version)) or type(kv) is not int or kv < 1:
                raise ValueError()
            key = load_key(kv)
            if op == 'status':
                result = {'key_state': 'available', 'key_version': kv}
            elif op == 'seal':
                raw = base64.b64decode(data, validate=True)
                if len(raw) > 8192:
                    raise ValueError()
                nonce, cipher = encrypt(key, project, secret, version, kv, raw)
                result = {'nonce': nonce, 'ciphertext': cipher}
            elif op == 'totp' and secret == 'totp' and version == project:
                if set(data) != {'nonce', 'ciphertext', 'counter', 'code'} or type(data['counter']) is not int:
                    raise ValueError()
                raw = decrypt(key, project, secret, version, kv, data['nonce'], data['ciphertext'])
                result = {'valid': hmac.compare_digest(totp(raw.decode(), data['counter']), data['code'])}
            elif op == 'open' and uid == self.server.agent_uid:
                if set(data) != {'nonce', 'ciphertext'}:
                    raise ValueError()
                raw = decrypt(key, project, secret, version, kv, data['nonce'], data['ciphertext'])
                result = {'material': base64.b64encode(raw).decode()}
            else:
                raise PermissionError()
            status = 200
        except PermissionError:
            status, result = 403, {'code': 'permission_denied'}
        except (ValueError, KeyError, TypeError):
            status, result = 422, {'code': 'invalid_request'}
        except Exception:
            pass
        raw = json.dumps(result).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Server(socketserver.UnixStreamServer):
    pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--socket', default='/run/chkpz/vault/vault.sock')
    p.add_argument('--web-uid', type=int, required=True)
    p.add_argument('--agent-uid', type=int, required=True)
    p.add_argument('--gid', type=int, required=True)
    args = p.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Root required')
    os.umask(0o077)
    # Never unlink a live or unknown socket automatically.
    from pathlib import Path
    path = Path(args.socket)
    if path.exists():
        if not path.is_socket():
            raise SystemExit('Unsafe socket path')
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(1)
            try:
                probe.connect(args.socket)
            except ConnectionRefusedError:
                path.unlink()
            else:
                raise SystemExit('Vault already running')
    with Server(args.socket, Handler) as server:
        server.web_uid = args.web_uid
        server.agent_uid = args.agent_uid
        os.chown(args.socket, 0, args.gid)
        os.chmod(args.socket, 0o660)
        try:
            server.serve_forever()
        finally:
            os.unlink(args.socket)


if __name__ == '__main__':
    main()
