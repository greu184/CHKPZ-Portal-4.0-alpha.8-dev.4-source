#!/bin/bash
# Sourced by MariaDB entrypoint only on a new isolated volume.
set +x
core_migrate=$(cat /run/secrets/migrate_password)
core_runtime=$(cat /run/secrets/runtime_password)
[[ $core_migrate =~ ^[0-9a-f]{64}$ && $core_runtime =~ ^[0-9a-f]{64}$ ]] || exit 1
docker_process_sql <<SQL
CREATE USER 'portal_migrate'@'%' IDENTIFIED BY '$core_migrate';
CREATE USER 'portal_runtime'@'%' IDENTIFIED BY '$core_runtime';
GRANT ALL PRIVILEGES ON \`chkpz\\_portal\`.* TO 'portal_migrate'@'%';
GRANT SELECT, INSERT, UPDATE ON \`chkpz\\_portal\`.* TO 'portal_runtime'@'%';
SQL
unset core_migrate core_runtime
