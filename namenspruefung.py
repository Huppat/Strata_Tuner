#!/usr/bin/env python3
"""Prüft, ob die beiden Bildschirm-Dateien keine Namen doppelt vergeben.

Ein doppelter Name auf der obersten Ebene überschreibt im JavaScript den früheren: die Tabelle der
Optionen blieb leer, als die Karte für das automatische Tunen dieselbe Funktion bekam
(Lauf vom 20.12.2026, 19:55 Uhr). Geprüft wird das Bildschirm-Programm, nicht der Helfer.

Aufruf:  python3 namenspruefung.py [ordner]        (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import collections
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).parent
DATEIEN = ("ui/app.js", "ui/ergebnis.js")
MUSTER = re.compile(r"^(?:async\s+)?(?:function|class)\s+([A-Za-z_$][\w$]*)")


def doppelte_namen(pfad: Path) -> list[tuple[str, list[int]]]:
    """Die Namen auf der obersten Datei-Ebene, die zweimal definiert sind, samt Zeilen."""
    if not pfad.is_file():
        raise SystemExit(f"keine Datei: {pfad}")
    stellen: dict[str, list[int]] = collections.defaultdict(list)
    for nr, zeile in enumerate(pfad.read_text(encoding="utf-8").splitlines(), 1):
        treffer = MUSTER.match(zeile.strip())
        if treffer:
            stellen[treffer.group(1)].append(nr)
    return sorted((name, orte) for name, orte in stellen.items() if len(orte) > 1)


def main() -> int:
    anfang = Path(sys.argv[1]) if len(sys.argv) > 1 else WURZEL
    funde = 0
    for relativ in DATEIEN:
        for name, orte in doppelte_namen(anfang / relativ):
            print(f"{relativ}: {name} zweimal in Zeile {', '.join(map(str, orte))}")
            funde += 1
    if funde:
        print(f"Funde: {funde}")
        return 1
    print("Funde: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
