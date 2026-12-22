#!/usr/bin/env python3
"""Prüft, ob die Bildschirm-Dateien keine Namen doppelt vergeben und die Sprachschicht keine
deutschen Argument-Wörter mehr benutzt.

Ein doppelter Name auf der obersten Ebene überschreibt im JavaScript den früheren: die Tabelle der
Optionen blieb leer, als die Karte für das automatische Tunen dieselbe Funktion bekam
(Lauf vom 20.12.2026, 19:55 Uhr). Geprüft wird das Bildschirm-Programm, nicht der Helfer.

Das zweite Prüfstück sieht die Aufrufe der Sprachschicht durch: `language.t` nimmt `values`,
`language_name` und `directory`. Ein Aufruf mit `werte=` läuft still durch — die Platzhalter des
Textes bleiben stehen und stehen so auf dem Bildschirm (22.12.2026: sieben solcher Stellen, gemeldet
durch das Prüfstück `messpruefung.py`, das einen Grundtext mit unversetzten `{…}`-Wörtern verglich).

Aufruf:  python3 namenspruefung.py [ordner]        (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import ast
import collections
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).parent
DATEIEN = ("ui/app.js", "ui/ergebnis.js")
MUSTER = re.compile(r"^(?:async\s+)?(?:function|class)\s+([A-Za-z_$][\w$]*)")

#: Die alten deutschen Argument-Wörter der Sprachschicht. Freie Wörter sind erlaubt: ein Aufruf wie
#: `t("text", anzahl=3)` setzt genau die Platzhalter des Textes.
VERBOTENE_WÖRTER = {"werte", "sprache_name", "schluessel", "verzeichnis", "sprache"}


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


def sprach_argumente(ordner: Path) -> list[str]:
    """Jeder Aufruf der Sprachschicht, der ein veraltetes Argument-Wort benutzt — samt Ort."""
    funde: list[str] = []
    for pfad in sorted(p for p in ordner.rglob("*.py") if "__pycache__" not in p.parts):
        astz = ast.parse(pfad.read_text(encoding="utf-8"))
        for knoten in ast.walk(astz):
            if not isinstance(knoten, ast.Call):
                continue
            name = (knoten.func.attr if isinstance(knoten.func, ast.Attribute)
                    else getattr(knoten.func, "id", ""))
            if name != "t":
                continue
            for kw in knoten.keywords:
                if kw.arg in VERBOTENE_WÖRTER:
                    ort = kw.value.lineno if kw.value is not None else knoten.lineno
                    funde.append(f"{pfad.name}:{ort}: {kw.arg}= in {name}(…) — die Platzhalter "
                                 f"des Textes bleiben dann unversetzt stehen")
    return funde


def main() -> int:
    anfang = Path(sys.argv[1]) if len(sys.argv) > 1 else WURZEL
    funde = 0
    for relativ in DATEIEN:
        for name, orte in doppelte_namen(anfang / relativ):
            print(f"{relativ}: {name} zweimal in Zeile {', '.join(map(str, orte))}")
            funde += 1
    for grund in sprach_argumente(anfang):
        print(grund)
        funde += 1
    if funde:
        print(f"Funde: {funde}")
        return 1
    print("Funde: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
