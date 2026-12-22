#!/usr/bin/env python3
"""Liest nur und prueft, was der Tuner an einem NemoChonk-Modell vorlegt — ohne Modellstart.

  - das Terminal erkennt die Familie des Modells und den Pfad zu seiner Engine
  - die Flags dieser Familie kommen in der Flag-Kenntnis vor
  - die allgemein gueltigen Schalter (Kontext, Ziehung, KV-Cache, Vorhalten, Speicher) gehoeren
    zu dieser Familie und sind uebernehmbar
  - die sampling-Optionen hoeren zu dieser Familie und sind uebernehmbar

Kein Modellstart, kein Messlauf, kein Schreiben.
Aufruf: python3 nemochonkpruefung.py   (Ausgabe: Zahlen und die Namen der Funde)
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

import usage
import katalog
import strata_io

# Die Schalter, die dieses Modell selbst annimmt (gelesen aus strata_control/nemochonk_family.py
# und nemochonk_fit.py der installierten Control-Fassung). Die Ziehung steht nicht als Flag in der
# Config, sondern als Schluessel „drafting“ — beim naechsten Start gewinnt der Schluessel.
FAMILY = "nemochonk"
SWITCH = ("--ctx", "drafting", "--mtp-depth", "--kv", "--elastic", "--prefix-cache",
            "--vram-gib", "--ram-gib", "--cpu-threads", "--vision", "--vision-mode")
# Die Werte ohne Neustart nimmt der Server ab; seine Regeln stehen in serve/runconfig.py.
SAMPLING = ("sampling.temperature", "sampling.top_p", "sampling.top_k", "sampling.min_p")


def die_config() -> str:
    """Die echte Start-Config dieses Modells, falls sie auf der Platte liegt."""
    match_list = [p for p in glob.glob(str(strata_io.RUN_FOLDER / "*.json")) if FAMILY in p or "nano" in p]
    return match_list[0] if match_list else ""


def environment_form(path: str) -> usage.Environment | None:
    data = strata_io.lies_config(path)
    info = strata_io.engine_info(data)
    return usage.Environment(family=info["familie"], backend=info["backend"], cards=1,
                              engine_pfad=info["pfad"], engine_version=info["version"],
                              vision_programm=info["vision_programm"],
                              flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                              args=info["args"], env=info["env"], konfig=data)


def prüffamilie() -> list[str]:
    """Familie, Engine-Pfad und Flag-Kenntnis an der echten Config."""
    finding = []
    path = die_config()
    if not path:
        return [f"keine Start-Config fuer {FAMILY} gefunden]"]
    u = environment_form(path)
    if u.family != FAMILY:
        finding.append(f"die Config heisst Familie {u.family}, erwartet {FAMILY}")
    if not u.engine_pfad:
        finding.append("der Pfad der Engine bleibt leer")
    elif "nemochonk" not in u.engine_pfad:
        finding.append(f"die Engine heisst {u.engine_pfad}, erwartet eine zu nemochonk")
    for flag in ("--ctx", "--mtp", "--kv"):
        if u.flags_der_engine and flag not in u.flags_der_engine:
            finding.append(f"{flag} fehlt in der Flag-Kenntnis")
    return finding


def prüfschalter() -> list[str]:
    """Die allgemein gueltigen Schalter hoeren zu dieser Familie und sind uebernehmbar."""
    finding = []
    path = die_config()
    u = environment_form(path) if path else usage.Environment(family=FAMILY, backend="cuda")
    for name in SWITCH:
        hits = [o for o in katalog.ALLE_OPTS if o.name == name and FAMILY in o.families]
        if not hits:
            finding.append(f"{name}: keine Option zu {FAMILY}")
            continue
        verdict = usage.check(hits[0], u)
        if not verdict.applicable:
            finding.append(f"{name}: {verdict.reason}")
    return finding


def prüfsampling() -> list[str]:
    """Die Werte ohne Neustart hoeren zu dieser Familie und sind uebernehmbar. Die Grenzen holt
    der Server (serve/runconfig.py), sie gelten also fuer jede Familie gleich."""
    finding = []
    for name in SAMPLING:
        hits = [o for o in katalog.ALLE_OPTS if o.name == name and FAMILY in o.families]
        if not hits:
            finding.append(f"{name}: nicht fuer {FAMILY} eingetragen")
        elif not hits[0].adoptable:
            finding.append(f"{name}: nicht uebernehmbar")
    return finding


def prüforbner() -> list[str]:
    """Der Neustart nimmt den Server der Control-Fassung, die diese Familie kennt.

    Die aeltere Config zeigt auf eine Fassung ohne das Familien-Modul. Dann startet der Tuner das
    normale Strata statt der eigenen Engine — unabhaengig davon, welche Version installiert ist."""
    finding = []
    for path in sorted(glob.glob(str(strata_io.RUN_FOLDER / "mistral-5-nano-ultra-*.json"))):
        data = strata_io.lies_config(path)
        if _familie_der_config(data) != FAMILY:
            continue
        folder = strata_io._worker_folder(data)
        if not (Path(folder) / "serve" / "nemochonk_kind.py").is_file():
            finding.append(f"{Path(path).name}: der Arbeiter nimmt {folder}, ohne das Familien-Modul")
            continue
        command = worker_command(path, 8080)
        if not command or str(Path(folder) / "serve" / "server.py") not in command:
            finding.append(f"{Path(path).name}: der Startbefehl nennt den Server nicht")
    return finding


def _familie_der_config(data: dict) -> str:
    return strata_io._family(str(data.get("exe") or ""), str(data.get("model") or ""), data)


def worker_command(path: str, port: int) -> str:
    """Den Startbefehl des Arbeiters, ohne ihn auszufuehren."""
    return " ".join(strata_io.Worker(path, port)._argv())


def display() -> int:
    findings = []
    if die_config():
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
