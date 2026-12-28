#!/usr/bin/env python3
"""Die Pruef-Batterie auf einmal: alle check-Dateien nebeneinander, kompakte Meldung.

Ohne Angabe laufen alle `check_*.py` im eigenen Ordner. Mit Angabe laeuft nur ein Teil,
gewaehlt nach Namensstueck — `python3 prueflauf.py http ids` prueft also nur diese beiden
Stuecke. Die Pruefer warten meist auf Platte oder einen Helfer-Subprozess, darum laufen sie
nebeneinander statt hintereinander: auf diesem Rechner (28.12.2026) braucht die ganze
Batterie hintereinander 99 s, nebeneinander 15 s.

Ein Pruefer, der mit einem andern Code als 0 endet, gilt als Fehler; der Lauf endet dann mit
1. Gezeigt wird die letzte Ausgabezeile des Pruefers, dazu seine Laufzeit.

Aufruf: python3 prueflauf.py [namensstueck …]
"""
from __future__ import annotations

import concurrent.futures
import os
import pathlib
import subprocess
import sys
import time

WURZEL = pathlib.Path(__file__).resolve().parent


def pruefer(name: str) -> tuple[str, float, int, str]:
    """Einen Pruefer laufen lassen; die letzte Ausgabezeile gehoert zur Meldung."""
    anfang = time.time()
    try:
        ergebnis = subprocess.run([sys.executable, name], cwd=str(WURZEL),
                                  capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as fehler:
        return name, time.time() - anfang, 2, f"Start fehlgeschlagen: {fehler}"
    zeilen = (ergebnis.stdout or "").strip().splitlines()
    if not zeilen:
        zeilen = (ergebnis.stderr or "").strip().splitlines()
    dauer = time.time() - anfang
    return name, dauer, ergebnis.returncode, (zeilen[-1].strip() if zeilen else "(keine Ausgabe)")


def main() -> int:
    wahl = [wort.lower() for wort in sys.argv[1:]]
    dateien = sorted(p for p in WURZEL.glob("check_*.py")
                     if not wahl or any(wort in p.name.lower() for wort in wahl))
    if not dateien:
        print("keine Pruefer gefunden")
        return 1
    kerne = os.cpu_count() or 4
    arbeiter = max(4, min(12, kerne * 2))
    ergebnisse = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=arbeiter) as vorrat:
        for ergebnis in vorrat.map(pruefer, [p.name for p in dateien]):
            ergebnisse.append(ergebnis)
    fehler = 0
    for name, dauer, ende, zeile in sorted(ergebnisse, key=lambda e: (-e[2], e[0])):
        print(f"{'FEHLER' if ende else 'ok    '}  {dauer:5.1f}s  {name:<28}{zeile[:94]}")
        fehler += 1 if ende else 0
    print(f"{len(dateien)} Pruefer, {fehler} fehlgeschlagen")
    return 1 if fehler else 0


if __name__ == "__main__":
    raise SystemExit(main())
