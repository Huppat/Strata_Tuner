#!/usr/bin/env python3
"""Prüft die Haus-Regeln und das Aufnehmen einer Config-Datei: eine gewählte Datei führt zu ihrer
Konfiguration, und eine Konfiguration von einem anderen Laufwerk wird in die eigenen Ordner
übernommen, ohne das Original anzufassen.

Es wird nichts ins echte Haus geschrieben: die eigenen Ordner zeigen während der Prüfung in einen
Vorgabeordner des Prüfers.

Auftakt: python3 check_pick.py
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


def schreibe(pfad: Path, daten: dict) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return pfad


# ------------------------------------------------------------------ die Haus-Regeln

def haus_regeln() -> None:
    """Hausordner wiedererkennen, home-relativ merken und wieder auflösen."""
    haus = strata_io.haus_wurzel("/mnt/media/System/home/anna/.config/strata/profiles/launch-a.json")
    if haus != "/mnt/media/System/home/anna":
        fund(f"die Hauswurzel des Mounted ist {haus!r}")
    if strata_io.haus_wurzel(str(strata_io.RUN_FOLDER / "a.json")) != str(strata_io.HOME):
        fund("das eigene Haus wird nicht erkannt")
    if strata_io.haus_wurzel("/mnt/media/Schnell/home/anna/models/x.gguf") != "":
        fund("ein Modellordner gibt eine Hauswurzel vor")

    eigen = str(strata_io.RUN_FOLDER / "a.json")
    gemerkt = strata_io.heim_relative(eigen)
    if not gemerkt.startswith("~/"):
        fund(f"ein Pfad im eigenen Haus wird nicht als ~/ gemerkt: {gemerkt}")
    if strata_io.heim_lesen(gemerkt) != eigen:
        fund(f"der gemerkte Pfad löst nicht zurück auf: {gemerkt}")
    fremd = "/mnt/media/Schnell/home/anna/models/x.gguf"
    if strata_io.heim_relative(fremd) != fremd or strata_io.heim_lesen(fremd) != fremd:
        fund("ein Pfad auf einem anderen Laufwerk wird verändert")

    alt = "/mnt/media/System/home/anna/.local/state/strata/launch/a.json"
    neu = strata_io.neu_verankern(alt, "/mnt/media/System/home/anna")
    if neu != str(strata_io.RUN_FOLDER / "a.json"):
        fund(f"ein Pfad aus dem anderen Haus verankert nicht hier: {neu}")
    if strata_io.neu_verankern(fremd, "/mnt/media/System/home/anna") != fremd:
        fund("ein Modellpfad wird mitverankert")
    if strata_io.in_haus(alt, "/mnt/media/Andere/home/bo") != \
            "/mnt/media/Andere/home/bo/.local/state/strata/launch/a.json":
        fund("in_haus setzt den Strang nicht um")


# ------------------------------------------------------------------ die Rollen der Dateien

def rollen() -> None:
    """Jede Datei einer Konfiguration führt über denselben Namen zu ihr."""
    expected = {
        "/x/.local/state/strata/launch/iq3_s-a.json": ("Lauf-Config", "iq3_s-a"),
        "/x/.config/strata/launch-presets/iq3_s-a.json": ("Startvorgabe", "iq3_s-a"),
        "/x/.local/state/strata/launch/iq3_s-a.choices.json": ("gewählte Werte", "iq3_s-a"),
        "/x/.config/strata/profiles/launch-iq3_s-a.json": ("Serving-Profil", "iq3_s-a"),
        "/x/.local/share/strata/install/strata-qwen36.json": ("Modellinstallation", "qwen36"),
        "/x/.local/share/strata/install/run-qwen36.sh": ("Startskript", "qwen36"),
    }
    for pfad, soll in expected.items():
        if strata_io._datei_rolle(Path(pfad)) != soll:
            fund(f"{Path(pfad).name}: erwartet {soll}, gefunden {strata_io._datei_rolle(Path(pfad))}")


# ------------------------------------------------------ eine fremde Config zusammenfinden und holen

def haus_zwei(basis: Path) -> Path:
    """Ein zweites Haus auf einem anderen Laufwerk: dieselben Ordner, andere Wurzel."""
    haus = basis / "mnt" / "System" / "home" / "anna"
    slug = "iq3_s-256k-dflash2"
    model = str(basis / "mnt" / "Schnell" / "home" / "anna" / "models" / "x.gguf")
    (Path(model)).parent.mkdir(parents=True, exist_ok=True)
    Path(model).write_text("gguf", encoding="utf-8")
    schreibe(haus / f".local/state/strata/launch/{slug}.json", {
        "model_name": "IQ3_S 256K DFlash2", "family": "qwen", "port": 8080,
        "model": model,
        "cwd": str(haus / ".local/state/strata/launch"),
        "log": str(haus / f".local/state/strata/launch/{slug}.engine.log"),
        "args": ["--model", model, "--native", str(haus / ".local/share/strata/terminal/0.1.75")],
        "user_args": ["--mmap-experts"],
    })
    schreibe(haus / f".config/strata/launch-presets/{slug}.json",
             {"name": "IQ3_S 256K DFlash2", "family": "qwen", "model": "IQ3_S", "port": 8080})
    schreibe(haus / f".config/strata/profiles/launch-{slug}.json", {
        "id": f"launch-{slug}", "schema_version": 1,
        "overrides": {"host": "127.0.0.1", "port": 8080},
        "source_config": str(strata_io.RUN_FOLDER / f"{slug}.json"),
    })
    return haus


def aufnehmen() -> None:
    """Ein Serving-Profil von einem anderen Laufwerk wird zur Konfiguration in den eigenen Ordnern."""
    with tempfile.TemporaryDirectory() as ordner:
        basis = Path(ordner)
        haus = haus_zwei(basis)
        slug = "iq3_s-256k-dflash2"
        profil = haus / f".config/strata/profiles/launch-{slug}.json"

        grund = strata_io.config_aus_datei(str(profil))
        if not grund.get("ok"):
            fund(f"das Profil führt zu keiner Config: {grund.get('fehler')}")
            return
        if grund["slug"] != slug:
            fund(f"der Slug aus dem Profil ist {grund['slug']!r}")
        if grund.get("lauf_config") != str(haus / f".local/state/strata/launch/{slug}.json"):
            fund(f"die Startdatei wird im anderen Haus nicht gefunden: {grund.get('lauf_config')}")

        # Die eigenen Ordner des Helfers zeigen in den Vorgabeordner des Prüfers.
        eigen, vorgaben = strata_io.RUN_FOLDER, strata_io.DEFAULTS_FOLDER
        heimat = strata_io.EINSTELLUNGEN
        try:
            strata_io.RUN_FOLDER = basis / "eigen" / ".local/state/strata/launch"
            strata_io.DEFAULTS_FOLDER = basis / "eigen" / ".config/strata/launch-presets"
            strata_io.EINSTELLUNGEN = basis / "einstellungen.json"
            hole = strata_io.config_importieren(str(profil))
            if not hole.get("ok"):
                fund(f"die Übernahme misslingt: {hole.get('fehler')}")
                return
            ziel = Path(str(hole["pfad"]))
            if ziel != strata_io.RUN_FOLDER / f"{slug}.json":
                fund(f"die Kopie liegt nicht im eigenen Launch-Ordner: {ziel}")
            daten = json.loads(ziel.read_text(encoding="utf-8"))
            if str(daten.get("cwd", "")).startswith(str(haus)):
                fund(f"cwd zeigt weiter ins alte Haus: {daten.get('cwd')}")
            if not str(daten.get("log", "")).startswith(str(strata_io.RUN_FOLDER)):
                fund(f"log zeigt weiter ins alte Haus: {daten.get('log')}")
            model = str(daten["args"][1])
            if "Schnell" not in model:
                fund(f"der Modellpfad auf dem anderen Laufwerk wurde umgeschrieben: {model}")
            if str(daten["args"][3]).startswith(str(haus)):
                fund(f"--native zeigt weiter ins alte Haus: {daten['args'][3]}")
            vorgabe = strata_io.DEFAULTS_FOLDER / f"{slug}.json"
            if not vorgabe.is_file():
                fund("die Startvorgabe wurde nicht übernommen")

            unveraendert = json.loads((haus / f".local/state/strata/launch/{slug}.json")
                                      .read_text(encoding="utf-8"))
            if not str(unveraendert.get("cwd", "")).startswith(str(haus)):
                fund("das Original auf dem anderen Laufwerk ist verändert")

            # Dieselbe Datei noch einmal aufgenommen: gemeint ist dieselbe Konfiguration, nicht
            # eine zweite Kopie mit „-2“ daneben.
            zweite = strata_io.config_importieren(str(profil))
            if not zweite.get("ok"):
                fund(f"die zweite Übernahme misslingt: {zweite.get('fehler')}")
            elif Path(str(zweite["pfad"])) != Path(str(hole["pfad"])):
                fund(f"die zweite Übernahme legt eine zweite Config an: {zweite.get('pfad')}")
            elif slug not in str(zweite.get("hinweis") or ""):
                fund(f"die vorhandene Übernahme wird nicht genannt: {zweite.get('hinweis')}")

            # Eine andere Datei mit demselben Namen ist noch nicht übernommen: die bekommt „-2“.
            anderes = schreibe(basis / "mnt" / "Anderes" / "home" / "bo" /
                               f".local/state/strata/launch/{slug}.json",
                               {"model_name": "Andere Config", "family": "qwen", "port": 8090,
                                "args": ["--model", "/sonst/eine/gguf"]})
            dritte = strata_io.config_importieren(str(anderes))
            if not dritte.get("ok"):
                fund(f"die andere Datei wird nicht übernommen: {dritte.get('fehler')}")
            elif Path(str(dritte["pfad"])).name == f"{slug}.json":
                fund("ein Namensstreit mit einer anderen Quelle wird nicht aufgelöst")
        finally:
            strata_io.RUN_FOLDER, strata_io.DEFAULTS_FOLDER = eigen, vorgaben
            strata_io.EINSTELLUNGEN = heimat


def stuck() -> None:
    """Ohne Startdatei und Startvorgabe gibt es keinen Grund, eine Datei zu laden."""
    with tempfile.TemporaryDirectory() as ordner:
        haus = Path(ordner) / "mnt" / "Andere" / "home" / "bo"
        verwaist = schreibe(haus / ".config/strata/profiles/launch-phantom.json",
                            {"id": "launch-phantom", "overrides": {"port": 8080},
                             "schema_version": 1})
        grund = strata_io.config_aus_datei(str(verwaist))
        if grund.get("ok"):
            fund("eine verwaiste Profildatei wird als Config angenommen")
        fremd = schreibe(Path(ordner) / "sonst" / "notizen.json", {"hinweis": "kein Strata-Ordner"})
        if strata_io.config_aus_datei(str(fremd)).get("ok"):
            fund("eine Datei außerhalb eines Strata-Ordners wird als Config angenommen")


def schutz() -> None:
    """Eine Datei ohne args wird nicht als Konfiguration gerendert; die Startdatei vertritt sie."""
    import tuner

    with tempfile.TemporaryDirectory() as ordner:
        haus = Path(ordner) / "mnt" / "Andere" / "home" / "bo"
        slug = "iq3_s-schutz"
        start = schreibe(haus / f".local/state/strata/launch/{slug}.json",
                         {"model_name": "Schutz", "family": "qwen", "port": 8080,
                          "args": ["--model", str(haus / "x.gguf")], "user_args": []})
        profil = schreibe(haus / f".config/strata/profiles/launch-{slug}.json",
                          {"id": f"launch-{slug}", "schema_version": 1,
                           "overrides": {"port": 8080}, "source_config": str(start)})
        antwort = tuner.options_for(str(profil))
        if antwort.get("pfad") != str(start):
            fund(f"gezeigt wird nicht die Startdatei: {antwort.get('pfad')}")
        if not antwort.get("optionen"):
            fund("die Startdatei bringt keine Optionen mit")
        if not antwort.get("hinweis"):
            fund("die Übernahme bleibt ohne Grund auf der Seite")

        verwaist = schreibe(haus / ".config/strata/profiles/launch-geist.json",
                            {"id": "launch-geist", "schema_version": 1, "overrides": {}})
        try:
            tuner.options_for(str(verwaist))
            fund("eine verwaiste Profildatei wird als Konfiguration gerendert")
        except ValueError:
            pass
        erg = tuner.apply(str(verwaist), [{"name": "sampling.top_p", "wert": 0.5}], new_start=False)
        if "fehler" not in erg:
            fund("Anwenden schreibt Optionen in eine Datei ohne args")
        if json.loads(verwaist.read_text(encoding="utf-8")).get("sampling.top_p") is not None:
            fund("die Profildatei ist trotzdem geschrieben worden")


def eigene_fassung() -> None:
    """Ist dieselbe Konfiguration hier übernommen, wird die eigene Fassung gezeigt und geschrieben."""
    import tuner

    with tempfile.TemporaryDirectory() as ordner:
        basis = Path(ordner)
        haus = haus_zwei(basis)
        slug = "iq3_s-256k-dflash2"
        start = haus / f".local/state/strata/launch/{slug}.json"
        profil = haus / f".config/strata/profiles/launch-{slug}.json"
        eigen, vorgaben, heimat = strata_io.RUN_FOLDER, strata_io.DEFAULTS_FOLDER, strata_io.HOME
        einstellungen = strata_io.EINSTELLUNGEN
        try:
            strata_io.HOME = basis / "eigen"
            strata_io.RUN_FOLDER = basis / "eigen" / ".local/state/strata/launch"
            strata_io.DEFAULTS_FOLDER = basis / "eigen" / ".config/strata/launch-presets"
            strata_io.EINSTELLUNGEN = basis / "einstellungen.json"
            hole = strata_io.config_importieren(str(profil))
            if not hole.get("ok"):
                fund(f"die Übernahme misslingt: {hole.get('fehler')}")
                return

            antwort = tuner.options_for(str(profil))
            if antwort.get("pfad") != str(hole["pfad"]):
                fund(f"gezeigt wird die fremde Datei statt der eigenen Fassung: {antwort.get('pfad')}")
            if f"{slug}.json" not in str(antwort.get("hinweis") or ""):
                fund(f"die eigene Fassung wird nicht genannt: {antwort.get('hinweis')}")

            erg = tuner.apply(str(start), [{"name": "sampling.top_p", "wert": 0.5}], new_start=False)
            if "fehler" not in erg:
                fund("Anwenden schreibt in die Startdatei auf dem anderen Laufwerk")
            if "sampling.top_p" in json.loads(start.read_text(encoding="utf-8")):
                fund("die fremde Startdatei ist trotzdem geschrieben worden")
            if "sampling.top_p" in json.loads((strata_io.RUN_FOLDER / f"{slug}.json")
                                              .read_text(encoding="utf-8")):
                fund("die abgelehnte Änderung ist in der eigenen Fassung gelandet")
            # Über die eigene Fassung darf dieselbe Änderung natürlich geschrieben werden.
            erg = tuner.apply(str(hole["pfad"]), [{"name": "sampling.top_p", "wert": 0.5}],
                              new_start=False)
            if "fehler" in erg:
                fund(f"die eigene Fassung lehnt Anwenden ab: {erg['fehler']}")
        finally:
            strata_io.RUN_FOLDER, strata_io.DEFAULTS_FOLDER = eigen, vorgaben
            strata_io.HOME = heimat
            strata_io.EINSTELLUNGEN = einstellungen


def konflikt_zaehler() -> None:
    """Der Port-Zähler hängt an jeder Liste: `/api/folder` und `/api/beginning` müssen ihn beide
    mitgeben, sonst verschwindet der Konfliktblick beim periodischen Nachsehen der Oberfläche."""
    import tuner

    erg = tuner.port_conflicts([{"port": 8080}, {"port": 8080}, {"port": 8090}, {}])
    if [e["port_konflikt"] for e in erg] != [1, 1, 0, 0]:
        fund(f"der Port-Zähler stimmt nicht: {[e.get('port_konflikt') for e in erg]}")


def main() -> int:
    for name, probe in (("Haus-Regeln", haus_regeln), ("Rollen der Dateien", rollen),
                        ("eine fremde Config aufnehmen", aufnehmen), ("ohne Startdatei", stuck),
                        ("eine Datei ohne args", schutz), ("die eigene Fassung benutzen",
                                                            eigene_fassung),
                        ("der Port-Zähler der Liste", konflikt_zaehler)):
        print(f"{name}:")
        probe()
    print("geprüft" if not FEHLER else f"{FEHLER} Fund")
    return 0 if not FEHLER else 1


if __name__ == "__main__":
    raise SystemExit(main())
