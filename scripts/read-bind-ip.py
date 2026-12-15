"""Parse one IPv4 bind address without executing dotenv as shell code."""
import ipaddress
import sys
from pathlib import Path

def read_bind(path):
    values = [line.split("=", 1)[1].strip() for line in Path(path).read_text().splitlines() if line.startswith("CHKPZ_BIND_IP=")]
    if not values:
        return "0.0.0.0"
    if len(values) != 1:
        raise ValueError("Duplicate CHKPZ_BIND_IP")
    return str(ipaddress.IPv4Address(values[0]))

if __name__ == "__main__":
    try:
        print(read_bind(sys.argv[1]))
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Invalid CHKPZ_BIND_IP: {exc}")
