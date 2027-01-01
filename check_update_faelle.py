#!/usr/bin/env python3
"""Checks the known model update cases (31.12.2026, user: the helper knows which model
has a new version — no guessing). `tuner.update_faelle` reports the cases this machine
has not answered yet, inside the case's helper-version window and only when the disk
holds the older revision; `tuner.update_faelle_antwort` stores the answer so the
question never comes back.

The checker works with one fake case and fake folders: the older file (by marker and by
size), the newer file in the same folder and in a second folder, a cut view whose stamp
names the older shard, the answer marker, and the version window. Nothing real is read
or written outside the temporary folder.

Run: python3 check_update_faelle.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io
import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


ALT = "9" * 64
NEU = "a" * 64

FAELL = ({"id": "bau-eins-v2", "familie": "testfamilie", "modell": "BAU-EINS",
          "titel": "Test Familie · BAU-EINS",
          "dateien": ("Bau-Eins-00001-of-00002.gguf",),
          "neu": (NEU, 200), "alt": (ALT, 100),
          "ab": (0, 1, 84), "bis": (0, 1, 87)},)


def marke(pfad: Path, summe: str) -> None:
    pfad.with_name(pfad.name + ".done").write_text(f"sha256 {summe}\n", encoding="utf-8")


def main() -> int:
    faelle_echt = tuner.UPDATE_FAELLE
    tuner.UPDATE_FAELLE = FAELL
    fassung_echt = tuner.FASSUNG
    tuner.FASSUNG = "0.1.85"
    haus = tempfile.TemporaryDirectory()
    grund = Path(haus.name)
    tuner.UPDATE_ANTWORTEN_DATEN = grund / "antworten.json"
    bau = grund / "modelle" / "hersteller-testfamilie" / "bau-eins"
    bau.mkdir(parents=True)
    scherb = bau / "Bau-Eins-00001-of-00002.gguf"
    strata_io.modell_ordner_lesen = lambda: [str(grund / "modelle")]
    tuner.modell_ordner_auto = lambda installriert=None: []
    tuner.reparat_info = lambda name: {"familie": "testfamilie", "modell": "BAU-EINS",
                                       "titel": "Test Familie"}

    def meldung() -> list[dict]:
        return tuner.update_faelle()

    # 1. the older revision stands there: the case is named with the folder it lives in
    scherb.write_bytes(b"alt")
    marke(scherb, ALT)
    strata_io.models_installed = lambda: [{"modellname": "test-1", "pfade": [str(scherb)]}]
    found = meldung()
    if len(found) != 1:
        fund(f"der Fall mitaelterer Fassung: {found}")
    else:
        eintrag = found[0]
        if (eintrag.get("familie"), eintrag.get("modell"),
                eintrag.get("neue_bytes")) != ("testfamilie", "BAU-EINS", 200):
            fund(f"der Fall: {eintrag}")
        if eintrag.get("ordner") != str(bau):
            fund(f"der Ordner der alten Fassung: {eintrag}")
        if eintrag.get("dateien") != ["Bau-Eins-00001-of-00002.gguf"]:
            fund(f"die Datei des Falls: {eintrag}")
        if eintrag.get("teil_bytes"):
            fund(f"ohne halben Download wird ein Teil gemeldet: {eintrag}")

    # 1b. the half download of the case: the run that stopped left its pieces there —
    #     the next run continues there, so the page must say what stands where
    (bau / (scherb.name + ".part")).write_bytes(b"x" * 60)
    (bau / (scherb.name + ".part.src")).write_text(json.dumps(
        {"url": "https://example/unsloth/x/-/UD-Q8_K_XL/" + scherb.name,
         "etag": "0" * 40}), encoding="utf-8")
    found = meldung()
    if not found or found[0].get("teil_bytes") != 60 or found[0].get("teil_ordner") != str(bau):
        fund(f"der halbe Download: {found}")
    (bau / (scherb.name + ".part.src")).write_text(
        json.dumps({"url": "https://example/andere-baugestalt/andewiter.gguf"}),
        encoding="utf-8")
    found = meldung()
    if found and found[0].get("teil_bytes"):
        fund(f"ein fremder halber Download wird benutzt: {found}")
    (bau / (scherb.name + ".part")).unlink()
    (bau / (scherb.name + ".part.src")).unlink()

    # 2. without a marker the size says which revision it is
    scherb.unlink()
    scherb.with_name(scherb.name + ".done").unlink()
    scherb.write_bytes(b"x" * 100)
    if not meldung():
        fund("die alte Fassung nach Groesse wird nicht gemeldet")
    scherb.write_bytes(b"x" * 200)
    if meldung():
        fund("die neue Fassung nach Groesse wird gefragt")

    # 3. the marker names the new revision: nothing to ask
    scherb.write_bytes(b"neu")
    marke(scherb, NEU)
    if meldung():
        fund("die neue Fassung wird gefragt")

    # 4. the newer revision in a second folder beside the older one: nothing to ask
    zweit = grund / "andere-platte" / "testfamilie" / "bau-eins"
    zweit.mkdir(parents=True)
    (zweit / scherb.name).write_bytes(b"neu")
    marke(zweit / scherb.name, NEU)
    scherb.with_name(scherb.name + ".done").unlink()
    scherb.write_bytes(b"alt")
    marke(scherb, ALT)
    strata_io.modell_ordner_lesen = lambda: [str(grund / "modelle"),
                                             str(grund / "andere-platte")]
    if meldung():
        fund("die zweite Fassung im zweiten Ordner wird übersehen")

    # 5. the cut view made from the older shard: asked, and the view's folder is named
    (zweit / scherb.name).unlink()
    (zweit / (scherb.name + ".done")).unlink()
    scherb.unlink()
    scherb.with_name(scherb.name + ".done").unlink()
    ansicht = bau / "trunk40-Bau-Eins.gguf"
    ansicht.write_bytes(b"view")
    (ansicht.parent / (ansicht.name + ".prepared.json")).write_text(
        json.dumps({"tool": "qwen4_split_gguf", "version": 1,
                    "source": {"size": 100, "sha256": ALT}}), encoding="utf-8")
    found = meldung()
    if len(found) != 1 or found[0].get("ordner") != str(bau):
        fund(f"die Ansicht aus der alten Schere: {found}")
    (ansicht.parent / (ansicht.name + ".prepared.json")).write_text(
        json.dumps({"tool": "qwen4_split_gguf", "version": 1,
                    "source": {"size": 200, "sha256": NEU}}), encoding="utf-8")
    if meldung():
        fund("die Ansicht aus der neuen Schere wird gefragt")
    ansicht.unlink()
    (ansicht.parent / (ansicht.name + ".prepared.json")).unlink()

    # 6. the answer is kept: the same machine is never asked again
    scherb.write_bytes(b"alt")
    marke(scherb, ALT)
    if not meldung():
        fund("der Fall steht nicht mehr bereit")
    antwort = tuner.update_faelle_antwort("bau-eins-v2", "spaeter")
    if not antwort.get("ok"):
        fund(f"die Antwort: {antwort}")
    if meldung():
        fund("der Fall wird nach der Antwort noch einmal gemeldet")
    if not tuner.update_faelle(False):
        fund("die Modellseite bekommt den beantworteten Fall nicht mehr")
    if tuner.update_faelle_antwort("bau-eins-v2", "vielleicht").get("ok"):
        fund("eine unbekannte Antwort wird angenommen")
    if not tuner.update_faelle_antwort("anderer-fall", "ja").get("fehler"):
        fund("ein unbekannter Fall wird beantwortet")

    # 7. outside the case's version window the helper stays quiet
    tuner.update_faelle_antwort("bau-eins-v2", "ja")
    tuner.UPDATE_ANTWORTEN_DATEN.unlink()
    marke(scherb, ALT)
    scherb.write_bytes(b"alt")
    tuner.FASSUNG = "0.1.88"
    if meldung():
        fund("der Fall nach dem Fenster")
    tuner.FASSUNG = "0.1.83"
    if meldung():
        fund("der Fall vor dem Fenster")
    tuner.FASSUNG = "0.1.84"
    if not meldung():
        fund("der Fall im Fenster fehlt")

    # 8. what the start files read decides the state: the newer revision is on the disk,
    #    but the model still starts from the older one — take it over, then free the space
    (zweit / scherb.name).write_bytes(b"neu")
    marke(zweit / scherb.name, NEU)
    neue_ansicht = zweit / "trunk40-Bau-Eins.gguf"
    neue_ansicht.write_bytes(b"new view")
    (neue_ansicht.parent / (neue_ansicht.name + ".prepared.json")).write_text(
        json.dumps({"tool": "qwen4_split_gguf", "version": 1,
                    "source": {"size": 200, "sha256": NEU}}), encoding="utf-8")
    alte_ansicht = bau / "trunk40-Bau-Eins.gguf"
    alte_ansicht.write_bytes(b"old view")
    (alte_ansicht.parent / (alte_ansicht.name + ".prepared.json")).write_text(
        json.dumps({"tool": "qwen4_split_gguf", "version": 1,
                    "source": {"size": 100, "sha256": ALT}}), encoding="utf-8")
    cfg = grund / "strata-testfamilie-bau-eins.json"
    cfg.write_text(json.dumps({"model_name": "testfamilie-bau-eins", "tokenizer": str(bau),
                               "vision": {"model": str(alte_ansicht)},
                               "args": ["--native", str(alte_ansicht),
                                        "--native-dense-gguf", str(alte_ansicht)]}),
                   encoding="utf-8")
    strata_io.BACKEN_FOLDER = grund / "backen"
    strata_io._dateien_eines_modells = lambda name: [cfg]
    if tuner.update_faelle():
        fund("die Startfrage legt sich vor die Modellseite, wenn die neue Fassung schon steht")
    if not tuner.update_faelle(False):
        fund("die Modellseite sieht den Übernehm-Fall nicht")
    gefunden = tuner.update_faelle(False)
    if not gefunden or not gefunden[0].get("uebernehmen") or gefunden[0].get("ordner") != str(bau):
        fund(f"die neue Fassung auf der Platte, der Start auf der alten: {gefunden}")
    if tuner.update_freigeben("bau-eins-v2").get("ok"):
        fund("das Freigeben ohne Zustimmung löscht Dateien")
    übernehm = tuner.update_uebernehmen("bau-eins-v2")
    if not übernehm.get("ok"):
        fund(f"das Übernehmen: {übernehm}")
    else:
        stellen = json.loads(cfg.read_text(encoding="utf-8"))["args"]
        if stellen != ["--native", str(neue_ansicht), "--native-dense-gguf", str(neue_ansicht)]:
            fund(f"die Startdatei nach dem Übernehmen: {stellen}")
        if (json.loads(cfg.read_text(encoding="utf-8")).get("vision") or {}).get("model") \
                != str(neue_ansicht):
            fund("die vision-Datei der Startdatei wird nicht umgestellt")
        if übernehm.get("ordner") != str(bau):
            fund(f"der Zielordner des Übernehmens: {übernehm}")
        if set(übernehm.get("frei_geben") or []) != {str(scherb), str(alte_ansicht)}:
            fund(f"was nach dem Übernehmen Platz gibt: {übernehm}")
    if tuner.update_faelle():
        fund("der Startfrage-Fall nach dem Übernehmen")
    nach = tuner.update_faelle(False)
    if not nach or not nach[0].get("aktuell") or not nach[0].get("alt_dateien"):
        fund(f"die Modellseite nach dem Übernehmen: {nach}")
    if not tuner.update_freigeben("bau-eins-v2", bestaetigt=True).get("ok"):
        fund("das Freigeben nach der Zustimmung")
    if scherb.exists() or alte_ansicht.exists():
        fund("die alten Blätter stehen noch")
    if (alte_ansicht.parent / (alte_ansicht.name + ".prepared.json")).exists():
        fund("der alte Quellstempel bleibt stehen")
    if not neue_ansicht.is_file():
        fund("die neue Fassung ist beim Freigeben weg")
    if tuner.update_faelle(False):
        fund("der Fall nach dem Freigeben")

        # 9. the real case list keeps its window up to the helper's own version: a version
    #    bump must not drop a hint the Models page still offers (01.01.2027, Benutzer:
    #    the hint stays as long as it only stands at the model row)
    tuner.FASSUNG = fassung_echt
    tuner.UPDATE_ANTWORTEN_DATEN = grund / "antworten-weg.json"
    for fall in faelle_echt:
        if not (tuple(fall["ab"]) <= tuner._fassung_punkte(fassung_echt) <= tuple(fall["bis"])):
            fund(f"der Fall {fall['id']} steht ausserhalb der Helfer-Fassung {fassung_echt}")

    haus.cleanup()
    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
