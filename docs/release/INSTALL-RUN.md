# Single installer
Copy .run to /tmp; sudo bash /tmp/CHKPZ-Portal-4.0-alpha.4.2-linux-amd64.run
No ZIP/unzip step. Installs to /opt/chkpz-portal, prompts for port/IP/admin password if new. Existing .env/secrets/data preserved; DB backup as in install.sh. Use only trusted local LAN (test HTTP), not internet.
Verify package without installing: bash file.run --check. Extract for inspection: bash file.run --extract /tmp/chkpz-inspect (new directory).
Python wheels included (CPython 3.12 linux amd64); Docker image is assembled using --no-index. Host package and base image downloads still need internet in this online installer. This is not a fully offline host bundle.
Rebuild on Linux amd64 CPython 3.12: python3.12 scripts/build-installer.py --output /tmp/new.run. To package ready Docker images: sudo bash scripts/build-offline-run.sh /tmp/CHKPZ-offline.run on internet-connected builder with Docker, Python 3.12; target host must have host packages preinstalled from signed Ubuntu repos. Offline image bundle has checksum checks; no network image fetch on target. No actual offline Docker images were available in development executor.
