#!/bin/sh
# Nach einem Stop den Tuner-Helfer ohne erneute Inventur-Extraktion starten.
# Normal: sh reconnect.sh [Port]
# LAN:    sh reconnect.sh --lan [Port]
set -eu
cd "$(dirname "$0")"
PORT=8790
LAN=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --lan)
            LAN=--lan
            shift
            ;;
        --port)
            [ "$#" -ge 2 ] || exit 2
            PORT=$2
            shift 2
            ;;
        *)
            PORT=$1
            shift
            ;;
    esac
done
if [ -n "$LAN" ]; then
    exec python3 tuner.py --port "$PORT" --lan
fi
exec python3 tuner.py --port "$PORT"
