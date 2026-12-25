#!/usr/bin/env python3
"""Liest nur und prueft, was der Tuner an einem NemoChonk-Modell vorlegt — ohne Modellstart.

  - das Terminal erkennt die Familie des Modells und den Pfad zu seiner Engine
  - die Flags dieser Familie kommen in der Flag-Kenntnis vor
  - die allgemein gueltigen Schalter (Kontext, Ziehung, KV-Cache, Vorhalten, Speicher) gehoeren
    zu dieser Familie und sind uebernehmbar
  - die sampling-Optionen hoeren zu dieser Familie und sind uebernehmbar

Kein Modellstart, kein Messlauf, kein Schreiben.
Aufruf: python3 check_nemochonk.py   (Ausgabe: Zahlen und die Namen der Funde)
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

import usage
import catalog
import strata_io

# Die Schalter, die dieses Modell selbst annimmt (gelesen aus strata_control/nemochonk_family.py
# und nemochonk_fit.py der installierten Control-Fassung). Für .strata-Packs gilt der kleinere
# ncx-Satz; GGUF behält die Flags der Community-Engine. Die Ziehung steht bei Packs im Schlüssel
# nemochonk_dmtp5, nicht als wirkungsloses drafting-Flag in user_args.
FAMILY = "nemochonk"
SWITCH = ("--ctx", "drafting", "--mtp-depth", "--kv", "--elastic", "--prefix-cache",
            "--vram-gib", "--ram-gib", "--cpu-threads", "--vision", "--vision-mode")
PACK_SWITCH = ("--ctx", "drafting", "--prefix-cache", "--vram-gib", "--ram-gib", "--vision", "--vision-mode")
PACK_METAL_SWITCH = ("--ctx", "drafting")
PACK_UNSUPPORTED = ("--mtp-depth", "--kv", "--elastic", "--max-ckpts", "--cpu-threads")
PACK_METAL_UNSUPPORTED = PACK_UNSUPPORTED + ("--prefix-cache", "--vram-gib", "--ram-gib", "--vision", "--vision-mode")
# Die Werte ohne Neustart nimmt der Server ab; seine Regeln stehen in serve/runconfig.py.
SAMPLING = ("sampling.temperature", "sampling.top_p", "sampling.top_k", "sampling.min_p")


def the_config() -> str:
    """Die echte Start-Config dieses Modells, falls sie auf der Platte liegt."""
    match_list = [p for p in glob.glob(str(strata_io.RUN_FOLDER / "*.json")) if FAMILY in p or "nano" in p]
    return match_list[0] if match_list else ""


def environment_form(path: str) -> usage.Environment | None:
    data = strata_io.read_config(path)
    info = strata_io.engine_info(data)
    return usage.Environment(family=info["familie"], backend=info["backend"], cards=1,
                              engine_path=info["pfad"], engine_version=info["version"],
                              vision_program=info["vision_programm"],
                              flags_of_engine=strata_io.flags_of_engine(info["pfad"]),
                              args=info["args"], env=info["env"], konfig=data)


def prüffamilie() -> list[str]:
    """Familie, Engine-Pfad und Flag-Kenntnis an der echten Config."""
    finding = []
    path = the_config()
    if not path:
        return [f"keine Start-Config fuer {FAMILY} gefunden]"]
    u = environment_form(path)
    if u.family != FAMILY:
        finding.append(f"die Config heisst Familie {u.family}, erwartet {FAMILY}")
    if not u.engine_path:
        # Diese Form braucht eine eigene Engine (strata_control/shape_engine.py: „{model} needs its
        # own engine, which is not installed or does not fit this PC“). Fehlt sie auf diesem
        # Rechner, ist an dieser Config nichts zu lesen: keine Flag-Kenntnis, keine Engine-Fassung.
        finding.append("die Engine dieser Form fehlt auf diesem Rechner — `strata components "
                        "engines` zeigt sie nicht; ohne sie ist die Flag-Kenntnis leer")
    elif "nemochonk" not in u.engine_path:
        finding.append(f"die Engine heisst {u.engine_path}, erwartet eine zu nemochonk")
    if strata_io.is_nemochonk_pack(u.konfig) and strata_io.is_nemochonk_metal(u.konfig):
        expected_flags = ("--ctx", "--spec-pack")
    elif strata_io.is_nemochonk_pack(u.konfig):
        expected_flags = ("--ctx", "--prefix-cache", "--vram-gib")
    else:
        expected_flags = ("--ctx", "--mtp", "--kv")
    for flag in expected_flags:
        if u.flags_of_engine and flag not in u.flags_of_engine:
            finding.append(f"{flag} fehlt in der Flag-Kenntnis")
    return finding


def prüfschalter() -> list[str]:
    """Die allgemein gueltigen Schalter hoeren zu dieser Familie und sind uebernehmbar."""
    finding = []
    path = the_config()
    u = environment_form(path) if path else usage.Environment(family=FAMILY, backend="cuda")
    pack = strata_io.is_nemochonk_pack(u.konfig)
    metal = pack and strata_io.is_nemochonk_metal(u.konfig)
    expected = PACK_METAL_SWITCH if metal else (PACK_SWITCH if pack else SWITCH)
    for name in expected:
        hits = [o for o in catalog.ALL_ITEMS_OPTS if o.name == name and FAMILY in o.families]
        if not hits:
            finding.append(f"{name}: keine Option zu {FAMILY}")
            continue
        verdict = usage.check(hits[0], u)
        if not verdict.applicable:
            finding.append(f"{name}: {verdict.reason}")
    if pack:
        unsupported = PACK_METAL_UNSUPPORTED if metal else PACK_UNSUPPORTED
        for name in unsupported:
            hits = [o for o in catalog.ALL_ITEMS_OPTS if o.name == name and FAMILY in o.families]
            if hits and usage.check(hits[0], u).applicable:
                finding.append(f"{name}: für ncx-Pack fälschlich uebernehmbar")
    return finding


def prüfsampling() -> list[str]:
    """Die Werte ohne Neustart hoeren zu dieser Familie und sind uebernehmbar. Die Grenzen holt
    der Server (serve/runconfig.py), sie gelten also fuer jede Familie gleich."""
    finding = []
    for name in SAMPLING:
        hits = [o for o in catalog.ALL_ITEMS_OPTS if o.name == name and FAMILY in o.families]
        if not hits:
            finding.append(f"{name}: nicht fuer {FAMILY} eingetragen")
        elif not hits[0].can_apply:
            finding.append(f"{name}: nicht uebernehmbar")
    return finding


def prüforbner() -> list[str]:
    """Der Neustart nimmt den Server der Control-Fassung, die diese Familie kennt.

    Die aeltere Config zeigt auf eine Fassung ohne das Familien-Modul. Dann startet der Tuner das
    normale Strata statt der eigenen Engine — unabhaengig davon, welche Version installiert ist."""
    finding = []
    for path in sorted(glob.glob(str(strata_io.RUN_FOLDER / "mistral-5-nano-ultra-*.json"))):
        data = strata_io.read_config(path)
        if _family_of_config(data) != FAMILY:
            continue
        folder = strata_io._worker_folder(data)
        if not (Path(folder) / "serve" / "nemochonk_kind.py").is_file():
            finding.append(f"{Path(path).name}: der Arbeiter nimmt {folder}, ohne das Familien-Modul")
            continue
        command = worker_command(path, 8080)
        if not command or str(Path(folder) / "serve" / "server.py") not in command:
            finding.append(f"{Path(path).name}: der Startbefehl nennt den Server nicht")
    return finding


def _family_of_config(data: dict) -> str:
    return strata_io._family(str(data.get("exe") or ""), str(data.get("model") or ""), data)


def worker_command(path: str, port: int) -> str:
    """Den Startbefehl des Arbeiters, ohne ihn auszufuehren."""
    return " ".join(strata_io.Worker(path, port)._argv())


def display() -> int:
    findings = []
    if the_config():
        findings += prüffamilie()
    else:
        print(f"(keine Start-Config fuer {FAMILY} auf der Platte — Familie und Engine nicht geprueft)")
    findings += prüfschalter() + prüfsampling() + prüforbner()
    print(f"Schalter: {len(SWITCH)}, sampling: {len(SAMPLING)}")
    print(f"Funde: {len(findings)}")
    for hit in findings:
        print(f"  {hit}")
    return len(findings)


if __name__ == "__main__":
    sys.exit(1 if display() else 0)
