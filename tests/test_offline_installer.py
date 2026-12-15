"""Check the offline control flow with a fake Docker CLI; no real images/daemon."""
import os, shutil, subprocess, tempfile, unittest, tarfile
from pathlib import Path
class OfflineInstaller(unittest.TestCase):
    def test_no_network_commands_and_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); (p/"scripts").mkdir(); (p/"offline").mkdir(); (p/"bin").mkdir()
            for name in ("load-offline.sh","install-test.sh","ensure-ingest-db.sh"): shutil.copy(Path("scripts")/name,p/"scripts"/name)
            for name in ("ingest-state","ingest-ipc/admin","ingest-ipc/worker"):
                (p/name).mkdir(parents=True)
            (p/"offline/images.tar").write_bytes(b"test image")
            (p/"offline/image-ids.txt").write_text("sha256:web linux/amd64\nsha256:db linux/amd64\n")
            (p/"offline/platform.txt").write_text("linux/amd64\n")
            with (p/"offline/SHA256SUMS").open("w") as f:
                subprocess.run(["sha256sum","offline/images.tar","offline/image-ids.txt","offline/platform.txt"],cwd=p,stdout=f,check=True)
            docker=p/"bin/docker";docker.write_text("""#!/bin/bash
printf '%s\\n' "$*" >> "$FAKE_DOCKER_LOG"
case "$*" in
  'info --format {{.Architecture}}') echo x86_64 ;;
  'image inspect --format '* ) printf 'sha256:web linux/amd64\\nsha256:db linux/amd64\\n' ;;
  'build '*|'pull '*) exit 77 ;;
esac
""");docker.chmod(0o755)
            env={**os.environ,"PATH":str(p/"bin")+":"+os.environ["PATH"],"FAKE_DOCKER_LOG":str(p/"calls")}
            r=subprocess.run(["bash","scripts/install-test.sh","--offline"],input="8501\n",text=True,cwd=p,env=env,capture_output=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            calls=(p/"calls").read_text()
            self.assertIn("image load -i offline/images.tar",calls)
            self.assertIn("compose up -d --no-build --pull never web",calls)
            self.assertFalse(any(line.startswith("build ") for line in calls.splitlines()))
            self.assertNotIn("\npull ",calls)
            secret=(p/"secrets/root_password").read_text()
            r=subprocess.run(["bash","scripts/install-test.sh","--offline"],cwd=p,env=env,capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual((p/"secrets/root_password").read_text(),secret)
            (p/"offline/images.tar").write_bytes(b"tampered"); (p/"calls").write_text("")
            r=subprocess.run(["bash","scripts/load-offline.sh"],cwd=p,env=env,capture_output=True)
            self.assertNotEqual(r.returncode,0)
            self.assertNotIn("image load",(p/"calls").read_text())

    def test_prepare_archive_excludes_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); (p/"bin").mkdir()
            script=p/"bin/docker"
            script.write_text("""#!/bin/bash
case "$1 $2" in
  'image save') printf 'fake tar image' > "$4" ;;
  'image inspect') printf 'sha256:web linux/amd64\\nsha256:db linux/amd64\\n' ;;
esac
""")
            script.chmod(0o755)
            output=p/"bundle.tar.gz"
            env={**os.environ,"PATH":str(p/"bin")+":"+os.environ["PATH"],"CHKPZ_PLATFORM":"linux/amd64"}
            r=subprocess.run(["bash","scripts/prepare-offline.sh",str(output)],env=env,text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            with tarfile.open(output) as t:
                names=t.getnames()
                self.assertIn("portal/offline/images.tar",names)
                self.assertIn("portal/offline/SHA256SUMS",names)
                self.assertFalse(any(n.startswith(("portal/secrets/","portal/data/","portal/.env")) for n in names))
