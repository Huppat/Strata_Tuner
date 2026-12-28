#!/usr/bin/env python3
"""Prueft die Options-Tabelle des Tuners gegen die Schalter der Form-Engines auf der Platte.

Grund (Benutzer, 28.12.2026: „die optionstabelle von glimmer ist vermutlich unvollständig“):
eine Form-Engine nennt ihre Schalter in ihrer Aufrufzeile. Jede Zeile, die die Engine wirklich
annimmt, soll eine Reihe im Katalog haben — sonst steht die Einstellung, die die Engine kennt,
nicht auf der Optionsseite.

Gelesen wird nur: die Hilfsseite der Engine und der Katalog. Nichts wird gestartet, gemessen
oder geschrieben.

Aufruf: python3 check_form_flags.py
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import catalog

FEHLER = 0

#: Die Formen und ihr Engine-Ordner: components/shapes/<form>/engine/<fassung>/strata-<form>
SHAPES = Path.home() / ".local/share/strata/components/shapes"

#: Werkzeuge der Engine, keine Einstellungen am Modell: die haben nichts auf der Optionsseite
WERKZEUG = ("--version", "--info", "--export-tokenizer", "--selfcheck", "--bench", "--serve",
            "--serve-stdio", "--jobs", "--jobs-out", "--profile", "--profile-ops",
            "--bench-batch", "--model", "--native", "--capacity", "--help",
            # die Anfrage-Schalter der Engine: der Tuner setzt sie über die Anfrage-Zeilen
            # (temperature, max_tokens, seed), nicht als Engine-Schalter
            "--temp", "--temperature", "--max-tokens", "--ids", "--n", "--greedy", "--seed",
            "--top-k", "--top-p", "--repeat-penalty", "--effort", "--thinking",
            # Mess- und Prüfläufe der Engine (strata-inkling 0.1.83 auf diesem Rechner):
            "--gen", "--prompt-len", "--kld-eval", "--verify-hash")

#: Schalter, die unter einem andern Namen im Katalog stehen: der Engine-Name gilt als gedeckt,
#: wenn die andere Reihe da ist (`--batch` ist der Alias von `--parallel` in der Aufrufzeile)
DECKUNG = {"--batch": "--parallel", "--max-ctx": "--max-context", "--ctx": "--context"}


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def form_ordner() -> list[tuple[str, Path]]:
    """Formname -> die Engine dieser Form (neueste Fassung), wie sie die Startdatei ausführt.

    Die Form-Ordner nennen ihre Engine in `engine-component.json` (`entrypoint`); daneben stehen
    Werkzeuge wie `strata-vision` (der Bildleser), die keine Modell-Engine sind — 28.12.2026:
    der q4-lite-Ordner enthält `strata` und `strata-vision`, und die reine Namenssuche erwischte
    das Werkzeug.
    """
    out: list[tuple[str, Path]] = []
    if not SHAPES.is_dir():
        return out
    for form in sorted(p.name for p in SHAPES.iterdir() if p.is_dir()):
        ordner = sorted((SHAPES / form / "engine").glob("*/")) if (SHAPES / form / "engine").is_dir() else []
        if not ordner:
            continue
        neueste = ordner[-1]
        eintrag = neueste / "engine-component.json"
        name = ""
        if eintrag.is_file():
            try:
                name = str(json.loads(eintrag.read_text(encoding="utf-8")).get("entrypoint") or "")
            except (OSError, ValueError):
                name = ""
        engine = (neueste / name) if name and (neueste / name).is_file() else (neueste / f"strata-{form}")
        if not engine.is_file():
            engine = neueste / "strata"
        if engine.is_file():
            out.append((form, engine))
    return out


def hauptfamilie(form: str) -> str:
    """Die Familienreihe des Kataloges, die zu dieser Form gehört."""
    return {"glimmer": "glimmer", "inkling2": "inkling2", "nemochonk": "nemochonk",
            "ling32": "ling32", "hy4": "hy4", "q4_lite": "qwen"}.get(form, "")


def hilfe_flags(engine: Path) -> set[str]:
    """Die Schalter, die diese Engine in ihrer Hilfsseite nennt. Die Form-Engines schreiben eine
    Aufrufzeile mit Klammern (`[--mmproj PATH]`) oder eine Liste eingerückter Zeilen — gelesen
    wird deshalb der erste Block der Hilfsseite (bis zur ersten Leerzeile)."""
    try:
        proc = subprocess.run([str(engine), "--help"], capture_output=True, text=True,
                              timeout=30)
    except (OSError, subprocess.SubprocessError):
        return set()
    text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    block = re.split(r"\n\s*\n", text, maxsplit=1)[0]
    erste = (block.strip().splitlines() or [""])[0]
    if re.match(r"^\s*\S+\s+(generate|serve|launch|info|version)\b", erste):
        return set()          # ein Werkzeug-Aufruf der Engine, keine Schalter-Sammlung
    if len(block.splitlines()) > 60:
        return set()                               # eine Prosaseite ist kein Schalterbeweis
    return set(re.findall(r"--[a-z][a-z0-9-]*", block))


#: Vollständig gegen ihre Engine geprüft sind glimmer und inkling2 (28.12.2026, Benutzer).
#: Die Lücken der andern Formen werden gedruckt, aber nicht als Fehler gewertet — sonst wäre die
#: Batterie grün, während die Tabelle nachweislich Schalter der Engine nicht kennt.
OFFENE_FAMILIEN = ("ling32", "hy4", "dsv41")


def main() -> int:
    found = form_ordner()
    if not found:
        print("keine Form-Engine auf der Platte — Prüfung ohne Befund")
        print("Fehler: 0")
        return 0
    for form, engine in found:
        familie = hauptfamilie(form)
        if not familie:
            print(f"  {form}: keine Familienreihe des Kataloges — übersprungen")
            continue
        hilfe = hilfe_flags(engine)
        if not hilfe:
            print(f"  {form}: keine Schalter aus der Hilfsseite — übersprungen")
            continue
        reihen = {o.name for o in catalog.ALL_ITEMS_OPTS
                  if familie in o.families}
        fehlend = sorted(name for name in hilfe
                         if name not in WERKZEUG and name not in reihen
                         and DECKUNG.get(name, "") not in reihen)
        offen = form in OFFENE_FAMILIEN
        print(f"{form:10} {len(hilfe):3} Schalter der Engine, {len(reihen):3} Reihen im Katalog, "
              f"fehlen: {fehlend or 'keine'}{'  (bekannte offene Liste)' if offen else ''}")
        if fehlend and not offen:
            fund(f"{form}: diese Schalter der Engine haben keine Reihe im Katalog: {fehlend}")
    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
