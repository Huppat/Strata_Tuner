#!/usr/bin/env python3
"""Prüft heal_paths gegen veraltete Paketordner: ein Pfad auf eine ältere Fassung muß auf die
neueste gleiche Bauart wandern, solange die neue Fassung dieselbe Datei hat; fehlt sie dort,
bleibt der lebendige alte Pfad stehen. Das Terminal folgt dem current-Verweis. Baut alles in
einen eigenen Vorgabeordner — das echte Haus wird nicht angefaßt.

Auftakt: python3 check_heal.py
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


def heile(wert: str) -> tuple[str, list[str]]:
    daten = {"_pfad": "probe", "feld": wert}
    geändert = strata_io.heal_paths(daten)
    return daten["feld"], geändert


def erwarte(name: str, wert: str, soll: str) -> None:
    nach, geändert = heile(wert)
    if nach != soll:
        fund(f"{name}: {wert} → {nach}, erwartet {soll}")
    if bool(geändert) != (nach != wert):
        fund(f"{name}: Meldung und Änderung passen nicht zusammen: {geändert}")


def main() -> int:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        komponenten = grund / "components"
        terminal = grund / "share" / "strata" / "terminal"
        strata_io.KOMPONENTEN = komponenten
        strata_io.TERMINAL_ROOT = terminal
        alt = komponenten / "engine" / "0.1.73-linux-x86_64-cuda-cuda13"
        neu = komponenten / "engine" / "0.1.93-linux-x86_64-cuda-cuda13"
        for ordner in (alt, neu):
            ordner.mkdir(parents=True)
            (ordner / "strata").write_text("x", encoding="utf-8")
            (ordner / "strata-vision").write_text("x", encoding="utf-8")
        (alt / "nur-alt.bin").write_text("x", encoding="utf-8")

        uralt = komponenten / "engine" / "0.0.1-linux-x86_64-cuda-cuda13"
        uralt.mkdir(parents=True)

        # 1. Veraltete Engine mit lebendigem Ordner: beide Dateien wandern nach vorn.
        erwarte("engine-alt", str(alt / "strata"), str(neu / "strata"))
        erwarte("vision-alt", str(alt / "strata-vision"), str(neu / "strata-vision"))

        # 2. Die Datei fehlt in der neuen Fassung: der lebendige alte Pfad bleibt.
        erwarte("engine-nur-alt", str(alt / "nur-alt.bin"), str(alt / "nur-alt.bin"))

        # 3. Die neueste Fassung bleibt unberührt.
        erwarte("engine-neu", str(neu / "strata"), str(neu / "strata"))

        # 4. Der tote Ordner geht weiter auf das neueste Paket (alte Regel, unverändert).
        erwarte("engine-tot", str(uralt / "strata"), str(neu / "strata"))

        # 5. control folgt der active.json, auch wenn der alte Ordner noch lebt.
        control = komponenten / "control"
        (control / "0.1.90-control").mkdir(parents=True)
        (control / "0.1.93-control").mkdir(parents=True)
        (control / "0.1.93-control" / "serve").mkdir()
        (control / "0.1.93-control" / "serve" / "server.py").write_text("x", encoding="utf-8")
        (control / "active.json").write_text(json.dumps({"folder": "0.1.93-control"}),
                                             encoding="utf-8")
        erwarte("control-alt", str(control / "0.1.90-control" / "serve" / "server.py"),
                str(control / "0.1.93-control" / "serve" / "server.py"))

        # 6. Das Terminal folgt dem current-Verweis — mit Dateiprüfung wie bei den Paketen.
        (terminal / "0.1.75.2" / "data").mkdir(parents=True)
        (terminal / "0.1.75.2" / "data" / "expert-profile.bin").write_text("x", encoding="utf-8")
        (terminal / "0.1.99.0").mkdir()
        (terminal / "current").symlink_to(terminal / "0.1.99.0")
        erwarte("terminal-alt-ohne-datei", str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"),
                str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"))
        (terminal / "0.1.99.0" / "data").mkdir()
        (terminal / "0.1.99.0" / "data" / "expert-profile.bin").write_text("x", encoding="utf-8")
        erwarte("terminal-alt", str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"),
                str(terminal / "0.1.99.0" / "data" / "expert-profile.bin"))
        (terminal / "current").unlink()
        (terminal / "current").symlink_to(terminal / "0.1.75.2")
        erwarte("terminal-aktuell", str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"),
                str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"))

        # 7. Ein Modellpfad, der nirgends ein Paket ist, bleibt wo er steht.
        erwarte("modellpfad", str(grund / "models" / "x.gguf"), str(grund / "models" / "x.gguf"))

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
