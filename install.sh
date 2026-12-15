#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
umask 077
[[ $EUID == 0 ]] || { echo "Use sudo bash install.sh --online (or --offline)"; exit 1; }
mode=${1:---online}
case "$mode" in --online|--offline) mode=${mode#--} ;; *) echo "Usage: sudo bash install.sh [--online|--offline]"; exit 2;; esac
# Local root Docker only; never operate on a remote context selected by the user.
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES
export DOCKER_HOST=unix:///var/run/docker.sock
source scripts/host-dependencies.sh
check_host
host_dependencies "$mode"
[[ -x /usr/bin/docker ]] || { echo "Docker CLI must be /usr/bin/docker for agent"; exit 1; }
if [[ "$mode" == offline ]]; then bash scripts/load-offline.sh; else
    if [[ -d wheelhouse ]]; then
        docker build --pull -f Dockerfile.wheels -t chkpz/portal:4.0.0-alpha.8-dev.4 .
    else
        docker build --pull -t chkpz/portal:4.0.0-alpha.8-dev.4 .
    fi
    if ! docker image inspect chkpz/mariadb:10.11-core4 >/dev/null 2>&1; then
        docker pull mariadb:10.11
        docker tag mariadb:10.11 chkpz/mariadb:10.11-core4
    fi
fi
# Do not source .env as shell code. Parse known fields only.
if [[ ! -f .env ]]; then
    if docker volume inspect chkpz-core4-test_core-db >/dev/null 2>&1; then echo "Existing DB volume without .env: restore original configuration first"; exit 1; fi
    read -rp "Portal port [8501]: " port; port=${port:-8501}
    [[ "$port" =~ ^[0-9]{1,5}$ ]] && ((10#$port >=1024 && 10#$port <=65535)) || exit 1
    printf 'CHKPZ_PORT=%s\nCHKPZ_UID=10001\nCHKPZ_GID=10001\n' "$port" > .env
fi
read_env() { python3.12 - "$1" <<'PY'
import re,sys
from pathlib import Path
key=sys.argv[1]; matches=[line.split("=",1)[1] for line in Path(".env").read_text().splitlines() if line.startswith(key+"=")]
if len(matches)!=1 or not re.fullmatch(r"[0-9]{1,10}",matches[0]): raise SystemExit("Invalid or absent "+key)
print(int(matches[0]))
PY
}
if ! grep -q '^CHKPZ_BIND_IP=' .env; then
    echo "IPv4 addresses of this machine (select LAN address; not Docker bridge):"
    ip -4 -o addr show scope global || true
    read -rp "Portal binding IP [0.0.0.0, all IPv4 interfaces]: " bind
    bind=${bind:-0.0.0.0}
    python3.12 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$bind"
    printf '\nCHKPZ_BIND_IP=%s\n' "$bind" >> .env
fi
bind=$(python3.12 scripts/read-bind-ip.py .env)
export CHKPZ_BIND_IP="$bind"
port=$(read_env CHKPZ_PORT); web_uid=$(read_env CHKPZ_UID); web_gid=$(read_env CHKPZ_GID)
((port>=1024 && port<=65535 && web_uid>0 && web_gid>0)) || { echo "Invalid .env settings; do not use root UID/GID"; exit 1; }
if ! getent group chkpz-ipc >/dev/null; then groupadd --system chkpz-ipc; fi
ipc_gid=$(getent group chkpz-ipc | cut -d: -f3)
# Preserve a previously configured IPC group (if present), not an arbitrary replacement.
if grep -q '^CHKPZ_IPC_GID=' .env; then ipc_gid=$(read_env CHKPZ_IPC_GID); getent group "$ipc_gid" >/dev/null; else printf '\nCHKPZ_IPC_GID=%s\n' "$ipc_gid" >> .env; fi
((ipc_gid>0)) || exit 1
export CHKPZ_UID="$web_uid" CHKPZ_GID="$web_gid" CHKPZ_PORT="$port" CHKPZ_IPC_GID="$ipc_gid"
# Install/update the root-owned agent and restart it. Persistent state stays in /var/lib.
CHKPZ_WEB_UID="$web_uid" bash scripts/install-vault.sh
CHKPZ_WEB_UID="$web_uid" bash scripts/install-agent.sh
for n in {1..30}; do [[ -S /run/chkpz/ipc/agent.sock ]] && break; sleep 1; done
[[ -S /run/chkpz/ipc/agent.sock ]] || { echo "Agent socket unavailable; inspect journalctl -u chkpz-agent"; exit 1; }
existing=0
if docker volume inspect chkpz-core4-test_core-db >/dev/null 2>&1; then existing=1; fi
mkdir -p secrets
chmod 700 secrets
if ((existing)); then
    for f in root_password migrate_password runtime_password; do [[ -s secrets/$f ]] || { echo "Existing DB volume; restore original secrets/$f"; exit 1; }; done
fi
python3.12 - <<'PY'
from pathlib import Path
import secrets
paths=[Path("secrets")/x for x in ("root_password","migrate_password","runtime_password")]
if any(p.exists() for p in paths) and not all(p.is_file() for p in paths): raise SystemExit("Partial secret set; restore existing files")
for p in paths:
    if not p.exists(): p.write_text(secrets.token_hex(32)+"\n")
    p.chmod(0o444)
PY
# New state is separate from the release payload and retained on update.
python3.12 - <<'EOF'
from pathlib import Path
import secrets
p=Path("secrets/ingest_password")
if not p.exists():
    if Path("ingest-state/events.sqlite").exists(): raise SystemExit("Restore original ingest secret")
    p.write_text(secrets.token_hex(32)+"\n")
p.chmod(0o444)
EOF
[[ "$web_uid" != 10002 && "$web_uid" != 10003 ]] || { echo "Web UID conflicts with reserved ingest UIDs"; exit 1; }
for dir in ingest-state ingest-ipc ingest-ipc/admin ingest-ipc/worker; do
    [[ ! -L "$dir" ]] || exit 1
    install -d -m 0770 -o 10002 -g "$web_gid" "$dir"
done
[[ ! -L quarantine ]] || { echo "Unexpected quarantine symlink"; exit 1; }
install -d -m 0700 -o "$web_uid" -g "$web_gid" quarantine
compose=(docker compose -f compose.yaml -f compose.agent.yaml)
"${compose[@]}" config -q
# Ensure the initialization hook remains readable to the mysql user on bind mount.
chmod 644 infra/init-db.sh
if ! "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 180 db; then
    echo "MariaDB failed readiness; no volume has been deleted. Check the following logs:" >&2
    "${compose[@]}" ps -a db >&2 || true
    "${compose[@]}" logs --tail=100 db >&2 || true
    exit 1
fi
if ((existing)); then
    # Consistent snapshot: stop both ingest processes before copying spool/WAL.
    "${compose[@]}" stop web chkpz-worker chkpz-receiver
    mkdir -p backups; chmod 700 backups
    # Quarantine is immutable, but stop web before snapshot to match DB metadata.
    if [[ -n "$(find quarantine -mindepth 1 -maxdepth 1 -type f -print -quit)" ]]; then
        required=$(du -sb quarantine | cut -f1)
        available=$(df -B1 --output=avail backups | tail -1)
        ((available > required + 268435456)) || { echo "Insufficient backup space; services stopped, no data removed"; exit 1; }
        qbackup=backups/quarantine-pre-alpha8-dev2-$(date -u +%Y%m%dT%H%M%S)-$$.tar.gz
        tar -czf "$qbackup.partial" -C quarantine .
        mv "$qbackup.partial" "$qbackup"
        sha256sum "$qbackup" > "$qbackup.sha256"
    fi
    if [[ -f ingest-state/events.sqlite ]]; then
        snapshot=backups/spool-pre-alpha8-dev2-$(date -u +%Y%m%dT%H%M%S)-$$.tar.gz
        tar -czf "$snapshot.partial" -C ingest-state .
        mv "$snapshot.partial" "$snapshot"
        "${compose[@]}" exec -T db sh -ec 'MYSQL_PWD=$(cat /run/secrets/root_password) mariadb-dump -uroot --single-transaction --databases chkpz_ingest' > "$snapshot.sql.partial"
        [[ -s "$snapshot.sql.partial" ]]
        mv "$snapshot.sql.partial" "$snapshot.sql"
    fi
    mkdir -p backups; chmod 700 backups
    backup=backups/pre-alpha8-dev2-$(date -u +%Y%m%dT%H%M%S)-$$.sql
    "${compose[@]}" exec -T db sh -ec 'MYSQL_PWD=$(cat /run/secrets/root_password) mariadb-dump -uroot --single-transaction --databases chkpz_portal' > "$backup.partial"
    [[ -s "$backup.partial" ]] || { echo "Empty backup; abort"; exit 1; }
    mv "$backup.partial" "$backup"
    echo "DB backup: $backup"
fi
# Repair missing service accounts after a prior interrupted first initialization.
# Existing accounts/passwords are not overwritten.
"${compose[@]}" exec -T db bash -s < scripts/ensure-db-accounts.sh
"${compose[@]}" exec -T db bash -s < scripts/ensure-ingest-db.sh
"${compose[@]}" run --rm migrate
# Stage 3 reservation cleanup uses DELETE only on this table; never grant broad DELETE.
"${compose[@]}" exec -T db sh -ec 'MYSQL_PWD=$(cat /run/secrets/root_password) mariadb -uroot' <<'SQL'
GRANT DELETE ON chkpz_portal.catalog_bindings TO 'portal_runtime'@'%';
GRANT DELETE ON chkpz_portal.mfa_recovery TO 'portal_runtime'@'%';
GRANT DELETE ON chkpz_portal.role_permissions TO 'portal_runtime'@'%';
GRANT DELETE ON chkpz_portal.user_grants TO 'portal_runtime'@'%';
GRANT DELETE ON chkpz_portal.user_profiles TO 'portal_runtime'@'%';
GRANT SELECT ON chkpz_ingest.events TO 'portal_runtime'@'%';
SQL
"${compose[@]}" run --rm migrate python -m app.bootstrap
"${compose[@]}" up -d --no-build --pull never --force-recreate --wait web chkpz-receiver chkpz-worker
check_ip="$bind"; [[ "$bind" != 0.0.0.0 ]] || check_ip=127.0.0.1
curl --fail --silent --show-error "http://$check_ip:$port/ready"; echo
bash scripts/show-lan-links.sh "$bind" "$port"
