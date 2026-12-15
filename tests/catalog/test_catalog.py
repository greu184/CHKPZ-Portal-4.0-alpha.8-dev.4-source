import os, tempfile, subprocess, sys, unittest, threading
from pathlib import Path
from tests.agent.test_ipc import Fake
from agent.store import Store
from agent.server import Server
class Catalog(unittest.TestCase):
    def test_portal_real_socket(self):
        # separate interpreter avoids shared module engine/env from baseline tests
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); s=Store(str(p/"operations.sqlite"),Fake());s.collect()
            sock=str(p/"agent.sock")
            try: server=Server(sock,s,[os.getuid()],os.getgid())
            except PermissionError: self.skipTest("AF_UNIX denied in executor")
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            stop=threading.Event()
            def worker():
                while not stop.wait(.05):
                    with s.lock:s.work();s.collect()
            w=threading.Thread(target=worker,daemon=True);w.start()
            env=dict(os.environ,CHKPZ_SQLITE_PATH=str(p/"portal.sqlite"),CHKPZ_DB_MODE="sqlite",CHKPZ_ENV="development",CHKPZ_SECURE_COOKIE="0",CHKPZ_AGENT_SOCKET=sock)
            try:
                result=subprocess.run([sys.executable,"-m","tests.catalog.scenario"],env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            finally:stop.set();server.shutdown();server.server_close();thread.join();w.join();s.db.close();s.metrics.db.close()

    def test_portal_direct_fake(self):
        with tempfile.TemporaryDirectory() as tmp:
            env=dict(os.environ,CHKPZ_SQLITE_PATH=str(Path(tmp)/"portal.sqlite"),CHKPZ_DB_MODE="sqlite",CHKPZ_ENV="development",CHKPZ_SECURE_COOKIE="0",CHKPZ_TEST_DIRECT="1")
            result=subprocess.run([sys.executable,"-m","tests.catalog.scenario"],env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
