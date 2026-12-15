#!/usr/bin/env bash
# Recreate ONLY portal web; no DB/agent changes, no builds.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f .env && -f compose.yaml && -f compose.agent.yaml ]] || { echo "Run in existing Alpha 4.1 portal directory"; exit 1; }
[[ $# == 1 ]] || { echo "Usage: sudo bash scripts/configure-lan.sh VM_LAN_IP (or 0.0.0.0)"; exit 2; }
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES
export DOCKER_HOST=unix:///var/run/docker.sock
bind=$(python3.12 -c 'import ipaddress,sys; print(ipaddress.IPv4Address(sys.argv[1]))' "$1")
if [[ "$bind" != 0.0.0.0 && "$bind" != 127.0.0.1 ]]; then
    ip -4 -o addr show | awk '{split($4,a,"/"); print a[1]}' | grep -Fx "$bind" >/dev/null || { echo "IP is not assigned to this VM"; exit 1; }
fi
export CHKPZ_BIND_IP="$bind"
compose=(docker compose -f compose.yaml -f compose.agent.yaml)
"${compose[@]}" config -q
# Check that existing portal is present before changing configuration.
"${compose[@]}" ps -a -q web | grep -q . || { echo "Existing web container not found"; exit 1; }
python3.12 - "$bind" <<'PY'
from pathlib import Path
import os, sys, tempfile
p=Path(".env")
lines=p.read_text().splitlines()
lines=[x for x in lines if not x.startswith("CHKPZ_BIND_IP=")]
lines.append("CHKPZ_BIND_IP="+sys.argv[1])
fd, name=tempfile.mkstemp(dir=p.parent,prefix=".env.")
with os.fdopen(fd,"w") as out: out.write("\n".join(lines)+"\n")
os.replace(name,p)
PY
"${compose[@]}" up -d --no-deps --no-build --pull never --force-recreate --wait web
"${compose[@]}" ps web
port=$("${compose[@]}" port web 8000 | head -1 | awk -F: '{print $NF}')
bash scripts/show-lan-links.sh "$bind" "$port"
