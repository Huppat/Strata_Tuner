#!/usr/bin/env python3
"""Checks the record of the last install run (31.12.2026, user: an update that stopped
halfway left no word on the page — the answer line lived in memory only and was gone
after the helper restarted).

The tuner keeps the run on the disk: its answer, the tail of its protocol, and a marker
for a run that was cut short by the helper's own restart. The next start reads it back
into the install state, which the Models page renders as its answer line.

Run: python3 check_install_letzter.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    with tempfile.TemporaryDirectory() as haus:
        tuner.ZULETZT_DATEN = Path(haus) / "daten" / "zuletzt_gelaufen.json"

        # a stopped run: the helper's restart left it there, the next start says so
        tuner.INSTALL.update({"laufend": False, "familie": "testfamilie", "modell": "BAU",
                              "titel": "Test · BAU", "protokoll": "line 1\nline 2",
                              "meldung": "", "status": -1, "pausiert": False})
        tuner._zuletzt_schreiben(unterbrochen=True)
        if not tuner.ZULETZT_DATEN.is_file():
            fund("der letzte Lauf bleibt nicht auf der Platte stehen")

        leer = dict(tuner.INSTALL)
        tuner.INSTALL.update({"laufend": False, "familie": "", "modell": "", "titel": "",
                              "protokoll": "", "meldung": "", "status": None,
                              "fortschritt": None, "fertig_am": 0.0, "beginn_am": 0.0,
                              "pausiert": False})
        tuner._zuletzt_lesen()
        if tuner.INSTALL["titel"] != "Test · BAU":
            fund("der unterbrochene Lauf wird nicht gelesen")
        if "Test · BAU" not in str(tuner.INSTALL["meldung"]):
            fund(f"die Antwort auf den unterbrochenen Lauf: {tuner.INSTALL['meldung']}")
        if "line 2" not in tuner.INSTALL["protokoll"]:
            fund(f"das Protokoll: {tuner.INSTALL['protokoll']}")
        if not tuner.INSTALL["fertig_am"]:
            fund("der unterbrochene Lauf hat kein Ende")

        # a finished run: its own answer wins, and no restart wording
        tuner.INSTALL.update({"laufend": False, "familie": "testfamilie", "modell": "BAU",
                              "titel": "Test · BAU", "protokoll": "", "meldung": "done",
                              "status": 0, "pausiert": False})
        tuner._zuletzt_schreiben()
        tuner.INSTALL.update(leer)
        tuner.INSTALL.update({"laufend": False, "pausiert": False, "meldung": "",
                              "status": None, "titel": ""})
        tuner._zuletzt_lesen()
        if tuner.INSTALL["meldung"] != "done" or tuner.INSTALL["status"] != 0:
            fund(f"der beendete Lauf: {tuner.INSTALL['meldung']}")

        # an angehaltener Lauf (Resume-Knopf) überdeckt den letzten Lauf
        tuner.INSTALL.update({"laufend": False, "pausiert": True, "meldung": "paused",
                              "titel": "Test · BAU"})
        tuner._zuletzt_lesen()
        if tuner.INSTALL["meldung"] != "paused":
            fund("der angehaltene Lauf wird überdeckt")

        # without the file: nothing at all
        tuner.ZULETZT_DATEN.unlink()
        tuner.INSTALL.update({"laufend": False, "pausiert": False, "meldung": "", "titel": ""})
        tuner._zuletzt_lesen()
        if tuner.INSTALL["meldung"] or tuner.INSTALL["titel"]:
            fund("ohne Datei wird ein Lauf gemeldet")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
