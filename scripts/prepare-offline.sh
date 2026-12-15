#!/usr/bin/env bash
# Run on an internet-connected Docker host. No changes to existing portal containers/volumes.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
command -v docker >/dev/null
docker info >/dev/null
docker compose version >/dev/null
command -v python3 >/dev/null
platform=${CHKPZ_PLATFORM:-linux/amd64}
case "$platform" in linux/amd64|linux/arm64) ;; *) echo "Unsupported platform: $platform"; exit 1;; esac
out=${1:-"$PWD/../CHKPZ-Portal-4.0-alpha.8-dev.4-offline-${platform#linux/}.tar.gz"}
out=$(python3 -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$out")
[[ ! -e "$out" ]] || { echo "Output already exists: $out"; exit 1; }
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/portal/offline"
buildfile=Dockerfile
if [[ -d wheelhouse ]]; then
    [[ "$platform" == linux/amd64 ]] || { echo "Bundled wheelhouse is amd64 only"; exit 1; }
    buildfile=Dockerfile.wheels
fi
docker build --pull --platform "$platform" -f "$buildfile" -t chkpz/portal:4.0.0-alpha.8-dev.4 .
docker pull --platform "$platform" mariadb:10.11
docker tag mariadb:10.11 chkpz/mariadb:10.11-core4
# Explicit allow-list: do not include .env, secrets, DB, local caches or credentials.
for p in AGENTS.md CHKPZ-05-REPORT.md CHKPZ-45-REPORT.md CHKPZ-0A2-REPORT.md CHKPZ-044-REPORT.md install.sh Dockerfile.wheels CHKPZ-042-REPORT.md CHKPZ-041-REPORT.md CHKPZ-04-REPORT.md CHKPZ-02-REPORT.md CHKPZ-03-REPORT.md CHKPZ-23-REPORT.md changes agent app contracts migrations infra scripts docs build tests fixtures README.md requirements.in requirements.lock Dockerfile compose.yaml compose.agent.yaml alembic.ini pyproject.toml .dockerignore .gitignore; do cp -a "$p" "$stage/portal/"; done
if [[ -d wheelhouse ]]; then cp -a wheelhouse "$stage/portal/"; fi
find "$stage/portal" -type d -name __pycache__ -prune -exec rm -rf {} +
docker image save -o "$stage/portal/offline/images.tar" chkpz/portal:4.0.0-alpha.8-dev.4 chkpz/mariadb:10.11-core4
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' chkpz/portal:4.0.0-alpha.8-dev.4 chkpz/mariadb:10.11-core4 > "$stage/portal/offline/image-ids.txt"
while read -r id image_platform; do
  [[ "$image_platform" == "$platform" ]] || { echo "Image $id has platform $image_platform, expected $platform"; exit 1; }
done < "$stage/portal/offline/image-ids.txt"
printf '%s\n' "$platform" > "$stage/portal/offline/platform.txt"
(cd "$stage/portal"; find . -type f ! -path './offline/SHA256SUMS' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > offline/SHA256SUMS)
mkdir -p "$(dirname "$out")"
tar -czf "$out.partial" -C "$stage" portal
mv "$out.partial" "$out"
sha256sum "$out"
echo "Offline bundle: $out"
