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

        # 8. Das Startskript (run-*.sh) heilt mit: eine Shellzeile mit control/0.1.62 muß auf
        # den jetzigen Steuerungsordner stehen (27.12.2026: „hat er wieder die Versionen in
        # den Configs nicht angepasst").
        skript = grund / "run-qwen36.sh"
        skript.write_text(
            "#!/bin/sh\ncd \"/home/hubi/.local/share/strata/components/control/0.1.90\"\n"
            "exec \"/home/hubi/.local/share/strata/components/control/0.1.90/python/bin/python3\" "
            "\"/home/hubi/.local/share/strata/components/control/0.1.90/serve/server.py\" --open\n",
            encoding="utf-8")
        skript.chmod(0o755)
        meld = strata_io.heal_skript(skript)
        nach = skript.read_text(encoding="utf-8")
        if "control/0.1.90" in nach or not meld:
            fund(f"startskript: die alte Fassung bleibt oder es fehlt die Meldung: {meld}")
        if "control/0.1.93-control/serve/server.py" not in nach:
            fund(f"startskript: server.py wandert nicht mit: {nach}")
        if oct(skript.stat().st_mode)[-3:] != "755":
            fund("startskript: die Rechte fehlen nach der Heilung")
        # Ein Skript ohne alte Fassung bleibt unangetastet.
        zeit = skript.stat().st_mtime_ns
        if strata_io.heal_skript(skript) or skript.stat().st_mtime_ns != zeit:
            fund("startskript: eine unveränderte Datei wurde neu geschrieben")

        # 9. heal_grenzen: --kv-resident zwischen 1 und 20479 steht unter der Engine-Grenze
        # und muß auf 20480 rücken — in args, user_args und beiden Schnappschüssen.
        daten = {"args": ["--kv-resident", "4096", "--max-context", "131072"],
                 "user_args": ["--kv-resident", "16384"],
                 "args_written": ["--kv-resident", "4096"]}
        meld = strata_io.heal_grenzen(daten)
        if " ".join(daten["args"]) != "--kv-resident 20480 --max-context 131072":
            fund(f"heal_grenzen: args: {daten['args']}")
        if daten["user_args"] != ["--kv-resident", "20480"] or \
                daten["args_written"] != ["--kv-resident", "20480"]:
            fund(f"heal_grenzen: user_args/Schnappschuß: {daten['user_args']} {daten['args_written']}")
        if not meld:
            fund("heal_grenzen: Meldung fehlt")
        # 0 ist erlaubt, ein Wert ab 20480 auch: die Datei bleibt, wie sie ist.
        for erlaubt in (["--kv-resident", "0"], ["--kv-resident", "32768"]):
            daten = {"args": list(erlaubt)}
            if strata_io.heal_grenzen(daten) or daten["args"] != erlaubt:
                fund(f"heal_grenzen: {erlaubt} wurde angerührt")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
