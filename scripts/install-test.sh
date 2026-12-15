#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
command -v docker >/dev/null || { echo "Docker not installed; install Docker Engine and Compose plugin first."; exit 1; }
docker compose version >/dev/null
docker info >/dev/null
command -v python3 >/dev/null
if [[ $(id -u) == 0 ]]; then echo "Run as a non-root Docker-enabled user."; exit 1; fi
mode=${1:---offline}
case "$mode" in
  --offline) bash scripts/load-offline.sh ;;
  --online)
    docker build --pull -t chkpz/portal:4.0.0-alpha.8-dev.4 .
    docker pull mariadb:10.11
    docker tag mariadb:10.11 chkpz/mariadb:10.11-core4 ;;
  *) echo "Usage: $0 [--offline|--online]"; exit 1 ;;
esac
if [[ ! -f .env ]]; then
  read -rp "Local test port [8501]: " port
  port=${port:-8501}
  [[ $port =~ ^[0-9]+$ ]] && ((port>=1024 && port<=65535)) || exit 1
  printf 'CHKPZ_PORT=%s\nCHKPZ_UID=%s\nCHKPZ_GID=%s\n' "$port" "$(id -u)" "$(id -g)" > .env
fi
mkdir -p secrets
chmod 700 secrets
python3 - <<'PY'
from pathlib import Path
import secrets
paths=[Path("secrets") / s for s in ("root_password","migrate_password","runtime_password")]
if any(p.exists() for p in paths) and not all(p.exists() for p in paths):
    raise SystemExit("Partial secrets set: restore missing files; refusing to rotate.")
if not any(p.exists() for p in paths):
    for p in paths:
        with p.open("x") as f: f.write(secrets.token_hex(32)+"\n")
PY
python3 - <<'EOF'
from pathlib import Path
import secrets
p=Path("secrets/ingest_password")
if not p.exists(): p.write_text(secrets.token_hex(32)+"\n")
p.chmod(0o444)
EOF
mkdir -p quarantine; chmod 700 quarantine
# Non-root local test requires pre-created dedicated UID directories.
for dir in ingest-state ingest-ipc/admin ingest-ipc/worker; do
  [[ -d "$dir" ]] || { echo "Prepare $dir with owner 10002 and CHKPZ_GID (0770) before running"; exit 1; }
done
chmod 444 secrets/root_password secrets/migrate_password secrets/runtime_password
docker compose up -d --no-build --pull never db
docker compose exec -T db bash -s < scripts/ensure-ingest-db.sh
docker compose run --rm migrate
docker compose run --rm migrate python -m app.bootstrap
docker compose up -d --no-build --pull never web chkpz-receiver chkpz-worker
echo "Local test: http://127.0.0.1:$(grep '^CHKPZ_PORT=' .env | cut -d= -f2)/"
echo "Remote testing via SSH port forwarding; do not expose on public interface."
