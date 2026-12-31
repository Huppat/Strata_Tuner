#!/usr/bin/env python3
"""Prueft die Bau-Heimat der Tabelle und das Beiwerk im Bauordner (29.12.2026, Benutzer:
die Tabelle entscheidet, welcher Bau wo hin gehoert — und Dateien bis 1.2 GB, die ein Bau
fuer sich braucht, bekommen ihre eigne Datei im Bauordner: harter Link oder Kopie).

1. _summen_auswahl: zwei gleichnamige Kandidaten — der eigne Bauordner des Modells gewinnt,
   der Kandidat des andern Baus faellt raus (Standardbau: ista-daslab, UkisAI: ukisai).
2. pfad_anwenden: ein toter Beiwerk-Pad in der Installationsdatei — die Datei wird in den
   Bauordner gelegt (Link) und die Config zeigt danach dorthin.
3. Tabellen-Dateien (mmproj) bleiben geteilt: die Config zeigt auf den Fundort, im
   Bauordner wird nichts zususaetzlich gelegt.

Baut alles in einem eigenen Vorgabeordner — das echte Haus wird nicht angefasst.

Auftakt: python3 check_beiwerk_heim.py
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


def main() -> int:
    # 1. die Tabelle entscheidet die Bau-Heimat: Standardbau -> ista-daslab, UkisAI -> ukisai
    k = ["/mnt/media/HiSpeed/home/hubi/models/ista-daslab-qwen4-35b-a3b/expert-profile-40x256.bin",
         "/mnt/media/HiSpeed/home/hubi/models/ukisai-qwen4-35b-a3b/ukisai-gsq-rco-iq3_s/"
         "expert-profile-40x256.bin"]
    if "ista-daslab" not in strata_io._summen_auswahl(
            "qwen4-35b-a3b-gsq-rco-iq3_s", "/alt/expert-profile-40x256.bin", k):
        fund("der Standardbau bekommt nicht die ista-daslab-Datei")
    if "ukisai-" not in strata_io._summen_auswahl(
            "qwen4-35b-a3b-ukisai-gsq-rco-iq3_s", "/alt/expert-profile-40x256.bin", k):
        fund("der UkisAI-Bau bekommt nicht die ukisai-Datei")

    # 2. und 3. pfad_anwenden: Beiwerk zieht in den Bauordner, Tabellen-Datei bleibt geteilt
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        ista = grund / "ista-daslab-qwen4-35b-a3b"
        bau = ista / "gsq-rco-iq3_s"
        bau.mkdir(parents=True)
        (ista / "expert-profile-40x256.bin").write_bytes(b"x" * 2_000_000)
        (ista / "mmproj-BF16.gguf").write_bytes(b"y" * 2_000_000)
        (grund / "ukisai-qwen4-35b-a3b").mkdir()
        (grund / "ukisai-qwen4-35b-a3b" / "expert-profile-40x256.bin").write_bytes(b"z" * 2_000_000)
        (grund / "ukisai-qwen4-35b-a3b" / "mmproj-BF16.gguf").write_bytes(b"w" * 2_000_000)
        (bau / "trunk40-GSQ-RCO-IQ3_S.gguf").write_bytes(b"a" * 2_000_000)
        tot_bin = str(grund / "qwen4-35b-a3b" / "expert-profile-40x256.bin")
        tot_mm = str(grund / "qwen4-35b-a3b" / "mmproj-BF16.gguf")
        inst = Path(haus) / "install"
        inst.mkdir()
        cfg = inst / "strata-qwen4-35b-a3b-gsq-rco-iq3_s.json"
        cfg.write_text(json.dumps({"model_name": "qwen4-35b-a3b-gsq-rco-iq3_s",
                                   "args": [str(bau / "trunk40-GSQ-RCO-IQ3_S.gguf"),
                                            tot_bin, tot_mm]}), encoding="utf-8")
        alt = (strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER, strata_io.BACKEN_FOLDER,
               strata_io.pfad_such_wurzeln)
        strata_io.RUN_FOLDER = Path(haus) / "launch"
        strata_io.RUN_FOLDER.mkdir()
        strata_io.INSTALL_FOLDER = inst
        strata_io.BACKEN_FOLDER = Path(haus) / "backup"
        strata_io.pfad_such_wurzeln = lambda: [grund]
        try:
            strata_io.pfad_anwenden("qwen4-35b-a3b-gsq-rco-iq3_s")
        finally:
            (strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER, strata_io.BACKEN_FOLDER,
             strata_io.pfad_such_wurzeln) = alt
        daten = json.loads(cfg.read_text(encoding="utf-8"))
        wege = [str(a) for a in daten.get("args") or []]
        # Beiwerk: eigene Datei im Bauordner, die Config zeigt dorthin
        heim = str(bau / "expert-profile-40x256.bin")
        if heim not in wege:
            fund(f"das Beiwerk zieht nicht in den Bauordner: {wege}")
        elif not Path(heim).is_file():
            fund("die gelegte Beiwerk-Datei fehlt im Bauordner")
        # Tabellen-Datei: bleibt geteilt, die Config zeigt auf den Fundort der Heimat
        if str(ista / "mmproj-BF16.gguf") not in wege:
            fund(f"die Tabellen-Datei wird nicht auf den Familienort gestellt: {wege}")
        if (bau / "mmproj-BF16.gguf").exists():
            fund("die Tabellen-Datei wurde unnötig in den Bauordner gelegt")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
