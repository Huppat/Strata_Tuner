#!/usr/bin/env python3
"""Prüft, wo die Installation liest und schreibt, wenn der Knopf ohne eigenen Ordner gedrückt wird.

Der Fehler vom 26.12.2026 (anderes System): `strata install` lud in den Standardordner der
Installation („not enough free disk space in /home/hubi/programme/strata/models …“), obwohl der
angegebene Modellordner oben auf der Modellseite stand, und derselbe Fehler als Doppel-Download:
ein Reparaturlauf lud 21 GB nach, obwohl die Datei im angegebenen Modellordner stand. Jetzt gilt:
eine Funddatei im gewählten Modellordner wird daraus eingerichtet (--gguf-dir, kein Nachladen) —
auch bei einem Installationsdatensatz; nur ein Datensatz ohne Funddateien repariert an seinen
Pins; sonst lädt das neue Modell in den ersten gewählten Modellordner (--models-dir).

Der Prüfer legt Menü, Installationsdatensätze und Scan-Stand als Kunststücke daneben — es läuft
kein Strata-Befehl und kein echtes Verzeichnis wird angefasst.

Aufruf: python3 check_install_ziele.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


MENUE = {"qwen4-35b-a3b": {"title": "Qwen Qwen4-35B-A3B", "name": "Qwen4-35B-A3B",
                           "tag": "UkisAI",
                           "bauten": [{"size": "IQ3_S", "weg": "download"},
                                       {"size": "IQ2_S", "weg": "datei"}]}}


def main() -> int:
    # Die Kunststücke: Menü, Datensätze und Scan immer wieder neu gesetzt, echte Zustände bleiben
    # ungelesen, weil alle vier Zugriffe zur Aufrufzeit nachgeschaut werden.
    tuner.models_menu_cached = lambda *a, **kw: MENUE
    import strata_io
    strata_io.models_installed = lambda: []
    tuner.modell_fonde_lesen = lambda *a, **kw: {"funde": [], "uebersprungen": 0}
    strata_io.modell_ordner_lesen = lambda: ["/mnt/disk/modelle"]

    # 1. Kein Datensatz, kein Scan: das neue Modell lädt in den ersten gewählten Ordner.
    if tuner._install_ziele("qwen4-35b-a3b", "IQ3_S") != ("", "/mnt/disk/modelle"):
        fund(f"ohne Fund lädt nicht im gewählten Ordner: {tuner._install_ziele('qwen4-35b-a3b', 'IQ3_S')!r}")

    # 2. Das Modell steht als Datei im gewählten Ordner: daraus einrichten, nichts nachladen —
    #    und die Vorbereitungsdateien folgen in denselben gewählten Ordner.
    tuner.modell_fonde_lesen = lambda *a, **kw: {"funde": [
        {"familie": "qwen4-35b-a3b", "modell": "IQ3_S", "ordner": "/mnt/disk/modelle/qwen4-35b-a3b"}]}
    if tuner._install_ziele("qwen4-35b-a3b", "IQ3_S") != ("/mnt/disk/modelle/qwen4-35b-a3b",
                                                          "/mnt/disk/modelle"):
        fund(f"der Fund gewinnt nicht: {tuner._install_ziele('qwen4-35b-a3b', 'IQ3_S')!r}")

    # 3a. Ein Datensatz mit Funddateien im gewählten Ordner: der Fund gewinnt trotzdem —
    #     sonst lädt setup die fehlenden Teile in seinen Standardordner nach, obwohl sie
    #     im angegebenen Modellordner schon dastehen (26.12.2026, Benutzer).
    strata_io.models_installed = lambda: [{"modellname": "Qwen4-35B-A3B-iq3_s", "pfade": []}]
    if tuner._install_ziele("qwen4-35b-a3b", "IQ3_S") != ("/mnt/disk/modelle/qwen4-35b-a3b",
                                                          "/mnt/disk/modelle"):
        fund(f"der Fund gewinnt beim Datensatz nicht: {tuner._install_ziele('qwen4-35b-a3b', 'IQ3_S')!r}")

    # 3b. Ein Installationsdatensatz ohne Funddateien repariert an seinen Pins — ohne jeden Ordner.
    tuner.modell_fonde_lesen = lambda *a, **kw: {"funde": [], "uebersprungen": 0}
    if tuner._install_ziele("qwen4-35b-a3b", "IQ3_S") != ("", ""):
        fund(f"der Datensatz ohne Fund repariert nicht an den Pins: "
             f"{tuner._install_ziele('qwen4-35b-a3b', 'IQ3_S')!r}")

    # 4. Der Befehl trägt beide Ordner an ihrer Stelle — und startet das Modell nicht selbst
    #    nach (zweiter Start auf dem laufenden Server wäre Fehler 2, 26.12.2026).
    befehl = tuner._install_befehl("qwen4-35b-a3b", "IQ3_S", "/mnt/disk/modelle/qwen4", "/mnt/disk/modelle")
    if befehl[-4:] != ["--gguf-dir", "/mnt/disk/modelle/qwen4", "--models-dir", "/mnt/disk/modelle"]:
        fund("der Befehl trägt die Ordner nicht: " + " ".join(befehl))
    if "--no-start" not in befehl or "--yes" not in befehl:
        fund("der Befehl startet nach dem Einstand selbst: " + " ".join(befehl))
    if "--gguf-dir" in tuner._install_befehl("qwen4-35b-a3b", "IQ3_S", "", ""):
        fund("der leere Befehl trägt einen Ordner")

    # 5. Setup aus einem Ordner, der laut Strata eine andere Feinheit ist: nachfragen,
    #    statt setup mit „shard missing“ laufen zu lassen. Passende Zeilen bleiben offen.
    strata_io.models_import_plan = lambda ordner, timeout=60: {
        "candidate_selection": {"family": "qwen4-35b-a3b", "model": "UkisAI-GSQ-RCO-IQ3_S"}}
    if "fehler" not in tuner._setup_ordner_pruefen("qwen4-35b-a3b", "GSQ-RCO-IQ3_S", "/x"):
        fund("die falsche Feinheit bleibt ungefragt")
    if "fehler" in tuner._setup_ordner_pruefen("qwen4-35b-a3b", "UkisAI-GSQ-RCO-IQ3_S", "/x"):
        fund("die passende Zeile wird gesperrt")
    if "fehler" in tuner._setup_ordner_pruefen("anderes", "IQ3_S", "/x"):
        fund("eine andere Familie wird geprüft, obwohl nicht nötig")

    # 6. Verwirft setup die gefundene Datei (Größe oder SHA-256 gegen die Veröffentlichung),
    #    lädt der Lauf nach — er lässt die Datei nicht stehen. Vollständige Feinabnahmen
    #    (Stratas Warnung, „uses it as it is“) bleiben dagegen gelten, sonst läde man die
    #    eigene Feinabnahme immer wieder weg.
    abweichend = ("trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf is 16,127,163,648 bytes; "
                  "the published file is 16,613,949,664")
    if not tuner._setup_verwirft_datei(abweichend):
        fund("die andere Größe wird nicht als Verwerfung erkannt")
    pruef = ("Qwen4-35B-A3B-UkisAI-GSQ-RCO-IQ3_S-00001-of-00002.gguf does not match the "
             "published file (SHA-256 2d10…, expected b1e1…)")
    if not tuner._setup_verwirft_datei(pruef):
        fund("die abweichende SHA-256 wird nicht als Verwerfung erkannt")
    pruef2 = ("Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf does not match the pinned "
              "SHA-256 (it is 2d10…, Strata expects b1e1…); the file was kept as x.bad")
    if not tuner._setup_verwirft_datei(pruef2):
        fund("die verworfene Pin-Datei wird nicht erkannt")
    benutzung = ("trunk40-UkisAI.gguf is not the published file (SHA-256 2d10…, expected "
                 "b1e1…) but it is a complete GGUF file, so Strata uses it as it is")
    if tuner._setup_verwirft_datei(benutzung):
        fund("die benutzte Feinabnahme wird zur Nachladelast")
    groessen_warnung = ("trunk40-UkisAI.gguf is 16,127,163,648 bytes; the published file is "
                        "16,613,949,664. It is a complete GGUF file, so Strata uses it as it is")
    if tuner._setup_verwirft_datei(groessen_warnung):
        fund("die Feinabnahme-Größenwarnung wird zur Nachladelast")

    # 7. Der Fond-Scanner irrt beim Namen: ein Ordner, der als Familie/Bau erkannt wird, aber
    #    die Katalog-Hauptdatei nicht enthält (29.12.2026, Benutzer: der Qwen3.6-Ordner zählt
    #    als Ornith Q6_K), darf nicht eingerichtet werden — die Reparatur lädt nach. Hält der
    #    Ordner die Hauptdatei dagegen, gewinnt der Fund weiter (kein Nachladen).
    strata_io.models_installed = lambda: [{"modellname": "Qwen4-35B-A3B-iq3_s", "pfade": []}]
    tuner.modell_fonde_lesen = lambda *a, **kw: {"funde": [
        {"familie": "qwen4-35b-a3b", "modell": "IQ3_S", "ordner": "/mnt/disk/fremd"}]}
    echt_pruefen = tuner.tabelle.ordner_pruefen
    echt_laden = tuner.tabelle.laden
    tuner.tabelle.laden = lambda familie: {}
    try:
        tuner.tabelle.ordner_pruefen = lambda daten, modell, ordner: {
            "da": 0, "ganz": 1, "fehlt": [{"name": "Ornith-Q6_K.gguf", "art": "haupt"}],
            "abweichungen": []}
        if tuner._install_ziele("qwen4-35b-a3b", "IQ3_S") != ("", ""):
            fund(f"der fremde Fundordner richtet ein statt nachzuladen: "
                 f"{tuner._install_ziele('qwen4-35b-a3b', 'IQ3_S')!r}")
        tuner.tabelle.ordner_pruefen = lambda daten, modell, ordner: {
            "da": 1, "ganz": 1, "fehlt": [], "abweichungen": []}
        if tuner._install_ziele("qwen4-35b-a3b", "IQ3_S") != ("/mnt/disk/fremd", "/mnt/disk/modelle"):
            fund(f"der Fundordner mit Hauptdatei wird nicht eingerichtet: "
                 f"{tuner._install_ziele('qwen4-35b-a3b', 'IQ3_S')!r}")
    finally:
        tuner.tabelle.ordner_pruefen = echt_pruefen
        tuner.tabelle.laden = echt_laden

    # 8. A folder that holds only the cut view (`trunk40-<Build>.gguf`): the Setup protocol
    #    must not complain about the Scherben the view replaces (30.12.2026 — the same
    #    asymmetry that made the Model page offer 41.65 GB for files the model never opens).
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x")
        if tuner._tabelle_ordner_note("qwen4-35b-a3b", "UD-Q8_K_XL", str(grund)):
            fund(f"the view folder is still complained about: "
                 f"{tuner._tabelle_ordner_note('qwen4-35b-a3b', 'UD-Q8_K_XL', str(grund))!r}")
        if not tuner._fond_haelt_hauptdatei(str(grund), "qwen4-35b-a3b", "UD-Q8_K_XL"):
            fund("the view folder does not count as holding the main file")

    # 9. The update of a known older revision (31.12.2026): a `models_dir` given from outside
    #    is the target Strata downloads into — the update fetches the newer revision into the
    #    folder the model itself stands in, and the "new folder beside the old" way names its
    #    target right away. An empty target keeps the old rule: the first chosen folder. A
    #    gone target says so before any run starts.
    import threading
    gefaengt: list[dict] = []
    lauf_lost = threading.Event()

    def faux_lauf(**kwargs):
        gefaengt.append(kwargs)
        tuner.INSTALL.update({"laufend": False, "status": 0})
        lauf_lost.set()

    tuner._install_run = faux_lauf
    tuner._install_daten_loeschen = lambda: None
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        # the run records stay inside the checker's own folder: the helper's data dir
        # must not be written by a test (31.12.2026)
        tuner.INSTALL_DATEN = grund / "install.json"
        tuner.ZULETZT_DATEN = grund / "zuletzt_gelaufen.json"
        if tuner.install_start("qwen4-35b-a3b", "IQ3_S", trotz_download=True,
                               models_dir=str(grund / "weg")) .get("fehler", "")[:7] != "folder ":
            fund("ein fehlender Zielordner wird nicht gemeldet")
        if tuner.install_start("qwen4-35b-a3b", "IQ3_S", trotz_download=True,
                               models_dir=str(grund)) .get("ok") is not True:
            fund("der gesetzte Zielordner wird abgelehnt")
        if not lauf_lost.wait(2) or not gefaengt:
            fund("der Lauf läuft nicht")
        else:
            if gefaengt[-1]["models_dir"] != str(grund) or gefaengt[-1]["gguf_dir"]:
                fund(f"der Lauf lädt nicht in den gesetzten Ordner: {gefaengt[-1]}")
        gefaengt.clear()
        lauf_lost.clear()
        if tuner.install_start("qwen4-35b-a3b", "IQ3_S", trotz_download=True).get("ok") is not True:
            fund("der leere Zielordner läuft nicht")
        if not lauf_lost.wait(2) or not gefaengt:
            fund("der leere Zielordner läuft nicht")
        else:
            if gefaengt[-1]["models_dir"] != "/mnt/disk/modelle":
                fund(f"der leere Zielordner wartet nicht den ersten gewählten: {gefaengt[-1]}")

        # 31.12.2026: nennt ein Update-Knopf den Ordner der Datei, holt der Helfer die
        # Ebene, auf die Strata schreibt — `setup` setzt in `<models-dir>/<familie>`
        eigern = grund / "modelle" / "hersteller-qwen4-35b-a3b" / "ud-q8_k_xl"
        eigern.mkdir(parents=True)
        gefaengt.clear()
        lauf_lost.clear()
        if tuner.install_start("qwen4-35b-a3b", "IQ3_S", trotz_download=True,
                               models_dir=str(eigern)).get("ok") is not True:
            fund("der eigene Ordner des Modells wird abgelehnt")
        if not lauf_lost.wait(2) or not gefaengt:
            fund("der eigene Ordner läuft nicht")
        else:
            if gefaengt[-1]["models_dir"] != str(grund / "modelle"):
                fund(f"das Ziel steht eine Ebene zu tief: {gefaengt[-1]}")
            if gefaengt[-1]["shared_dir"] != str(grund / "modelle" / "qwen4-35b-a3b"):
                fund(f"die Neben-Dateien gehen an den falschen Ort: {gefaengt[-1]}")
        if not tuner.ZULETZT_DATEN.is_file():
            fund("der frische Lauf bleibt nicht auf der Platte stehen")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
