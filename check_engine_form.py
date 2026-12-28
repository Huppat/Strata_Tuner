#!/usr/bin/env python3
"""Prüft die Engine einer Modellform: welche Config eine eigene Engine braucht, was der Prüfbe-
richt darüber meldet, und dass der Helfer nichts herunterlädt, bevor der Bildschirm zugesagt hat.

Es wird nichts heruntergeladen und nichts installiert: geprüft wird nur die Lesung (welche Form
eine Config nennt) und die Nachfrage vor dem Download. Der Feed wird ein einziges Mal gelesen.

Auftakt: python3 check_engine_form.py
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


def startdatei(**werte) -> Path:
    """Eine Startdatei, die nur dem Prüfer gehört; ihr Port gehört niemandem."""
    daten = {"exe": "component:strata-nemochonk", "family": "nemochonk", "port": 59999,
             "args": ["--model", "none.strata"], "user_args": []}
    daten.update(werte)
    ort = Path(tempfile.mkdtemp(prefix="strata-tuner-form-"))
    pfad = ort / "probe.json"
    pfad.write_text(json.dumps(daten, indent=1, ensure_ascii=False), encoding="utf-8")
    return pfad


def fehlende_form() -> tuple[str, str]:
    """Eine Form, deren Engine auf diesem Rechner wirklich fehlt — die Prüfung darf nicht
    von einer fest eingekauften Form ausgehen (29.12.2026, Benutzer: Glimmer war als
    „fehlend" im Test stand, war aber längst installiert und der Prüfer meldete ins Leere).
    Leer, wenn alle bekannten Formen installiert sind — dann sagt der Prüfer das."""
    for form in ("dsv41", "ling32", "hy4"):
        exe = "component:strata-" + form.replace("_", "-")
        if strata_io.engine_form({"exe": exe}) == form and not strata_io._engine_path(exe):
            return form, exe
    return "", ""


# ------------------------------------------------------------------ die Form einer Config

def formen_lesen() -> None:
    """Welche Config braucht eine eigene Engine — und unter welchem Namen?

    Die Namen, wie Strata sie bricht (strata_control/shape_engine.py: component_id): `q4_lite`
    heißt in der Config `strata-q4-lite`, `inkling2` heißt `strata-inkling`."""
    erwartung = {
        "component:strata-engine": "",                    # die allgemeine Engine: keine Form
        "component:strata-nemochonk": "nemochonk",
        "component:strata-q4-lite": "q4_lite",
        "component:strata-inkling": "inkling2",
        "component:strata-dsv41": "dsv41",
        "component:strata-engine/strata": "",
        "/home/anna/strata": "",                          # eine Engine von Hand genannt
    }
    for exe, form in erwartung.items():
        gelesen = strata_io.engine_form({"exe": exe})
        if gelesen != form:
            fund(f"{exe} nennt die Form {gelesen!r}, erwartet {form!r}")


def bericht_mit_form() -> None:
    """Der Prüfbericht nennt die Form mit, damit der Bildschirm danach fragen kann."""
    form, exe = fehlende_form()
    if not form:
        print("  Hinweis: alle bekannten Formen-Engine sind installiert — nichts geprüft")
        return
    pfad = startdatei(exe=exe)                            # eine Form ohne Engine auf diesem Rechner
    bericht = strata_io.start_check(str(pfad))
    engine = next((f for f in bericht["prüfung"] if f["punkt"] == "engine"), None)
    if not engine:
        fund("der Prüfbericht meldet keine Engine")
        return
    if engine["befund"] != "fehler":
        fund(f"eine fehlende Formen-Engine wird als {engine['befund']} gemeldet")
    if engine.get("form") != form:
        fund(f"die Form fehlt im Prüfbefund: {engine.get('form')!r}")
    if not engine["text"]:
        fund("der Engine-Fund hat keinen Text")

    # eine Config ohne eigene Form bleibt beim kurzen Text und nennt keine Form
    allgemein = startdatei(exe="component:strata-engine")
    bericht2 = strata_io.start_check(str(allgemein))
    engine2 = next((f for f in bericht2["prüfung"] if f["punkt"] == "engine"), None)
    if (engine2 or {}).get("form"):
        fund("die allgemeine Engine nennt eine Form")


# ------------------------------------------------------------------ vor dem Download fragen

def nachfrage() -> None:
    """Ohne Zusage des Bildschirms wird nichts geholt — und ohne Formnamen auch nicht."""
    ohne = tuner.form_start("nemochonk")
    if "fehler" not in ohne:
        fund("der Helfer holt die Engine, ohne dass der Bildschirm zugesagt hat")
    if tuner.FORMHOLUNG["laufend"]:
        fund("ein Download ist angestoßen, obwohl niemand zugesagt hat")
    fehlerhaft = tuner.form_start("", bestaetigt=True)
    if "fehler" not in fehlerhaft:
        fund("ohne Formnamen wird ein Download angestoßen")
    if tuner.FORMHOLUNG["laufend"]:
        fund("ein Download ist angestoßen, obwohl die Config keine Form nennt")
    if "fehler" not in tuner.form_info(""):
        fund("ohne Formnamen wird der Feed gelesen")


def steuerung_und_futter() -> None:
    """Die Steuerung, über die Strata seine Pakete liest, ist da — und der Feed antwortet."""
    ordner = strata_io.steuerung_ordner()
    if not ordner.is_dir():
        fund(f"die Steuerung fehlt: {ordner}")
        return
    python = strata_io._steuerung_python()
    if not Path(python).is_file():
        fund(f"die Python der Steuerung fehlt: {python}")
    stand = strata_io.engine_form_info("nemochonk")
    if "form" not in stand:
        fund(f"der Feed antwortet nicht in seiner eigenen Form: {stand}")
    elif stand.get("fehler"):
        print("  Hinweis: der Feed sagt", stand["fehler"])
    elif stand.get("paket"):
        paket = stand["paket"]
        if not int(paket.get("download") or 0) or not int(paket.get("platte") or 0):
            fund(f"das Paket nennt keine Größen: {paket}")
        print(f"  das Paket steht bereit: {paket['fassung']}, {paket['datei']}, "
              f"{int(paket['download']) / 1e9:.1f} GB")
    elif stand.get("hier"):
        print("  die Engine ist hier installiert:", stand["hier"])


def holen_ohne_paket() -> None:
    """Der Weg, der die Engine holt, läuft und meldet zurück, was die Steuerung sagt — an einem
    Feed, den es nicht gibt, also ohne Netzwerk, ohne Download, ohne etwas zu installieren."""
    ordner = Path(tempfile.mkdtemp(prefix="strata-tuner-kein-feed-"))
    speis = str(ordner / "es-steht-kein-feed-drin")
    rueckgabe, ergebnis = strata_io.engine_holen("nemochonk", quelle=speis)
    if rueckgabe == 0:
        fund(f"ein nicht lesbarer Feed wird als Erfolg gemeldet: {ergebnis}")
    if ergebnis.get("status") != "feed":
        fund(f"der nicht lesbare Feed meldet nicht als Feed: {ergebnis}")
    if not ergebnis.get("note"):
        fund(f"die Steuerung sagt keinen Grund: {ergebnis}")
    lesen = strata_io.engine_form_info("nemochonk", quelle=speis)
    if not lesen.get("fehler"):
        fund(f"ein nicht lesbarer Feed wird ohne Grund gemeldet: {lesen}")
    if lesen.get("form") != "nemochonk":
        fund("die Lesung nennt ihre Form nicht")


def schnipsel_gueltig() -> None:
    """Die Snipsel, die in der Steuerung lesen und holen, sind lesbares Python, und der Holt-Schnipsel
    meldet seinen Fortschritt in der Zeile, die der Helfer liest."""
    for name in ("_FORM_LESEN", "_FORM_HOLEN"):
        schnitt = getattr(strata_io, name).format(steuerung="/tmp/steuerung", bauteile="/tmp/bauteile",
                                                  form="nemochonk", quelle="")
        try:
            compile(schnitt, name, "exec")
        except SyntaxError as exc:
            fund(f"{name} ist kein lesbares Python: {exc}")
    holen = strata_io._FORM_HOLEN.format(steuerung="/tmp/steuerung", bauteile="/tmp/bauteile",
                                          form="nemochonk", quelle="")
    if "PROZENT" not in holen:
        fund("der Holt-Schnipsel meldet keinen Fortschritt")
    if "ERGEBNIS" not in holen:
        fund("der Holt-Schnipsel meldet kein Ergebnis")


def listen_mit_engine() -> None:
    """Die Konfigurationsliste kennt die Engine ihrer Configs schon beim Aufzählen: eine fehlende
    wird gemeldet, eine vorhandene nicht. Die Liste fragt nichts, sie sieht nur nach."""
    eigen, vorgaben = strata_io.RUN_FOLDER, strata_io.DEFAULTS_FOLDER
    heimat = strata_io.HOME
    basis = Path(tempfile.mkdtemp(prefix="strata-tuner-liste-"))
    try:
        strata_io.HOME = basis / "eigen"
        strata_io.RUN_FOLDER = strata_io.HOME / ".local/state/strata/launch"
        strata_io.DEFAULTS_FOLDER = strata_io.HOME / ".config/strata/launch-presets"
        strata_io.EINSTELLUNGEN = basis / "einstellungen.json"
        strata_io.RUN_FOLDER.mkdir(parents=True, exist_ok=True)
        strata_io.DEFAULTS_FOLDER.mkdir(parents=True, exist_ok=True)
        form, fehl_exe = fehlende_form()
        eintraege = [("allgemeine-engine", "component:strata-engine")]
        if form:
            eintraege.insert(0, ("fehlende-form", fehl_exe))
        for slug, exe in eintraege:
            (strata_io.RUN_FOLDER / f"{slug}.json").write_text(json.dumps(
                {"exe": exe, "port": 59998, "args": ["--ctx", "1024"]}), encoding="utf-8")
            (strata_io.DEFAULTS_FOLDER / f"{slug}.json").write_text(
                json.dumps({"name": slug}), encoding="utf-8")
        punkte = {k["slug"]: k for k in strata_io.configs()}
        fehlend = punkte.get("fehlende-form") or {}
        da = punkte.get("allgemeine-engine") or {}
        if form and fehlend.get("engine_da") is not False:
            fund(f"eine fehlende Formen-Engine wird in der Liste nicht gemeldet: {fehlend}")
        if form and fehlend.get("engine_form") != form:
            fund(f"die Liste nennt die Form nicht: {fehlend.get('engine_form')!r}")
        if da.get("engine_da") is not True:
            fund(f"eine vorhandene Engine wird in der Liste als fehlend gemeldet: {da}")
        if da.get("engine_form"):
            fund("die allgemeine Engine nennt in der Liste eine Form")
    finally:
        strata_io.RUN_FOLDER, strata_io.DEFAULTS_FOLDER = eigen, vorgaben
        strata_io.HOME = heimat


def heilung_nach_dem_holen() -> None:
    """Nach dem Download stellt der Helfer die Pfade der Configs auf das neue Paket um: ein Build,
    den es hier nie gab, bleibt sonst als Bildprogramm- und Startpfad stehen, und die Prüfung
    meldet ein fehlendes Bildprogramm, bis jemand von Hand schreibt."""
    echt = (strata_io.engine_holen, strata_io.update_fix_configs, strata_io.engine_vorrat_vergessen)
    gemeldet: list[str] = []
    try:
        strata_io.engine_holen = lambda form, **kwargs: (0, {"ok": True, "note": "engine installed"})
        strata_io.update_fix_configs = lambda *args: ["ukisai.json: shapes/q4_lite/engine/0.1.89-… gesetzt"]
        strata_io.engine_vorrat_vergessen = lambda: None
        tuner._form_holen("q4_lite")
    finally:
        strata_io.engine_holen, strata_io.update_fix_configs, strata_io.engine_vorrat_vergessen = echt
    if tuner.FORMHOLUNG["status"] != 0:
        fund(f"der geübte Download meldet keinen Erfolg: {tuner.FORMHOLUNG['status']}")
    if "gesetzt" not in tuner.FORMHOLUNG["protokoll"]:
        fund("der Helfer sagt nicht, welche Config-Pfade er nach dem Download gesetzt hat")
    if tuner.FORMHOLUNG["laufend"]:
        fund("der geübte Download läuft noch")


def bildprogramm_und_form() -> None:
    """Das Bildprogramm einer Formen-Config liegt im Engine-Paket dieser Form: fehlt das Paket,
    meldet die Prüfung dasselbe wie oben (die fehlende Engine) und nicht noch einen eigenen
    Fehler. Ist das Paket da und die Datei fehlt, bleibt es ein Fehler."""
    basis = Path(tempfile.mkdtemp(prefix="strata-tuner-bildprogramm-"))
    eigene = strata_io.KOMPONENTEN
    tot = ("components/shapes/q4_lite/engine/0.1.89-linux-x86_64-cuda-cuda13/strata-vision")
    try:
        # 1. das Paket dieser Form fehlt hier: derselbe Grund, nur einmal als Hinweis
        strata_io.KOMPONENTEN = basis / "leer"
        pfad = startdatei(exe="component:strata-q4-lite", vision={"exe": str(basis / tot)})
        bericht = strata_io.start_check(str(pfad))
        stelle = next((f for f in bericht["prüfung"] if f["punkt"] == "vision"), None)
        if stelle is None:
            fund("der Prüfbericht meldet kein Bildprogramm")
        elif stelle["befund"] == "fehler":
            fund("ein Bildprogramm ohne Paket der Form wird als eigener Fehler gemeldet")
        elif stelle.get("form") != "q4_lite":
            fund(f"das Bildprogramm nennt seine Form nicht: {stelle}")

        # 2. das Paket ist da, die Datei darin nicht: ein echter Fehler
        bauteil = strata_io.KOMPONENTEN / "shapes/q4_lite/engine/0.1.93-linux-x86_64-cuda-cuda13"
        bauteil.mkdir(parents=True)
        pfad = startdatei(exe="component:strata-q4-lite", vision={"exe": str(basis / tot)})
        bericht = strata_io.start_check(str(pfad))
        stelle = next((f for f in bericht["prüfung"] if f["punkt"] == "vision"), None)
        if stelle is None or stelle["befund"] != "fehler":
            fund(f"das fehlende Bildprogramm im Paket wird nicht als Fehler gemeldet: {stelle}")
    finally:
        strata_io.KOMPONENTEN = eigene


def main() -> int:
    for name, probe in (("die Form einer Config", formen_lesen),
                        ("der Prüfbericht mit Form", bericht_mit_form),
                        ("das Bildprogramm einer Form", bildprogramm_und_form),
                        ("die Liste der Configs", listen_mit_engine),
                        ("die Nachfrage vor dem Download", nachfrage),
                        ("Steuerung und Feed", steuerung_und_futter),
                        ("die Snipsel der Steuerung", schnipsel_gueltig),
                        ("der Weg, der die Engine holt", holen_ohne_paket),
                        ("die Heilung nach dem Download", heilung_nach_dem_holen)):
        print(name + ":")
        probe()
    print("Fundstellen:", FEHLER)
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
