#!/usr/bin/env python3
"""Prüft die Familientrennung der Konfigurationsliste: Qwen3.6, Qwen3.8 und Qwen4 müssen
eigene Gruppen sein und jeder Eintrag eine Familie tragen. Liest nur.

Auftakt: python3 check_config_gruppen.py
"""
from __future__ import annotations

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    # 1. Die drei Qwen-Zweige müssen verschiedene Namen tragen.
    namen = {
        "qwen3.8-flash-next-iq3_s": "Qwen3.8 Flash Next",
        "qwen3.8-flash-next-unsloth-ud-iq4_xs-v31": "Qwen3.8 Flash Next",
        "qwen3.6-35b-a3b-ud-q6_k_xl": "Qwen3.6 35B A3B",
        "qwen4-35b-a3b-ultra": "Qwen4 35B A3B",
        "qwen4-35b-a3b-ud-q8_k_xl": "Qwen4 35B A3B",
        "nemochonk-ultra": "Mistral 5 NemoChonk",
        "inkling-2-mini-sq-10": "Inkling 2 Mini",
    }
    for modell, soll in namen.items():
        if strata_io._familien_name(modell) != soll:
            fund(f"{modell}: Familie ist „{strata_io._familien_name(modell)}“, soll „{soll}“")
    if len({strata_io._familien_name(m) for m in namen}) < 4:
        fund("die Qwen-Zweige sind nicht getrennt")

    # 2. Jede Config dieser Installation trägt eine Familie.
    gruppen: dict[str, list[str]] = {}
    for eintrag in strata_io.configs():
        familie = eintrag.get("familie") or ""
        if not familie:
            fund(f"{eintrag['anzeige']}: ohne Familie ({eintrag['modell']})")
        gruppen.setdefault(familie, []).append(str(eintrag.get("modell") or ""))
    qwen = {g for g in gruppen if g.startswith("Qwen")}
    if len(qwen & {"Qwen3.8 Flash Next", "Qwen4 35B A3B", "Qwen3.6 35B A3B"}) < 2:
        fund(f"auf diesem Rechner fehlen die Qwen-Gruppen: {sorted(qwen)}")

    print("Gruppen:", ", ".join(sorted(gruppen)))
    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
