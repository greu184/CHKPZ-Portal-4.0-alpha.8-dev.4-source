import importlib.util, pathlib, tempfile, unittest
import yaml
spec=importlib.util.spec_from_file_location("bind", "scripts/read-bind-ip.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class LAN(unittest.TestCase):
    def test_bind(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/".env"
            for text,expected in [("CHKPZ_PORT=8501\n","0.0.0.0"),("CHKPZ_BIND_IP=10.77.101.127\n","10.77.101.127"),("CHKPZ_BIND_IP=127.0.0.1\n","127.0.0.1")]:
                p.write_text(text);self.assertEqual(m.read_bind(p),expected)
            for text in ["CHKPZ_BIND_IP=bad\n","CHKPZ_BIND_IP=1.2.3.4\nCHKPZ_BIND_IP=1.2.3.5\n"]:
                p.write_text(text)
                with self.assertRaises(ValueError):m.read_bind(p)
    def test_mapping(self):
        d=yaml.safe_load(pathlib.Path("compose.yaml").read_text())
        self.assertNotIn("ports",d["services"]["db"])
        self.assertEqual(d["services"]["web"]["ports"],["${CHKPZ_BIND_IP:-0.0.0.0}:${CHKPZ_PORT:-8501}:8000"])
