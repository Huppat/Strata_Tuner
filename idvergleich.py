#!/usr/bin/env python3
"""Liest nur und vergleicht: jede ID, die ein Bildschirmskript abfragt, muss in der dazugehörigen
Seite stehen. Geprüft werden beide Seiten des Tuners — die Options-Seite und die Ergebnis-Seite."""
from __future__ import annotations

import re
from pathlib import Path

BASE = Path(__file__).resolve().parent

# Das Feld entsteht erst beim Zeigen des Messlauf-Ergebnisses im selben Behälter.
EIGEN = {"einzelheiten"}

SEITEN = (("app.js", "index.html", EIGEN), ("ergebnis.js", "ergebnis.html", set()))

MUSTER = r'\$\("([a-z0-9-]+)"\)|getElementById\("([a-z0-9-]+)"\)'


def prüfe(skript: str, seite: str, eigene: set[str]) -> int:
    text = (BASE / "ui" / skript).read_text(encoding="utf-8")
    html = (BASE / "ui" / seite).read_text(encoding="utf-8")
    abgefragt = {gruppe for paare in re.findall(MUSTER, text) for gruppe in paare if gruppe}
    vorhandene = set(re.findall(r'id="([a-zA-Z0-9_-]+)"', html))
    # Felder, die das Skript selbst in einen Behälter schreibt, stehen nicht in der Seite:
    # `update-stop` entsteht erst beim Aufklappen der Update-Karte (app.js, Zeile 1288).
    vorhanden_im_skript = set(re.findall(r'id="([a-zA-Z0-9_-]+)"', text))
    fehlend = sorted((abgefragt - vorhandene - vorhanden_im_skript) - eigene)
    print(f"{skript}: abgefragte IDs {len(abgefragt)}, vorhandene IDs {len(vorhandene)} in {seite}")
    print(f"  fehlt in {seite}:", fehlend or "keine")
    return len(fehlend)


fund = sum(prüfe(*seite) for seite in SEITEN)
raise SystemExit(1 if fund else 0)
