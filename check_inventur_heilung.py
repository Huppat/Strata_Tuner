#!/usr/bin/env python3
"""Prüft die Heilung einer dünnen Inventur (29.12.2026: die --mtp-Falschkarte).

Rechner ohne Quelltext-Checkout und ohne volle Inventur kennen nur, was die Engine-Hilfe
nennt — die 0.1.94 nennt `--mtp` nicht, obwohl sie es annimmt. `extract_flags` mischt in
dem Fall die mitgebrachte Inventur von GitHub unter. Der Prüfer legt beides als Kunststück
daneben: es läuft kein echtes Netzwerk.

Aufruf: python3 check_inventur_heilung.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import extract_flags

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    # 1. Dünne und volle Inventur unterscheiden.
    duenn = {"qwen": {"--spec": {"help": ["x"]}}}
    voll = {"qwen": {"--mtp": {"accepted_by_source": True}},
            "engines": [{"build": "0.1.94"}]}
    if extract_flags._kennt_annahme(duenn):
        fund("eine dünne Inventur gilt als voll")
    if not extract_flags._kennt_annahme(voll):
        fund("eine volle Inventur gilt als dünn")

    # 2. Mischen: Fehlendes wird ganz übernommen, die eigene Auskunft bleibt stehen.
    neu = {"qwen": {"--spec": {"help": ["eigene"]}}}
    extract_flags._mische_bestand(voll, neu)
    if not neu["qwen"]["--mtp"].get("accepted_by_source"):
        fund("der fehlende Eintrag wurde nicht übernommen")
    if neu["qwen"]["--spec"]["help"] != ["eigene"]:
        fund("die eigene Auskunft wurde überschrieben")

    # 3. Der Lauf: dünne Datei auf der Platte, Kunststück von GitHub — danach steht die
    #    Annahme im gemerkten Bestand.
    with tempfile.TemporaryDirectory() as temporar:
        ort = Path(temporar)
        echt_out = extract_flags.OUT
        echt_mit = extract_flags._mitgebrachte_bestand
        extract_flags.OUT = ort / "inventur.json"
        extract_flags.OUT.write_text(json.dumps(duenn), encoding="utf-8")
        extract_flags._mitgebrachte_bestand = lambda: {
            "qwen": {"--mtp": {"accepted_by_source": True, "source_doc": "doc"}}}
        try:
            ergebnis: dict = {"qwen": {"--spec": {"help": ["eigene"]}}}
            extract_flags.keep_the_old_bestand(ergebnis)
        finally:
            extract_flags.OUT = echt_out
            extract_flags._mitgebrachte_bestand = echt_mit
        if not ergebnis["qwen"].get("--mtp", {}).get("accepted_by_source"):
            fund("die mitgebrachte Inventur wurde nicht untergemischt")
        if ergebnis["qwen"]["--spec"]["help"] != ["eigene"]:
            fund("die eigene Auskunft blieb nicht stehen")

    # 4. Ohne Netz: der Lauf bleibt brauchbar (None wird ignitiert, kein Absturz).
    with tempfile.TemporaryDirectory() as temporar:
        ort = Path(temporar)
        echt_out = extract_flags.OUT
        echt_mit = extract_flags._mitgebrachte_bestand
        extract_flags.OUT = ort / "inventur.json"
        extract_flags.OUT.write_text(json.dumps(duenn), encoding="utf-8")
        extract_flags._mitgebrachte_bestand = lambda: None
        try:
            ergebnis2: dict = {"qwen": {"--spec": {"help": ["eigene"]}}}
            extract_flags.keep_the_old_bestand(ergebnis2)
        finally:
            extract_flags.OUT = echt_out
            extract_flags._mitgebrachte_bestand = echt_mit
        if list(ergebnis2["qwen"]) != ["--spec"]:
            fund("ohne Netz blieb der Lauf nicht unverändert")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
