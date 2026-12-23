#!/bin/sh
# Den Strata-Tuner starten. Er braucht nur Python 3, keine zusätzlichen Pakete.
# Normal: sh anlassen.sh [Port]
# LAN:    sh anlassen.sh --lan [Port]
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
    # Die Inventur schreibt data/inventur.json. Im LAN-Modus soll der Helfer
    # keine Tuning-Aktionen ausführen; deshalb bleibt dieser Schritt aus.
    exec python3 tuner.py --port "$PORT" --lan
fi
python3 extract_flags.py >/dev/null 2>&1      # die Options-Inventur auffrischen, wenn Engine oder Quelltext neu sind
exec python3 tuner.py --port "$PORT"
