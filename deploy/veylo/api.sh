#!/bin/sh
set -eu
[ "${VEYLO_ENV:-}" = production ] && [ "${VEYLO_TARGET:-}" = "$1" ] || exit 1
shift
# Reject missing, wildcard, and catch-all trust before parsing forwarded addresses.
python -IB - <<'PY'
import ipaddress
import os
try:
    for address in os.environ["FORWARDED_ALLOW_IPS"].split(","):
        network = ipaddress.ip_network(address.strip())
        if not network.prefixlen:
            raise ValueError
except (KeyError, ValueError):
    raise SystemExit("Expected explicit trusted proxy addresses or subnets")
PY
exec "$@"
