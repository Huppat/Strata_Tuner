#!/usr/bin/env python3
"""Holt die Options-Inventur von Strata und legt sie als JSON ab.

Drei Quellen, weil keine allein vollstaendig ist:

1. `--help` der installierten Engine-Binaries. Die Qwen-Engine schreibt ihre Nutzung nach stderr,
   bricht nach Zeile 203 mit einem Segfault (Rueckgabewert 139) ab und laesst etliche Knopfe weg
   (--expert-cache, --adapt-*, --pool-*, --pcie-frac, --serve, --layer-split). Der Text wird trotzdem
   gelesen; ein Absturz ist hier kein Grund, die Liste zu verwerfen.
2. Der Parse-Block im Quelltext (`src/program/generate.cpp`, `src/dsv41/ds4_main.cpp`,
   `src/qwen35/q36_engine.cu`): jede Zeile,
   in der ein Flag verglichen wird. Das ist die Menge, die die Engine wirklich annimmt.
3. Die Option-Deklaration im Quelltext (Kommentar + Standardwert) fuer die Default-Werte.

Ausgabe: data/inventur.json mit einem Eintrag pro Flag und was ueber es bekannt ist.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import strata_io

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "inventur.json"

#: Der Quelltext-Checkout wird gesucht, nichts wird vorausgesetzt. Der Hausordner wird dabei nie
#: wörtlich geschrieben: ab dem Home ist der Ordnerstrang auf jeder Installation gleich, also
#: reichen das Home, die Eltern des Tuners (ein Entwickler-Checkout daneben) und das aktuelle
#: Verzeichnis.
SOURCE_CANDIDATES = [Path.home(), ROOT.parent, Path.cwd()]
ENGINE_ROOTS = [Path.home() / ".local/share/strata/components/engine"]

HELP_FLAG = re.compile(r"^\s+(--[a-z0-9][a-z0-9-]*)\s*(\S*)\s*(.*)$")
#: ein Schalterwort mit seinem Wert in der Nutzungazeile der Steuerung
#: (`--draft-model <pack>`, `--spec 6`, `--mtp <folder>`)
FAHNE_METAVAR = re.compile(r"(--[a-z][a-z0-9-]*)\s*(?:``)?\s*(<[^>]+>|-?\d+(?:\.\d+)?)?")
SRC_COMPARE = re.compile(r'(?:==|!=)\s*"(--[a-z][a-z0-9-]*)"|"(--[a-z][a-z0-9-]*)"\s*(?:==|!=)')
#: Ein Flagwort mit Wortgrenze danach — erfaßt auch die Nutzungazeilen des Serve-Paketes
#: (`[--overlap 0|1]`), nicht nur die verglichenen Literalen des Parse-Blocks.
SRC_ANY = re.compile(r'"(--[a-z][a-z0-9-]*)"')
SRC_WORD = re.compile(r"(--[a-z][a-z0-9-]*)(?=\b)")  # Control-Module: auch Nutzungazeilen wie [--overlap 0|1]


CONTROL_ROOT = Path.home() / ".local/share/strata/components/control"

#: Familien ohne Hilfetext: ihre Schalter stehen als Wort in den Modulen des Control-Paketes.
#: Die Serve-Schicht nennt in ihrer Nutzungazeile, welche Schalter die Engine wirklich annimmt.
#: Jede Familie nennt die Serve-Schicht (die den Start zusammenbaut) und die Control-Schicht
#: (die ihn prüft); beide zusammen ergeben die Menge, die die Engine ihrerseils annimmt.
FAMILIES_SOURCES = {
    "nemochonk": ("strata_control/nemochonk_fit.py", "strata_control/nemochonk_family.py",
                  "serve/nemochonk_kind.py", "serve/nemochonk_dialect.py"),
    "dsv41": ("strata_control/dsv41_fit.py", "strata_control/dsv41_family.py", "serve/dsv41_kind.py"),
    "glimmer": ("strata_control/glimmer_fit.py", "strata_control/glimmer_family.py",
                "serve/muse_kind.py", "serve/muse_dialect.py", "serve/glimmer_kind.py",
                "serve/glimmer_dialect.py"),
    "ling32": ("strata_control/ling32_fit.py", "strata_control/ling32_family.py",
               "serve/ling32_kind.py", "serve/ling32_dialect.py"),
    "hy4": ("strata_control/hy4_fit.py", "strata_control/hy4_family.py", "strata_control/hy4_flash.py",
            "serve/hy4_kind.py", "serve/hy4_dialect.py"),
    "inkling2": ("strata_control/inkling_fit.py", "strata_control/inkling_family.py",
                 "serve/inkling_kind.py", "serve/inkling_dialect.py"),
    "qwen4": ("strata_control/qwen4_fit.py", "strata_control/qwen4_family.py",
              "serve/qwen4_kind.py", "serve/qwen4_dialect.py"),
}

#: Startdatei → Familienname im Katalog. Die Formen-Engine heßt anders als die Familie, die ihr
#: Schalter im Katalog bekommt (`strata-muse` und `strata-glimmer` gehören beide zu glimmer).
SHAPE_TO_FAMILY = {"q4_lite": "qwen4", "inkling2": "inkling2", "nemochonk": "nemochonk",
                   "dsv41": "dsv41", "glimmer": "glimmer", "ling32": "ling32", "hy4": "hy4"}

#: Startdateien, deren Engine nicht installiert ist: ihr Hilfetext ist nicht zu lesen, deshalb gilt
#: nur, was die Steuerung nennt — und das ist gelesene Quelle, kein Messwert.
NO_HELP_ENGINES = ("dsv41", "glimmer", "ling32", "hy4", "inkling2", "qwen4")

#: Vom Engine-Parser belegte Flags, die nicht in Controls automatisch erzeugten Flag-Tabellen
#: stehen. Sie müssen bei jeder Extraktion erhalten bleiben, sonst verschwindet die Option wieder
#: aus dem Tuner. Control merged diese manuellen user_args bei jedem Start in den Engine-argv.
EXTRA_FLAGS = {
    "nemochonk": {
        "--max-ckpts": "engine 03bfd7fa6b43 ncx_main.cu:8120,8188,8432; manual user_args",
        "--conversation-cache-mib": "engine 03bfd7fa6b43 ncx_main.cu:8120-8121,8189,8413-8433; manual user_args",
        "--conversation-cache-slots": "engine 03bfd7fa6b43 ncx_main.cu:8120-8121,8190,8432-8433; manual user_args",
        "--conversation-cache-min-tokens": "engine 03bfd7fa6b43 ncx_main.cu:8120-8121,8191,8432-8433; manual user_args",
    },
}


def last_control() -> Path | None:
    """The newest Control on the plate, if there is one.

    Sorted by its numbers, not by its name: 0.1.100 is newer than 0.1.99, and a name sort
    would put 0.1.99 last (2026-12-31, found while reading the 0.1.100 modules)."""
    if not CONTROL_ROOT.is_dir():
        return None
    def version(p: Path) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", p.name)) or (-1,)
    for version_folder in sorted((p for p in CONTROL_ROOT.iterdir()
                                 if p.is_dir() and re.match(r"\d+\.", p.name)),
                                 key=version, reverse=True):
        if (version_folder / "strata_control").is_dir():
            return version_folder
    return None


#: Schalter, die die Steuerung einer Familie ausdrücklich ablehnt: in ihren Modulzeilen steht, was
#: die Engine **nicht** hat („takes none of the Flash-Next flags serve adds …“). Die Wörter werden
#: trotzdem gefunden, weil in demselben Absatz die eigene Nutzungazeile steht — in der Inventur
#: stehen sie deshalb als abgelehnt, und die Prüfskala läßt sie nicht als eigenen Schalter durch.
#: Die Angabe stammt wörtlich aus serve/muse_kind.py, serve/ling32_kind.py, serve/hy4_kind.py und
#: serve/nemochonk_kind.py (Fassung 0.1.92).
NOT_TAKEN = {
    "glimmer": ("--vram-reserve-mib", "--resident-budget-gib", "--batch"),
    "ling32": ("--vram-reserve-mib", "--resident-budget-gib", "--batch"),
    "hy4": ("--vram-reserve-mib", "--resident-budget-gib", "--pool-workers", "--batch"),
    #: `--batch` is out of this list on purpose: Control 0.1.100 (serve/nemochonk_kind.py:603)
    #: reads it as an alias of `--parallel`, so the pack engine takes it (0.1.99 said "takes
    #: none of … --batch", and that sentence is gone from the 0.1.100 module).
    "nemochonk": ("--vram-reserve-mib",),
}

NOT_TAKEN_DOC = {
    "glimmer": "serve/muse_kind.py: takes none of the Flash-Next flags",
    "ling32": "serve/ling32_kind.py: takes none of the Flash-Next flags",
    "hy4": "serve/hy4_kind.py: strata-hy4 does not have these flags",
    "nemochonk": "serve/nemochonk_kind.py: own short flag list (0.1.100)",
}


def switch_from_the_control(family: str) -> tuple[dict[str, dict], str]:
    """Die Schalter einer Familie, wörtlich aus ihren Control-Modulen gelesen — nicht gemessen.
    Dazu die Fassung, aus der sie stammen."""
    control = last_control()
    if not control:
        return {}, ""
    entries: dict[str, dict] = {}
    for file in FAMILIES_SOURCES.get(family, ()):
        path = control / file
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for flag in sorted(set(SRC_WORD.findall(text))):
            entry = entries.setdefault(flag, {"help": [], "metavars": [], "help_default": None})
            entry["accepted_by_source"] = True
            entry.setdefault("source_doc", f"control {control.name}: {file}")
    for flag, source in EXTRA_FLAGS.get(family, {}).items():
        entry = entries.setdefault(flag, {"help": [], "metavars": [], "help_default": None})
        entry["accepted_by_source"] = True
        entry["source_doc"] = source
    # Die abgelehnten Schalter bleiben stehen, aber als das, was sie sind: von der Engine nicht
    # genommen. Sonst liest die Prüfskala einen Katalogschalter durch, den keine Engine annimmt.
    for flag in NOT_TAKEN.get(family, ()):
        entry = entries.get(flag) or {"help": [], "metavars": [], "help_default": None}
        entry["accepted_by_source"] = False
        entry["not_taken"] = True
        entry["source_doc"] = f"{NOT_TAKEN_DOC[family]} ({control.name})"
        entries[flag] = entry
    return (entries, control.name) if entries else ({}, "")


def _mische_bestand(vorher: dict, inventur: dict[str, dict]) -> None:
    """Die Einträge einer früheren Inventur in die neue mischen: was die neue Quelle nicht
    kennt, bleibt erhalten; die neue Annahme-Auskunft (not_taken, accepted_by_source) schlägt."""
    for familie, eintraege in vorher.items():
        if familie == "engines" or not isinstance(eintraege, dict):
            continue
        neu = inventur.setdefault(familie, {})
        for flag, eintrag in eintraege.items():
            if not isinstance(eintrag, dict):
                continue
            if flag not in neu:
                neu[flag] = eintrag
                continue
            for feld, wert in eintrag.items():
                # Die neue Auskunft über das Annehmen schlägt die alte immer: die Quelle der
                # früheren Datei ist oft nicht mehr zu beschaffen, die Steuerung hier schon.
                if feld in ("not_taken", "accepted_by_source"):
                    continue
                if not neu[flag].get(feld):
                    neu[flag][feld] = wert


def _kennt_annahme(inventur: dict) -> bool:
    """Nennt die Inventur Schalter, die als Annahmen aus Quelltext oder Paket bekannt sind?
    Ohne solche Einträge ist sie dünn: sie kennt nur, was eine Engine im Hilfetext nennt."""
    for familie, eintraege in inventur.items():
        if familie == "engines" or not isinstance(eintraege, dict):
            continue
        for eintrag in eintraege.values():
            if isinstance(eintrag, dict) and (eintrag.get("accepted_by_source")
                                              or eintrag.get("not_taken")):
                return True
    return False


def _mitgebrachte_bestand() -> dict | None:
    """Die Inventur, die das Paket auf GitHub mitbringt; sonst nichts.

    Ein Rechner ohne Quelltext-Checkout und ohne volle Inventur kennt sonst nur, was die
    Engine-Hilfe nennt — und die 0.1.94 listet `--mtp` nicht, obwohl sie es annimmt. So eine
    dünne Inventur meldete die Falschkarte „this engine version does not name --mtp"
    (Benutzerbericht 29.12.2026; die meisten der etwa 60 Installationen haben diesen Stand).
    Die GitHub-Datein zu schreiben verbietet sich — der Ausgleich läuft über das Programm
    selbst: dieser Ladevorgang mischt die mitgebrachte Inventur unter den lokalen Lauf."""
    try:
        import urllib.request

        import install
        url = f"https://raw.githubusercontent.com/{install.REPOSITORY}/main/data/inventur.json"
        anfrage = urllib.request.Request(url, headers={"User-Agent": "Strata-Tuner-Inventur"})
        with urllib.request.urlopen(anfrage, timeout=20) as antwort:
            daten = json.loads(antwort.read().decode("utf-8"))
        return daten if isinstance(daten, dict) else None
    except Exception:  # noqa: BLE001 - Netzwerkfehler: der lokale Lauf bleibt, wie er ist
        return None


def keep_the_old_bestand(inventur: dict[str, dict]) -> None:
    """Die frühere Inventur bleibt erhalten, wo die neue Quelle nichts weiß.

    `extract_flags.py` schreibt die Datei jedes Mal ganz neu. Die Schalter, die einmal aus einem
    Quelltext-Checkout oder einer installierten Engine stammen, sind danach nicht mehr zu
    beschaffen: der Checkout liegt nicht mehr hier, und die Engine einer Form ist oft nicht
    installiert. Ohne Zusammenführen wären sie mit einem einzigen Lauf verloren — bei den
    Qwen-Schaltern wären das 90 von 194 gewesen (Stand 23.12.2026).

    Ist die eigene Inventur dünn (keine Annahme-Einträge), mischt der Ladevorgang die
    mitgebrachte Inventur von GitHub unter — einmal, danach bleibt sie im eigenen Bestand.
    """
    if OUT.is_file():
        try:
            vorher = json.loads(OUT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            vorher = None
        if isinstance(vorher, dict):
            _mische_bestand(vorher, inventur)
    if not _kennt_annahme(inventur):
        mitgebracht = _mitgebrachte_bestand()
        if isinstance(mitgebracht, dict):
            _mische_bestand(mitgebracht, inventur)


def engine_binaries() -> list[tuple[Path, str]]:
    """Die Engine-Programme auf der Platte: das allgemeine und je Modellform ihr eigenes.
    Dazu die Familie, der ihr Hilfetext gehört (``""`` beim allgemeinen).

    Die Formen-Engine liegen nicht unter `components/engine`, sondern neben ihr:
    `components/shapes/<form>/engine/<fassung>-<plattform>-<backend>/`."""
    out: list[tuple[Path, str]] = []
    for root in ENGINE_ROOTS:
        if not root.is_dir():
            continue
        for build in sorted(root.iterdir(), reverse=True):
            for name in ("strata", "strata-split-2-sm120", "strata-split-2-sm86", "strata-dsv41"):
                p = build / name
                if p.is_file():
                    out.append((p, "dsv41" if "dsv41" in name else ""))
    for form in SHAPE_TO_FAMILY:
        root = Path.home() / ".local/share/strata/components/shapes" / form / "engine"
        if not root.is_dir():
            continue
        for build in sorted(root.iterdir(), reverse=True):
            for p in sorted(build.iterdir()):
                if (p.is_file() and p.name.startswith("strata") and not p.suffix
                        and os.access(p, os.X_OK)):
                    out.append((p, SHAPE_TO_FAMILY[form]))
                    break
    return out


def _core_sperren():
    """Vorlage für Kindprozesse, die abstürzen dürfen: ein --help mit Segfault darf keinen
    ~128-MB-Kern auf der Platte hinterlassen. Ohne resource (Windows) ist die Vorlage None."""
    try:
        import resource
    except ImportError:
        return None

    def kind() -> None:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return kind


kein_core = _core_sperren()


def run_help(binary: Path) -> tuple[str, int]:
    """Der Hilfetext einer Engine, gleich gueltig aus stdout und stderr; ein Absturz zaehlt nicht."""
    try:
        proc = subprocess.run([str(binary), "--help"], capture_output=True, text=True, timeout=30,
                              preexec_fn=kein_core)
    except (OSError, subprocess.SubprocessError) as exc:
        return "", -1
    return f"{proc.stdout or ''}\n{proc.stderr or ''}", proc.returncode


def parse_help(text: str) -> dict[str, dict]:
    """Die Nutzung der Engine -> ein Eintrag pro Flag. Ein Flag, das zweimal aufgefuehrt wird
    (--kv fp16|int8 und --kv q4_0), sammelt alle Beschreibungen."""
    found: dict[str, dict] = {}
    order: list[str] = []
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("  --") or (line.startswith("\t--")):
            m = HELP_FLAG.match(line)
            if not m:
                current = None
                continue
            flag, meta, desc = m.group(1), m.group(2), m.group(3).strip()
            if meta in {"|", "/", ","}:
                # "--turbo | --turbo-max  opt-in speed presets": das Zeichen ist ein
                # Trenner, keine Meta-Variablen — und der zweite Schalter teilt diese
                # Zeile: beide bekommen dieselbe Beschreibung.
                if desc.startswith("--"):
                    second, _, rest = desc.partition(" ")
                    rest = rest.strip()
                    e = found.get(second)
                    if e is None:
                        e = found[second] = {"help": [], "metavars": [], "help_default": None}
                        order.append(second)
                    if rest:
                        e["help"].append(rest)
                    desc = rest
                else:
                    desc = f"{meta} {desc}".strip()
                meta = ""
            if meta and not meta.startswith("--") and re.match(r"^[a-z]+:", desc or ""):
                # Description, not metavar: "--no-ple-prefetch  A/B arm: read ..." – the word after
                # the token has a colon, so the token belongs to the text (in "A/B arm", A/B is not
                # a metavar). Real metavars (N, F, PATH, A,B) appear before a capitalized description.
                desc = f"{meta} {desc}".strip()
                meta = ""
            entry = found.get(flag)
            if entry is None:
                entry = found[flag] = {"help": [], "metavars": [], "help_default": None}
                order.append(flag)
            if meta and not meta.startswith("--"):
                if meta not in entry["metavars"]:
                    entry["metavars"].append(meta)
            if desc:
                entry["help"].append(desc)
            current = flag
        elif current and line.strip() and line.startswith("    "):
            found[current]["help"].append(line.strip())
        elif not line.strip():
            current = None
    for entry in found.values():
        text_ = " ".join(entry["help"])
        entry["help"] = [text_]
        m = re.search(r"\(\s*(?:the )?default[: ]\s*([^)]*)\)", text_, re.I)
        if m:
            entry["help_default"] = m.group(1).strip().rstrip(".,;")
    return found


def source_flags(path: Path) -> dict[str, dict]:
    """Jedes Flag, das der Quelltext nennt. Ein Flag, das verglichen wird (`a == "--spec"`), nimmt die
    Engine wirklich an; eines, das nur in einem Kommentar steht, nicht. Beides wird festgehalten."""
    out: dict[str, dict] = {}
    if not path.is_file():
        return out
    for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        compared = {m.group(1) or m.group(2) for m in SRC_COMPARE.finditer(line)}
        for m in SRC_ANY.finditer(line):
            entry = out.setdefault(m.group(1), {"lines": [], "compared": False})
            if len(entry["lines"]) < 8:
                entry["lines"].append(n)
            if m.group(1) in compared:
                entry["compared"] = True
    return out


def source_defaults(path: Path) -> dict[str, str]:
    """Die Option-Deklaration: `bool x = false;` / `int64_t y = 700; // --flag ...`.

    Die Zeilen in der Options-Struktur nennen Flag und Wert zusammen; das ist die zuverlaessigste
    Quelle fuer einen Standardwert, weil die Engine ihn selbst so initialisiert."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    text = path.read_text(encoding="utf-8", errors="replace")
    decl = re.compile(r"^\s*(?:bool|int|int64_t|float|double|size_t|std::string|int32_t)\s+([a-z_0-9]+)\s*=\s*([^;]+);")
    for line in text.splitlines():
        m = decl.match(line)
        if not m:
            continue
        flag = re.search(r"(--[a-z][a-z0-9-]+)", line)
        if flag and flag.group(1) not in out:
            out[flag.group(1)] = m.group(2).strip()
    # Kommentare der Form `/// --flag ... (default N)`
    for m in re.finditer(r"(--[a-z][a-z0-9-]+)[^#\n]*?\(default[: ]+([^)]{1,40})\)", text):
        out.setdefault(m.group(1), m.group(2).strip())
    return out


#: Ein Parse-Zweig, der ein Schalterwort nennt, die Wertform der Steuerung aber ausdrücklich
#: verwirft — der q36-Zweig sagt für `--mtp <Ordner>` „ignoring --mtp … (this family's MTP is the
#: GGUF's own block: --mtp N drafts)“ (src/qwen35/q36_engine.cu:3758). Dasselbe Wort, andere Form:
#: die Inventur merkt die Warnung, damit usage.check eine Config-Zeile nicht als wirksam zeigt.
IGNORIERTE_WERTFORM = re.compile(r"ignoring\s+(--[\w-]+)")


def source_wertform_ablehnung(path: Path, flag: str, zeilen: list[int]) -> str:
    """Der Warnungs-Wortlaut, mit dem dieser Parse-Block eine fremde Wertform desselben Schalters
    verwirft — gelest in den Zeilen nach dem Vergleich. Leer, wenn der Block die Form annimmt."""
    if not path.is_file():
        return ""
    texte = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for start in zeilen:
        for fenster in range(start - 1, min(len(texte), start + 6)):
            fund = IGNORIERTE_WERTFORM.search(texte[fenster])
            if fund and fund.group(1) == flag:
                return " ".join(texte[fenster:fenster + 3])[:240]
    return ""


def _zuweisung_wortlaut(text: str, name: str) -> tuple[object, list[int]]:
    """Der wörtliche Wert einer Zuweisung im Quelltext, mit ihren Zeilennummern. None, wenn es
    sie nicht gibt oder ast.literal_eval sie nicht als Wert liest."""
    try:
        zweig = ast.parse(text)
    except SyntaxError:
        return None, []
    for knoten in zweig.body:
        if not isinstance(knoten, ast.Assign):
            continue
        if not any(getattr(z, "id", "") == name for z in knoten.targets):
            continue
        try:
            return ast.literal_eval(knoten.value), [knoten.lineno]
        except ValueError:
            return None, [knoten.lineno]
    return None, []


#: Die Wertform, die eine Steuerung angibt, wenn sie einen Schalter schreibt: ein Pfad aus
#: `<folder>` / `<pack>` / `<file>` / `str(Path(...))`, eine Zahl, sonst die Wortangabe selbst.
WERT_PFAD = re.compile(r"^<[^>]*(?:folder|dir|path|pack|file|vocab)[^>]*>$", re.IGNORECASE)
WERT_ZAHL = re.compile(r"^-?\d+(?:\.\d+)?$")


def _wertform(metavar: str) -> str:
    """Die Form, in der die Steuerung eine Flag schreibt: Pfad, Zahl oder Wort."""
    if WERT_PFAD.match((metavar or "").strip()):
        return "pfad"
    if WERT_ZAHL.match((metavar or "").strip()):
        return "zahl"
    return "wort" if (metavar or "").strip() else ""


def config_schluessel_aus_der_control() -> tuple[dict[str, dict], str]:
    """Die Config-Schlüssel der Steuerung, die beim Start Schalter **der Engine** schreiben, mit den
    Schaltern und der Wertform, die die Steuerung schreibt. Gelesen, nicht gemessen.

    Der Katalog nennt diese Zeilen als Config-Schlüssel (nicht als `--flag`), deshalb hält die
    Prüfstelle sie bisher nicht gegen die Schaltermenge des Engine-Zweigs: die q36-Seite zeigte
    `drafting`, `mtp` und `vram_reserve_mib`, obwohl der q36-Parse-Block deren Schalter beim Start
    verwirft. Zwei Quellen, beide wörtlich in der installierten Steuerung:

    1. `serve/runconfig.py::EDITABLE`: die Art `("arg", "--flag")` sagt es wörtlich.
    2. `strata_control/drafting.py`: der Nutzungstext des Moduls nennt je Entwurf-Angabe die
    Schalter samt Wertform (`--mtp <folder>`, `--spec 6`), die Tabellen `DRAFT_FLAGS` und
    `MTP_ONLY_FLAGS` (ebenda:2446, :2449) nennen die zugehörigen Schalter.

    Eine Zeile ohne Schalter bleibt weg: `open_browser`, `aliases` und ihresgleichen handelt der
    Server selbst, die Engine sieht davon nichts — die Zeile ist auch in jedem Zweig anwendbar."""
    control = last_control()
    if not control:
        return {}, ""
    funde: dict[str, dict] = {}

    datei = control / "serve" / "runconfig.py"
    if datei.is_file():
        text = datei.read_text(encoding="utf-8", errors="replace")
        try:
            knoten = next(k for k in ast.parse(text).body
                          if isinstance(k, ast.Assign)
                          and any(getattr(z, "id", "") == "EDITABLE" for z in k.targets))
        except (SyntaxError, StopIteration):
            knoten = None
        if knoten is not None:
            for eintrag in getattr(knoten.value, "elts", ()):
                zeile = getattr(eintrag, "lineno", 0)
                if not isinstance(eintrag, ast.Tuple) or len(eintrag.elts) < 2:
                    continue
                schluessel = getattr(eintrag.elts[0], "value", "")
                art = eintrag.elts[1]
                if (isinstance(art, ast.Tuple) and len(art.elts) == 2
                        and getattr(art.elts[0], "value", "") == "arg"):
                    fahne = str(getattr(art.elts[1], "value", ""))
                    if schluessel and fahne.startswith("--"):
                        funde[str(schluessel)] = {
                            "flags": [{"flag": fahne, "wertform": "zahl", "wertformen": ["zahl"]}],
                            "quelle": f"({control.name}) serve/runconfig.py:{zeile} art ('arg',)",
                        }

    datei = control / "strata_control" / "drafting.py"
    if datei.is_file():
        text = datei.read_text(encoding="utf-8", errors="replace")
        try:
            zweig = ast.parse(text)
        except SyntaxError:
            zweig = None
        if zweig is None:
            return funde, control.name
        nutzung = ast.get_docstring(zweig) or ""
        # Der Nutzungstext nennt je Angabe, was die Engine beim Start bekommt:
        #   dflash2  `--draft dflash2 --draft-model <pack> … --spec 6 --draft-conf 0.35`
        #   mtp      the model's own draft layer (`--mtp <folder>`)
        # Die beiden Schalter-Tabellen desselben Moduls stehen unter :2446 und :2449.
        angabe = re.compile(r"^\s{2,}(dflash2|mtp|off|auto)\b.*$")
        je_angabe: dict[str, dict[str, dict]] = {}
        for lauf, zeile in enumerate(nutzung.splitlines(), 1):
            treffer = angabe.match(zeile)
            if not treffer:
                continue
            fahnen = je_angabe.setdefault(treffer.group(1), {})
            for wort, metavar in re.findall(FAHNE_METAVAR, zeile):
                fahnen.setdefault(wort, {"flag": wort, "wertform": _wertform(metavar), "zeile": lauf})
        tabellen, orte = _zuweisung_wortlaut(text, "DRAFT_FLAGS")
        draft_zeile = orte[0] if orte else 0
        tabellen_mtp, orte = _zuweisung_wortlaut(text, "MTP_ONLY_FLAGS")
        mtp_zeile = orte[0] if orte else 0
        for schlüssel, tabelle, orte_angaben, quelzeile, quellname in (
                ("drafting", tabellen, list(je_angabe.values()), draft_zeile, "DRAFT_FLAGS"),
                ("mtp", tabellen_mtp, [je_angabe.get("mtp", {})], mtp_zeile, "MTP_ONLY_FLAGS")):
            if not isinstance(tabelle, dict):
                continue
            gemischt = {str(e["flag"]): {"flag": str(e["flag"])}
                        for e in funde.get(schlüssel, {}).get("flags", [])}
            formen: dict[str, set[str]] = {}
            for eintrag in funde.get(schlüssel, {}).get("flags", []):
                if eintrag.get("wertform"):
                    formen.setdefault(str(eintrag["flag"]), set()).add(str(eintrag["wertform"]))
            for fahnen in orte_angaben:
                for wort, eintrag in fahnen.items():
                    gemischt.setdefault(wort, {"flag": wort})
                    if eintrag.get("wertform"):
                        formen.setdefault(wort, set()).add(eintrag["wertform"])
            for wort, eintrag in gemischt.items():
                erlaubte = sorted(formen.get(wort, ()))
                # Eine Angabe kann dieselbe Flag in zwei Formen schreiben (`--mtp` ohne Wert in der
                # dflash2-Zeile, `--mtp <folder>` in der mtp-Zeile): alle Formen bleiben stehen.
                eintrag["wertformen"] = erlaubte
                eintrag["wertform"] = next((f for f in ("pfad", "zahl", "wort")
                                            if f in erlaubte), "")
            if not gemischt and isinstance(tabelle, dict):
                # Eine Steuerung ohne Nutzungstext-zeilen: dann bleibt nur die Schalter-Tabelle,
                # ohne Form-Auskunft — mehr weiß die Quelle nicht.
                for fahne in tabelle:
                    gemischt[fahne] = {"flag": fahne, "wertformen": [], "wertform": ""}
            funde[schlüssel] = {
                "flags": [gemischt[f] for f in sorted(gemischt)],
                # Die Tabelle desselben Moduls ist die Menge, die beim Wechsel des Entwurfs aus den
                # args genommen wird — nicht die, die der Schlüssel schreibt. Die Prüfstelle hält
                # nur das Geschriebene gegen die Engine: `--batch-mtp` etwa nimmt der q36-Zweig,
                # und die Config-Zeile wäre sonst fälschlich wirksam, obwohl ihr `--mtp <Ordner>`
                # dort verworfen wird.
                "verwaelt": sorted(str(f) for f in tabelle),
                "quelle": f"({control.name}) strata_control/drafting.py:{quelzeile} {quellname}, "
                          "Nutzungstext, :1662 (args beim Start)",
            }
    return funde, control.name


def source_doc(path: Path, flag: str) -> str:
    """Der Kommentar, der ein Flag als erstes erklaert (bestimmt aus der Options-Struktur)."""
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for n, line in enumerate(lines):
        if flag in line and ("///" in line or "//" in line):
            text = line.split("//", 1)[1].strip()
            if len(text) > 12:
                return text[:600]
    return ""


def source_umgebung(path: Path) -> list[dict]:
    """Die Umgebungsvariaten, die diese Engine-Quelldatei selbst liest, mit der Zeile, die sie
    nennt. Gelesen werden `getenv("…")` und `std::getenv("…")`; gesetzt wird nichts."""
    if not path.is_file():
        return []
    funde: dict[str, dict] = {}
    for lauf, zeile in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        for name in re.findall(r"(?:std::)?getenv\(\"([A-Z][A-Z0-9_]*)\"", zeile):
            eintrag = funde.setdefault(name, {"name": name, "zeilen": [], "quelle": ""})
            eintrag["zeilen"].append(lauf)
            if not eintrag["quelle"]:
                text = zeile.strip()
                eintrag["quelle"] = text[:160]
        for name in re.findall(r"(?:std::)?setenv\(\"([A-Z][A-Z0-9_]*)\"", zeile):
            eintrag = funde.setdefault(name, {"name": name, "zeilen": [], "quelle": ""})
            eintrag["zeilen"].append(lauf)
            if not eintrag["quelle"]:
                eintrag["quelle"] = zeile.strip()[:160]
    return [funde[name] for name in sorted(funde)]


def main() -> int:
    src = next((p for p in SOURCE_CANDIDATES if (p / "src/program/generate.cpp").is_file()), None)
    qwen_src = src / "src/program/generate.cpp" if src else None
    ds_src = src / "src/dsv41/ds4_main.cpp" if src else None
    # Qwen3.6 (qwen35moe) läuft auf einem eigenen Engine-Pfad in der allgemeinen Engine
    # (der Familien-Umschalter in generate.cpp): sein Parse-Block steht in
    # src/qwen35/q36_engine.cu. Ohne diese Datei bleiben die q36-Schalter (--hybrid-rows,
    # --expert-slots, --expert-vram, --chunk …) unbekannt, und der eigene q36-Messplan löst
    # die Falschkarte „does not name" aus (Fund 29.12.2026 beim Prüfen der q36-Vorlagen).
    q36_src = src / "src/qwen35/q36_engine.cu" if src else None

    inventur: dict[str, dict] = {"qwen": {}, "dsv41": {}, "engines": []}

    for binary, familie in engine_binaries():
        text, rc = run_help(binary)
        flags = parse_help(text)
        inventur["engines"].append({
            # Der Pfad wird home-relativ gemerkt (`~/.local/share/...`): ein wörtlicher Hausordner
            # wäre auf jeder anderen Installation falsch. `build` ist der Bauordner selbst.
            "path": strata_io.heim_relative(binary),
            "build": Path(binary).parent.name,
            "family": familie,
            "help_returncode": rc,
            "help_lines": len(text.splitlines()),
            "help_flags": sorted(flags),
            "help_truncated": rc != 0 and len(flags) > 100,
        })
        ziel = "qwen" if familie == "" else familie
        inventur.setdefault(ziel, {})
        for f, e in flags.items():
            inventur[ziel].setdefault(f, {}).update({k: v for k, v in e.items() if v})

    # q36 haelt einen eigenen Abschnitt: der Familien-Schalter in generate.cpp leitet
    # `qwen35moe` in src/qwen35/q36_engine.cu, dessen Parse-Block eine eigene, schmalere
    # Flag-Liste hat (2.1.2027). In den qwen-Abschnitt gefaltet, haette die allgemeinen
    # Engine-Flags mit q36 vermischt und der Start-Check liese MoE-Flags auf q36 als erlaubt.
    for kind, path in (("qwen", qwen_src), ("dsv41", ds_src), ("q36", q36_src)):
        if not path:
            continue
        defaults = source_defaults(path)
        for flag, info in source_flags(path).items():
            entry = inventur.setdefault(kind, {}).setdefault(flag, {"help": [], "metavars": [], "help_default": None})
            entry["source_lines"] = info["lines"]
            # Mehrere Quelltextdateien koennen denselben Schalter nennen: einer darf ihn nicht
            # herabsetzen, nur weil eine zweite Datei ihn nur in einem Kommentar traegt.
            entry["accepted_by_source"] = bool(info["compared"]) or bool(
                entry.get("accepted_by_source"))
            if flag in defaults:
                entry.setdefault("source_default", defaults[flag])
            doc = source_doc(path, flag)
            if doc:
                entry.setdefault("source_doc", doc)
            # Derselbe Schalter in einer andren Wertform: der q36-Zweig verwirft das
            # `--mtp <Ordner>` der Steuerung ausdrücklich (q36_engine.cu:3758). Die Warnung wird
            # gemerkt, damit usage.check eine Config-Zeile, die genau diese Form schreibt, nicht
            # als wirksam zeigt.
            abwehr = source_wertform_ablehnung(path, flag, info["lines"])
            if abwehr:
                entry.setdefault("wertform_ablehnung", abwehr)

    # Die Umgebungsvariaten, die der q36-Zweig selbst liest: eine eigene Liste, damit die
    # Schalter der Engine und die Variaten ihrer Laufbahn getrennt bleiben (usage.check gateert
    # die Umgebungszeilen des Katalogs dagegen). q36_engine.cu liest nur STRATA_Q36_* und drei
    # gemeinsame Variaten — die Umgebungszeile der allgemeinen Qwen-Engine tut dort nichts.
    if q36_src and q36_src.is_file():
        inventur["q36_umgebung"] = source_umgebung(q36_src)

    # Die Config-Schlüssel der Steuerung, die beim Start Schalter der Engine schreiben: eine eigene
    # Reihe, damit usage.check die Config-Zeilen derselben Prüfung hält wie die Engine-Zeilen.
    # Ohne sie zeigt die q36-Seite `drafting`, `mtp` und `vram_reserve_mib`, deren Schalter der
    # q36-Parse-Block beim Start verwirft (2.1.2027, Benutzer: Ornith 3.6).
    schlüssel, fassung = config_schluessel_aus_der_control()
    if schlüssel:
        inventur["config_schluessel"] = schlüssel
        print(f"  config_schluessel: {len(schlüssel)} Schlüssel (Steuerung {fassung})")

    for familie in FAMILIES_SOURCES:
        eintraege, version = switch_from_the_control(familie)
        ziel = inventur.setdefault(familie, {})
        for flag, eintrag in eintraege.items():
            alt = ziel.setdefault(flag, {"help": [], "metavars": [], "help_default": None})
            if eintrag.get("not_taken"):
                alt["not_taken"] = True
                alt["accepted_by_source"] = False
                alt["source_doc"] = eintrag["source_doc"]
                continue
            alt["accepted_by_source"] = True
            alt.setdefault("source_doc", eintrag["source_doc"])
        if eintraege:
            print(f"  {familie}: {len(ziel)} Schalter"
                  f"{f' (zuletzt aus Control {version})' if version else ''}")

    keep_the_old_bestand(inventur)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(inventur, indent=1, ensure_ascii=False), encoding="utf-8")

    for kind in ("qwen", "dsv41"):
        flags = sorted(inventur[kind])
        in_help = {f for e in inventur["engines"] for f in e["help_flags"]}
        print(f"{kind}: {len(flags)} Flags erkannt, davon {sum(1 for f in flags if f in in_help)} im Hilfetext")
    print(f"geschrieben: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
