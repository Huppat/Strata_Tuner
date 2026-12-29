#!/usr/bin/env python3
"""Prueft tabelle.abgleich gegen einen Kunstordner: eine Pflichtscherbe fehlt, ein
Tempo-Beiwerk fehlt (wird angeboten), die Pruefumme eines mmproj weicht vom Marker
ab (wird gemeldet), und die echte Tabelle der qwen4-Familie fuegt sich ein. Baut
alles in einem eigenen Vorgabeordner — das echte Haus wird nicht angefasst.

Auftakt: python3 check_tabelle.py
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


DATEN = {"familie": "testfamilie", "titel": "Test Familie", "hersteller": {"unsloth": {
    "UD-Q8_K_XL": {"hf": "unsloth/x", "dateien": [
        {"name": "UD-Q8_K_XL/a.gguf", "art": "scherb", "bytes": 10, "sha256": "a" * 64,
         "hf": "unsloth/x"},
        {"name": "UD-Q8_K_XL/b.gguf", "art": "scherb", "bytes": 10, "sha256": "b" * 64,
         "hf": "unsloth/x"},
        {"name": "mmproj.gguf", "art": "mmproj", "bytes": 5, "sha256": "c" * 64,
         "hf": "unsloth/x"},
        {"name": "mtp-x.gguf", "art": "mtp", "bytes": 5, "sha256": "d" * 64,
         "hf": "unsloth/x"},
    ]}}}}


def main() -> int:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "UD-Q8_K_XL").mkdir()
        (grund / "UD-Q8_K_XL" / "a.gguf").write_bytes(b"x")
        (grund / "UD-Q8_K_XL" / "a.gguf.done").write_text("sha256 " + "a" * 64 + "\n")
        (grund / "mmproj.gguf").write_bytes(b"x")
        (grund / "mmproj.gguf.done").write_text("sha256 " + "f" * 64 + "\n")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)])
        if [s["name"] for s in bericht["fehlt"]] != ["b.gguf"]:
            fund(f"Pflicht fehlt: {bericht['fehlt']}")
        if [s["name"] for s in bericht["angebote"]] != ["mtp-x.gguf"] \
                or not bericht["angebote"][0]["tempo"]:
            fund(f"Tempo-Angebot: {bericht['angebote']}")
        if [s["name"] for s in bericht["pruefsummen"]] != ["mmproj.gguf"]:
            fund(f"Pruefumme: {bericht['pruefsummen']}")
        summe = bericht["pruefsummen"][0]
        if summe["soll"] != "c" * 64 or summe["ist"] != "f" * 64:
            fund(f"Pruefumme gemischt: {summe}")
        leer = tabelle.abgleich(DATEN, "Ganz-Anders", [str(grund)])
        if leer:
            fund(f"Baue ohne Tabellenbild: {leer}")

    # die geschnittene Ansicht: steht `trunk40-<Bau>.gguf` im Ordner, sind die Scherben
    # ersetzt — die Tabelle fordert kein Gigabyte mehr nach (29.12.2026, UkisAI-Fund)
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)])
        if bericht["fehlt"]:
            fund(f"Ansicht ohne Scherben-Forderung: {bericht['fehlt']}")
        if [s["name"] for s in bericht["angebote"]] != ["mmproj.gguf", "mtp-x.gguf"]:
            fund(f"Ansicht ohne Beiwerk-Angebote: {bericht['angebote']}")
        # ohne Ansicht bleiben die Scherben Pflicht
    with tempfile.TemporaryDirectory() as haus2:
        grund2 = Path(haus2)
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund2)])
        if sorted(s["name"] for s in bericht["fehlt"]) != ["a.gguf", "b.gguf"]:
            fund(f"ohne Ansicht: {bericht['fehlt']}")

    # der Ordner-Vorcheck für setup aus eigener Hand: Größe und Marker zählen
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x" * 10)           # richtige Größe, Marker passt
        (grund / "a.gguf.done").write_text("sha256 " + "a" * 64 + "\n")
        (grund / "mmproj.gguf").write_bytes(b"x" * 999)     # falsche Größe
        (grund / "mtp-x.gguf").write_bytes(b"x" * 5)        # Größe passt, Marker weicht ab
        (grund / "mtp-x.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        bericht = tabelle.ordner_pruefen(DATEN, "UD-Q8_K_XL", str(grund))
        if [s["name"] for s in bericht["fehlt"]] != ["b.gguf"]:
            fund(f"Ordner fehlt: {bericht['fehlt']}")
        if bericht["fehlt"][0]["hf"] != "unsloth/x":
            fund(f"Ordner fehlt ohne HF-Ordner: {bericht['fehlt']}")
        if [(s["name"], s["grund"]) for s in bericht["abweichungen"]] != \
                [("mmproj.gguf", "groesse"), ("mtp-x.gguf", "pruefumme")]:
            fund(f"Ordner Abweichungen: {bericht['abweichungen']}")
        if bericht["da"] != 3 or bericht["ganz"] != 4:   # da zählt: a, mmproj, mtp-x
            fund(f"Ordner Zählung: da={bericht['da']} ganz={bericht['ganz']}")

    # der Familien-Index: die Tabelle nennt Familie, Bau und Hersteller zu einem Dateinamen
    index = tabelle.zeiger()
    if "qwen4-35b-a3b-gsq-rco-iq3_s-00001-of-00002.gguf" not in index:
        fund("der Index kennt die qwen4-Scherbe nicht")
    bild = tabelle.zuordnung(["qwen4-35b-a3b-gsq-rco-iq3_s-00001-of-00002.gguf"])
    if (bild.get("familie"), bild.get("modell"), bild.get("geber")) != \
            ("qwen4-35b-a3b", "GSQ-RCO-IQ3_S", "gsq-rco-ista-daslab"):
        fund(f"Zuordnung der Scherbe: {bild}")
    if tabelle.zuordnung(["qwen4-35b-a3b-gsq-rco-iq3_s-00001-of-00002.gguf",
                          "inkling-2-mini-sq-10.strata"]):
        fund("zwei Familien werden entschieden")
    seite = tabelle.zuordnung(["mmproj-muse-glimmer-1.5-30b-bf16.gguf"])
    if (seite.get("familie"), seite.get("modell"), seite.get("seiten")) != \
            ("glimmer", "", "seiten"):
        fund(f"Beiwerk-Zuordnung: {seite}")
    if tabelle.zuordnung(["irgendein-datei-name.gguf"]):
        fund("eine fremde Datei wird einer Familie zugeschrieben")

    # die echte Tabelle: qwen4 kennt UD-Q8_K_XL mit den zwei Scherben
    daten = tabelle.laden("qwen4-35b-a3b")
    if not daten:
        fund("die qwen4-Tabelle fehlt")
    else:
        soll = tabelle.bau_dateien(daten, "UD-Q8_K_XL")
        scherben = [s for s in soll if s["art"] == "scherb"]
        if len(scherben) != 2:
            fund(f"UD-Q8_K_XL Scherben in der Tabelle: {len(scherben)}")
        if not all(s["sha256"] for s in soll):
            fund("eine Tabellen-Datei ohne Pruefumme")
    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
