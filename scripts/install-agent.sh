#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(id -u) == 0 ]] || { echo "Run as root on isolated Linux host"; exit 1; }
: "${CHKPZ_WEB_UID:?numeric web UID required}" "${CHKPZ_IPC_GID:?dedicated numeric IPC GID required}"
[[ "$CHKPZ_WEB_UID" =~ ^[1-9][0-9]*$ && "$CHKPZ_IPC_GID" =~ ^[1-9][0-9]*$ ]]
/usr/bin/python3.12 -c 'import sys; assert sys.version_info[:2] == (3,12)'
getent group "$CHKPZ_IPC_GID" >/dev/null
# Root service must never import user-owned source; install individual known files.
for d in /opt/chkpz-agent /opt/chkpz-agent/agent /opt/chkpz-agent/app /opt/chkpz-agent/app/domain /etc/chkpz-agent; do
    [[ ! -L "$d" ]] || { echo "Unexpected symlink $d"; exit 1; }
    install -d -o root -g root -m 0755 "$d"
done
for f in agent/{__init__,protocol,server,store,docker,metrics,host_metrics,project_runtime,project_compose}.py app/__init__.py app/domain/{__init__,canonical,states}.py; do
    [[ -f "$f" && ! -L "$f" && ! -L "/opt/chkpz-agent/$f" ]] || exit 1
    install -o root -g root -m 0644 "$f" "/opt/chkpz-agent/$f"
done
umask 077
printf 'CHKPZ_WEB_UID=%s\nCHKPZ_IPC_GID=%s\n' "$CHKPZ_WEB_UID" "$CHKPZ_IPC_GID" > /etc/chkpz-agent/config
chmod 600 /etc/chkpz-agent/config
install -m 0644 infra/systemd/chkpz-agent.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable chkpz-agent
systemctl restart chkpz-agent
