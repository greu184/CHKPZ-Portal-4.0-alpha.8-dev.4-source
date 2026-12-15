import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from agent.host_metrics import HostMonitor
from agent.protocol import Error

class HostMonitorTests(unittest.TestCase):
    def test_rates_history_and_gap(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"host.sqlite"
            m=HostMonitor(p)
            with patch("agent.host_metrics.time.time",side_effect=[3600,3630,3721]), \
                 patch("agent.host_metrics.read_cpu",side_effect=[(100,50),(200,80),(300,120)]), \
                 patch("agent.host_metrics.read_net",side_effect=[{"eth0":(0,0)},{"eth0":(3000,6000)},{"eth0":(6000,9000)}]):
                a=m.collect([]);b=m.collect([]);c=m.collect(None)
            self.assertIsNone(a["cpu_pct"])
            self.assertEqual(b["cpu_pct"],70)
            self.assertEqual(b["net_rx_bps"],100)
            self.assertEqual(b["net_tx_bps"],200)
            self.assertIsNone(c["cpu_pct"])
            self.assertIsNone(c["net_rx_bps"])
            m.db.close()
            restored=HostMonitor(p)
            with patch("agent.host_metrics.time.time",return_value=3730):
                d=restored.get("1h")
            self.assertEqual(d["latest"]["ts"],3721)
            self.assertFalse(d["stale"])
            self.assertEqual(len(d["points"]),120)
            self.assertTrue(any(x["cpu_pct"]==70 for x in d["points"]))
            self.assertTrue(any(x["cpu_pct"] is None for x in d["points"]))
            with patch("agent.host_metrics.time.time",return_value=4000):
                self.assertTrue(restored.get("1h")["stale"])
            with self.assertRaises(Error):
                restored.get("invalid")
            restored.db.close()
