#!/usr/bin/env python3
"""Prüft, ob die Bildschirm-Dateien keine Namen doppelt vergeben und die Sprachschicht keine
deutschen Argument-Wörter mehr benutzt.

Ein doppelter Name auf der obersten Ebene überschreibt im JavaScript den früheren: die Tabelle der
Optionen blieb leer, als die Karte für das automatische Tunen dieselbe Funktion bekam
(Lauf vom 20.12.2026, 19:55 Uhr). Geprüft wird das Bildschirm-Programm, nicht der Helfer.

Das zweite Prüfstück sieht die Aufrufe der Sprachschicht durch: `language.t` nimmt `values`,
`language_name` und `directory`. Ein Aufruf mit `werte=` läuft still durch — die Platzhalter des
Textes bleiben stehen und stehen so auf dem Bildschirm (22.12.2026: sieben solcher Stellen, gemeldet
durch das Prüfstück `check_measurement.py`, das einen Grundtext mit unversetzten `{…}`-Wörtern verglich).

Aufruf:  python3 check_names.py [ordner]        (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import ast
import collections
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).parent
FILES = ("ui/app.js", "ui/ergebnis.js", "ui/models.js")
PATTERN = re.compile(r"^(?:async\s+)?(?:function|class)\s+([A-Za-z_$][\w$]*)")

#: Die alten deutschen Argument-Wörter der Sprachschicht. Freie Wörter sind erlaubt: ein Aufruf wie
#: `t("text", anzahl=3)` setzt genau die Platzhalter des Textes.
FORBIDDEN_WORDS = {"werte", "sprache_name", "schluessel", "verzeichnis", "sprache"}


def duplicate_names(path: Path) -> list[tuple[str, list[int]]]:
    """Die Namen auf der obersten Datei-Ebene, die zweimal definiert sind, samt Zeilen."""
    if not path.is_file():
        raise SystemExit(f"keine Datei: {path}")
    place: dict[str, list[int]] = collections.defaultdict(list)
    for nr, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        hits = PATTERN.match(line.strip())
        if hits:
            place[hits.group(1)].append(nr)
    return sorted((name, orte) for name, orte in place.items() if len(orte) > 1)


def language_arguments(folder: Path) -> list[str]:
    """Jeder Aufruf der Sprachschicht, der ein veraltetes Argument-Wort benutzt — samt Ort."""
    findings: list[str] = []
    for path in sorted(p for p in folder.rglob("*.py") if "__pycache__" not in p.parts):
        astz = ast.parse(path.read_text(encoding="utf-8"))
        for nodes in ast.walk(astz):
            if not isinstance(nodes, ast.Call):
                continue
            name = (nodes.func.attr if isinstance(nodes.func, ast.Attribute)
                    else getattr(nodes.func, "id", ""))
            if name != "t":
                continue
            for kw in nodes.keywords:
                if kw.arg in FORBIDDEN_WORDS:
                    ort = kw.value.lineno if kw.value is not None else nodes.lineno
                    findings.append(f"{path.name}:{ort}: {kw.arg}= in {name}(…) — die Platzhalter "
                                 f"des Textes bleiben dann unversetzt stehen")
    return findings


def main() -> int:
    beginning = Path(sys.argv[1]) if len(sys.argv) > 1 else WURZEL
    findings = 0
    for relativ in FILES:
        for name, orte in duplicate_names(beginning / relativ):
            print(f"{relativ}: {name} zweimal in Zeile {', '.join(map(str, orte))}")
            findings += 1
    for reason in language_arguments(beginning):
        print(reason)
        findings += 1
    if findings:
        print(f"Funde: {findings}")
        return 1
    print("Funde: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
