#!/usr/bin/env bash
# Run on online Ubuntu amd64 builder with Docker and Python 3.12.
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:?absolute output .run path required}
out=$(realpath -m "$out")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash scripts/prepare-offline.sh "$tmp/images.tar.gz"
tar -xzf "$tmp/images.tar.gz" -C "$tmp"
python3.12 scripts/build-installer.py --source "$tmp/portal" --offline --output "$out"
