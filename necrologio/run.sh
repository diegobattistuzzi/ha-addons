#!/usr/bin/with-contenv bashio
set -euo pipefail

echo "[necrologi-addon] Avvio servizio..."
exec python3 -B -u /app/src/main.py
