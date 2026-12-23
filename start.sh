#!/bin/sh
# Startet den Tuner im Hintergrund und öffnet seine Weboberfläche.
# Normal: sh start.sh [Port]
# LAN:    sh start.sh --lan [Port]
set -u
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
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
URL="http://127.0.0.1:$PORT"
LOG="$HERE/strata-tuner.log"
PIDFILE="$HERE/strata-tuner.pid"

reachable() {
    python3 - "$URL" <<'PY'
import sys
import urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=1) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

lan_reachable() {
    python3 - "$URL/api/lan/state" <<'PY'
import json
import sys
import urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=1) as response:
        data = json.loads(response.read().decode("utf-8"))
    sys.exit(0 if data.get("lan_modus") is True else 1)
except Exception:
    sys.exit(1)
PY
}

lan_urls() {
    python3 - "$HERE" "$PORT" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import lan_discovery
for address in lan_discovery.local_ipv4():
    print(f"Strata-Tuner (LAN): http://{address}:{sys.argv[2]}/")
PY
}

open_url() {
    if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$URL" >/dev/null 2>&1 &
    else
        echo "Strata Tuner: $URL"
    fi
    if [ -n "$LAN" ]; then
        lan_urls
    fi
}

if reachable; then
    if [ -n "$LAN" ] && ! lan_reachable; then
        echo "Auf Port $PORT läuft bereits ein lokaler Tuner. Für LAN einen anderen Port verwenden." >&2
        exit 1
    fi
    open_url
    exit 0
fi

if [ -n "$LAN" ]; then
    nohup sh "$HERE/anlassen.sh" --port "$PORT" --lan >>"$LOG" 2>&1 &
else
    nohup sh "$HERE/anlassen.sh" --port "$PORT" >>"$LOG" 2>&1 &
fi
echo "$!" >"$PIDFILE"

# Auf den Helfer warten, ohne eine bereits laufende Engine anzufassen.
count=0
while [ "$count" -lt 10 ]; do
    if reachable; then
        break
    fi
    sleep 1
    count=$((count + 1))
done

if reachable; then
    open_url
else
    echo "Der Tuner startet nicht. Details: $LOG" >&2
    exit 1
fi
