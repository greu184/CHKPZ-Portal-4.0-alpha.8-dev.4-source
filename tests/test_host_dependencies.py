import os, subprocess, tempfile, unittest
from pathlib import Path
class Dependencies(unittest.TestCase):
    def exercise(self, mode, installed):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            # mock shell functions override command/apt/systemctl; verify no host writes.
            script=r'''
set -euo pipefail
source scripts/host-dependencies.sh
command() {
  if [[ "$1" == -v ]]; then
    if [[ "$2" == docker || "$2" == python3.12 ]]; then [[ "$INSTALLED" == yes ]]; return; fi
    return 0
  fi
  builtin command "$@"
}
docker() { if [[ "$1" == compose || "$1" == buildx ]]; then return 0; fi; }
python3.12() { :; }
apt-get() { echo "APT $*"; }
systemctl() { echo "SYSTEMCTL $*"; }
host_dependencies "$MODE"
'''
            return subprocess.run(["bash","-c",script],env=dict(os.environ,MODE=mode,INSTALLED=installed),text=True,capture_output=True)
    def test_clean_online(self):
        r=self.exercise("online","no");self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("APT install -y --no-install-recommends python3.12 docker.io docker-compose-v2 docker-buildx",r.stdout)
        self.assertIn("SYSTEMCTL enable --now docker.service",r.stdout)
    def test_existing_online(self):
        r=self.exercise("online","yes");self.assertEqual(r.returncode,0,r.stderr);self.assertNotIn("APT",r.stdout)
    def test_offline_missing(self):
        r=self.exercise("offline","no");self.assertNotEqual(r.returncode,0);self.assertNotIn("APT",r.stdout)
    def test_offline_existing(self):
        r=self.exercise("offline","yes");self.assertEqual(r.returncode,0,r.stderr);self.assertNotIn("APT",r.stdout)
