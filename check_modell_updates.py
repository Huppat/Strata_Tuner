#!/usr/bin/env python3
"""Checks `tuner.model_updates`: the installed models whose file table knows a newer
revision than the disk holds. The helper asks with it right after its restart; yes
starts the update, no points to the Models page (31.12.2026, user).

The answer must name family, build, title, the deviating files, the table's size and
the folder the older file stands in — everything the question and the install call
need. Models without a menu build stay out; a family without a table stays out.

The checker builds fake folders; nothing real is read or written.

Run: python3 check_modell_updates.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import strata_io
import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


DATEN = {"familie": "testfamilie", "titel": "Test Familie", "hersteller": {"unsloth": {
    "BAU-EINS": {"hf": "unsloth/x", "dateien": [
        {"name": "a.gguf", "art": "scherb", "bytes": 10, "sha256": "a" * 64,
         "hf": "unsloth/x"},
    ]}}}}


def main() -> int:
    # the table knows the newer file; the disk holds a checksum Control expects
    tuner.tabelle.laden = lambda familie: DATEN
    tuner.tabelle.control_variants = lambda *a, **kw: {
        "a.gguf": [{"bytes": 1, "sha256": "9" * 64}]}
    tuner.reparat_info = lambda name: ({"familie": "testfamilie", "modell": "BAU-EINS",
                                        "titel": "Test Familie"}
                                       if name == "q4-alt" else {})

    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x")
        (grund / "a.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        strata_io.models_installed = lambda: [
            {"modellname": "q4-alt", "pfade": [str(grund / "a.gguf")]},
            {"modellname": "ohne-menue", "pfade": [str(grund / "a.gguf")]}]
        antwort = tuner.model_updates()
        modelle = antwort.get("modelle") or []
        if len(modelle) != 1:
            fund(f"ein Update, aber es sind mehrere: {modelle}")
        else:
            eintrag = modelle[0]
            if (eintrag.get("modellname"), eintrag.get("familie"),
                    eintrag.get("modell")) != ("q4-alt", "testfamilie", "BAU-EINS"):
                fund(f"die Zuordnung: {eintrag}")
            if eintrag.get("dateien") != ["a.gguf"] or eintrag.get("bytes") != 10:
                fund(f"die Dateien: {eintrag}")
            if eintrag.get("ordner") != str(grund):
                fund(f"der Ordner des alten Standes: {eintrag}")

    # a family without a table image says nothing at all
    tuner.tabelle.laden = lambda familie: {}
    antwort = tuner.model_updates()
    if antwort.get("modelle"):
        fund(f"ohne Tabelle wird gemeldet: {antwort}")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
