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
                     "--expert-cache", str(grund / "cache/exp.bin"),
                     "--expert-profile-save", str(grund / "schreibt-neu.bin")],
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
            # Das Schreib-Ziel von --expert-profile-save schreibt die Engine beim Dienen selbst:
            # es ist nie eine fehlende Eingabe (29.12.2026, Benutzer: ein laufendes Modell meldete
            # „1 path missing", weil dort erst die Expert-Profile hinge schreibt).
            schreibt = str(grund / "schreibt-neu.bin")
            if schreibt in (datensatz.get("fehlende_pfade") or []):
                fund(f"Das Schreib-Ziel der Engine zählt als fehlende Eingabe: {datensatz}")
            if schreibt in (datensatz.get("alle_pfade") or []):
                fund(f"Das Schreib-Ziel der Engine zählt als Modelldatei: {datensatz}")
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
def pack_heilung() -> int:
    """Die toten Referenzen der Paket-Metadaten werden auf den wahren Ort der Datei umgeschrieben
    — über die eigene Config des Modells (billig, kein Plattensuch-Lauf), und das JSON bleibt
    gültig (29.12.2026)."""
    with tempfile.TemporaryDirectory() as o:
        w = Path(o)
        pack_dir = w / "packs" / "p"
        pack_dir.mkdir(parents=True)
        dead = w / "alt" / "xx.gguf"                        # tote Referenz: nirgends zu finden
        (pack_dir / "compat.json").write_text(json.dumps({"source": str(dead)}), encoding="utf-8")
        bau = w / "bau"
        bau.mkdir()
        echt = bau / "xx.gguf"                              # gleicher Name, wahrer Ort
        echt.write_text("x", encoding="utf-8")
        cfg = w / "cfg.json"
        cfg.write_text(json.dumps({"args": ["--pack", str(pack_dir), "--native", str(echt)]}),
                       encoding="utf-8")
        grund_dateien = strata_io._dateien_eines_modells
        grund_wurzeln = strata_io.pfad_such_wurzeln
        strata_io._dateien_eines_modells = lambda name: [cfg] if name == "p" else []
        strata_io.pfad_such_wurzeln = lambda: [w]           # die Suche hätte hier nur nachschauen
        try:
            umbau = strata_io.pack_pfade_heilen("p")
            if umbau.get(str(pack_dir), {}).get(str(dead)) != str(echt):
                fund(f"pack_pfade_heilen setzt die Referenz falsch: {umbau}")
            text = (pack_dir / "compat.json").read_text(encoding="utf-8")
            if str(dead) in text or str(echt) not in text:
                fund(f"das Pack-JSON wurde nicht auf den wahren Ort geschrieben: {text}")
            try:
                json.loads(text)
            except ValueError:
                fund("das umgeschriebene Pack-JSON ist kaputt")
            if strata_io.pack_ausstaende("p"):
                fund("nach der Heilung bleiben alte Pack-Referenzen stehen")
        finally:
            strata_io._dateien_eines_modells = grund_dateien
            strata_io.pfad_such_wurzeln = grund_wurzeln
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

            # 5. Der Reparaturlauf ohne Download: tote Pack-Referenzen werden auf den wahren
            #    Ort der Datei umgeschrieben. Ein Strata-Lauf (prepare oder setup) darf hier
            #    nie starten — er würde Dateien aus dem Netz laden (29.12.2026, Benutzer:
            #    „da ist irgendwas am Runterladen, ohne mich zu fragen").
            angwandt: dict = {}

            def pfad_anwenden(name, *, suche=None):
                angwandt["name"] = name
                return {"geaendert": 2, "dateien": []}
            grund_anwenden = strata_io.pfad_anwenden
            grund_plan = strata_io.pfad_wiederherstellung
            grund_neubau = strata_io.pack_neubau
            grund_setup = strata_io.setup_ordner_einrichten
            grund_ordner = strata_io._modell_ordner
            grund_suchfelder = strata_io._pfad_suchfelder
            grund_wurzeln = strata_io.pfad_such_wurzeln
            grund_refresh = tuner.models_refresh
            setup_lief: list = []
            neubau_lief: list = []
            strata_io.pfad_anwenden = pfad_anwenden
            strata_io.pfad_wiederherstellung = lambda name, suche=None: [
                {"datei": str(config), "alt": str(wurzel / "models" / "es-fehlt.gguf"),
                 "neu": str(heil / "da.gguf"), "art": "datei", "kandidaten": []}]
            # Startet ein Strata-Lauf doch, beißt der Prüfer zu — hier darf er nie laufen.
            strata_io.pack_neubau = (lambda *a, **kw: neubau_lief.append(1) or (0, ""))
            strata_io.setup_ordner_einrichten = (lambda *a, **kw: setup_lief.append(1) or (0, ""))
            strata_io._modell_ordner = lambda name: str(heil)
            # die Suche liefert einen kontrollierten Treffer: die echte Datei gleichen Namens
            # steht im Unterordner.
            strata_io.pfad_such_wurzeln = lambda: [wurzel]
            strata_io._pfad_suchfelder = lambda pfad, memo, wurzeln: {
                "gefunden": str(heil / "bau" / "es-fehlt.gguf"), "kandidaten": [], "eindeutig": True}
            tuner.models_refresh = lambda *a, **kw: None
            try:
                (heil / "bau").mkdir(exist_ok=True)
                (heil / "bau" / "es-fehlt.gguf").write_text("echter-ort", encoding="utf-8")
                bericht = tuner.model_reparatur("test")
                if angwandt.get("name") != "test":
                    fund("die Pfadkorrektur läuft nicht")
                if setup_lief or neubau_lief:
                    fund("der Reparaturlauf hat einen Strata-Lauf gestartet — Download-Gefahr")
                if not any("now points to where the files really stand" in m
                           for m in bericht["meldungen"]):
                    fund(f"die Pack-Verweis-Heilung fehlt in der Meldung: {bericht['meldungen']}")
                if str(heil / "bau" / "es-fehlt.gguf") not in (
                        pack / "compat-bf16.json").read_text(encoding="utf-8"):
                    fund("das Pack-JSON wurde nicht auf den wahren Ort umgeschrieben")
                if strata_io.pack_ausstaende("test"):
                    fund("nach der Heilung bleiben alte Pack-Referenzen stehen")
                # 6. Echte Lücke: Config-Pin auf eine Datei, die nirgends steht — gemeldet,
                #    nie heruntergeladen.
                bericht2 = tuner.model_reparatur("test2")
                if setup_lief or neubau_lief:
                    fund("der Reparaturlauf einer echten Lücke startet einen Strata-Lauf — "
                         "Download-Gefahr")
                if not any("truly missing" in m for m in bericht2["meldungen"]):
                    fund(f"die echte Lücke bleibt ungemeldet: {bericht2['meldungen']}")
            finally:
                strata_io.pfad_anwenden = grund_anwenden
                strata_io.pfad_wiederherstellung = grund_plan
                strata_io.pack_neubau = grund_neubau
                strata_io.setup_ordner_einrichten = grund_setup
                strata_io._modell_ordner = grund_ordner
                strata_io._pfad_suchfelder = grund_suchfelder
                strata_io.pfad_such_wurzeln = grund_wurzeln
                tuner.models_refresh = grund_refresh
        finally:
            strata_io._dateien_eines_modells = grund

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


def haupt_datei_zuordnung() -> None:
    """Die Zuordnung der Hauptdatei: eine Config zeigt auf eine vorhandene, aber falsche Datei.
    Der Katalog (Größe + Prüfumme) entscheidet — nicht der Dateiname. Echte Datei gefunden:
    umschreiben; nirgends gefunden: Lücke melden (29.12.2026, Benutzer: die Ornith-Config zeigte
    auf die Qwen3.6-Datei, der Katalog gab aber Ornith Q6_K vor). Nie ein Download."""
    global FEHLER
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        config = grund / "strata-test.json"
        falsch = grund / "models" / "wrong.gguf"
        falsch.parent.mkdir(parents=True)
        falsch.write_bytes(b"wrong")                 # Größe paßt nicht zur Soll-Liste
        config.write_text(json.dumps({"args": ["--native", str(falsch)]}), encoding="utf-8")
        soll = {"art": "haupt", "name": "right.gguf", "bytes": 9_999_999, "sha256": "a" * 64}
        katalog = {"hersteller": {"strata-pack": {"T1": {"dateien": [soll]}}}}
        grund_laden = strata_io.tabelle.laden
        grund_dateien = strata_io._dateien_eines_modells
        grund_wurzeln = strata_io.pfad_such_wurzeln
        grund_backen = strata_io.BACKEN_FOLDER
        try:
            strata_io.tabelle.laden = lambda familie: katalog
            strata_io._dateien_eines_modells = lambda name: [config]
            strata_io.pfad_such_wurzeln = lambda: [grund]
            strata_io.BACKEN_FOLDER = grund / "backen"

            # 1. Die abweichende Datei fällt auf, obwohl sie vorhanden ist.
            if strata_io.haupt_datei_abweichung("test", "fam", "T1") != [str(falsch)]:
                fund(f"die falsche Hauptdatei fällt nicht auf: "
                     f"{strata_io.haupt_datei_abweichung('test', 'fam', 'T1')}")

            # 2. Ohne echte Datei im Ordner: nur Lücke, keine Umschreibung.
            tausche, luecken = strata_io.haupt_datei_umschreibung("test", "fam", "T1")
            if tausche:
                fund(f"ohne echte Datei wird verstellt, obwohl sie fehlt: {tausche}")
            if not luecken or luecken[0]["soll"] != ["right.gguf"]:
                fund(f"die Lücke der fehlenden Katalogdatei fehlt: {luecken}")

            # 3. Die echte Katalogdatei steht da (Name + Größe passend): umschreiben und anwenden.
            echt = grund / "models" / "right.gguf"
            echt.write_bytes(b"x" * 9_999_999)
            tausche, luecken = strata_io.haupt_datei_umschreibung("test", "fam", "T1")
            if not tausche or tausche[0]["neu"] != str(echt):
                fund(f"die echte Katalogdatei wird nicht gefunden: {tausche}")
            if luecken:
                fund(f"bei gefundener Datei bleibt eine Lücke stehen: {luecken}")
            if strata_io.haupt_datei_anwenden(tausche) != 1:
                fund("die Umschreibung zählt nicht")
            text = config.read_text(encoding="utf-8")
            if str(echt) not in text or str(falsch) in text:
                fund(f"die Config zeigt weiter auf die falsche Datei: {text}")
            if strata_io.haupt_datei_abweichung("test", "fam", "T1"):
                fund("nach der Umschreibung bleibt die Abweichung bestehen")
        finally:
            strata_io.tabelle.laden = grund_laden
            strata_io._dateien_eines_modells = grund_dateien
            strata_io.pfad_such_wurzeln = grund_wurzeln
            strata_io.BACKEN_FOLDER = grund_backen
    print(f"Fehler: {FEHLER}")


def main() -> int:
    # Die Stuecke setzen globale Pfade auf Tempordner; das echte Haus bleibt danach erhalten.
    komponenten_vorher = strata_io.KOMPONENTEN
    terminal_vorher = strata_io.TERMINAL_ROOT
    for lauf in (pfad_berichtigung, pack_heilung, laufwerk_und_metadaten, haupt_datei_zuordnung):
        lauf()
    strata_io.KOMPONENTEN = komponenten_vorher
    strata_io.TERMINAL_ROOT = terminal_vorher
    print("Fehler: " + str(FEHLER))
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
