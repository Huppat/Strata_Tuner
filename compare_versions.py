#!/usr/bin/env python3
"""Vergleicht zwei ausgelesene Optionstabelen der Control-Pakete — lesend, ohne zu messen.

Aufruf:  python3 vergleich_fassungen.py [alt] [neu]
Vorgabe: die beiden neuesten Tabellen im data-Ordner."""
from __future__ import annotations

import json
import sys
from pathlib import Path

WURZEL = Path(__file__).parent
FIELDS = ("familien", "backends", "antwort", "flags", "environment", "bedingungen",
          "speicher_mib", "messgroesse", "etikett", "vorgaben", "dynamic", "nur_grundlich", "klassen")


def angleichen(data: dict) -> dict:
    """Tabellen vor der englischen Umbenennung schreiben das Feld `umgebung`. Auf den Namen der
    jetzigen Fassung umstellen, damit ein Vergleich zweier Tabellen nicht denselbe Inhalt als
    Unterschied meldet."""
    for entry in data.get("optionen") or []:
        if "environment" not in entry:
            entry["environment"] = entry.get("umgebung") or {}
    return data


def tabellen() -> list[Path]:
    files = sorted((WURZEL / "data").glob("optionen-*.json"))
    return files[-2:]


def main() -> int:
    files = [Path(p) for p in sys.argv[1:]] or tabellen()
    if len(files) < 2:
        print("zwei Tabellen nötig")
        return 1
    old, new = files[0], files[1]
    a, b = angleichen(json.loads(old.read_text(encoding="utf-8"))), angleichen(
        json.loads(new.read_text(encoding="utf-8")))
    print(f"alt: {old.name} (Fassung {a.get('fassung')})   neu: {new.name} (Fassung {b.get('fassung')})")
    ai = {str(o.get("id")): o for o in a.get("optionen") or []}
    bi = {str(o.get("id")): o for o in b.get("optionen") or []}
    print(f"Einträge: {len(ai)} → {len(bi)}")

    dropped = sorted(set(ai) - set(bi))
    added = sorted(set(bi) - set(ai))
    print("weggefallen:", ", ".join(dropped) or "keine")
    print("dazugekommen:", ", ".join(added) or "keine")

    schiede = [(k, field) for k in sorted(set(ai) & set(bi)) for field in FIELDS
               if ai[k].get(field) != bi[k].get(field)]
    print("Felder unterschiedlich:", len(schiede))
    for identifier, field in schiede:
        print(f"  {identifier} · {field}: {ai[identifier].get(field)!r} → {bi[identifier].get(field)!r}")

    print("\nEinträge der neuen Tabelle, nach Familie:")
    families: dict[str, list[str]] = {}
    for identifier, entry in bi.items():
        for family in tuple(entry.get("familien") or ()):
            families.setdefault(family, []).append(identifier)
    for family in sorted(families):
        print(f"  {family}: {len(families[family])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
