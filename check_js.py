#!/usr/bin/env python3
"""Prueft die Bildschirm-Skriete auf Syntax (29.12.2026, Benutzer: das Modelle-Bild war leer —
ein Kommentar in models.js ohne // brachte einen Bruch, und die Batterie sah ihn nicht, weil
kein Prüfer die Skriete las). node --check liest jedes ui/*.js; ohne node auf dem Rechner
überspringt der Prüfer und sagt es."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
FEHLER = 0


def main() -> int:
    global FEHLER
    node = shutil.which("node")
    if not node:
        print("kein node auf diesem Rechner — Überspringen")
        return 0
    for skript in sorted((BASE / "ui").glob("*js")):
        lauf = subprocess.run([node, "--check", str(skript)],
                              capture_output=True, text=True, timeout=60)
        if lauf.returncode != 0:
            FEHLER += 1
            print(f"Fund: {skript.name}: {lauf.stderr.strip().splitlines()[-1:]}")
    print(f"Skriete geprüft, Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
