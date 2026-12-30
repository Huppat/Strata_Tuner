#!/usr/bin/env python3
"""Prueft die q36-Chunk-Grenze: Strata-Q36 (src/qwen35/q36_engine.cu:3795) verwirft einen
--chunk ueber 4096 und bricht mit "bad --chunk / --max-context" ab. heal_chunk_kontext setzt
einen zu grossen Chunk auf 4096, die start_check meldet ihn. Die Grenze gilt nur im q36-Zweig
(arch qwen35moe); eine andere Engine bleibt unangetastet.

Es wird nichts gestartet und nichts echt gelesen: die Config liegt als dict im Programm.

Aufruf: python3 check_q36_grenze.py
"""
from __future__ import annotations

import os

os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def q36_config() -> dict:
    return {
        "arch": "qwen35moe",
        "exe": "component:strata-engine",
        "model_name": "ornith-1.5-35b-a3b-q6_k",
        "args": ["--native", "/x/Ornith.gguf", "--prefill", "auto", "--mtp", "2",
                 "--chunk", "8192", "--max-context", "40960"],
        "user_args": ["--chunk", "8192", "--max-context", "40960"],
        "port": 8123,
    }


def main() -> int:
    # 1. q36-Erkennung: arch qwen35moe ist der q36-Pfad, eine andere Architektur nicht.
    if not strata_io.q36_pfad(q36_config()):
        fund("q36_pfad erkennt arch qwen35moe nicht")
    if strata_io.q36_pfad({"arch": "qwen4exp_q4_lite"}):
        fund("q36_pfad haelt eine andere Architektur fuer q36")

    # 2. Heilung: ein q36-Chunk ueber 4096 wird auf 4096 gesetzt, in allen Arg-Listen.
    cfg = q36_config()
    meld = strata_io.heal_chunk_kontext(cfg)
    if not meld:
        fund("heal_chunk_kontext meldet die q36-Grenze nicht")
    if "--chunk" not in str(cfg["args"]) or "8192" in str(cfg["args"]) or "8192" in str(cfg["user_args"]):
        fund(f"der q36-Chunk wurde nicht auf 4096 gesetzt: {cfg['args']} / {cfg['user_args']}")
    if '"4096"' in str(cfg["args"]) and cfg["args"][cfg["args"].index("--chunk") + 1] != "4096":
        fund("der Chunk-Wert in args ist nicht 4096")

    # 3. Rand: ein Dicht-Modell (kein qwen35moe) mit chunk 8192 bleibt unangetastet.
    dicht = q36_config()
    dicht["arch"] = "qwen4exp_q4_lite"
    if strata_io.heal_chunk_kontext(dicht):
        fund(f"heilung ruehrt eine Nicht-q36-Config an: {dicht['args']}")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
