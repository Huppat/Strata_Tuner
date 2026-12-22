#!/usr/bin/env python3
"""Liest nur und vergleicht: jede ID, die ein Bildschirmskript abfragt, muss in der dazugehörigen
Seite stehen. Geprüft werden beide Seiten des Tuners — die Options-Seite und die Ergebnis-Seite."""
from __future__ import annotations

import re
from pathlib import Path

BASE = Path(__file__).resolve().parent

# Das Feld entsteht erst beim Zeigen des Messlauf-Ergebnisses im selben Behälter.
OWN = {"einzelheiten"}

PAGES = (("app.js", "index.html", OWN), ("ergebnis.js", "ergebnis.html", set()))

MUSTER = r'\$\("([a-z0-9-]+)"\)|getElementById\("([a-z0-9-]+)"\)'


def prüfe(skript: str, page: str, own: set[str]) -> int:
    text = (BASE / "ui" / skript).read_text(encoding="utf-8")
    html = (BASE / "ui" / page).read_text(encoding="utf-8")
    asked = {group for pairs in re.findall(MUSTER, text) for group in pairs if group}
    existing = set(re.findall(r'id="([a-zA-Z0-9_-]+)"', html))
    # Felder, die das Skript selbst in einen Behälter schreibt, stehen nicht in der Seite:
    # `update-stop` entsteht erst beim Aufklappen der Update-Karte (app.js, Zeile 1288).
    vorhanden_im_skript = set(re.findall(r'id="([a-zA-Z0-9_-]+)"', text))
    fehlend = sorted((asked - existing - vorhanden_im_skript) - own)
    print(f"{skript}: abgefragte IDs {len(asked)}, vorhandene IDs {len(existing)} in {page}")
    print(f"  fehlt in {page}:", fehlend or "keine")
    return len(fehlend)


hit = sum(prüfe(*page) for page in PAGES)
raise SystemExit(1 if hit else 0)
