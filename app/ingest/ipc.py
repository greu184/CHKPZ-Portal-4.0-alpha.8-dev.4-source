"""Bounded, local Unix socket protocol. Separate mount per privilege."""
import json
import os
import socket
import socketserver
import threading
from pathlib import Path

LIMIT = 2*1024*1024


def call(path, op, **args):
    raw = json.dumps(dict(op=op, **args), separators=(",", ":")).encode()+b"\n"
    if len(raw) > LIMIT:
        raise ValueError("IPC message too large")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(10)
        sock.connect(path)
        sock.sendall(raw)
        with sock.makefile("rb") as f:
            answer = f.readline(LIMIT+1)
    if len(answer) > LIMIT or not answer.endswith(b"\n"):
        raise ValueError("Invalid IPC response")
    return json.loads(answer)


def serve(path, dispatch):
    from app.ingest.spool import Refusal
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(5)
            try:
                raw = self.rfile.readline(LIMIT+1)
                if len(raw)>LIMIT or not raw.endswith(b"\n"):
                    return
                data = json.loads(raw)
                answer = dict(ok=True, result=dispatch(data))
            except Refusal as exc:
                answer = dict(ok=False,status=exc.status,code=exc.code)
            except Exception:
                answer = dict(ok=False,status=503,code="dependency_unavailable")
            out = json.dumps(answer,separators=(",", ":")).encode()+b"\n"
            if len(out)<=LIMIT:
                self.wfile.write(out)
    p = Path(path)
    p.unlink(missing_ok=True)
    server = socketserver.UnixStreamServer(str(p), Handler)
    os.chmod(p, 0o660)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
