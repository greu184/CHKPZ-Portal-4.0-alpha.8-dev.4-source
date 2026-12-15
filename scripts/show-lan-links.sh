#!/usr/bin/env bash
set -euo pipefail
bind=$1; port=$2
if [[ "$bind" == 0.0.0.0 ]]; then
    echo "Available host IPv4 addresses (use the VM LAN IP, not Docker bridge):"
    ip -4 -o addr show scope global | awk -v port="$port" '{split($4,a,"/"); print $2 ": http://" a[1] ":" port "/"}'
else
    echo "Portal: http://$bind:$port/"
fi
echo "Diagnostics: /health and /ready"
echo "HTTP test deployment: use trusted LAN only, no internet forwarding."
