#!/usr/bin/env python3
"""Helt die Trennung von Standard- und Feinnahme-Bau fest (29.12.2026, Benutzer: „Du musst
die beiden im Programm unterscheiden“).

Das UkisAI-Modell ist eine veränderte ISTA-DASLab-Feinnahme: beide Bauten heben sich nur im
ersten Wort der Datei- und Bau-Namen — `Qwen4-35B-A3B-GSQ-RCO-IQ3_S-…` (ISTA-DASLab) gegen
`Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-…` (UkisAI), Bau `GSQ-RCO-IQ3_S` gegen `UkisAI-GSQ-RCO-IQ3_S`.
Die Scherbe 00002 ist bytegleich, die 00001 nicht. Ein Lauf darf nie die Scherbe des einen
Baus für den andern gelten lassen — die Pruefummen der Tabelle entscheiden.

Aufruf: python3 check_bau_trennung.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import tabelle

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    daten = tabelle.laden("qwen4-35b-a3b")
    if not daten:
        fund("Familien-JSON qwen4-35b-a3b fehlt")
        print(f"Fehler: {FEHLER}")
        return FEHLER

    # 1. die Tabelle fuehrt beide Bauten mit ihren eigenen Scherben
    standard = {str(s.get("name") or "").rsplit("/", 1)[-1]
                for s in tabelle.bau_dateien(daten, "GSQ-RCO-IQ3_S")
                if s.get("art") == "scherb"}
    feinnahme = {str(s.get("name") or "").rsplit("/", 1)[-1]
                 for s in tabelle.bau_dateien(daten, "UkisAI-GSQ-RCO-IQ3_S")
                 if s.get("art") == "scherb"}
    if "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf" not in standard:
        fund("Standard-Bau fuehrt seine eigene Scherbe nicht")
    if "Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf" not in feinnahme:
        fund("UkisAI-Bau fuehrt seine eigene Scherbe nicht")
    if standard & feinnahme:
        fund(f"beide Bauten nennen dieselbe Scherbe: {standard & feinnahme}")

    # 2. die Scherbe des einen Baus gilt dem andern nicht — auch nicht im eigenen Ordner
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        for name in ("Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf",
                     "Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00002-of-00002.gguf"):
            (grund / name).write_bytes(b"x")
        bericht = tabelle.abgleich(daten, "GSQ-RCO-IQ3_S", [str(grund)])
        if not any(s["name"] == "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf"
                   for s in bericht["fehlt"]):
            fund("Standard-Bau laesst die UkisAI-Scherbe als seine gelten")
        bericht = tabelle.abgleich(daten, "UkisAI-GSQ-RCO-IQ3_S", [str(grund)])
        if any("Swift-" in s["name"] for s in bericht["fehlt"]):
            fund("UkisAI-Bau findet seine eigene Scherbe nicht")

    # 3. die Pruefummen der beiden 00001-Scherben unterscheiden sich (die 00002 nicht)
    def summe(bau: str, name: str) -> str:
        for satz in tabelle.bau_dateien(daten, bau):
            if str(satz.get("name") or "").endswith(name):
                return str(satz.get("sha256") or "")
        return ""

    s_std = summe("GSQ-RCO-IQ3_S", "-00001-of-00002.gguf")
    s_uki = summe("UkisAI-GSQ-RCO-IQ3_S", "-00001-of-00002.gguf")
    if not s_std or not s_uki or s_std == s_uki:
        fund("die 00001-Scherben der beiden Bauten haben dieselbe Pruefumme")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
