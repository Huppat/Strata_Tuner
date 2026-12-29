#!/usr/bin/env python3
"""Prueft den gemeinsamen Prozessgruppen-Abschalter `strata_io.prozess_anhalten`.

Der Helper steckt in einer abgekoppelten Prozessgruppe laufende Prozesse weg: erst SIGTERM
(trifft auch die Kinder), nach einer Frist SIGKILL. Pause und Engine-Stop rufen ihn statt zwei
gleicher Codeblöcke. Der Pruefer laesft echte Kindprozesse in einer eigenen Gruppe
(`start_new_session`): ein normaler, ein SIGTERM-Blockierer und ein schon beendeter.

Aufruf: python3 check_prozess_anhalten.py
"""
from __future__ import annotations

import subprocess
import time

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


import strata_io


def main() -> int:
    # 1. Normalpfad: ein Prozess, der SIGTERM annimmt, geht per SIGTERM weg (kein SIGKILL noetig).
    proc = subprocess.Popen(["sleep", "300"], start_new_session=True)
    strata_io.prozess_anhalten(proc, 5)
    if proc.poll() is None:
        fund("SIGTERM-Prozess wurde nicht beendet")

    # 2. Fehlerpfad: ein Prozess, der SIGTERM ignoriert, muss nach der Frist per SIGKILL weichen.
    proc = subprocess.Popen(
        ["python3", "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
         "time.sleep(300)"], start_new_session=True)
    time.sleep(0.4)
    strata_io.prozess_anhalten(proc, 2)
    # der Helper schickt nur SIGKILL und reapet nicht selbst (bei Pause/Stop reapet ein anderer
    # Strang) — hier einsammeln und pruefen, dass der Blockierer wirklich tot ist.
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        fund("SIGTERM-Blockierer wurde nicht per SIGKILL beendet")
    if proc.poll() is None:
        fund("SIGTERM-Blockierer ist nach SIGKILL noch da")

    # 3. Rand: ein schon beendeter Prozess darf weder haengen noch werfen.
    proc = subprocess.Popen(["true"], start_new_session=True)
    proc.wait()
    try:
        strata_io.prozess_anhalten(proc, 2)
    except Exception as exc:                            # noqa: BLE001 - der Helper soll nicht werfen
        fund(f"beendeter Prozess wirft: {exc}")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
