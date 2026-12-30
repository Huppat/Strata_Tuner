#!/usr/bin/env python3
"""Prueft die Rueckmeldung ueber eine fremde Hauptdatei in einer Config.

Zwei Stuecke: die Detail-Angabe aus `strata_io` (welche Config auf welche fremde Datei zeigt und
was der Katalog stattdessen erwartet) und der Bericht des Helfers (`tuner.check_model`, dazu die
Menue-Pforte). Die Pruefung laeuft in Tempordnern: keine echte Strata-Installation, kein Download,
kein Modellstart, kein Config-Schreiben ausserhalb des Tempordners.

Anlass (29.12.2026, Benutzer): die Ornith-Config zeigte wochenlang auf die Qwen3.6-Datei, die
Prüfung meldete nur eine fehlende Katalogdatei, aber kein Reparatur-Feld.

Aufruf: python3 check_haupt_datei.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


import strata_io
import tuner
import tabelle


def aufbau(grund: Path) -> tuple[Path, Path, Path]:
    """Tempordner mit einer Config, die auf eine fremde .gguf zeigt, und der Katalog-Liste dazu."""
    config = grund / "strata-test.json"
    fremd = grund / "models" / "qwen-andere.gguf"
    fremd.parent.mkdir(parents=True)
    fremd.write_bytes(b"andere")                       # Groesse passt nicht zur Soll-Liste
    config.write_text(json.dumps({"args": ["--native", str(fremd)]}), encoding="utf-8")
    soll = {"art": "haupt", "name": "Ornith.gguf", "bytes": 9_999_999,
            "sha256": "a" * 64, "hf": "ornith-ai/Ornith-GGUF"}
    katalog = {"hersteller": {"strata-pack": {"T1": {"dateien": [soll]}}}}
    return config, fremd, katalog


def detail_und_ruhe() -> None:
    """Die fremde Datei wird benannt ( samt Soll-Datei und Groeesse); eine passende Datei und ein
    toter Pfad ergeben keine Meldung — die Pfadprüfung meldet den toten Pfad."""
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        config, fremd, katalog = aufbau(grund)
        grund_laden = strata_io.tabelle.laden
        grund_dateien = strata_io._dateien_eines_modells
        try:
            strata_io.tabelle.laden = lambda familie: katalog
            strata_io._dateien_eines_modells = lambda name: [config]

            treffer = strata_io.haupt_datei_abweichung_detail("test", "fam", "T1")
            if len(treffer) != 1:
                fund(f"die fremde Hauptdatei wird nicht benannt: {treffer}")
            else:
                eintrag = treffer[0]
                if eintrag.get("pfad") != str(fremd) or eintrag.get("datei") != str(config):
                    fund(f"die Meldung nennt nicht die Stelle: {eintrag}")
                if eintrag.get("soll") != ["Ornith.gguf"]:
                    fund(f"die erwartete Katalogdatei fehlt in der Meldung: {eintrag}")
                if eintrag.get("bytes") != 9_999_999:
                    fund(f"die erwartete Groeesse fehlt in der Meldung: {eintrag}")
                if eintrag.get("hf") != "ornith-ai/Ornith-GGUF":
                    fund(f"der Katalog-Herkunft fehlt in der Meldung: {eintrag}")

            # Negativ-Probe 1: die passende Datei — nichts darf gemeldet werden.
            echt = grund / "models" / "Ornith.gguf"
            echt.write_bytes(b"x" * 9_999_999)
            config.write_text(json.dumps({"args": ["--native", str(echt)]}), encoding="utf-8")
            if strata_io.haupt_datei_abweichung_detail("test", "fam", "T1"):
                fund("die passende Katalogdatei wird als fremd gemeldet")

            # Negativ-Probe 2: toter Pfad — hier entscheidet die Pfadberichtigung, nicht diese.
            config.write_text(json.dumps({"args": ["--native", str(grund / "weg.gguf")]}),
                              encoding="utf-8")
            if strata_io.haupt_datei_abweichung_detail("test", "fam", "T1"):
                fund("ein toter Pfad wird als fremde Hauptdatei gemeldet")
        finally:
            strata_io.tabelle.laden = grund_laden
            strata_io._dateien_eines_modells = grund_dateien


def menue_und_bericht() -> None:
    """Der Helfer meldet die fremde Datei im Check-Bericht und setzt das Fehl-Urteil; ein Name ohne
    Menue bleibt stumm, weil keine Katalog-Pruefung entscheidet."""
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        config, _fremd, katalog = aufbau(grund)
        menue = {"fam": {"name": "test", "title": "Test",
                         "bauten": [{"size": "T1", "weg": "strata"}]}}
        grund_laden = strata_io.tabelle.laden
        grund_dateien = strata_io._dateien_eines_modells
        grund_menue = tuner.models_menu_cached
        grund_heilung = tuner._heilung_ohne_download
        grund_start = strata_io.model_start_check
        grund_abgleich = tabelle.abgleich
        try:
            strata_io.tabelle.laden = lambda familie: katalog
            strata_io._dateien_eines_modells = lambda name: [config]
            tuner.models_menu_cached = lambda: menue
            tuner._heilung_ohne_download = lambda name: None
            strata_io.model_start_check = lambda name: {
                "modell": name, "befund": "ok", "startbar": True,
                "modell_dateien": [str(config)]}
            tabelle.abgleich = lambda *arg, **kw: {"fehlt": [], "andere": []}

            if tuner.haupt_datei_meldung("test-t1") == []:
                fund("das Menue laesst die fremde Hauptdatei unberuehrt")
            if tuner.haupt_datei_meldung("ganz-anderes-modell"):
                fund("ein Name ohne Menue meldet eine fremde Hauptdatei")

            bericht = tuner.check_model("test-t1")
            if len(bericht.get("haupt_datei") or []) != 1:
                fund(f"der Check-Bericht nennt die fremde Datei nicht: {bericht}")
            if bericht.get("befund") != "datei_fehlt":
                fund(f"der Bericht bleibt startbar, obgleich die Hauptdatei fremd ist: "
                     f"{bericht.get('befund')}")

            # Negativ-Probe: fehlt die Hauptdatei nur in der Tabelle (die Config zeigt auf eine
            # passende Datei), muss dieselbe Urteil- Stufe greifen.
            echt = grund / "models" / "Ornith.gguf"
            echt.write_bytes(b"x" * 9_999_999)
            config.write_text(json.dumps({"args": ["--native", str(echt)]}), encoding="utf-8")
            tabelle.abgleich = lambda *arg, **kw: {
                "fehlt": [{"art": "haupt", "name": "Ornith.gguf", "bytes": 9_999_999,
                           "hf": "ornith-ai/Ornith-GGUF"}], "andere": []}
            bericht = tuner.check_model("test-t1")
            if bericht.get("haupt_datei"):
                fund("bei passender Datei wird eine fremde Hauptdatei gemeldet")
            if bericht.get("befund") != "datei_fehlt":
                fund(f"die fehlende Katalog-Hauptdatei ergibt kein Fehl-Urteil: "
                     f"{bericht.get('befund')}")
        finally:
            strata_io.tabelle.laden = grund_laden
            strata_io._dateien_eines_modells = grund_dateien
            tuner.models_menu_cached = grund_menue
            tuner._heilung_ohne_download = grund_heilung
            strata_io.model_start_check = grund_start
            tabelle.abgleich = grund_abgleich


def startdateien_sind_nicht_modell_dateien() -> None:
    """`modell_dateien` sind die referenzierten Modell-Pfade, nicht die Start-JSONs.

    Die `read`-Menge des Tabellen-Vergleichs muss aus den Lauf-/Install-Configs kommen.
    Sonst wird eine GGUF als JSON gelesen und die Menge bleibt leer (30.12.2026)."""
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        config = grund / "strata-test.json"
        fremd = grund / "models" / "qwen-andere.gguf"
        fremd.parent.mkdir(parents=True)
        fremd.write_bytes(b"not json")                  # darf nie als JSON gelesen werden
        config.write_text(json.dumps({"args": ["--native", str(fremd)]}), encoding="utf-8")
        menue = {"fam": {"name": "test", "title": "Test",
                         "bauten": [{"size": "T1", "weg": "strata"}]}}
        grund_laden = strata_io.tabelle.laden
        grund_dateien = strata_io._dateien_eines_modells
        grund_menue = tuner.models_menu_cached
        grund_heilung = tuner._heilung_ohne_download
        grund_start = strata_io.model_start_check
        grund_abgleich = tabelle.abgleich
        grund_such_ordner = strata_io.such_ordner
        grund_read_config = strata_io.read_config
        gelesen: list[Path] = []
        capture: dict[str, object] = {}

        def read_config(p):
            gelesen.append(Path(p))
            return grund_read_config(p)

        def abgleich(*args, **kwargs):
            capture["read"] = kwargs.get("read")
            return {"fehlt": [], "pruefsummen": [], "not_needed": [],
                    "variant": [], "size_note": []}

        try:
            strata_io.tabelle.laden = lambda familie: {}
            strata_io._dateien_eines_modells = lambda name: [config]
            strata_io.such_ordner = lambda: []
            strata_io.read_config = read_config
            tuner.models_menu_cached = lambda: menue
            tuner._heilung_ohne_download = lambda name: None
            strata_io.model_start_check = lambda name: {
                "modell": name, "befund": "ok", "pfad_plan": [],
                "modell_dateien": [str(fremd)]}
            tabelle.abgleich = abgleich

            tuner.check_model("test-t1")
            if gelesen != [config]:
                fund(f"als Startdatei wurden nicht die Configs gelesen: {gelesen}")
            if capture.get("read") != {fremd.name.lower()}:
                fund(f"read kommt nicht aus der Startdatei: {capture.get('read')!r}")
        finally:
            strata_io.tabelle.laden = grund_laden
            strata_io._dateien_eines_modells = grund_dateien
            strata_io.such_ordner = grund_such_ordner
            strata_io.read_config = grund_read_config
            tuner.models_menu_cached = grund_menue
            tuner._heilung_ohne_download = grund_heilung
            strata_io.model_start_check = grund_start
            tabelle.abgleich = grund_abgleich


def main() -> int:
    # Die Stuecke setzen globale Pfade auf Tempordner; das echte Haus bleibt danach erhalten.
    for lauf in (detail_und_ruhe, menue_und_bericht, startdateien_sind_nicht_modell_dateien):
        lauf()
    print("Fehler: " + str(FEHLER))



    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
