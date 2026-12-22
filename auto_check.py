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


def tip_path() -> str:
    """Die neueste Lauf-Config, wenn der Aufruf keine nennt."""
    laeufer = sorted(strata_io.RUN_FOLDER.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    laeufer = [p for p in laeufer if not p.name.endswith(".choices.json")]
    if not laeufer:
        raise SystemExit(f"keine Config in {strata_io.RUN_FOLDER} gefunden")
    return str(laeufer[0])


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else tip_path()
    data = strata_io.lies_config(path)
    chosen, left_out = auto_tune.tips(data, extras=auto_tune.zusatz_option(data))
    known = {v.options_id for v in auto_tune.tips(data)[0]}

    print(f"Config: {path}")
    print(f"Familie {auto_tune.familie_der_config(data)} | "
          f"Backend {auto_tune.backend_der_config(data) or '?'} | "
          f"Options-Fassung {optionen_extract.load().get('fassung', '?')}")
    for v in chosen:
        values = ", ".join(" ".join(f"{a.name}={a.value}" for a in variant) for variant in v.candidates())
        unchecked = f"  (Bedingung ungeprüft: {', '.join(v.unchecked)})" if v.unchecked else ""
        print(f"  + {v.options_id:22s} {values}{unchecked}")
        if v.options_id not in known:
            print(f"      {v.origin}")
    for identifier, reason in left_out:
        print(f"  - {identifier:22s} {reason}")
    count = sum(len(v.candidates()) for v in chosen)
    print(f"Kandidaten zusammen: {count} (ohne die anschließende Gruppennachmessung)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
