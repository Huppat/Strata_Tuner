#!/bin/sh
# Startet den Tuner im Hintergrund und öffnet seine Weboberfläche.
# Normal: sh start.sh [Port]
# LAN:    sh start.sh --lan [Port]
# Update: sh start.sh --no-open [Port] — derselbe Neustart ohne neues Browserfenster
set -u
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PORT=8790
LAN=
NO_OPEN=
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
        --no-open)
            NO_OPEN=1
            shift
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

stop_existing() {
    # Nur diese Installation und nur der Tuner-Helfer auf dem gewünschten Port.
    # Der Strata-Modellserver auf Port 8080 wird hier nie angesprochen.
    if [ -n "$LAN" ]; then
        python3 "$HERE/start_helper.py" --url "$URL" --pidfile "$PIDFILE" \
            --root "$HERE" --port "$PORT" --lan
    else
        python3 "$HERE/start_helper.py" --url "$URL" --pidfile "$PIDFILE" \
            --root "$HERE" --port "$PORT"
    fi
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

# Ein bereits laufender Helfer wird vor dem Neustart beendet. Der Helfer prüft
# dabei Prozesspfad, Port und Modus; ein fremder Server bleibt unverändert.
if ! stop_existing; then
    echo "Der Tuner konnte nicht sicher neu gestartet werden. Details siehe oben." >&2
    exit 1
fi

# Der eigentliche Start, ohne eigenes Starter-Skript daneben:
# ohne LAN vorher die Options-Inventur auffrischen (Engine oder Quelltext könnten neu sein).
if [ -n "$LAN" ]; then
    # Im LAN-Modus soll der Helfer keine Tuning-Aktionen ausführen; die Inventur bleibt aus.
    nohup python3 "$HERE/tuner.py" --port "$PORT" --lan >>"$LOG" 2>&1 &
else
    ( cd "$HERE" && python3 extract_flags.py >/dev/null 2>&1
      exec python3 tuner.py --port "$PORT" ) >>"$LOG" 2>&1 &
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
    if [ -z "$NO_OPEN" ]; then
        open_url
    fi
else
    echo "Der Tuner startet nicht. Details: $LOG" >&2
    exit 1
fi
