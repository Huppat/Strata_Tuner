#!/bin/sh
# Den Strata-Tuner starten. Er braucht nur Python 3, keine zusätzlichen Pakete.
cd "$(dirname "$0")"
PORT=${1:-8790}
python3 extract_flags.py >/dev/null 2>&1      # die Options-Inventur auffrischen, wenn Engine oder Quelltext neu sind
exec python3 tuner.py --port "$PORT"
