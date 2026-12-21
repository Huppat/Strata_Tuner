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

import anwendung
import katalog
import strata_io

# Die Schalter, die dieses Modell selbst annimmt (gelesen aus strata_control/nemochonk_family.py
# und nemochonk_fit.py der installierten Control-Fassung). Die Ziehung steht nicht als Flag in der
# Config, sondern als Schluessel „drafting“ — beim naechsten Start gewinnt der Schluessel.
FAMILIE = "nemochonk"
SCHALTER = ("--ctx", "drafting", "--mtp-depth", "--kv", "--elastic", "--prefix-cache",
            "--vram-gib", "--ram-gib", "--cpu-threads", "--vision", "--vision-mode")
# Die Werte ohne Neustart nimmt der Server ab; seine Regeln stehen in serve/runconfig.py.
SAMPLING = ("sampling.temperature", "sampling.top_p", "sampling.top_k", "sampling.min_p")


def die_config() -> str:
    """Die echte Start-Config dieses Modells, falls sie auf der Platte liegt."""
    fuer = [p for p in glob.glob(str(strata_io.LAUF_ORDNER / "*.json")) if FAMILIE in p or "nano" in p]
    return fuer[0] if fuer else ""


def umgebung_bilden(pfad: str) -> anwendung.Umgebung | None:
    daten = strata_io.lies_config(pfad)
    info = strata_io.engine_info(daten)
    return anwendung.Umgebung(familie=info["familie"], backend=info["backend"], karten=1,
                              engine_pfad=info["pfad"], engine_version=info["version"],
                              vision_programm=info["vision_programm"],
                              flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                              args=info["args"], env=info["env"], konfig=daten)


def prüffamilie() -> list[str]:
    """Familie, Engine-Pfad und Flag-Kenntnis an der echten Config."""
    befund = []
    pfad = die_config()
    if not pfad:
        return [f"keine Start-Config fuer {FAMILIE} gefunden]"]
    u = umgebung_bilden(pfad)
    if u.familie != FAMILIE:
        befund.append(f"die Config heisst Familie {u.familie}, erwartet {FAMILIE}")
    if not u.engine_pfad:
        befund.append("der Pfad der Engine bleibt leer")
    elif "nemochonk" not in u.engine_pfad:
        befund.append(f"die Engine heisst {u.engine_pfad}, erwartet eine zu nemochonk")
    for flag in ("--ctx", "--mtp", "--kv"):
        if u.flags_der_engine and flag not in u.flags_der_engine:
            befund.append(f"{flag} fehlt in der Flag-Kenntnis")
    return befund


def prüfschalter() -> list[str]:
    """Die allgemein gueltigen Schalter hoeren zu dieser Familie und sind uebernehmbar."""
    befund = []
    pfad = die_config()
    u = umgebung_bilden(pfad) if pfad else anwendung.Umgebung(familie=FAMILIE, backend="cuda")
    for name in SCHALTER:
        treffer = [o for o in katalog.ALLE_OPTS if o.name == name and FAMILIE in o.familien]
        if not treffer:
            befund.append(f"{name}: keine Option zu {FAMILIE}")
            continue
        urteil = anwendung.pruefe(treffer[0], u)
        if not urteil.anwendbar:
            befund.append(f"{name}: {urteil.grund}")
    return befund


def prüfsampling() -> list[str]:
    """Die Werte ohne Neustart hoeren zu dieser Familie und sind uebernehmbar. Die Grenzen holt
    der Server (serve/runconfig.py), sie gelten also fuer jede Familie gleich."""
    befund = []
    for name in SAMPLING:
        treffer = [o for o in katalog.ALLE_OPTS if o.name == name and FAMILIE in o.familien]
        if not treffer:
            befund.append(f"{name}: nicht fuer {FAMILIE} eingetragen")
        elif not treffer[0].uebernehmbar:
            befund.append(f"{name}: nicht uebernehmbar")
    return befund


def prüforbner() -> list[str]:
    """Der Neustart nimmt den Server der Control-Fassung, die diese Familie kennt.

    Die aeltere Config zeigt auf eine Fassung ohne das Familien-Modul. Dann startet der Tuner das
    normale Strata statt der eigenen Engine — unabhaengig davon, welche Version installiert ist."""
    befund = []
    for pfad in sorted(glob.glob(str(strata_io.LAUF_ORDNER / "mistral-5-nano-ultra-*.json"))):
        daten = strata_io.lies_config(pfad)
        if _familie_der_config(daten) != FAMILIE:
            continue
        ordner = strata_io._arbeiter_ordner(daten)
        if not (Path(ordner) / "serve" / "nemochonk_kind.py").is_file():
            befund.append(f"{Path(pfad).name}: der Arbeiter nimmt {ordner}, ohne das Familien-Modul")
            continue
        befehl = arbeiter_befehl(pfad, 8080)
        if not befehl or str(Path(ordner) / "serve" / "server.py") not in befehl:
            befund.append(f"{Path(pfad).name}: der Startbefehl nennt den Server nicht")
    return befund


def _familie_der_config(daten: dict) -> str:
    return strata_io._familie(str(daten.get("exe") or ""), str(daten.get("model") or ""), daten)


def arbeiter_befehl(pfad: str, port: int) -> str:
    """Den Startbefehl des Arbeiters, ohne ihn auszufuehren."""
    return " ".join(strata_io.Arbeiter(pfad, port)._argv())


def anzeige() -> int:
    funde = []
    if die_config():
        funde += prüffamilie()
    else:
        print(f"(keine Start-Config fuer {FAMILIE} auf der Platte — Familie und Engine nicht geprueft)")
    funde += prüfschalter() + prüfsampling() + prüforbner()
    print(f"Schalter: {len(SCHALTER)}, sampling: {len(SAMPLING)}")
    print(f"Funde: {len(funde)}")
    for fund in funde:
        print(f"  {fund}")
    return len(funde)


if __name__ == "__main__":
    sys.exit(1 if anzeige() else 0)
