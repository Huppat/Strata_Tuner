#!/usr/bin/env python3
"""Prueft update_evaluate gegen die Fehlerantworten des Terminals: Status 7 (einander
laufend) nennt die Busy-Meldung, ein andrer Grund nennt seinen Text, gute Auskunft
bleibt ohne Fehler. Baut nichts — liest nur JSON-Antworten durch.

Auftakt: python3 check_update_busy.py
"""
from __future__ import annotations

import json

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    # 1. Status 7: das Terminal laeuft schon — der Grund heisst lauffähig, nicht Zahl
    antwort = json.dumps({"schema_version": 1, "ok": False,
                          "error": {"code": 7,
                                    "message": "another update is already running"}})
    bericht = strata_io.update_evaluate(antwort)
    if "laufend" not in str(bericht["fehler"]).lower() \
            and "running" not in str(bericht["fehler"]).lower():
        fund(f"Status 7 nennt keine Busy-Meldung: {bericht['fehler']}")
    if bericht["engine"].get("status", "") != "":
        fund("Busy-Auskunft ohne Engine-Feld")

    # 2. ein andrer Grund: der Text des Terminals steht in der Karte
    antwort = json.dumps({"schema_version": 1, "ok": False,
                          "error": {"code": 4, "message": "feed does not verify"}})
    bericht = strata_io.update_evaluate(antwort)
    if "feed does not verify" not in str(bericht["fehler"]):
        fund(f"Grund fehlt in der Karte: {bericht['fehler']}")

    # 3. gute Auskunft bleibt ohne Fehler
    bericht = strata_io.update_evaluate(json.dumps(
        {"schema_version": 1, "ok": True, "shape_engines": [], "control": {}}))
    if bericht["fehler"] is not None:
        fund(f"gute Auskunft meldet Fehler: {bericht['fehler']}")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
