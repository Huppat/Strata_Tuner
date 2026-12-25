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

    # 4. Das Bildprogramm einer Modellform: ein Pfad auf einen nicht mehr vorhandenen Bau dieser
    # Form muss auf den nächsten Bau derselben Form gehen (25.12.2026: eine q4_lite-Config hielt
    # an shapes/q4_lite/engine/0.1.89-…/strata-vision fest, während 0.1.93 schon da war). Der
    # Prüfer tut so, als läge das Paket im eigenen Komponentenordner — ein temporärer Baum mit
    # demselben Muster, weil die Heilung nur Pfade unter „components/“ ansieht.
    eigene = strata_io.KOMPONENTEN
    with tempfile.TemporaryDirectory() as bauteile:
        try:
            haus = Path(bauteile) / "components"
            strata_io.KOMPONENTEN = haus
            form = haus / "shapes" / "q4_lite" / "engine"
            bau = form / "0.1.93-linux-x86_64-cuda-cuda13"
            bau.mkdir(parents=True)
            (bau / "strata-vision").write_text("#", encoding="utf-8")
            tot = form / "0.1.89-linux-x86_64-cuda-cuda13" / "strata-vision"
            daten = {"_pfad": "probe", "cwd": str(form / "0.1.89-linux-x86_64-cuda-cuda13"),
                     "vision": {"exe": str(tot), "mmproj": "/sonst/wo"}}
            geändert = strata_io.heal_paths(daten)
            nach = str(daten["vision"]["exe"])
            if not geändert:
                fund("Bildprogramm einer Modellform wurde nicht geheilt")
            elif not Path(nach).is_file():
                fund(f"das Bildprogramm zeigt auf keine Datei: {nach}")
            elif "0.1.89" in nach:
                fund(f"das Bildprogramm bleibt auf dem toten Bau: {nach}")
            if "0.1.89" in str(daten["cwd"]):
                fund(f"das Startverzeichnis bleibt auf dem toten Bau: {daten['cwd']}")
            if str(daten["vision"]["mmproj"]) != "/sonst/wo":
                fund("ein Modellpfad im Bildprogramm wurde verschoben")
        finally:
            strata_io.KOMPONENTEN = eigene

    # 5. Eine Flag, die mit zwei verschiedenen Werten an zwei Stellen steht, bleibt einmal stehen:
    # die Gruppe in args fällt, der Wert in user_args gewinnt — dieselbe Reihenfolge wie
    # strata_control/user_args.py (merge) vor dem Start.
    daten = {"_pfad": "probe", "args": ["--kv", "q4_0", "--kv-resident", "16384"],
             "user_args": ["--kv-resident", "32768"]}
    vorher = strata_io.arguments(daten)["--kv-resident"]
    gemeldet = strata_io.heal_dopplungen(daten)
    if not gemeldet:
        fund("eine Flag mit zwei Werten wurde nicht aufgeräumt")
    if daten["args"] != ["--kv", "q4_0"]:
        fund(f"die Flag steht noch in args: {daten['args']}")
    if strata_io.arguments(daten)["--kv-resident"] != vorher:
        fund(f"der Gewinnwert hat sich geändert: {vorher}")
    if not any("16384" in m and "32768" in m for m in gemeldet):
        fund(f"die Meldung nennt nicht beide Werte: {gemeldet}")

    # 6. Derselbe Wert an beiden Stellen ist nichts zu übernehmen: die Datei bleibt, wie sie ist.
    gleich = {"_pfad": "probe", "args": ["--kv", "q4_0", "--spec", "2"],
              "user_args": ["--spec", "2"]}
    if strata_io.heal_dopplungen(gleich) or gleich["args"] != ["--kv", "q4_0", "--spec", "2"]:
        fund(f"eine gleiche Flag an beiden Stellen wurde trotzdem umgeschrieben: {gleich}")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
