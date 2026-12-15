#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || exit 1
: "${CHKPZ_WEB_UID:?}" "${CHKPZ_IPC_GID:?}"
[[ "$CHKPZ_WEB_UID" =~ ^[1-9][0-9]*$ && "$CHKPZ_IPC_GID" =~ ^[1-9][0-9]*$ ]] || exit 1
# The root service imports only its own root-owned source and environment.
base=/opt/chkpz-vault
[[ ! -L "$base" ]] || exit 1
if [[ -e "$base" ]]; then
    python3.12 - "$base" <<'PYCODE'
import os,stat,sys
from pathlib import Path
root=Path(sys.argv[1])
for path in [root,*root.rglob('*')]:
    info=path.lstat()
    if info.st_uid!=0 or not stat.S_ISLNK(info.st_mode) and info.st_mode & 0o022:
        raise SystemExit('Existing vault environment must be root-owned and protected')
PYCODE
fi
install -d -o root -g root -m 0755 "$base"
for path in app app/auth app/storage app/db app/domain agent; do
    [[ ! -L "$base/$path" ]] || exit 1
    install -d -o root -g root -m 0755 "$base/$path"
done
for f in app/__init__.py app/auth/{__init__,keyring,mfa,crypto_client,schema,security}.py app/storage/{__init__,vault,sql_policy}.py app/db/{__init__,schema}.py app/domain/{__init__,canonical}.py agent/{__init__,vault_service,database_runtime,files,storage_worker,storage_policy,storage_backup,storage_service}.py; do
    [[ -f "$f" && ! -L "$f" && ! -L "$base/$f" ]] || exit 1
    install -o root -g root -m 0644 "$f" "$base/$f"
done
[[ ! -L "$base/venv" ]] || exit 1
python3.12 -m venv "$base/venv"
"$base/venv/bin/python" -m pip install --no-index --find-links wheelhouse -r requirements.lock
[[ ! -L /etc/chkpz && ! -L /etc/chkpz/vault.conf ]] || exit 1
install -d -o root -g root -m 0700 /etc/chkpz
printf 'CHKPZ_WEB_UID=%s\nCHKPZ_AGENT_UID=0\nCHKPZ_VAULT_GID=%s\n' "$CHKPZ_WEB_UID" "$CHKPZ_IPC_GID" > /etc/chkpz/vault.conf
chmod 600 /etc/chkpz/vault.conf
install -m 0644 infra/systemd/chkpz-vault.service /etc/systemd/system/chkpz-vault.service
systemctl daemon-reload
systemctl enable chkpz-vault
systemctl restart chkpz-vault
# Key escrow/loading is deliberately separate; an unavailable key locks MFA enrollment.

install -d -o root -g root -m 0755 /srv/chkpz-projects
install -d -o root -g root -m 0700 /etc/chkpz/storage-ca
if [[ ! -e /etc/chkpz/storage-approved.json ]]; then
    printf '%s\n' '{"databases":{},"roots":{}}' > /etc/chkpz/storage-approved.json
    chmod 600 /etc/chkpz/storage-approved.json
fi
install -m 0644 infra/systemd/chkpz-storage.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable chkpz-storage
systemctl restart chkpz-storage
