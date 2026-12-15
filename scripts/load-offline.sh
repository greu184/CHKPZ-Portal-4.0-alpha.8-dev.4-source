#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v docker >/dev/null || { echo 'Docker Engine must be preinstalled on offline server.'; exit 1; }
docker info >/dev/null
docker compose version >/dev/null
[[ -s offline/images.tar && -s offline/SHA256SUMS && -s offline/image-ids.txt && -s offline/platform.txt ]] || { echo 'Offline images missing. Run prepare-offline.sh on an internet-connected Docker host.'; exit 1; }
sha256sum -c offline/SHA256SUMS >/dev/null
expected=$(cat offline/platform.txt)
arch=$(docker info --format '{{.Architecture}}')
case "$arch" in x86_64|amd64) arch=amd64;; aarch64|arm64) arch=arm64;; *) echo "Unsupported architecture $arch"; exit 1;; esac
[[ "$expected" == "linux/$arch" ]] || { echo "Bundle is $expected, server is linux/$arch"; exit 1; }
docker image load -i offline/images.tar
actual=$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' chkpz/portal:4.0.0-alpha.8-dev.4 chkpz/mariadb:10.11-core4)
[[ "$actual" == "$(cat offline/image-ids.txt)" ]] || { echo 'Loaded image IDs do not match bundle'; exit 1; }
echo 'Verified offline images loaded.'
