#!/usr/bin/env python3
"""Nachlesen, welche Tempo-Optionen für eine Config angeboten werden — ohne zu messen.

Der automatische Tuning-Lauf (`auto_tune.py`) entscheidet beim Start, welche Optionen in Frage kommen.
Dieses Prüfstück zeigt genau diese Entscheidung für eine echte Config, damit vor dem ersten Lauf
klar ist, was angeboten wird, was fehlt und warum. Es wird nichts gemessen und nichts geschrieben.

Aufruf:  python3 auto_check.py [pfad-zur-config]
"""
from __future__ import annotations

import sys
from pathlib import Path

import auto_tune
import optionen_extract
import strata_io


def vorschlags_pfad() -> str:
    """Die neueste Lauf-Config, wenn der Aufruf keine nennt."""
    laeufer = sorted(strata_io.LAUF_ORDNER.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    laeufer = [p for p in laeufer if not p.name.endswith(".choices.json")]
    if not laeufer:
        raise SystemExit(f"keine Config in {strata_io.LAUF_ORDNER} gefunden")
    return str(laeufer[0])


def main() -> int:
    pfad = sys.argv[1] if len(sys.argv) > 1 else vorschlags_pfad()
    daten = strata_io.lies_config(pfad)
    gewaehlte, ausgelassen = auto_tune.vorschlaege(daten, zusaetze=auto_tune.zusatz_option(daten))
    bekannt = {v.options_id for v in auto_tune.vorschlaege(daten)[0]}

    print(f"Config: {pfad}")
    print(f"Familie {auto_tune.familie_der_config(daten)} | "
          f"Backend {auto_tune.backend_der_config(daten) or '?'} | "
          f"Options-Fassung {optionen_extract.laden().get('fassung', '?')}")
    for v in gewaehlte:
        werte = ", ".join(" ".join(f"{a.name}={a.wert}" for a in variante) for variante in v.kandidaten())
        ungeprueft = f"  (Bedingung ungeprüft: {', '.join(v.ungeprueft)})" if v.ungeprueft else ""
        print(f"  + {v.options_id:22s} {werte}{ungeprueft}")
        if v.options_id not in bekannt:
            print(f"      {v.herkunft}")
    for kennung, grund in ausgelassen:
        print(f"  - {kennung:22s} {grund}")
    anzahl = sum(len(v.kandidaten()) for v in gewaehlte)
    print(f"Kandidaten zusammen: {anzahl} (ohne die anschließende Gruppennachmessung)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
