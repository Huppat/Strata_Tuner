#!/usr/bin/env python3
"""Vergleicht zwei ausgelesene Optionstabelen der Control-Pakete — lesend, ohne zu messen.

Aufruf:  python3 vergleich_fassungen.py [alt] [neu]
Vorgabe: die beiden neuesten Tabellen im data-Ordner."""
from __future__ import annotations

import json
import sys
from pathlib import Path

WURZEL = Path(__file__).parent
FELDER = ("familien", "backends", "antwort", "flags", "environment", "bedingungen",
          "speicher_mib", "messgroesse", "etikett", "vorgaben", "dynamic", "nur_grundlich", "klassen")


def angleichen(daten: dict) -> dict:
    """Tabellen vor der englischen Umbenennung schreiben das Feld `umgebung`. Auf den Namen der
    jetzigen Fassung umstellen, damit ein Vergleich zweier Tabellen nicht denselbe Inhalt als
    Unterschied meldet."""
    for eintrag in daten.get("optionen") or []:
        if "environment" not in eintrag:
            eintrag["environment"] = eintrag.get("umgebung") or {}
    return daten


def tabellen() -> list[Path]:
    dateien = sorted((WURZEL / "data").glob("optionen-*.json"))
    return dateien[-2:]


def main() -> int:
    dateien = [Path(p) for p in sys.argv[1:]] or tabellen()
    if len(dateien) < 2:
        print("zwei Tabellen nötig")
        return 1
    alt, neu = dateien[0], dateien[1]
    a, b = angleichen(json.loads(alt.read_text(encoding="utf-8"))), angleichen(
        json.loads(neu.read_text(encoding="utf-8")))
    print(f"alt: {alt.name} (Fassung {a.get('fassung')})   neu: {neu.name} (Fassung {b.get('fassung')})")
    ai = {str(o.get("id")): o for o in a.get("optionen") or []}
    bi = {str(o.get("id")): o for o in b.get("optionen") or []}
    print(f"Einträge: {len(ai)} → {len(bi)}")

    weggefallen = sorted(set(ai) - set(bi))
    dazugekommen = sorted(set(bi) - set(ai))
    print("weggefallen:", ", ".join(weggefallen) or "keine")
    print("dazugekommen:", ", ".join(dazugekommen) or "keine")

    schiede = [(k, feld) for k in sorted(set(ai) & set(bi)) for feld in FELDER
               if ai[k].get(feld) != bi[k].get(feld)]
    print("Felder unterschiedlich:", len(schiede))
    for kennung, feld in schiede:
        print(f"  {kennung} · {feld}: {ai[kennung].get(feld)!r} → {bi[kennung].get(feld)!r}")

    print("\nEinträge der neuen Tabelle, nach Familie:")
    familien: dict[str, list[str]] = {}
    for kennung, eintrag in bi.items():
        for familie in tuple(eintrag.get("familien") or ()):
            familien.setdefault(familie, []).append(kennung)
    for familie in sorted(familien):
        print(f"  {familie}: {len(familien[familie])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
