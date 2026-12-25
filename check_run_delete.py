#!/usr/bin/env python3
"""Prüft das Löschen von Läufen auf der Ergebnisseite: das einzelne X an jedem Lauf und der
Knopf für alle, die gerade sichtbar sind.

Der Prüfer setzt die Lauf-Ablage auf einen eigenen Tempordner, damit echte Läufe des Nutzers
unberührt bleiben. Ein Modellserver wird nicht angefasst; es wird nichts gestartet.

Geprüft wird:
- einzelne Kennung löschen, unbekannte Kennung meldet „nicht gelöscht“
- mehrere Kennungen auf einmal: gelöschte zählen, fehlende zählen nicht
- der zuletzt gezeigte Stand fällt mit weg, sonst läde die Seite den Lauf nur neu
- ein laufender Messlauf bleibt stehen (er schreibt seinen Stand immer wieder)
- eine verbotene Kennung wird abgelehnt, bevor ein Pfad entsteht
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import sweep

PROJEKT = Path(__file__).resolve().parent


class FakeRun:
    """Ein Lauf, der gerade läuft: nur Kennung und Stand werden gebraucht."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.status = sweep.Run.STATUS_RUNNING


def write_run(folder: Path, run_id: str, *, status: str = "done") -> Path:
    path = folder / f"lauf-{run_id}.json"
    path.write_text(json.dumps({"lauf_id": run_id, "status": status, "name": run_id,
                                "ergebnisse": []}, ensure_ascii=False), encoding="utf-8")
    return path


def main() -> int:
    if not (PROJEKT / "sweep.py").is_file():
        print("  Kein Projektordner — Prüfauftrag fehlgeschlagen")
        return 1
    folder = Path(tempfile.mkdtemp(prefix="strata-tuner-loeschen-"))
    alte_ablage = sweep.WORK_FOLDER
    saved_runs = dict(sweep.RUNS)
    funde: list[str] = []
    try:
        sweep.WORK_FOLDER = folder
        sweep.RUNS.clear()

        # 1. das einzelne X an einem Lauf
        if not sweep.run_delete("fehlt"):
            pass                                        # unbekannte Kennung: ganz normal „nicht gelöscht“
        else:
            funde.append("eine unbekannte Kennung meldet „gelöscht“")
        write_run(folder, "eins")
        if not sweep.run_delete("eins"):
            funde.append("ein gespeicherter Lauf meldet nicht „gelöscht“")
        if (folder / "lauf-eins.json").exists():
            funde.append("die Datei des Laufes bleibt liegen")

        # 2. mehrere auf einmal, dazu eine fehlende Kennung
        for name in ("zwei", "drei"):
            write_run(folder, name)
        write_run(folder, "zeigt")
        (folder / "letzter-lauf.json").write_text(
            json.dumps({"lauf_id": "zeigt", "status": "done", "ergebnisse": []}),
            encoding="utf-8")
        bericht = sweep.runs_delete(["zwei", "drei", "fehlt", "zeigt"])
        if bericht["geloescht"] != 3:
            funde.append(f"es zählen als gelöscht: {bericht['geloescht']} statt 3")
        for name in ("zwei", "drei", "fehlt"):
            if (folder / f"{name}.json").exists():
                funde.append(f"{name}.json liegt noch in der Ablage")
        if (folder / "letzter-lauf.json").exists():
            funde.append("der zuletzt gezeigte Stand bleibt stehen — die Seite zeigt den Lauf wieder")

        # 3. ein laufender Messlauf darf nicht verschwinden
        write_run(folder, "laeuft", status="running")
        sweep.RUNS["/tmp/andere-config"] = FakeRun("laeuft")
        bericht = sweep.runs_delete(["laeuft"])
        if bericht["geloescht"] != 0 or bericht["laufend_uebersprungen"] != 1:
            funde.append(f"der laufende Messlauf wird gelöscht: {bericht}")
        if not (folder / "lauf-laeuft.json").exists():
            funde.append("die Datei des laufenden Messlaufes ist weg")
        if "laeuft" not in {run.run_id for run in sweep.RUNS.values()}:
            funde.append("der laufende Messlauf ist aus dem Speicher des Helfers gefallen")
        # Ein fertiger Lauf muss auch aus dem Speicher, sonst kommt er beim nächsten Neuladen zurück.
        sweep.RUNS.clear()
        write_run(folder, "fertig")
        sweep.RUNS["/tmp/fertig"] = type("Objekt", (), {"run_id": "fertig", "status": "done"})()
        sweep.runs_delete(["fertig"])
        if sweep.RUNS:
            funde.append("ein fertiger Lauf bleibt im Helfer-Speicher stehen")
        if (folder / "lauf-fertig.json").exists():
            funde.append("ein fertiger Lauf fällt nicht aus der Ablage")

        # 4. eine verbotene Kennung darf keinen Pfad ergeben
        try:
            sweep.runs_delete(["../andere-datei"])
            funde.append("eine verbotene Kennung wird nicht abgelehnt")
        except ValueError:
            pass
    finally:
        sweep.WORK_FOLDER = alte_ablage
        sweep.RUNS.clear()
        sweep.RUNS.update(saved_runs)
        shutil.rmtree(folder, ignore_errors=True)

    if funde:
        for grund in funde:
            print(f"  Fund: {grund}")
        return 1
    print("  Löschen der Läufe: einzeln, mehrere, zuletzt gezeigter Stand und laufender Messlauf")
    return 0


if __name__ == "__main__":
    sys.exit(main())
