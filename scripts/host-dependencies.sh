#!/usr/bin/env bash
# Source from the trusted root installer; functions also testable with fake commands.
check_host() {
    . /etc/os-release
    [[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || { echo "Supported host: Ubuntu 24.04 LTS" >&2; return 1; }
    command -v systemctl >/dev/null
}
host_dependencies() {
    local mode=$1 packages=()
    command -v python3.12 >/dev/null || packages+=(python3.12)
    python3.12 -c 'import ensurepip' >/dev/null 2>&1 || packages+=(python3.12-venv)
    command -v curl >/dev/null || packages+=(curl)
    command -v unzip >/dev/null || packages+=(unzip)
    if ! command -v docker >/dev/null; then
        packages+=(docker.io docker-compose-v2 docker-buildx)
    else
        if ! docker compose version >/dev/null 2>&1; then
            if dpkg-query -W -f='${Status}' docker-ce 2>/dev/null | grep -q 'install ok installed'; then
                packages+=(docker-compose-plugin)
            else
                packages+=(docker-compose-v2)
            fi
        fi
        if [[ "$mode" == online ]] && ! docker buildx version >/dev/null 2>&1; then
            if dpkg-query -W -f='${Status}' docker-ce 2>/dev/null | grep -q 'install ok installed'; then packages+=(docker-buildx-plugin); else packages+=(docker-buildx); fi
        fi
    fi
    if ((${#packages[@]})); then
        if [[ "$mode" == offline ]]; then
            echo "Offline: missing host packages: ${packages[*]}. Install from approved local Ubuntu package repository/cache before continuing." >&2
            return 1
        fi
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${packages[@]}"
    fi
    python3.12 -c 'import sys; assert sys.version_info[:2] == (3,12)'
    docker compose version
    systemctl enable --now docker.service
    docker info >/dev/null
}
