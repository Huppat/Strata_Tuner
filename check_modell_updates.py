#!/usr/bin/env python3
"""Checks `tuner.model_updates`: the installed models whose file table knows a newer
revision than the disk holds. The helper asks with it right after its restart; yes
starts the update, no points to the Models page (31.12.2026, user). Since 31.12.2026
the Models page answers too: every family folder is compared on its own.

Scenarios: an older revision only on disk — the entry offers both update ways
(`aktuell` false, `ordner` names where the older file stands). A current folder and
an older folder beside it — the entry keeps the note only (`aktuell` true,
`alt_ordner` names the older track). A current disk without older files — nothing.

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

    # 1. the older revision only: both ways open, the folder is the model's own
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "testfamilie"
        grund.mkdir()
        (grund / "a.gguf").write_bytes(b"x")
        (grund / "a.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        strata_io.models_installed = lambda: [
            {"modellname": "q4-alt", "pfade": [str(grund / "a.gguf")]},
            {"modellname": "ohne-menue", "pfade": [str(grund / "a.gguf")]}]
        strata_io.modell_ordner_lesen = lambda: []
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
            if eintrag.get("ordner") != str(grund) or eintrag.get("aktuell"):
                fund(f"der Update-Weg: {eintrag}")
            if eintrag.get("alt_ordner"):
                fund(f"die Spur der alten Fassung, obwohl nirgends aktuell: {eintrag}")

        # 2. the current file in the model's own folder, the older one in a chosen folder:
        #    note only — `alt_ordner` names the older track, no update is asked for
        (grund / "a.gguf").write_bytes(b"x")
        (grund / "a.gguf.done").write_text("sha256 " + "a" * 64 + "\n")
        alt = Path(haus) / "andere-platte" / "testfamilie"
        alt.mkdir(parents=True)
        (alt / "a.gguf").write_bytes(b"x")
        (alt / "a.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        strata_io.modell_ordner_lesen = lambda: [str(Path(haus) / "andere-platte")]
        antwort = tuner.model_updates()
        modelle = antwort.get("modelle") or []
        if len(modelle) != 1:
            fund(f"die Altspur fehlt: {modelle}")
        else:
            eintrag = modelle[0]
            if not eintrag.get("aktuell") or eintrag.get("alt_ordner") != [str(alt)]:
                fund(f"die Altspur wird nicht gemeldet: {eintrag}")

        # 3. only the current file on disk: nothing to say at all
        strata_io.modell_ordner_lesen = lambda: []
        if tuner.model_updates().get("modelle"):
            fund("bei aktuellem Stand wird gemeldet")

    # a family without a table image says nothing at all
    tuner.tabelle.laden = lambda familie: {}
    antwort = tuner.model_updates()
    if antwort.get("modelle"):
        fund(f"ohne Tabelle wird gemeldet: {antwort}")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
