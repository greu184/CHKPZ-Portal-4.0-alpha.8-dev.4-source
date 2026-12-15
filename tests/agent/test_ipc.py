import os, tempfile, unittest, threading, uuid
from datetime import datetime,timezone,timedelta
from pathlib import Path
from agent.store import Store
from agent.server import Server
from agent.protocol import Error
from app.agent_client.client import call,AgentError
from app.domain.canonical import payload_hash
class Fake:
    def inventory(self): return [{"candidate_id":"a"*64,"compose_name":"pilot","services":[{"service_key":"web","container_id":"b"*64,"state":"running","image_ref":"demo"}],"conflict":False}]
    def stats(self): return {"b"*64:{"cpu":.2,"working":1024,"net":[0,0],"io":[0,0]}}
    def logs(self,*a): return [{"at":"2026-12-11T00:00:00Z","message":"<script>","stream":"stdout"}]
def command(kind="inventory.refresh",project=None,target=None):
    t=datetime.now(timezone.utc)
    c=dict(command_id=str(uuid.uuid4()),actor_id=str(uuid.uuid4()),kind="task",command_type=kind,project_id=project,issued_at=t.isoformat(),expires_at=(t+timedelta(minutes=2)).isoformat(),idempotency_key="key",target=target or {})
    c["payload_hash"]=payload_hash(c); return c
class IPC(unittest.TestCase):
    def test_journal_socket_binding_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); s=Store(str(p/"operations.sqlite"),Fake()); s.collect()
            os.environ["CHKPZ_AGENT_SOCKET"]=str(p/"agent.sock")
            try: server=Server(str(p/"agent.sock"),s,[os.getuid()],os.getgid())
            except PermissionError: self.skipTest("AF_UNIX denied in executor")
            t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            try:
                self.assertEqual((p/"agent.sock").stat().st_mode&0o777,0o660)
                inv=call("/v1/inventory"); c=command("registry.bind",str(uuid.uuid4()),dict(candidate_id="a"*64,expected_compose_name="pilot",inventory_revision=inv["inventory_revision"]))
                a=call("/v1/commands","POST",c); self.assertFalse(a["duplicate"])
                self.assertTrue(call("/v1/commands","POST",c)["duplicate"])
                with s.lock: s.work(); s.collect()
                self.assertEqual(call("/v1/commands/"+c["command_id"])["state"],"succeeded")
                self.assertEqual(call("/v1/observations/latest?project_id="+c["project_id"])["status"],"running")
                self.assertGreater(call("/v1/metrics?project_id="+c["project_id"]+"&window=1h")["coverage"],0)
                self.assertEqual(call("/v1/logs?project_id="+c["project_id"]+"&service_key=web")["items"][0]["message"],"<script>")
                bad=dict(c,payload_hash="bad")
                with self.assertRaises(AgentError) as cm: call("/v1/commands","POST",bad)
                self.assertEqual(cm.exception.status,422)
                server.allowed=set()
                with self.assertRaises(AgentError) as cm: call("/v1/health")
                self.assertEqual(cm.exception.status,403)
            finally: server.shutdown(); server.server_close(); t.join(); s.db.close(); s.metrics.db.close(); os.environ.pop("CHKPZ_AGENT_SOCKET",None)
            s=Store(str(p/"operations.sqlite"),Fake())
            self.assertEqual(s.get(c["command_id"])["state"],"succeeded")
            self.assertTrue(s.accept(c)[1]["duplicate"])
            s.db.close();s.metrics.db.close()
