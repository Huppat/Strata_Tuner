#!/usr/bin/env python3
"""Prueft den Start-Check des Bildlese-Programms (vision.exe) in einer Config.

Der Fehler vom 2.1.2026: eine Config mit `vision.exe = component:strata-engine/strata-vision`
wurde beim Start-Check als "weg" gemeldet, obwohl Modell und mmproj da waren und das
Bildlese-Programm laengst installiert ist. Der Check hatte den rohen `component:`-String mit
`Path(...).exists()` geprueft, statt die Engine-Referenz aufzuloesen. Ein `component:`-Ziel darf
nie als Pfadfehler durchgehen; ein echter, fehlender Pfad (mmproj) dagegen sehr wohl.

Es wird nichts gestartet und nichts in die echte Installation geschrieben: die Config liegt im
Tempordner, die mmproj-Pfade zeigen teils auf echte, teils auf fehlende Dateien.

Aufruf: python3 check_vision_component.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def _vision_befunde(pruefung: list) -> list:
    return [pt for pt in pruefung if pt.get("punkt") == "vision"]


def main() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        ordner = Path(temporary)
        echt = ordner / "mmproj-da.gguf"
        echt.write_bytes(b"x" * 1024)

        # 1. Ein component:-Ziel, das zu einer installierten Engine aufloest: das Bildlese-Programm
        #    darf nicht als "weg" gelten (der Regression-Fall von 2.1.2026).
        config = {
            "exe": "component:strata-engine",
            "args": ["--native", str(echt), "--max-context", "4096", "--chunk", "4096"],
            "cwd": str(ordner),
            "tokenizer": str(ordner),
            "model_name": "vision-component-test",
            "arch": "qwen35moe",
            "port": 8199,
            "vision": {"exe": "component:strata-engine/strata-vision",
                       "mmproj": str(echt), "model": str(echt)},
        }
        pfad = ordner / "vision-component.json"
        pfad.write_text(json.dumps(config), encoding="utf-8")
        report = strata_io.start_check(str(pfad))
        exe_punkt = next((pt for pt in _vision_befunde(report["prüfung"])
                          if str(pt.get("wert", "")).startswith("component:")), None)
        if exe_punkt is None:
            fund("das component:-Bildlese-Programm wird gar nicht geprueft")
        elif exe_punkt.get("befund") == "fehler":
            fund(f"das component:-Bildlese-Programm gilt als Pfadfehler: {exe_punkt.get('text')}")

        # 2. Ein echter, fehlender mmproj-Pfad muss weiter als Pfadfehler gemeldet werden.
        config["vision"]["mmproj"] = str(ordner / "fehlt-hier-ganz.gguf")
        pfad.write_text(json.dumps(config), encoding="utf-8")
        report = strata_io.start_check(str(pfad))
        mmproj_punkt = next((pt for pt in _vision_befunde(report["prüfung"])
                             if str(pt.get("wert", "")).endswith("fehlt-hier-ganz.gguf")), None)
        if mmproj_punkt is None:
            fund("der fehlende mmproj-Pfad wird nicht geprueft")
        elif mmproj_punkt.get("befund") != "fehler":
            fund(f"der fehlende mmproj-Pfad gilt nicht als Fehler: {mmproj_punkt.get('befund')}")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
