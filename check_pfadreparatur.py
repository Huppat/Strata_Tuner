#!/usr/bin/env python3
"""Prüft die Pfadberichtigung des Check-Knopfs: Dateien wiederfinden und Pfade umschreiben.

Der Fall vom 26.12.2026 (anderes System): eine Startdatei zeigte auf `/media/hubi/...`, die
Platte hing aber unter `/mnt/media/...`. Alle Modelldateien lagen im zusätzlich gewählten
Modellordner — der Check meldete trotzdem „gone“ und bot nichts an. Jetzt: der Helfer sucht
den Dateinamen in Stratas Standardordner und den gewählten Modellordnern, und der Knopf
schreibt die Pfade der Startdatei um (mit .vor-tuner-Kopie).

Geprüft wird in Tempordnern: Suche mit Unterordnern (versteckte und Laufzeitordner bleiben
draußen, die TIEFE begrenzt den Lauf), die Plan- und die Umschreibfunktion zusammen, die
tokenizer- und vision-Felder mit. Kein Eingriff in echte Configs: die geprüften Dateien
stehen im Tempordner, die Modulordnung zeigt nur dorthin.

Aufruf: python3 check_pfadreparatur.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def suche() -> None:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "models/IQ1_S").mkdir(parents=True)
        (grund / "models/IQ1_S/Qwen.gguf").write_text("a", encoding="utf-8")
        (grund / "models/IQ1_S/unten/tief.gguf").mkdir(parents=True)
        (grund / "models/IQ1_S/unten/tief.gguf/x.gguf").write_text("b", encoding="utf-8")
        (grund / ".cache").mkdir()
        (grund / ".cache/Qwen.gguf").write_text("versteckt", encoding="utf-8")
        (grund / "cache/Qwen.gguf").parent.mkdir()
        (grund / "cache/Qwen.gguf").write_text("laufzeit", encoding="utf-8")
        treffer = strata_io.datei_suchen("Qwen.gguf", [grund])
        if len(treffer) != 1:
            fund(f"Suche findet {len(treffer)} statt einer Datei: {treffer}")
        elif "versteckt" in treffer[0] or treffer[0].count("cache"):
            fund(f"Suche läuft durch Cache-Ordnern: {treffer}")
        tief = strata_io.datei_suchen("x.gguf", [grund], tiefe=2)
        if tief:
            fund(f"Suche geht über die TIEFE hinaus: {tief}")


def umschreiben() -> None:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        modell_root = grund / "modelle"
        (modell_root / "IQ1_S").mkdir(parents=True)
        echt = modell_root / "IQ1_S/Qwen.gguf"
        echt.write_text("echt", encoding="utf-8")
        seite = modell_root / "Qwen-mtp.gguf"
        seite.write_text("mtp", encoding="utf-8")
        alt = "/media/hubi/HiSpeed/home/hubi/models/IQ1_S/Qwen.gguf"
        alt_seite = "/media/hubi/HiSpeed/home/hubi/models/Qwen-mtp.gguf"
        alt_bild = "/media/hubi/HiSpeed/home/hubi/models/IQ1_S/Qwen-mmproj.gguf"
        echt_bild = modell_root / "IQ1_S/Qwen-mmproj.gguf"
        echt_bild.write_text("mmproj", encoding="utf-8")

        cfg = grund / "iq3_s-128k.json"
        cfg.write_text(
            '{\n "model_name": "qwen-test",\n "args": ["--model", "x", "--native", "%s",'
            ' "--mtp", "%s"],\n "user_args": ["--mmproj", "%s"],\n'
            ' "tokenizer": "/media/hubi/HiSpeed/modelle/Qwen.gguf",\n'
            ' "vision": {"exe": "", "mmproj": "%s", "model": ""}\n}'
            % (alt, alt_seite, alt_bild, alt_bild), encoding="utf-8")

        # nur die Tempordner zählen — echte Configs bleiben, wo sie sind
        echt_ordner = strata_io.such_ordner
        echt_configs = strata_io.configs
        echt_install = strata_io._install_records
        strata_io.such_ordner = lambda: [modell_root]
        strata_io.configs = lambda *a, **kw: [{"modell": "qwen-test", "pfad": str(cfg)}]
        strata_io._install_records = lambda: {}
        try:
            plan = strata_io.pfad_wiederherstellung("qwen-test")
            paare = {e["alt"]: e["neu"] for e in plan}
            if paare.get(alt) != str(echt):
                fund(f"Plan findet die Native-Datei nicht: {paare}")
            if paare.get(alt_bild) != str(echt_bild):
                fund(f"Plan findet das mmproj nicht: {paare}")
            bericht = strata_io.pfad_anwenden("qwen-test")
            if not bericht.get("geaendert"):
                fund(f"Anwenden ändert nichts: {bericht}")
            text = cfg.read_text(encoding="utf-8")
            if alt in text or alt_bild in text:
                fund("alte Pfade stehen noch in der Datei")
            if str(echt) not in text or str(echt_bild) not in text:
                fund("neue Pfade fehlen in der Datei")
            if not (grund / "iq3_s-128k.json.vor-tuner").is_file():
                fund("Vorher-Kopie .vor-tuner fehlt")
            nachtrag = cfg.read_text(encoding="utf-8")
            if '"%s"' % str(echt) not in nachtrag:
                fund("tokenizer-Pfad nicht mitgeschrieben" if "tokenizer" in nachtrag
                     else "args nicht umgeschrieben")
            wieder = strata_io.pfad_anwenden("qwen-test")
            if wieder.get("geaendert"):
                fund("zweites Anwenden findet noch etwas zum Ändern")
        finally:
            strata_io.such_ordner = echt_ordner
            strata_io.configs = echt_configs
            strata_io._install_records = echt_install


def hauptteil() -> int:
    suche()
    umschreiben()
    if FEHLER:
        print(f"check_pfadreparatur: {FEHLER} Fund(e)")
        return 1
    print("check_pfadreparatur in Ordnung: Suche, Plan und Umschreiben passen")
    return 0


if __name__ == "__main__":
    raise SystemExit(hauptteil())
