#!/usr/bin/env python3
"""Prüft die Startdateien der Modellseite: welche Dateien zu einem Modell gehören und was ein
Start anfassen darf.

Der Benutzer-Wunsch vom 27.12.2026: installierte Modelle bekommen auf der Modellseite einen
Start-Knopf; hat ein Modell mehrere Startdateien, sind die auszuwählen — nur die passenden zu
diesem Modell. Gefälscht wird nichts gestartet: `new_start` wird nur aufgezeichnet.

Aufruf: python3 check_startdateien.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io
import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    with tempfile.TemporaryDirectory() as ordner:
        wurzel = Path(ordner)
        install = wurzel / "install"
        install.mkdir()
        (install / "strata-eins.json").write_text(json.dumps({"port": 8080}), encoding="utf-8")

        grund_configs = strata_io.configs
        grund_records = strata_io._install_records
        grund_dienende = strata_io._dienende_modellnamen
        grund_ordner = strata_io.INSTALL_FOLDER
        grund_start = strata_io.new_start

        def configs(additional=None):
            return [
                {"pfad": "/lauf/a.json", "anzeige": "A", "port": 8080, "laeuft": True,
                 "modell": "mit-zwei"},
                {"pfad": "/lauf/b.json", "anzeige": "B", "port": 8081, "laeuft": False,
                 "modell": "mit-zwei"},
                {"pfad": "/lauf/x.json", "anzeige": "X", "port": 8080, "laeuft": False,
                 "modell": "ein-anderes"},
                {"pfad": "", "anzeige": "ohne Lauf-Config", "port": None, "laeuft": False,
                 "modell": "nur-installation"},
            ]

        strata_io.configs = configs
        strata_io._install_records = lambda: {
            "mit-zwei": {"_datei": "mit-zwei"},
            "nur-installation": {"_datei": "eins"},
            "ganz-ohne": {"_datei": "fehlt"},
        }
        strata_io._dienende_modellnamen = lambda: {"mit-zwei"}
        strata_io.INSTALL_FOLDER = install
        try:
            # 1. Die Auskunft: jede Startdatei nur bei ihrem Modell, die Installationsdatei
            #    als einzige Datei, wenn keine Lauf-Config dazugehört.
            stand = tuner.model_startdateien()
            if sorted(stand["modelle"]) != ["ganz-ohne", "mit-zwei", "nur-installation"]:
                fund(f"nicht alle Modelle stehen da: {sorted(stand['modelle'])}")
            zwei = stand["modelle"]["mit-zwei"]
            if [k["pfad"] for k in zwei] != ["/lauf/a.json", "/lauf/b.json"]:
                fund(f"die Startdateien des Modells stimmen nicht: {zwei}")
            if not zwei[0]["laeuft"]:
                fund("die laufende Startdatei ist nicht als laufend gemerkt")
            if [k["pfad"] for k in stand["modelle"]["nur-installation"]] \
                    != [str(install / "strata-eins.json")]:
                fund("die Installationsdatei fehlt als einzige Startdatei")
            if stand["modelle"]["ganz-ohne"]:
                fund("ein Modell ohne jede Datei bekommt eine vorgestellt")
            if stand["dienende"] != ["mit-zwei"]:
                fund(f"das dienende Modell fehlt: {stand['dienende']}")

            # 2. Der Start: eine fremde Datei wird abgelehnt, die eigene Datei startet auf
            #    ihrem Port — und nichts wird wirklich gestartet.
            aufgerufen: list = []

            def neuer_start(*, config, port, force, reporter=None):
                aufgerufen.append({"config": config, "port": port, "force": force})
                return {"ok": True, "fehler": ""}

            strata_io.new_start = neuer_start
            bericht = tuner.model_dienen("mit-zwei", "/lauf/fremd.json")
            if "fehler" not in bericht:
                fund("die fremde Datei wurde durchgelassen")
            if aufgerufen:
                fund("bei der fremden Datei wurde trotzdem gestartet")
            bericht = tuner.model_dienen("mit-zwei", "/lauf/b.json")
            if not (bericht.get("ok") and aufgerufen
                    and aufgerufen[-1]["config"] == "/lauf/b.json"
                    and aufgerufen[-1]["port"] == 8081 and aufgerufen[-1]["force"]):
                fund(f"der Start lief falsch: {bericht} {aufgerufen}")
        finally:
            strata_io.configs = grund_configs
            strata_io._install_records = grund_records
            strata_io._dienende_modellnamen = grund_dienende
            strata_io.INSTALL_FOLDER = grund_ordner
            strata_io.new_start = grund_start

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
