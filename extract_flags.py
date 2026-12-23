#!/usr/bin/env python3
"""Holt die Options-Inventur von Strata und legt sie als JSON ab.

Drei Quellen, weil keine allein vollstaendig ist:

1. `--help` der installierten Engine-Binaries. Die Qwen-Engine schreibt ihre Nutzung nach stderr,
   bricht nach Zeile 203 mit einem Segfault (Rueckgabewert 139) ab und laesst etliche Knopfe weg
   (--expert-cache, --adapt-*, --pool-*, --pcie-frac, --serve, --layer-split). Der Text wird trotzdem
   gelesen; ein Absturz ist hier kein Grund, die Liste zu verwerfen.
2. Der Parse-Block im Quelltext (`src/program/generate.cpp`, `src/dsv41/ds4_main.cpp`): jede Zeile,
   in der ein Flag verglichen wird. Das ist die Menge, die die Engine wirklich annimmt.
3. Die Option-Deklaration im Quelltext (Kommentar + Standardwert) fuer die Default-Werte.

Ausgabe: data/inventur.json mit einem Eintrag pro Flag und was ueber es bekannt ist.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "inventur.json"

# Der Quelltext-Checkout und die installierten Engines. Beides wird gesucht, nichts wird vorausgesetzt.
SOURCE_CANDIDATES = [Path("/home/hubi"), Path.home()]
ENGINE_ROOTS = [Path.home() / ".local/share/strata/components/engine"]

HELP_FLAG = re.compile(r"^\s+(--[a-z0-9][a-z0-9-]*)\s*(\S*)\s*(.*)$")
SRC_COMPARE = re.compile(r'(?:==|!=)\s*"(--[a-z][a-z0-9-]*)"|"(--[a-z][a-z0-9-]*)"\s*(?:==|!=)')
#: Ein Flagwort mit Wortgrenze danach — erfaßt auch die Nutzungazeilen des Serve-Paketes
#: (`[--overlap 0|1]`), nicht nur die verglichenen Literalen des Parse-Blocks.
SRC_ANY = re.compile(r'"(--[a-z][a-z0-9-]*)"')
SRC_WORD = re.compile(r"(--[a-z][a-z0-9-]*)(?=\b)")  # Control-Module: auch Nutzungazeilen wie [--overlap 0|1]


CONTROL_ROOT = Path.home() / ".local/share/strata/components/control"

#: Familien ohne Hilfetext: ihre Schalter stehen als Wort in den Modulen des Control-Paketes.
#: Die Serve-Schicht nennt in ihrer Nutzungazeile, welche Schalter die Engine wirklich annimmt.
FAMILIES_SOURCES = {"nemochonk": ("strata_control/nemochonk_fit.py", "strata_control/nemochonk_family.py",
                                  "serve/nemochonk_kind.py", "serve/nemochonk_dialect.py")}

#:Vom Nutzer bestätigte Flags, die nicht im Control-Quelltext stehen. Sie müssen bei jeder
#: Extraktion erhalten bleiben, sonst verschwindet die Option wieder aus dem Tuner.
EXTRA_FLAGS = {
    "nemochonk": {"--max-ckpts": "vom Nutzer geliefertes Cache-Material: --max-ckpts 12"},
}


def last_control() -> Path | None:
    """Die neueste Control-Fassung auf der Platte, wenn es eine gibt."""
    if not CONTROL_ROOT.is_dir():
        return None
    for version in sorted((p for p in CONTROL_ROOT.iterdir() if p.is_dir()), reverse=True):
        if (version / "strata_control").is_dir():
            return version
    return None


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
            entry.setdefault("source_doc", f"control {control.name}: strata_control/{file}")
    for flag, source in EXTRA_FLAGS.get(family, {}).items():
        entry = entries.setdefault(flag, {"help": [], "metavars": [], "help_default": None})
        entry["accepted_by_source"] = True
        entry["source_doc"] = source
    return (entries, control.name) if entries else ({}, "")


def engine_binaries() -> list[Path]:
    out: list[Path] = []
    for root in ENGINE_ROOTS:
        if not root.is_dir():
            continue
        for build in sorted(root.iterdir(), reverse=True):
            for name in ("strata", "strata-split-2-sm120", "strata-split-2-sm86", "strata-dsv41"):
                p = build / name
                if p.is_file():
                    out.append(p)
    return out


def run_help(binary: Path) -> tuple[str, int]:
    """Der Hilfetext einer Engine, gleich gueltig aus stdout und stderr; ein Absturz zaehlt nicht."""
    try:
        proc = subprocess.run([str(binary), "--help"], capture_output=True, text=True, timeout=30)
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


def main() -> int:
    src = next((p for p in SOURCE_CANDIDATES if (p / "src/program/generate.cpp").is_file()), None)
    qwen_src = src / "src/program/generate.cpp" if src else None
    ds_src = src / "src/dsv41/ds4_main.cpp" if src else None

    inventur: dict[str, dict] = {"qwen": {}, "dsv41": {}, "engines": []}

    for binary in engine_binaries():
        text, rc = run_help(binary)
        flags = parse_help(text)
        inventur["engines"].append({
            "path": str(binary),
            "help_returncode": rc,
            "help_lines": len(text.splitlines()),
            "help_flags": sorted(flags),
            "help_truncated": rc != 0 and len(flags) > 100,
        })
        if "dsv41" in binary.name:
            for f, e in flags.items():
                inventur["dsv41"].setdefault(f, {}).update({k: v for k, v in e.items() if v})
        else:
            for f, e in flags.items():
                inventur["qwen"].setdefault(f, {}).update({k: v for k, v in e.items() if v})

    for kind, path in (("qwen", qwen_src), ("dsv41", ds_src)):
        if not path:
            continue
        defaults = source_defaults(path)
        for flag, info in source_flags(path).items():
            entry = inventur[kind].setdefault(flag, {"help": [], "metavars": [], "help_default": None})
            entry["source_lines"] = info["lines"]
            entry["accepted_by_source"] = info["compared"]
            if flag in defaults:
                entry.setdefault("source_default", defaults[flag])
            doc = source_doc(path, flag)
            if doc:
                entry.setdefault("source_doc", doc)

    for family in FAMILIES_SOURCES:
        entries, version = switch_from_the_control(family)
        inventur[family] = entries
        if entries:
            print(f"  {family}: {len(entries)} Schalter aus Control {version}")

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
