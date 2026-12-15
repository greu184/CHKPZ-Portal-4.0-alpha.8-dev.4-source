import os, socket, socketserver, struct, json, threading, time, uuid, argparse, shutil, signal
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
from agent.protocol import Error, now
from agent.store import Store
from agent.docker import Docker
from app.domain.canonical import parse_strict, ContractError

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def log_message(self,*args): pass
    def setup(self):
        super().setup(); self.connection.settimeout(15)
    def send(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self.dispatch()
    def do_POST(self): self.dispatch()
    def dispatch(self):
        try:
            _,uid,_=struct.unpack("3i",self.connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid not in self.server.allowed: raise Error(403,"denied")
            u=urlsplit(self.path); q=parse_qs(u.query); path=u.path; s=self.server.store
            def v(k,d=None): return q.get(k,[d])[0]
            def num(k,d,maxval=200): 
                n=int(v(k,d)); 
                if not 0<=n<=maxval: raise Error(422,"validation_error")
                return n
            limit=num("limit",50)
            if not limit: raise Error(422,"validation_error")
            with s.lock:
                if self.command=="POST":
                    if path not in ("/v1/commands","/v1/project-runtime"): raise Error(404,"unknown")
                    if self.headers.get("Transfer-Encoding"): raise Error(422,"validation_error")
                    n=int(self.headers.get("Content-Length","0"))
                    if n>65536: raise Error(413,"too_large")
                    if n<=0: raise Error(422,"validation_error")
                    body=parse_strict(self.rfile.read(n))
                    if path=="/v1/project-runtime":
                        if not 0<=time.time()-body.pop("mfa_at",0)<=300: raise Error(403,"recent_mfa_required")
                        return self.send(202,self.server.runtime.submit(body))
                    status,data=s.accept(body); return self.send(status,data)
                if path in ("/v1/health","/v1/ready"):
                    ok=path.endswith("health") or not s.stale_now()
                    return self.send(200 if ok else 503,dict(status="ok" if ok else "unavailable",agent_id=s.agent_id,version="4.0.0-alpha.5"))
                if path.startswith("/v1/project-runtime/"): data=self.server.runtime.status(path.rsplit("/",1)[1])
                elif path=="/v1/inventory": data=s.inventory(num("cursor",0,1000000),limit)
                elif path.startswith("/v1/commands/"):
                    p=path.split("/")
                    if len(p)==4: data=s.get(p[3])
                    elif len(p)==5 and p[4]=="steps": data=s.steps(p[3],num("after_seq",0,2**53-1),limit)
                    else: raise Error(404,"unknown")
                elif path=="/v1/observations": data=s.observations(num("after_seq",0,2**53-1),limit)
                elif path=="/v1/observations/latest": data=s.latest(v("project_id"))
                elif path=="/v1/metrics":
                    from agent.metrics import gaps
                    data=s.metrics.get(s.agent_id,v("project_id"),v("window","1h"))
                elif path=="/v1/host/monitoring":
                    data=s.host_monitor.get(v("window","1h"))
                    data["docker_stale"]=s.stale_now()
                elif path=="/v1/host/status":
                    mem={}
                    for line in Path("/proc/meminfo").read_text().splitlines():
                        k,_,val=line.partition(":")
                        if k in ("MemAvailable","MemTotal"): mem[k]=int(val.split()[0])*1024
                    disk=shutil.disk_usage("/"); data=dict(status="ok",observed_at=now(),mem_available_bytes=mem.get("MemAvailable"),mem_total_bytes=mem.get("MemTotal"),cpu_count=os.cpu_count(),disk_available_bytes=disk.free,disk_used_bytes=disk.used)
                elif path=="/v1/logs":
                    p=s.latest(v("project_id"))
                    if p["status"]=="unknown": raise Error(503,"dependency_unavailable")
                    service=next((x for x in p["services"] if x["service_key"]==v("service_key") and x["container_id"]),None)
                    if not service: raise Error(404,"unknown")
                    items=s.adapter.logs(service["container_id"],limit)
                    truncated=len(items)>=limit
                    while len(json.dumps(items).encode())>250000: items.pop(0); truncated=True
                    data=dict(items=items,next_cursor=None,truncated=truncated,source="docker",observed_at=now())
                else: raise Error(404,"unknown")
                self.send(200,data)
        except Error as e: self.send(e.status,dict(code=e.code,message=e.code,request_id=str(uuid.uuid4())))
        except (ValueError,TypeError,KeyError,AssertionError,ContractError,RecursionError): self.send(422,dict(code="validation_error",message="Invalid request",request_id=str(uuid.uuid4())))
        except Exception: self.send(503,dict(code="dependency_unavailable",message="Dependency unavailable",request_id=str(uuid.uuid4())))

class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
    daemon_threads=True
    def __init__(self,path,store,allowed,gid):
        from agent.project_runtime import Runtime
        self.runtime=Runtime()
        self.store=store; self.allowed=set(allowed)
        super().__init__(path,Handler); os.chmod(path,0o660); os.chown(path,-1,gid)

def main():
    p=argparse.ArgumentParser(); p.add_argument("--socket",default="/run/chkpz/ipc/agent.sock"); p.add_argument("--state",default="/var/lib/chkpz-agent/operations.sqlite"); p.add_argument("--uid",type=int,required=True); p.add_argument("--gid",type=int,required=True); a=p.parse_args()
    os.umask(0o077); Path(a.state).parent.mkdir(parents=True,exist_ok=True)
    sock=Path(a.socket)
    # Refuse to unlink an active listener.
    if sock.exists():
        if not sock.is_socket(): raise RuntimeError("not a socket")
        with socket.socket(socket.AF_UNIX) as probe:
            try: probe.connect(a.socket)
            except ConnectionRefusedError: sock.unlink()
            else: raise RuntimeError("agent already active")
    s=Store(a.state,Docker()); server=Server(a.socket,s,[a.uid],a.gid)
    stop=threading.Event()
    def worker():
        last=0
        while not stop.wait(.5):
            with s.lock:
                s.work()
                if time.monotonic()-last>=30: s.collect(); last=time.monotonic()
    def builds():
        while not stop.wait(1):
            server.runtime.work()
    threading.Thread(target=builds,daemon=True).start()
    t=threading.Thread(target=worker,daemon=True); t.start()
    try: server.serve_forever()
    finally: stop.set(); server.server_close(); sock.unlink(missing_ok=True)
if __name__=="__main__": main()
