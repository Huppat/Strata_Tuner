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


def ordner_suche() -> None:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        erster = grund / "erster"
        zweiter = grund / "zweiter"
        (erster / "packs/iq3_s/tokenizer").mkdir(parents=True)
        (zweiter / "packs/iq3_s").mkdir(parents=True)
        alt = "/media/hubi/HiSpeed/home/hubi/packs/iq3_s"
        treffer = strata_io.pfad_suchen(alt, [erster, zweiter])
        if len(treffer) != 2 or not all(e["ordner"] for e in treffer):
            fund(f"Ordnersuche findet nicht beide Ordner: {treffer}")
        felder = strata_io._pfad_suchfelder(alt, {}, [erster, zweiter])
        if felder.get("eindeutig") or felder.get("gefunden"):
            fund(f"Mehrdeutige Ordner werden automatisch ausgewählt: {felder}")
        if len(felder.get("kandidaten") or []) != 2:
            fund(f"Mehrdeutige Kandidaten fehlen in der Anzeige: {felder}")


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
        echt_pack = modell_root / "packs/iq3_s"
        (echt_pack / "tokenizer").mkdir(parents=True)
        echt_mtp = modell_root / "mtp/rt"
        echt_mtp.mkdir(parents=True)
        alt_pack = "/media/hubi/HiSpeed/home/hubi/packs/iq3_s"
        alt_mtp = "/home/hubi/programme/strata/Strata-data/mtp/rt"
        alt_tokenizer = "/media/hubi/HiSpeed/home/hubi/packs/iq3_s/tokenizer"

        cfg = grund / "iq3_s-128k.json"
        cfg.write_text(
            '{\n "model_name": "qwen-test",\n "args": ["--model", "x", "--native", "%s",'
            ' "--mtp", "%s", "--pack", "%s", "--draft-model", "%s"],\n'
            ' "user_args": ["--mmproj", "%s"],\n'
            ' "tokenizer": "%s",\n'
            ' "vision": {"exe": "", "mmproj": "%s", "model": ""}\n}'
            % (alt, alt_seite, alt_pack, alt_mtp, alt_tokenizer, alt_bild, alt_bild),
            encoding="utf-8")

        # nur die Tempordner zählen — echte Configs bleiben, wo sie sind
        echt_ordner = strata_io.such_ordner
        echt_configs = strata_io.configs
        echt_install = strata_io._install_records
        strata_io.such_ordner = lambda: [modell_root]
        strata_io.BACKEN_FOLDER = grund / "Backup"
        strata_io.configs = lambda *a, **kw: [{"modell": "qwen-test", "pfad": str(cfg)}]
        strata_io._install_records = lambda: {}
        try:
            plan = strata_io.pfad_wiederherstellung("qwen-test")
            paare = {e["alt"]: e["neu"] for e in plan}
            if paare.get(alt) != str(echt):
                fund(f"Plan findet die Native-Datei nicht: {paare}")
            if paare.get(alt_bild) != str(echt_bild):
                fund(f"Plan findet das mmproj nicht: {paare}")
            if paare.get(alt_pack) != str(echt_pack):
                fund(f"Plan findet den Pack-Ordner nicht: {paare}")
            if paare.get(alt_mtp) != str(echt_mtp):
                fund(f"Plan findet den MTP-Ordner nicht: {paare}")
            if paare.get(alt_tokenizer) != str(echt_pack / "tokenizer"):
                fund(f"Plan findet den Tokenizer-Ordner nicht: {paare}")
            prüfung = strata_io.start_check(str(cfg), wurzeln=[modell_root])
            pfad_funde = list(prüfung.get("prüfung") or [])
            for alt_pfad, neu_pfad in ((alt_pack, str(echt_pack)), (alt_mtp, str(echt_mtp)),
                                       (alt_tokenizer, str(echt_pack / "tokenizer"))):
                if not any(f.get("wert") == alt_pfad and f.get("gefunden") == neu_pfad
                           for f in pfad_funde):
                    fund(f"Check-Bericht zeigt den Ordnerfund nicht: {alt_pfad} -> {neu_pfad}")
            bericht = strata_io.pfad_anwenden("qwen-test")
            if not bericht.get("geaendert"):
                fund(f"Anwenden ändert nichts: {bericht}")
            text = cfg.read_text(encoding="utf-8")
            if (alt in text or alt_bild in text or alt_pack in text or alt_mtp in text
                    or alt_tokenizer in text):
                fund("alte Pfade stehen noch in der Datei")
            if (str(echt) not in text or str(echt_bild) not in text
                    or str(echt_pack) not in text or str(echt_mtp) not in text
                    or str(echt_pack / "tokenizer") not in text):
                fund("neue Pfade fehlen in der Datei")
            if not (strata_io.BACKEN_FOLDER / "iq3_s-128k.json.vor-tuner").is_file():
                fund("Vorher-Kopie im Sicherungsordner fehlt")
            if any(p.name.endswith(".vor-tuner") for p in grund.iterdir()):
                fund("Vorher-Kopie liegt noch neben dem Original")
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


def fehlende() -> None:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        da = grund / "da.gguf"
        da.write_text("da", encoding="utf-8")
        fehlend = grund / "fehlt.gguf"
        ordner = grund / "pack"
        token = grund / "tokenizer"
        bild = grund / "bild.gguf"
        daten = {
            "model_name": "qwen-test", "_datei": "test.json",
            "args": ["--native", str(da), "--pack", str(ordner),
                     "--expert-cache", str(grund / "cache/exp.bin")],
            "user_args": ["--draft-model", str(fehlend)],
            "tokenizer": str(token),
            "vision": {"exe": str(grund / "engine/strata-vision"),
                       "mmproj": str(bild), "model": ""},
            "exe": str(grund / "engine/strata"), "cwd": str(grund / "alte-arbeit"),
        }
        echt = strata_io._install_records
        strata_io._install_records = lambda: {"qwen-test": daten}
        try:
            datensatz = strata_io.models_installed()[0]
            erwartet = {str(fehlend), str(ordner), str(token), str(bild)}
            if set(datensatz.get("fehlende_pfade") or []) != erwartet:
                fund(f"Fehlende Pfade sind nicht vollständig: {datensatz}")
            if str(da) not in (datensatz.get("alle_pfade") or []):
                fund(f"Vorhandene Pfade fehlen in alle_pfade: {datensatz}")
            if any("engine" in p or "alte-arbeit" in p or "cache" in p
                   for p in datensatz.get("fehlende_pfade") or []):
                fund(f"Engine, Arbeitsordner oder Cache wird als Modelldatei gezählt: {datensatz}")
        finally:
            strata_io._install_records = echt


def hauptteil() -> int:
    suche()
    ordner_suche()
    umschreiben()
    fehlende()
    if FEHLER:
        print(f"check_pfadreparatur: {FEHLER} Fund(e)")
        return 1
    print("check_pfadreparatur in Ordnung: Suche, Plan und Umschreiben passen")
    return 0


if __name__ == "__main__":
    raise SystemExit(hauptteil())
