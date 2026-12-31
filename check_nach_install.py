#!/usr/bin/env python3
"""Prueft die Nachkontrolle nach der Installation und den hohen KV-Cache der Qwen-Modelle
(29.12.2026, Benutzer: Modell installieren, Config pruefen, Mindestwerte sonst setzen;
und: den KV-Cache fuer alle Qwen-Modelle hochsetzen).

1. heal_grenzen setzt ein abgelehntes --kv-resident 4096 auf das bewaehrte 32768.
2. Jede Vorlagen-JSON data/optionen-*.json fuehrt kv_resident_64k fuer alle Qwen-Familien.
3. nach_install_pruefung heilt eine Config mit abgelehntem Wert in Lauf- und
   Installationsdatei zurueck und meldet jede Zeile dem Protokoll.

Baut alles in einem eigenen Vorgabeordner — das echte Haus wird nicht angefasst.

Auftakt: python3 check_nach_install.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io
import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    # 1. die Heilung der Engine-Grenze setzt hoch, nicht auf den kleinsten Erlaubten
    daten = {"args": ["--kv-resident", "4096"]}
    meldungen = strata_io.heal_grenzen(daten)
    if daten["args"][1] != "32768":
        fund(f"kv-resident wird nicht auf 32768 gesetzt: {daten['args']}")
    if not meldungen:
        fund("die Heilung meldet ihre Zeile nicht")

    # 2. die Vorlagen gelten fuer alle Qwen-Familien
    qwen = {"coder", "flash-next", "gyro", "nvfp4", "qwen", "qwen36", "qwen4-35b-a3b",
            "swift", "unsloth"}
    for pfad in sorted(Path("data").glob("optionen-*.json")):
        d = json.loads(pfad.read_text(encoding="utf-8"))
        for opt in d.get("optionen") or []:
            if opt.get("id") == "kv_resident_64k" and not qwen <= set(opt.get("familien") or []):
                fund(f"{pfad.name}: kv_resident_64k fehlt fuer {sorted(qwen - set(opt.get('familien') or []))}")

    # 3. die Nachkontrolle: Config mit abgelehntem Wert wird gesetzt und gemeldet
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        run, inst = grund / "launch", grund / "install"
        run.mkdir()
        inst.mkdir()
        cfg = run / "testlauf-256k.json"
        cfg.write_text(json.dumps({"model_name": "q4-test-gsq-rco-iq3_s",
                                   "args": ["--kv-resident", "4096"], "port": 8123}),
                       encoding="utf-8")
        alt = (strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER, strata_io.BACKEN_FOLDER)
        strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = run, inst
        strata_io.BACKEN_FOLDER = grund / "backup"
        zeilen: list[str] = []
        try:
            tuner.nach_install_pruefung("q4-test", "GSQ-RCO-IQ3_S", zeilen.append)
        finally:
            strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER, strata_io.BACKEN_FOLDER = alt
        daten = json.loads(cfg.read_text(encoding="utf-8"))
        if "32768" not in [str(t) for t in daten.get("args") or []]:
            fund(f"die Config wurde nicht gesetzt: {daten.get('args')}")
        if not any("32768" in z for z in zeilen):
            fund(f"das Protokoll nennt die Heilung nicht: {zeilen}")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
