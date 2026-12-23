#!/usr/bin/env python3
"""Prüft heal_paths: tote Paketverweisungen einer Startdatei müssen auf ein installiertes
Paket zeigen, lebendige bleiben unangetastet. Liest nur die eigenen Komponentenordner,
schreibt aber nichts ins echte Haus — die Config steht im Vorgabeordner des Prüfers.

Auftakt: python3 check_paths.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def probe(name: str, wert: str, *, soll_lebendig: bool) -> None:
    """Eine Config mit einem einzigen Verweis; heilen; das Ergebnis prüfen."""
    with tempfile.TemporaryDirectory() as ordner:
        daten = {"_pfad": str(Path(ordner) / "probe.json"), "cwd": wert}
        geändert = strata_io.heal_paths(daten)
        nach = daten["cwd"]
        if not geändert and soll_lebendig:
            return                                   # unverändert, wie es sein muß
        if not geändert:
            fund(f"{name}: {wert} wurde nicht umgeschrieben")
            return
        if not Path(nach.split("components/")[0].rstrip("/") or "/").exists():
            fund(f"{name}: der neue Pfad paßt nicht ins Haus: {nach}")
        if nach == wert:
            fund(f"{name}: Meldung ohne Änderung: {geändert}")
        if soll_lebendig:
            fund(f"{name}: lebendiger Pfad geändert: {wert} → {nach}")


def main() -> int:
    haus = strata_io.KOMPONENTEN
    control = haus / "control"
    engine = haus / "engine"

    # 1. Ein totes Paket muheilos gefunden werden: control zeigt auf eine Undotation.
    probe("control", str(control / "9.9.9-control"), soll_lebendig=False)
    if control.is_dir():
        aktiv = json.loads((control / "active.json").read_text(encoding="utf-8"))
        # Die fertige active-Datei darf nicht noch einmal umgeschrieben werden.
        probe("control-aktiv", str(control / str(aktiv.get("folder") or "?")), soll_lebendig=True)

    # 2. Eine Bau-Endung muss erhalten bleiben: Engine mit falscher Zahl, richtiger Ende.
    if engine.is_dir():
        vorhanden = [p.name for p in engine.iterdir() if p.is_dir()]
        ende = next((n.split("-", 1)[1] for n in vorhanden if "-" in n), "")
        if ende:
            daten = {"_pfad": "probe", "exe": str(engine / f"0.0.1-{ende}" / "strata")}
            geändert = strata_io.heal_paths(daten)
            if not geändert:
                fund(f"engine-Endung {ende}: nicht umgeschrieben")
            elif ende not in daten["exe"] or "0.0.1" in daten["exe"]:
                fund(f"engine-Endung: {daten['exe']} — Ende oder Zahl unversehrt")
            if not Path(daten["exe"]).parent.is_dir():
                fund(f"engine-Endung: der neue Ordner existiert nicht: {daten['exe']}")

    # 3. Ein Modellpfad unterhalb der Komponenten bleibt, wo er ist.
    daten = {"_pfad": "probe", "tokenizer": str(haus / "gibt-es-nicht" / "tokenizer")}
    if strata_io.heal_paths(daten):
        fund("Modellpfad unter components wurde umgeschrieben")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
