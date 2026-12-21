#!/bin/sh
# Nach einem Stop den Tuner-Helfer ohne erneute Inventur-Extraktion starten.
set -eu
cd "$(dirname "$0")"
PORT=${1:-8790}
exec python3 tuner.py --port "$PORT"
