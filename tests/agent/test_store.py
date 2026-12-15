import tempfile, unittest, uuid
from pathlib import Path
from tests.agent.test_ipc import Fake,command
from agent.store import Store
from agent.protocol import Error
class Journal(unittest.TestCase):
    def test_binding_replay_and_metrics(self):
        with tempfile.TemporaryDirectory() as td:
            p=str(Path(td)/"operations.sqlite");s=Store(p,Fake());s.collect()
            c=command("registry.bind",str(uuid.uuid4()),dict(candidate_id="a"*64,expected_compose_name="pilot",inventory_revision=s.revision))
            self.assertEqual(s.accept(c)[0],202);self.assertEqual(s.accept(c)[0],200)
            s.work();s.collect();self.assertEqual(s.get(c["command_id"])["state"],"succeeded")
            self.assertEqual(s.latest(c["project_id"])["status"],"running")
            self.assertGreater(s.metrics.get(s.agent_id,c["project_id"],"1h")["coverage"],0)
            bad=command("registry.bind",str(uuid.uuid4()),c["target"])
            with self.assertRaises(Error) as cm:s.accept(bad)
            self.assertEqual(cm.exception.status,409)
            s.db.close();s.metrics.db.close();s=Store(p,Fake())
            self.assertEqual(s.get(c["command_id"])["state"],"succeeded")
            self.assertEqual(s.accept(c)[0],200);s.db.close();s.metrics.db.close()
