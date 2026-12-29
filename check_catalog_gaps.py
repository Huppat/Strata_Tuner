#!/usr/bin/env python3
"""Liest nur und prueft den Katalog auf Sinnfaehigkeit: hat jede Option einen eigenen Satz in der
Ergebnis-Spalte, passt ihr Typ zu dem, was Strata meldet, und ist ein Bereich, eine Vorgabe und
eine Quelle angegeben. Kein Modellstart, kein Messlauf, kein Schreiben.

Aufruf: python3 check_catalog_gaps.py   (Ausgabe: Zahlen und die Namen der Luecken)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import catalog

BASE = Path(__file__).resolve().parent
INVENTUR = BASE / "data" / "inventur.json"

# Die Meta-Variablen im Hilfetext der Engine: N ist eine ganze Zahl, F eine Fliesskommalzahl.
# Andere einzelne Buchstaben (M, K, T, R, P) sind nur Namen in der Aufrufzeile, kein Typbeweis.
WHOLE_NUMBERS = {"N", "U"}
FLIESSZAHLEN = {"F"}


def quelltyp(name: str, capture: dict) -> str:
    """Der Typ, den Strata in seinem Hilfetext ankuendigt, oder "" wenn dort nichts steht."""
    info = capture.get(name) or {}
    meta = (info.get("metavars") or [""])[0].strip()
    if not any(ch.isalnum() for ch in meta):
        # Ein bloesses Trennzeichen ("--turbo | --turbo-max") kuendigt keinen Typ an.
        return ""
    if meta in WHOLE_NUMBERS:
        return "int"
    if meta in FLIESSZAHLEN:
        return "number"
    if meta in ("PATH", "DIR", "FILE", "SHARD1"):
        return "path"
    if meta in ("LIST", "A,B", "A/B"):
        return "path_list"
    if meta and ("/" in meta or "|" in meta):
        return "enum"
    return ""


def gaps_show() -> int:
    capture: dict = {}
    bestand: dict[str, set] = {}
    hilfe: dict[str, dict] = {}
    if INVENTUR.exists():
        data = json.loads(INVENTUR.read_text(encoding="utf-8"))
        for family in ("qwen", "dsv41"):
            capture.update(data.get(family) or {})
        # Der Flag-Bestand jeder Familie: nur Schalter, die eine Hilfe nennt oder deren
        # der Quelltext vergleicht (`a == "--flag"`), nimmt die Engine an. Was ihre Steuerung
        # ausdrücklich ablehnt (`not_taken`), bleibt draußen — dort steht, dass die Engine
        # den Schalter nicht hat.
        for family, eintraege in data.items():
            if family == "engines" or not isinstance(eintraege, dict):
                continue
            hilfe[family] = eintraege
            bestand[family] = {k for k, v in eintraege.items()
                               if not v.get("not_taken")
                               and (v.get("help") or v.get("accepted_by_source"))}

    gathered = {"satz": [], "typ": [], "bereich": [], "vorgabe": [], "herkunft": [], "vorschlag": [],
                "familie": []}
    for opt in catalog.ALL_ITEMS_OPTS:
        if not opt.result:
            gathered["satz"].append(opt.name)
        if opt.answer not in catalog.ANSWER:
            gathered["typ"].append(f"{opt.name}: unbekannte Antwortklasse {opt.answer}")
        if opt.class_name == "engine" and opt.name.startswith("--"):
            for family in opt.families:
                if family in bestand and opt.name not in bestand[family]:
                    gathered["familie"].append(
                        f"{opt.name}: von der Engine-Familie {family} nicht genommen")
        expects = ""
        if opt.name.startswith("--"):
            # Der Typ wird zuerst bei der eigenen Familie nachgesehen: derselbe Name kann bei
            # einer andern Familie ein andrer Typ sein (--draft ist bei Qwen eine Stufe, bei Muse
            # ein Pfad). Ist keine der Familien in der Inventur vertreten, gilt der alte Stand.
            for familie in opt.families:
                expects = quelltyp(opt.name, hilfe.get(familie) or {})
                if expects:
                    break
            if not expects and not any(familie in hilfe for familie in opt.families):
                expects = quelltyp(opt.name, capture)
        # auto_int ist eine Zahl plus auto: der Hilfettext kuendigt mit N nur die Zahl an,
        # die Engine nimmt zusaetzlich den auto-Pfad (gemessen an der Engine 0.1.94 auf
        # diesem Rechner: ihr Text "it needs --expert-cache 1 or auto"; die Hilfe der
        # --expert-cache-device1 schreibt selbst "N|auto"). Der Katalog bleibt richtig.
        if expects and opt.typ not in ("text", "path_list") and \
                not (opt.typ == "auto_int" and expects == "int") and \
                expects != opt.typ:
            gathered["typ"].append(f"{opt.name}: Katalog {opt.typ}, Hilfetext der Engine {expects}")
        zahlentyp = opt.typ in ("int", "number")
        if zahlentyp and not (opt.values or opt.min is not None or opt.max is not None or opt.tip):
            gathered["bereich"].append(f"{opt.name} (Typ {opt.typ})")
        if not opt.default and opt.typ != "bool":
            # Ein Schalter ohne Angabe ist aus; das sagt das Bild, die Vorgabe muss dort nicht stehen.
            gathered["vorgabe"].append(f"{opt.name} (Typ {opt.typ})")
        if not opt.origin:
            gathered["herkunft"].append(opt.name)
        if len(opt.tip) == 2:
            a, b = opt.tip
            if opt.min is not None and a < opt.min:
                gathered["vorschlag"].append(f"{opt.name}: Messvorschlag {a} unter der Grenze {opt.min}")
            if opt.max is not None and b > opt.max:
                gathered["vorschlag"].append(f"{opt.name}: Messvorschlag {b} ueber der Grenze {opt.max}")
            if a >= b:
                gathered["vorschlag"].append(f"{opt.name}: Messvorschlag {a} bis {b} ist leer")

    # Grundwert = der Wert, der ohne Angabe zaehlt. Nur eine Zahl, damit die Quelle der
    # Spalte „Aktuelle Einstellung" sichtbar ist; eine Luecke ist das nicht.
    base_values = [o.name for o in catalog.ALL_ITEMS_OPTS if o.base_value]

    print(f"gepruefte Optionen: {len(catalog.ALL_ITEMS_OPTS)}")
    print(f"  grundwert  gesetzt: {len(base_values)}")
    errors = 0
    for field, names in gathered.items():
        print(f"  {field:9} fehlt oder unpassend: {len(names)}")
        if field in ("satz", "typ", "bereich", "vorschlag", "familie"):
            errors += len(names)
        for n in names:
            print(f"      {n}")
    return errors


if __name__ == "__main__":
    sys.exit(1 if gaps_show() else 0)
