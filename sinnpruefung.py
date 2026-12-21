#!/usr/bin/env python3
"""Liest nur und prueft den Katalog auf Sinnfaehigkeit: hat jede Option einen eigenen Satz in der
Ergebnis-Spalte, passt ihr Typ zu dem, was Strata meldet, und ist ein Bereich, eine Vorgabe und
eine Quelle angegeben. Kein Modellstart, kein Messlauf, kein Schreiben.

Aufruf: python3 sinnpruefung.py   (Ausgabe: Zahlen und die Namen der Luecken)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import katalog

BASE = Path(__file__).resolve().parent
INVENTUR = BASE / "data" / "inventur.json"

# Die Meta-Variablen im Hilfetext der Engine: N ist eine ganze Zahl, F eine Fliesskommalzahl.
# Andere einzelne Buchstaben (M, K, T, R, P) sind nur Namen in der Aufrufzeile, kein Typbeweis.
GANZE_ZAHLEN = {"N", "U"}
FLIESSZAHLEN = {"F"}


def quelltyp(name: str, erfassung: dict) -> str:
    """Der Typ, den Strata in seinem Hilfetext ankuendigt, oder "" wenn dort nichts steht."""
    info = erfassung.get(name) or {}
    meta = (info.get("metavars") or [""])[0].strip()
    if meta in GANZE_ZAHLEN:
        return "int"
    if meta in FLIESSZAHLEN:
        return "zahl"
    if meta in ("PATH", "DIR", "FILE", "SHARD1"):
        return "pfad"
    if meta in ("LIST", "A,B", "A/B"):
        return "pfadliste"
    if meta and ("/" in meta or "|" in meta):
        return "enum"
    return ""


def luecken_zeigen() -> int:
    erfassung: dict = {}
    if INVENTUR.exists():
        daten = json.loads(INVENTUR.read_text(encoding="utf-8"))
        for familie in ("qwen", "dsv41"):
            erfassung.update(daten.get(familie) or {})

    befundene = {"satz": [], "typ": [], "bereich": [], "vorgabe": [], "herkunft": [], "vorschlag": []}
    for opt in katalog.ALLE_OPTS:
        if not opt.ergebnis:
            befundene["satz"].append(opt.name)
        if opt.antwort not in katalog.ANTWORT:
            befundene["typ"].append(f"{opt.name}: unbekannte Antwortklasse {opt.antwort}")
        erwartet = quelltyp(opt.name, erfassung) if opt.name.startswith("--") else ""
        if erwartet and erwartet != opt.typ and opt.typ not in ("text", "pfadliste"):
            befundene["typ"].append(f"{opt.name}: Katalog {opt.typ}, Hilfetext der Engine {erwartet}")
        zahlentyp = opt.typ in ("int", "zahl")
        if zahlentyp and not (opt.werte or opt.min is not None or opt.max is not None or opt.vorschlag):
            befundene["bereich"].append(f"{opt.name} (Typ {opt.typ})")
        if not opt.standard and opt.typ != "bool":
            # Ein Schalter ohne Angabe ist aus; das sagt das Bild, die Vorgabe muss dort nicht stehen.
            befundene["vorgabe"].append(f"{opt.name} (Typ {opt.typ})")
        if not opt.herkunft:
            befundene["herkunft"].append(opt.name)
        if len(opt.vorschlag) == 2:
            a, b = opt.vorschlag
            if opt.min is not None and a < opt.min:
                befundene["vorschlag"].append(f"{opt.name}: Messvorschlag {a} unter der Grenze {opt.min}")
            if opt.max is not None and b > opt.max:
                befundene["vorschlag"].append(f"{opt.name}: Messvorschlag {b} ueber der Grenze {opt.max}")
            if a >= b:
                befundene["vorschlag"].append(f"{opt.name}: Messvorschlag {a} bis {b} ist leer")

    # Grundwert = der Wert, der ohne Angabe zaehlt. Nur eine Zahl, damit die Quelle der
    # Spalte „Aktuelle Einstellung" sichtbar ist; eine Luecke ist das nicht.
    grundwerte = [o.name for o in katalog.ALLE_OPTS if o.grundwert]

    print(f"gepruefte Optionen: {len(katalog.ALLE_OPTS)}")
    print(f"  grundwert  gesetzt: {len(grundwerte)}")
    fehler = 0
    for feld, namen in befundene.items():
        print(f"  {feld:9} fehlt oder unpassend: {len(namen)}")
        if feld in ("satz", "typ", "bereich", "vorschlag"):
            fehler += len(namen)
        for n in namen:
            print(f"      {n}")
    return fehler


if __name__ == "__main__":
    sys.exit(1 if luecken_zeigen() else 0)
