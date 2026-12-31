#!/usr/bin/env python3
"""Liest nur und prüft die Datei-Arten der Katalog-Tabelle (katalog/).

Der Fehler vom 29.12.2026: in `qwen.json` und `coder.json` standen die
Allokations-Texte (`.rco-allocation.txt`) als `scherb`. Die Defektkarte zählt
Scherben als Pflicht (`tabelle.PLICHT`) und meldete die 39-KB-Textdatei mit
„the table says this file must be there — it is gone", obwohl Strata die Texte
selbst nie herunterlädt und alle anderen Kataloge sie als `beiwerk` führen.

Geprüft: jede `scherb` endet auf `.gguf` oder `.safetensors`, jede `haupt` auf
`.gguf` oder `.strata`. Dazu die Negativ-Probe: eine absichtlich gebrochene Tabelle muß die
Regel melden, sonst ist das Prüfstück blind. Kein Modellstart, kein Schreiben.

Aufruf: python3 check_katalog_arten.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent
GRUND = BASE / "katalog"

#: Welche Endung eine Art haben darf — alles andere ist ein Etikettenfehler.
#: `scherb` ist ein GGUF- oder Original-Safetensors-Schnitt, `haupt` die Startdatei
#: (GGUF oder `.strata`).
SIEHE = {"scherb": (".gguf", ".safetensors"), "haupt": (".gguf", ".strata")}


def dateien(daten: Any):
    """Jeder Datei-Satz der Tabelle (Name und Art), tief gesucht."""
    if isinstance(daten, dict):
        if daten.get("name") and daten.get("art"):
            yield daten
        for wert in daten.values():
            yield from dateien(wert)
    elif isinstance(daten, list):
        for wert in daten:
            yield from dateien(wert)


def prüfe(daten: dict[str, Any]) -> list[str]:
    """Die Etikettenfehler einer Familien-JSON: Art sagt etwas anderes als der Name."""
    fehlend = []
    for satz in dateien(daten):
        art = str(satz.get("art") or "")
        erlaubnis = SIEHE.get(art)
        if not erlaubnis:
            continue
        name = str(satz.get("name") or "")
        if not any(name.endswith(endung) for endung in erlaubnis):
            fehlend.append(f"{name}: art {art} paßt nicht — erlaubt sind {erlaubnis}")
    return fehlend


def main() -> int:
    fehler = 0
    dateien_anzahl = 0
    for pfad in sorted(GRUND.glob("*/*.json")):
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError) as fehlergrund:
            print(f"{pfad.relative_to(BASE)}: nicht lesbar ({fehlergrund})")
            fehler += 1
            continue
        treffer = prüfe(daten)
        dateien_anzahl += sum(1 for _ in dateien(daten))
        if treffer:
            print(f"{pfad.relative_to(BASE)}:")
            for trefferzeile in treffer:
                print("  ", trefferzeile)
            fehler += len(treffer)
    print(f"Datei-Sätze der Tabelle: {dateien_anzahl}, Etikettenfehler: {fehler or 'keine'}")
    # Negativ-Probe: ein Allokations-Text als Scherbe — die Regel muß melden.
    probe = {"dateien": [{"art": "scherb",
                          "name": "tensor-allocation/Probe.rco-allocation.txt"}]}
    if not prüfe(probe):
        print("Negativ-Probe bleibt ungemeldet — das Prüfstück ist blind")
        fehler += 1
    return fehler


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
