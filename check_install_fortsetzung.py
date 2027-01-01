#!/usr/bin/env python3
"""Prueft, dass ein angehaltener Download einen Helfer-Neustart (Update) uebersteht.

Der Stand eines Laufs sitzt nur im Speicher; der Update-Neustart wirft ihn weg. Deshalb schreibt
die Pause eine Datei in `daten/install.json` (die jedes Update unangetastet laesst), und der
Helfer-Start holt den Lauf daraus zurueck — die Models-Seite zeigt ihn dann wieder mit
Resume-Knopf. Der Pruefer laeuft in einem Tempordner: kein Strata-Befehl, kein echter Prozess,
kein echtes `daten/`.

Aufruf: python3 check_install_fortsetzung.py
"""
from __future__ import annotations

import tempfile
import threading
from pathlib import Path

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


import strata_io
import tuner

LEER = {"laufend": False, "familie": "", "modell": "", "titel": "", "protokoll": "",
        "meldung": "", "status": None, "fortschritt": None, "fertig_am": 0.0,
        "beginn_am": 0.0, "pausiert": False, "gguf_dir": "", "models_dir": ""}


def main() -> int:
    temporaer = Path(tempfile.mkdtemp())
    tuner.INSTALL_DATEN = temporaer / "install.json"
    tuner.ZULETZT_DATEN = temporaer / "zuletzt_gelaufen.json"

    def zuruecksetzen():
        tuner.INSTALL.clear()
        tuner.INSTALL.update(LEER)

    # 1. Keine Datei: es wird nichts vorgetaeuscht, die Seite sagt „nichts aktiv".
    zuruecksetzen()
    tuner._install_daten_wiederherstellen()
    if tuner.INSTALL["pausiert"] or tuner.INSTALL["familie"]:
        fund("ohne Datei wird ein Lauf wiederhergestellt")

    # 2. Pause schreibt die Datei (kein echter Prozess zum Killen, _INSTALL_PROC ist leer).
    zuruecksetzen()
    tuner.INSTALL.update({"laufend": True, "familie": "ornith", "modell": "Q6_K",
                          "titel": "Ornith · Q6_K", "gguf_dir": "", "models_dir": "/mnt/modelle"})
    tuner._INSTALL_PROC = None
    if not tuner.install_pause().get("ok"):
        fund("Pause meldet nicht ok")
    if not tuner.INSTALL_DATEN.is_file():
        fund("Pause schreibt keinen Merkzettel")

    # 3. „Neustart": leerer Speicher, Datei einlesen -> der Lauf ist mit Resume zurueck.
    zuruecksetzen()
    tuner._install_daten_wiederherstellen()
    if not (tuner.INSTALL.get("pausiert") and tuner.INSTALL.get("familie") == "ornith"
            and tuner.INSTALL.get("modell") == "Q6_K" and tuner.INSTALL.get("status") is None
            and not tuner.INSTALL.get("laufend")):
        fund(f"Wiederherstellung unvollstaendig: {tuner.INSTALL}")

    # 4. Resume raeumt den Merkzettel weg und startet denselben Bau (der Thread wird abgefangen).
    tuner.models_menu_cached = lambda *a, **kw: {
        "ornith": {"title": "Ornith", "bauten": [{"size": "Q6_K"}]}}
    strata_io.models_installed = lambda: []
    tuner.modell_fonde_lesen = lambda *a, **kw: {"funde": []}
    strata_io.modell_ordner_lesen = lambda: ["/mnt/modelle"]
    tuner._install_ziele = lambda *a, **kw: ("", "/mnt/modelle")
    echt_thread = threading.Thread
    threading.Thread = lambda *a, **kw: type("O", (), {"start": lambda s: None})()
    try:
        tuner.install_resume()
    finally:
        threading.Thread = echt_thread
    if tuner.INSTALL_DATEN.is_file():
        fund("Resume laesst den Merkzettel stehen")
    if not tuner.INSTALL.get("laufend"):
        fund("Resume startet den Lauf nicht")

    # 5. Ein frischer Lauf raeumt einen alten Merkzettel weg, bevor er startet.
    zuruecksetzen()
    tuner._install_daten_schreiben()
    if not tuner.INSTALL_DATEN.is_file():
        fund("_install_daten_schreiben legt keine Datei an")
    threading.Thread = lambda *a, **kw: type("O", (), {"start": lambda s: None})()
    try:
        tuner.install_start("ornith", "Q6_K")
    finally:
        threading.Thread = echt_thread
    if tuner.INSTALL_DATEN.is_file():
        fund("ein frischer Lauf laesst den alten Merkzettel stehen")

    # 6. Ein tauglicher Inhalt (ohne Familie) wird verworfen, die Datei verschwindet.
    zuruecksetzen()
    tuner.INSTALL_DATEN.write_text('{"modell": "Q6_K"}', encoding="utf-8")
    tuner._install_daten_wiederherstellen()
    if tuner.INSTALL["pausiert"] or tuner.INSTALL_DATEN.is_file():
        fund("ein Merkzettel ohne Familie bleibt stehen")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
