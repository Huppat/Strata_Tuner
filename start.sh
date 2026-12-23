#!/bin/sh
# Startet den Tuner im Hintergrund und öffnet seine Weboberfläche.
set -u
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PORT=${1:-8790}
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

if reachable; then
    if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$URL" >/dev/null 2>&1 &
    else
        echo "Strata Tuner: $URL"
    fi
    exit 0
fi

nohup sh "$HERE/anlassen.sh" "$PORT" >>"$LOG" 2>&1 &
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
    if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$URL" >/dev/null 2>&1 &
    else
        echo "Strata Tuner: $URL"
    fi
else
    echo "Der Tuner startet nicht. Details: $LOG" >&2
    exit 1
fi
