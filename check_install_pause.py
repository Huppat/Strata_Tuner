#!/usr/bin/env python3
"""Prüft Pause und Resume des Einstands-Laufs: was der Pause-Knopf mit dem Prozess macht und
was Resume starten darf.

Der Benutzer-Wunsch vom 27.12.2026: ein großer Download darf angehalten werden, damit ein
Neustart sicher ist; Resume setzt denselben Befehl bei den halbfertigen Dateien fort.
Es wird nichts echt installiert: der Prozess und der Start sind nur gestellt.

Aufruf: python3 check_install_pause.py
"""
from __future__ import annotations

import os
import signal
import tempfile
from pathlib import Path

os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


class FakeProc:
    """Der gestellte Einstands-Prozess: terminate zählt mit, killpg ebenso."""

    def __init__(self) -> None:
        self.pid = 424242
        self.term = 0

    def poll(self):
        return None

    def terminate(self) -> None:
        self.term += 1

    def wait(self, timeout=None):
        return -15

    def kill(self) -> None:
        pass


def main() -> int:
    saved = dict(tuner.INSTALL)
    grund_proc = tuner._INSTALL_PROC
    grund_start = tuner.install_start
    grund_getpgid = os.getpgid
    grund_killpg = os.killpg
    # der Pause-Merkzettel bleibt im eigenen Ordner: die Helfer-Daten dirfen einer Pruefung
    # nicht geschrieben werden (31.12.2026, Benutzer: ein Pruefstueck hinterliess dort
    # `daten/install.json`)
    haus = tempfile.TemporaryDirectory()
    grund_daten = Path(haus.name)
    tuner.INSTALL_DATEN = grund_daten / "install.json"
    tuner.ZULETZT_DATEN = grund_daten / "zuletzt_gelaufen.json"
    killpgs: list = []
    os.getpgid = lambda pid: pid
    os.killpg = lambda pgid, sig: killpgs.append((pgid, sig))

    # 1. Pause ohne Lauf: Fehler, kein Flag — der Knopf allein richtet nichts an.
    tuner.INSTALL.update({"laufend": False, "pausiert": False})
    tuner._INSTALL_PROC = None
    if "fehler" not in tuner.install_pause():
        fund("Pause ohne Lauf wird nicht abgelehnt")
    if tuner.INSTALL["pausiert"]:
        fund("Pause ohne Lauf setzt das Pause-Flag")

    # 2. Pause im Lauf: Flag gesetzt, der Prozess geht weg.
    proc = FakeProc()
    tuner.INSTALL.update({"laufend": True, "titel": "Test · X", "pausiert": False})
    tuner._INSTALL_PROC = proc
    if not tuner.install_pause().get("ok"):
        fund("die Pause im Lauf meldet nicht ok")
    if not tuner.INSTALL["pausiert"]:
        fund("das Pause-Flag fehlt")
    if killpgs != [(424242, signal.SIGTERM)]:
        fund(f"die Prozessgruppe wurde nicht angehalten: {killpgs}")
    if not tuner.INSTALL_DATEN.is_file():
        fund("der Pause-Merkzettel liegt nicht im Pruefungsordner")
    if (grund_daten / "install.json").read_text(encoding="utf-8").find('"titel": "Test · X"') < 0:
        fund("der Pause-Merkzettel meldet den falschen Lauf")
    if tuner.ZULETZT_DATEN.is_file():
        fund("die Pause schreibt den letzten Lauf")

    # 3. Resume: derselbe Befehl mit den gemerkten Ordnern — und nur nach einer Pause.
    aufgerufen: list = []
    tuner.install_start = lambda familie, modell, gguf_dir="": (
        aufgerufen.append((familie, modell, gguf_dir)) or {"ok": True})
    try:
        tuner.INSTALL.update({"laufend": False, "familie": "qwen", "modell": "IQ3_S",
                              "gguf_dir": "/ordner/da", "pausiert": True})
        tuner.install_resume()
        if aufgerufen != [("qwen", "IQ3_S", "/ordner/da")]:
            fund(f"der Resume-Start lief falsch: {aufgerufen}")
        tuner.INSTALL["pausiert"] = False
        if "fehler" not in tuner.install_resume():
            fund("Resume ohne Pause wird nicht abgelehnt")
    finally:
        tuner.install_start = grund_start
        tuner.INSTALL.clear()
        tuner.INSTALL.update(saved)
        tuner._INSTALL_PROC = grund_proc
        os.getpgid = grund_getpgid
        os.killpg = grund_killpg
        haus.cleanup()

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
