#!/usr/bin/env python3
"""Prueft die Pfadberichtigung: Suche, Plan, Umschreiben — und die Laufwerke dahinter.

Zusammengewachsen aus zwei Stuecken: die Berichtigung des Check-Knopfs (Dateien wiederfinden,
Pfade umschreiben, .vor-tuner-Kopie) und die Reparatur des Repaturen-Kopfs (Laufwerkssuche,
Paket-Metadaten auf fremden Pfaden, fehlende Pins).

Geprüft wird in Tempordnern: kein echter Strata-Lauf, kein echtes Laufwerk, keine echte Config.

Aufruf: python3 check_pfadreparatur.py
"""
from __future__ import annotations

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)
import tempfile
from pathlib import Path
import strata_io
import json
import tuner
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
def pfad_berichtigung() -> int:
    suche()
    ordner_suche()
    umschreiben()
    fehlende()
    if FEHLER:
        print(f"check_pfadreparatur: {FEHLER} Fund(e)")
        return 1
    print("check_pfadreparatur in Ordnung: Suche, Plan und Umschreiben passen")
    return 0
def laufwerk_und_metadaten() -> int:
    # 1. Die Mountpunkte: echte Geräte ja, Netze und Sondermüll nein, die Wurzel nie.
    with tempfile.TemporaryDirectory(dir=str(Path(__file__).parent)) as trs:
        l1, l2 = Path(trs) / "HiSpeed", Path(trs) / "home"
        l1.mkdir(), l2.mkdir()
        ausgabe = "\n".join([
            f"{l1} /dev/sdb1 ext4",
            "/anders/HiSpeed /dev/sdc1 ext4",
            f"{l2} /dev/nvme0n1p2 ext4",
            f"/ {l2} ext4",
            "/srv/fern  //nas/freigabe cifs",
            "/run/extra tmpfs",
        ])
        found = [str(p) for p in strata_io._mount_ziele(ausgabe)]
        if str(l1) not in found or str(l2) not in found:
            fund(f"die echten Laufwerke fehlen: {found}")
        if any(p in found for p in ("/", "/srv/fern", "/run/extra", "/mnt/media/HiSpeed")):
            fund(f"Wurzel oder Netzlaufwerk wird durchsucht: {found}")

    with tempfile.TemporaryDirectory() as ordner:
        wurzel = Path(ordner)

        # 2. Paket-Metadaten auf fremden Pfaden: ein compat-Paket, das eine Datei eines
        #    anderen Systems (oder eines umgezogenen Ordners) referenziert.
        pack = wurzel / "packs" / "iq3_s"
        pack.mkdir(parents=True)
        (pack / "compat-bf16.json").write_text(json.dumps({
            "source": str(wurzel / "models" / "es-fehlt.gguf"),
            "rounding": "nearest-even",
            "tensors": [{"name": "blk.0.weight", "bytes": 1}],
        }), encoding="utf-8")
        heil = wurzel / "models"
        heil.mkdir(parents=True)
        (heil / "es-fehlt.gguf")  # fehlt absichtlich
        (pack / "index.txt").write_text("tensor 0 0 0\n", encoding="utf-8")

        # 3. Eine Config mit vollständigen Pins — daneben das fremde Paket. Eine zweite
        #    Config mit echter Lücke — die meldet nur Download, kein Paketneubau.
        (heil / "da.gguf").write_bytes(b"x" * 10)
        config = wurzel / "strata-test.json"
        config.write_text(json.dumps({
            "args": ["--pack", str(pack), "--native", str(heil / "da.gguf")],
        }), encoding="utf-8")
        lucke = wurzel / "strata-test2.json"
        lucke.write_text(json.dumps({
            "args": ["--native", str(wurzel / "models" / "es-fehlt.gguf"),
                     "--cache", str(wurzel / "cache" / "exp-cache.bin")],
        }), encoding="utf-8")
        grund = strata_io._dateien_eines_modells

        def dateien(name):
            if name == "test":
                return [config]
            if name == "test2":
                return [config, lucke]
            return []
        strata_io._dateien_eines_modells = dateien
        try:
            stand = strata_io.pack_ausstaende("test")
            if list(stand) != [str(pack)]:
                fund(f"das fremde Paket wird nicht erkannt: {list(stand)}")
            if str(wurzel / "models" / "es-fehlt.gguf") not in (stand.get(str(pack)) or []):
                fund(f"die fremde Referenz fehlt: {stand}")

            # 4. Die prüfende Auskunft: fehlende Pins und fremde Pakete, ohne Suche.
            probe = strata_io.pfad_pruefung("test2")
            if str(wurzel / "models" / "es-fehlt.gguf") not in probe["fehlend"]:
                fund(f"der fehlende Pin fällt nicht auf: {probe['fehlend']}")
            if any("exp-cache" in f for f in probe["fehlend"]):
                fund(f"der Laufzeit-Cache gilt als fehlend: {probe['fehlend']}")
            if not probe["packs"]:
                fund("das fremde Paket bleibt in der Prüfung still")

            # 5. Der Reparaturlauf: Pfade umschreiben, Paket neu bauen, Meldung stimmt.
            #    Der prepare-Weg kennt die Familie nicht — der volle Setup-Lauf aus den
            #    Dateien muss es richten.
            angwandt: dict = {}

            def pfad_anwenden(name, *, suche=None):
                angwandt["name"] = name
                return {"geaendert": 2, "dateien": []}
            grund_anwenden = strata_io.pfad_anwenden
            grund_plan = strata_io.pfad_wiederherstellung
            grund_neubau = strata_io.pack_neubau
            grund_setup = strata_io.setup_ordner_einrichten
            grund_ordner = strata_io._modell_ordner
            strata_io.pfad_anwenden = pfad_anwenden
            strata_io.pfad_wiederherstellung = lambda name, suche=None: [
                {"datei": str(config), "alt": str(wurzel / "models" / "es-fehlt.gguf"),
                 "neu": str(heil / "da.gguf"), "art": "datei", "kandidaten": []}]
            strata_io.pack_neubau = (lambda ordner, gguf, familie="", modell="",
                                     timeout=14400: (2, "cannot prepare"))
            strata_io.setup_ordner_einrichten = (lambda familie, modell, gguf,
                                                 timeout=14400: (0, "fertig"))
            strata_io._modell_ordner = lambda name: str(heil)
            grund_refresh = tuner.models_refresh
            grund_info = tuner.reparat_info
            grund_abgleich = tuner.tabelle.abgleich
            # die Tabelle nennt keine Lücke: der Setup-Aufbau des Packs ist sicher erlaubt
            tuner.tabelle.abgleich = lambda daten, modell, ordner: {"fehlt": []}
            tuner.models_refresh = lambda *a, **kw: None
            tuner.reparat_info = lambda name: {"familie": "qwen", "modell": "IQ3_S"}
            try:
                bericht = tuner.model_reparatur("test")
                if angwandt.get("name") != "test":
                    fund("die Pfadkorrektur läuft nicht")
                if not any("rebuilt for this machine" in m for m in bericht["meldungen"]):
                    fund(f"der Paketneubau fehlt in der Meldung: {bericht['meldungen']}")
                # 5b. nennt die Tabelle aber eine Lücke, darf der Setup-Aufbau nie laufen —
                # er würde die fehlenden Dateien aus dem Netz laden (29.12.2026, Benutzer)
                tuner.tabelle.abgleich = lambda daten, modell, ordner: {
                    "fehlt": [{"name": "es-fehlt.txt", "bytes": 5_000_000_000}]}
                setup_lief = []
                strata_io.setup_ordner_einrichten = (lambda familie, modell, gguf,
                                                     timeout=14400: setup_lief.append(1) or (0, ""))
                bericht5 = tuner.model_reparatur("test")
                if setup_lief:
                    fund("bei Tabellenlücken baut der Setup-Lauf das Pack — Download-Gefahr")
                if not any("could not be rebuilt" in m for m in bericht5["meldungen"]):
                    fund(f"der fehlende Paketneubau mit Lücke bleibt ungemeldet: "
                         f"{bericht5['meldungen']}")
                tuner.tabelle.abgleich = lambda daten, modell, ordner: {"fehlt": []}
                # 6. Echte Lücke: kein Paketneubau, kein Download — der Knopf meldet ihn nur.
                bericht2 = tuner.model_reparatur("test2")
                if not any("truly missing" in m for m in bericht2["meldungen"]):
                    fund(f"die echte Lücke bleibt ungemeldet: {bericht2['meldungen']}")
                if any("pack rebuilt" in m for m in bericht2["meldungen"]):
                    fund("bei fehlenden Dateien wird das Paket trotzdem neu gebaut")
            finally:
                tuner.tabelle.abgleich = grund_abgleich
                strata_io.pfad_anwenden = grund_anwenden
                strata_io.pfad_wiederherstellung = grund_plan
                strata_io.pack_neubau = grund_neubau
                strata_io.setup_ordner_einrichten = grund_setup
                strata_io._modell_ordner = grund_ordner
                tuner.models_refresh = grund_refresh
                tuner.reparat_info = grund_info
        finally:
            strata_io._dateien_eines_modells = grund

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


def main() -> int:
    # Die Stuecke setzen globale Pfade auf Tempordner; das echte Haus bleibt danach erhalten.
    komponenten_vorher = strata_io.KOMPONENTEN
    terminal_vorher = strata_io.TERMINAL_ROOT
    for lauf in (pfad_berichtigung, laufwerk_und_metadaten):
        lauf()
    strata_io.KOMPONENTEN = komponenten_vorher
    strata_io.TERMINAL_ROOT = terminal_vorher
    print("Fehler: " + str(FEHLER))
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
