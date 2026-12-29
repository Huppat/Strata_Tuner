#!/usr/bin/env python3
"""Liest nur und prueft die Pfadberichtigung nach Pruefummen: die Tabelle entscheidet,
welche gleichnamige Datei zu welchem Modell passt.

Fund vom 29.12.2026: die Config `ukisai-gsq-rco-iq3_s-256k` verlor ihr Bildprogramm — zwei
Kandidaten hiessen beide `mmproj-BF16.gguf` (Qwen4 und Qwen3.6), die Pfad-Suche meldete
mehrere Treffer und lies das Umschreiben offen. Die Modellkataloge mit den Checksummen
sind fuer genau solche Faelle da: die Familie des Modells verspricht eine sha256, und die
Kandidatin mit der passenden Pruefumme (aus dem .done-Marker oder eigener Rechnung) gewinnt.

Kein Modellstart, kein Schreiben ausser im Kunstordner.
Aufruf: python3 check_pfad_summe.py   (Ausgabe: Zahlen und die Funde)
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import strata_io
import tabelle

Q4_MMPROF = "db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e"


def main() -> int:
    funde = []
    # 1. die Familie verspricht die Pruefumme ihres mmproj
    soll = tabelle.soll_pruefummen("qwen4-35b-a3b", "mmproj-BF16.gguf")
    if Q4_MMPROF not in soll:
        funde.append("Tabelle nennt keine Q4-Pruefumme fuer mmproj-BF16.gguf")
    if not tabelle.soll_pruefummen("qwen36", "mmproj-BF16.gguf"):
        funde.append("Qwen3.6 nennt keine Pruefumme fuer mmproj-BF16.gguf")
    # 2. Modellname findet die Tabellenfamilie
    if strata_io._tabelle_familie_zu_modell("qwen4-35b-a3b-ukisai-gsq-rco-iq3_s") != "qwen4-35b-a3b":
        funde.append("Modellname findet keine Tabellenfamilie")
    # 3. die Kandidatenauswahl entscheidet ueber die Pruefumme
    with tempfile.TemporaryDirectory() as grund:
        richig = Path(grund) / "q4-ordner"
        falsch = Path(grund) / "q36-ordner"
        richig.mkdir()
        falsch.mkdir()
        name = "mmproj-BF16.gguf"
        (richig / name).write_bytes(b"x")
        (richig / (name + ".done")).write_text(f"sha256 {Q4_MMPROF}\n", encoding="utf-8")
        (falsch / name).write_bytes(b"y")
        (falsch / (name + ".done")).write_text("sha256 " + "0" * 64 + "\n", encoding="utf-8")
        fund = strata_io._summen_auswahl("qwen4-35b-a3b-ukisai-gsq-rco-iq3_s",
                                         f"/alt/{name}",
                                         [str(falsch / name), str(richig / name)])
        if fund != str(richig / name):
            funde.append("Pruefumme entscheidet den Kandidaten nicht")
        # 4. zwei Kandidaten mit derselben Pruefumme sind dasselbe Bild: entschieden
        if not strata_io._summen_auswahl("qwen4-35b-a3b-x", f"/alt/{name}",
                                         [str(richig / name), str(richig / name)]):
            funde.append("zwei Kandidaten mit gleicher Pruefumme werden nicht entschieden")
        # 4a. beide Pruefummen passen nicht zur Familie: offen
        if strata_io._summen_auswahl("qwen4-35b-a3b-x", f"/alt/{name}",
                                     [str(falsch / name), str(falsch / name)]):
            funde.append("zwei unpassende Kandidaten werden entschieden")
        if strata_io._summen_auswahl("ganz-andere-familie", f"/alt/{name}",
                                     [str(richig / name)]):
            funde.append("fremde Familie entscheidet still")
        # 5. ohne Marker wird die Datei selbst gerechnet
        (richig / (name + ".done")).unlink()
        (richig / name).write_bytes(b"q")
        eigene = strata_io._datei_pruefumme(str(richig / name))
        import hashlib
        if eigene != hashlib.sha256(b"q").hexdigest():
            funde.append("eigene Pruefumme ohne Marker stimmt nicht")
    if funde:
        print("Funde:", len(funde))
        for meldung in funde:
            print("  ", meldung)
        return 1
    print("ok: die Pruefumme der Tabelle entscheidet die Pfadberichtigung")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
