#!/bin/bash
set -euo pipefail
set +x
password=$(cat /run/secrets/ingest_password)
[[ $password =~ ^[0-9a-f]{64}$ ]] || exit 1
MYSQL_PWD=$(cat /run/secrets/root_password) mariadb -uroot <<SQL
CREATE DATABASE IF NOT EXISTS chkpz_ingest CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE TABLE IF NOT EXISTS chkpz_ingest.events (
 source_id VARCHAR(36) NOT NULL, event_id VARCHAR(36) NOT NULL,
 project_id VARCHAR(36) NOT NULL, payload_hash VARCHAR(64) NOT NULL,
 payload LONGTEXT NOT NULL, received DOUBLE NOT NULL,
 occurred_at VARCHAR(64) NOT NULL, severity VARCHAR(8) NOT NULL, code VARCHAR(96) NOT NULL,
 correlation_id VARCHAR(128), KEY project_time(project_id,received),
 PRIMARY KEY(source_id,event_id)) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS chkpz_ingest.event_outbox (
 source_id VARCHAR(36) NOT NULL, event_id VARCHAR(36) NOT NULL,
 state VARCHAR(20) NOT NULL, PRIMARY KEY(source_id,event_id)) ENGINE=InnoDB;
CREATE USER IF NOT EXISTS 'ingest_worker'@'%' IDENTIFIED BY '$password';
GRANT SELECT, INSERT ON chkpz_ingest.events TO 'ingest_worker'@'%';
GRANT INSERT ON chkpz_ingest.event_outbox TO 'ingest_worker'@'%';
SQL
