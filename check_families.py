#!/usr/bin/env python3
"""Liest nur und prüft die Familien des Kataloges gegen Stratas eigene Tabellen auf der Platte.

Vier Behauptungen, jede mit Grund, warum sie den Tuner etwas angeht:

1. Jede Startdatei, die die Steuerung der installierten Fassung nennt, hat eine Vorlage im Katalog.
   Fehlt sie, bleibt ein laufendes Modell ohne Optionen da (`ui.update.without_template`).
2. Jedes Engine-Programm, das die Steuerung nennt, gehört zu einer Familie des Kataloges — sonst
   läuft eine Form unter `qwen` durch den Tuner und bekommt Schalter, die ihre Engine nicht kennt.
3. Jede Familie des Kataloges hat einen Eintrag in `data/inventur.json` und mindestens eine Option.
4. Jede Reasoning-Stufe, die eine Vorlage zuläßt, steht wörtlich in den Modulen dieser Familie.
5. Jeder Engine-Bau auf der Platte steht in `data/inventur.json`.

Kein Modellstart, kein Messlauf, kein Schreiben. Die Begründung der einzelnen Schalter prüft
`check_catalog_gaps.py`; hier geht es um die Familien selbst.

Aufruf: python3 check_families.py
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import catalog
import strata_io

BASE = Path(__file__).resolve().parent
INVENTUR = BASE / "data" / "inventur.json"
CONTROL_ROOT = Path.home() / ".local/share/strata/components/control"

#: Die Familien, deren Inventur nur die Engine einer Unterform meint (dsv41 und qwen4 teilen sich
#: die Schalter mit qwen3 nicht, haben aber dieselben Katalog-Reihen wie qwen).
#: q36 ist kein Familien-Zweig, sondern der q36-Pfad der allgemeinen qwen-Engine (generate.cpp
#: schaltet `qwen35moe` in src/qwen35/q36_engine.cu): eigener, schmaler Parse-Block, eigene
#: Inventur-Gruppe, aber dieselbe Katalog-Reihe wie qwen3 (2.1.2027).
EXTRA_INVENTUR = {"qwen4": "qwen3", "q36": "qwen3",
                  # die Umgebungsvariaten des q36-Zweigs sind keine Familie: eine eigene Liste in
                  # der Inventur, gelesen aus denselben Quelltext (usage.check haelt die
                  # Umgebungszeilen des Katalogs dagegen)
                  "q36_umgebung": "qwen36",
                  # die Config-Schluessel der Steuerung, die Engine-Schalter schreiben: eine eigene
                  # Liste, gelesen aus dem Steuerungs-Paket (usage.check haelt genau diese
                  # Katalogzeilen dagegen)
                  "config_schluessel": "qwen"}

#: Wo die Reasoning-Worte einer Familie stehen: die Serve-Schicht (die den Start zusammenbaut und
#: die Anfrage prüft) und die Control-Schicht (die die Config prüft). Dazu die gemeinsame Prüfstelle
#: für POST /settings, denn dort stehen die Worte der Familien, die keine eigene Gruppe haben.
#: Die Prüfstelle für POST /settings: dort stehen die Stufenworten der Familien, die dort keine
#: eigene Gruppe haben (qwen3, inkling2, dsv41).
SHARED_CHECK = "serve/server_parts/http_api.py"

FAMILY_MODULES = {
    "qwen3": (SHARED_CHECK, "serve/server_parts/engines.py",
              "serve/server.py", "strata_control/setup_config.py", "strata_control/arg_layers.py"),
    "qwen4": ("serve/qwen4_dialect.py", "serve/qwen4_kind.py", "strata_control/qwen4_family.py"),
    "inkling2": ("serve/inkling_dialect.py", "serve/inkling_kind.py",
                 "strata_control/inkling_family.py"),
    "nemochonk": ("serve/nemochonk_dialect.py", "serve/nemochonk_kind.py",
                  "strata_control/nemochonk_family.py"),
    "dsv41": ("serve/dsv41_kind.py", "strata_control/dsv41_family.py", "strata_control/dsv41_fit.py"),
    "glimmer": ("serve/muse_dialect.py", "serve/muse_kind.py", "serve/glimmer_dialect.py",
                "serve/glimmer_kind.py", "strata_control/glimmer_family.py"),
    "ling32": ("serve/ling32_dialect.py", "serve/ling32_kind.py", "strata_control/ling32_family.py"),
    "hy4": ("serve/hy4_dialect.py", "serve/hy4_kind.py", "strata_control/hy4_family.py"),
}

COMPONENT = re.compile(r'"(component:strata-[a-z0-9-]+)"')
ENGINE_EXE = re.compile(r'^\s*(?:EXE|EXE_PREFIX|EXE_PREFIXES)\s*=\s*(.*)$', re.MULTILINE)
PROGRAMM = re.compile(r'"(strata-[a-z0-9-]+)(?:\.exe)?"')


def last_control() -> Path | None:
    """Die neueste Control-Fassung auf der Platte, wenn es eine gibt."""
    if not CONTROL_ROOT.is_dir():
        return None
    def numbers(probe: Path) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", probe.name)) or (-1,)

    for version in sorted((p for p in CONTROL_ROOT.iterdir() if p.is_dir()),
                          key=numbers, reverse=True):
        if (version / "strata_control").is_dir():
            return version
    return None


def prüf_module(control: Path, *muster: str) -> list[Path]:
    """Die Module der Steuerung zu diesen Mustern, einmal, in fester Reihenfolge."""
    module: list[Path] = []
    for muster in muster:
        module += [p for p in control.glob(muster) if p.is_file()]
    return sorted(set(module), key=lambda p: str(p))


def start_files(control: Path) -> dict[str, str]:
    """Die Startdateien, die die Steuerung nennt, mit dem Modul, das sie nennt."""
    funde: dict[str, str] = {}
    for modul in prüf_module(control, "serve/*.py", "strata_control/*_family.py"):
        text = modul.read_text(encoding="utf-8", errors="replace")
        for name in COMPONENT.findall(text):
            funde.setdefault(name, str(modul.relative_to(control)))
    return funde


def engine_programme(control: Path) -> dict[str, str]:
    """Die Engine-Programme je Form, wie die Steuerung sie schreibt (`strata-muse`, `strata-hy4`).
    Dazu das Modul, das sie nennt — aus ihm stammt die Auskunft."""
    funde: dict[str, str] = {}
    for modul in prüf_module(control, "serve/*_kind.py", "strata_control/*_family.py"):
        text = modul.read_text(encoding="utf-8", errors="replace")
        for zuweisung in ENGINE_EXE.findall(text):
            for name in PROGRAMM.findall(zuweisung):
                if name in ("strata-engine", "strata-control"):
                    continue
                funde.setdefault(name, str(modul.relative_to(control)))
    return funde


def prüfe_startdateien(control: Path) -> int:
    """1. Kennt der Katalog jede Startdatei, die die Steuerung nennt?"""
    fehlend = []
    for name, modul in sorted(start_files(control).items()):
        if catalog.template_for(name) is None:
            fehlend.append(f"{name} (genannt in {modul})")
    print(f"Startdateien der Steuerung: {len(start_files(control))}")
    print("  ohne Vorlage:", fehlend or "keine")
    return len(fehlend)


def prüfe_engine_namen(control: Path) -> int:
    """2. Ordnet der Tuner jedes Engine-Programm einer Familie des Kataloges zu?"""
    programme = engine_programme(control)
    fehlend = []
    for name, modul in sorted(programme.items()):
        familie = strata_io.model_family({}, exe=name)
        if familie not in catalog.FAMILY_TO_TEMPLATE:
            fehlend.append(f"{name} (genannt in {modul}) → Familie {familie or 'le'}")
    print(f"Engine-Programme der Steuerung: {len(programme)}")
    print("  ohne Familien-Gruppe:", fehlend or "keine")
    return len(fehlend)


def prüfe_familien() -> int:
    """3. Hat jede Familie des Kataloges eine Inventur und eigene Optionen?"""
    inventur = {}
    ohne_inventur = not INVENTUR.is_file()
    if not ohne_inventur:
        inventur = json.loads(INVENTUR.read_text(encoding="utf-8"))
    fehlend = []
    for familie in catalog.ALL_ITEMS_FAMILIES:
        if familie not in inventur and familie not in EXTRA_INVENTUR and not ohne_inventur:
            fehlend.append(f"{familie}: kein Eintrag in data/inventur.json")
        if not any(familie in opt.families and opt.class_name == "engine"
                   for opt in catalog.ALL_ITEMS_OPTS):
            fehlend.append(f"{familie}: keine einzige Engine-Option im Katalog")
    for eintrag in sorted(inventur):
        if eintrag == "engines" or eintrag in catalog.ALL_ITEMS_FAMILIES or eintrag in EXTRA_INVENTUR:
            continue
        fehlend.append(f"{eintrag}: in der Inventur, aber keine Familie des Kataloges")
    for vorlage in catalog.START_TEMPLATES:
        gruppen = catalog.FAMILY_TO_TEMPLATE.get(vorlage.model_family)
        if not gruppen:
            fehlend.append(f"{vorlage.start_file}: Familie {vorlage.model_family} "
                           f"steht nicht in FAMILY_TO_TEMPLATE")
        elif not set(gruppen) <= set(catalog.DETAIL_FAMILIES):
            unbekannt = sorted(set(gruppen) - set(catalog.DETAIL_FAMILIES))
            fehlend.append(f"{vorlage.start_file}: {unbekannt} ist keine feine Familie des Kataloges")
        # Die Engine dieser Startdatei muß eine Katalogfamilie mit eigenen Optionen haben, sonst
        # sind ihre Schalter nicht zu lesen und die Vorlage wäre halbleer.
        engine = strata_io._family(vorlage.start_file)
        if engine not in catalog.ALL_ITEMS_FAMILIES:
            fehlend.append(f"{vorlage.start_file}: Engine-Familie {engine or 'le'} ist keine "
                           f"Katalogfamilie")
        elif not any(engine in opt.families and opt.class_name == "engine"
                     for opt in catalog.ALL_ITEMS_OPTS):
            fehlend.append(f"{vorlage.start_file}: {engine} hat keine eigene Engine-Option")
    print(f"Familien des Kataloges: {', '.join(catalog.ALL_ITEMS_FAMILIES)}")
    # Eine Familie ist gemessen, wenn ihr Hilfetext einer installierten Engine abgelesen ist. Bei
    # den andern stehen die Schalter nur als gelesene Quelle in der Inventur — kein Messwert.
    if ohne_inventur:
        # Eine frische Entpackung hat keine Inventur: die schreibt erst `extract_flags.py`. Die
        # Familien selbst sind trotzdem geprüft — Startdateien, Vorlagen und eigene Optionen.
        print("  keine Inventur da — der Schalterstand ist nicht prüfbar "
              "(erst `python3 extract_flags.py` laufen lassen)")
    else:
        gemessen = {familie for familie, eintraege in inventur.items()
                    if familie != "engines" and isinstance(eintraege, dict)
                    and any(eintrag.get("help") for eintrag in eintraege.values())}
        for familie in catalog.ALL_ITEMS_FAMILIES:
            anzahl = sum(1 for opt in catalog.ALL_ITEMS_OPTS
                         if familie in opt.families and opt.class_name == "engine")
            print(f"  {familie:10} {anzahl:3} Engine-Optionen, Schalter "
                  f"{'gemessen' if familie in gemessen else 'nur gelesen'}")
    print("  fehlt:", fehlend or "keins")
    return len(fehlend)


def prüfe_reasoning(control: Path) -> int:
    """4. Steht jede zugelassene Stufe wörtlich in den Modulen der Familie? Ein geschriebenes
    Wort, das dort nicht vorkommt, ist ausgedacht — die Nachfrage wäre nicht zu beantworten."""
    fehlend = []
    for vorlage in catalog.START_TEMPLATES:
        module = list(FAMILY_MODULES.get(vorlage.model_family, ()))
        # Die gemeinsame Prüfstelle für POST /settings gilt für jede Familie: dort stehen die
        # Worte der Familien, die dort keine eigene Gruppe haben.
        module.append(SHARED_CHECK)
        text = "\n".join((control / relativ).read_text(encoding="utf-8", errors="replace")
                         for relativ in module if (control / relativ).is_file())
        for stufe in vorlage.reasoning_live + vorlage.reasoning_request:
            if f'"{stufe}"' not in text:
                fehlend.append(f"{vorlage.model_family}: {stufe} steht in keinem Modul dieser Familie")
    fehlend = sorted(set(fehlend))
    print(f"Vorlagen mit Reasoning-Stufen: {len(catalog.START_TEMPLATES)}")
    print("  unbekannt:", fehlend or "keine")
    return len(fehlend)


def negative_kontrolle(control: Path) -> int:
    """Die Prüfstücke selbst: jede der vier Behauptungen muß eine absichtlich gebrochene Tabelle
    melden. Meldet eine Probe nicht, ist das Prüfstück blind — das zählt als Fehler."""
    blind = []
    probes = (("fehlende Vorlage", lambda: prüfe_startdateien(control)),
              ("falsche Engine-Zuordnung", lambda: prüfe_engine_namen(control)),
              ("Familie ohne Inventur", prüfe_familien),
              ("ausgedachte Reasoning-Stufe", lambda: prüfe_reasoning(control)))
    before = (catalog.START_TEMPLATES, strata_io.model_family, catalog.ALL_ITEMS_FAMILIES)
    try:
        catalog.START_TEMPLATES = before[0][1:]                     # 1: eine Vorlage fehlt
        strata_io.model_family = lambda *a, **kw: "qwen"            # 2: alles läuft unter qwen
        catalog.ALL_ITEMS_FAMILIES = before[2] + ("quassel",)       # 3: erfundene Familie
        catalog.START_TEMPLATES = (replace(catalog.START_TEMPLATES[0],
                                           reasoning_request=("none", "quassel")),) \
            + catalog.START_TEMPLATES[1:]                           # 4: erdachtes Wort
        for name, probe in probes:
            if not probe():
                blind.append(f"{name} bleibt ungemeldet")
    finally:
        (catalog.START_TEMPLATES, strata_io.model_family,
         catalog.ALL_ITEMS_FAMILIES) = before
    print("Negativ-Proben (jede muß melden):", blind or "alle gemeldet")
    return len(blind)


def prüfe_inventur_bauten() -> int:
    """5. Weist die Inventur jeden Engine-Bau aus, der auf der Platte steht?

    Fund 31.12.2026: nach dem Stand-Update 0.1.100 nannte die mitgebrachte Inventur weiter die
    0.1.99er Bauten. Jede neue Option dieser Bauten galt damit der Optionsseite als unbekannt und
    der Prüfseite als Schalter, „den diese Engine-Fassung nicht nennt“ — ein Falschfehler, bevor
    eine einzige Zeile der neuen Engines gelesen war. Genannt wird dasselbe wie in der Inventur:
    Familie und Bauordner-Name, weil die Pfade auf jeder Installation gleich sind."""
    if not INVENTUR.is_file():
        print("  keine Inventur da — der Engine-Stand ist nicht prüfbar")
        return 0
    data = json.loads(INVENTUR.read_text(encoding="utf-8"))
    genannt = {(str(e.get("family") or ""), str(e.get("build") or ""))
               for e in (data.get("engines") or []) if isinstance(e, dict)}
    try:
        import extract_flags
        bauten = extract_flags.engine_binaries()
    except Exception as exc:  # noqa: BLE001 - die Builderkennung ist nur ein Prüfmittel
        print(f"  Engine-Bauten nicht lesbar: {type(exc).__name__}: {exc}")
        return 0
    fehlend = []
    for pfad, familie in bauten:
        bau = pfad.parent.name
        if (familie, bau) not in genannt:
            fehlend.append(f"{familie or 'qwen'}: Bau {bau} fehlt in data/inventur.json "
                           f"(`python3 extract_flags.py` laufen lassen)")
    for familie, bau in sorted(genannt):
        if not bau:
            fehlend.append("eine Inventur-Reihe ohne Bauangabe")
    print(f"Engine-Bauten der Inventur: {', '.join(sorted(b for _, b in genannt)) or 'keine'}")
    for grund in fehlend:
        print("  ", grund)
    return len(fehlend)


def main() -> int:
    control = last_control()
    if control is None:
        print("keine Control-Fassung auf der Platte — Startdateien, Engine-Namen und Stufen sind "
              "nicht prüfbar")
        return prüfe_familien()
    print(f"gelesene Steuerung: {control.name}")
    fehler = 0
    fehler += prüfe_startdateien(control)
    fehler += prüfe_engine_namen(control)
    fehler += prüfe_familien()
    fehler += prüfe_reasoning(control)
    fehler += negative_kontrolle(control)
    fehler += prüfe_inventur_bauten()
    print("Fehler:", fehler)
    return fehler


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
