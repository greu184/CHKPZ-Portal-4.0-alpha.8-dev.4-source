#!/bin/bash
# Executed inside the existing DB, only after readiness and backup.
set -euo pipefail
set +x
core_migrate=$(cat /run/secrets/migrate_password)
core_runtime=$(cat /run/secrets/runtime_password)
[[ $core_migrate =~ ^[0-9a-f]{64}$ && $core_runtime =~ ^[0-9a-f]{64}$ ]] || { echo 'Invalid secret format'; exit 1; }
MYSQL_PWD=$(cat /run/secrets/root_password) mariadb -uroot <<SQL
CREATE USER IF NOT EXISTS 'portal_migrate'@'%' IDENTIFIED BY '$core_migrate';
CREATE USER IF NOT EXISTS 'portal_runtime'@'%' IDENTIFIED BY '$core_runtime';
GRANT ALL PRIVILEGES ON \`chkpz\\_portal\`.* TO 'portal_migrate'@'%';
GRANT SELECT, INSERT, UPDATE ON \`chkpz\\_portal\`.* TO 'portal_runtime'@'%';
SQL
