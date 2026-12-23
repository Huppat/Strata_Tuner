#!/usr/bin/env python3
"""Prüft den kontrollierten Helfer-Neustart ohne Prozess zu stoppen."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import start_helper

ROOT = Path("/tmp/strata-tuner-start-test").resolve()
PIDFILE = ROOT / "strata-tuner.pid"


def process(args: list[str] | None = None, *, pid: int = 4711) -> dict:
    return {
        "pid": pid,
        "args": args or ["python3", "tuner.py", "--port", "8790"],
        "cwd": ROOT,
        "state": "S",
        "start": "123",
    }


def process_matching_uses_this_installation() -> list[str]:
    findings: list[str] = []
    own = process()
    if not start_helper.process_matches(own, ROOT, 8790):
        findings.append("der eigene Tuner-Prozess wurde nicht erkannt")
    if start_helper.process_matches(own, ROOT, 8081):
        findings.append("ein anderer Port wurde akzeptiert")
    foreign = process(["python3", "tuner.py", "--port", "8790"], pid=4712)
    foreign["cwd"] = Path("/tmp/anderer-ordner")
    if start_helper.process_matches(foreign, ROOT, 8790):
        findings.append("ein Tuner aus einem anderen Ordner wurde akzeptiert")
    not_python = process(["vim", "tuner.py", "--port", "8790"])
    if start_helper.process_matches(not_python, ROOT, 8790):
        findings.append("ein fremdes Programm mit tuner.py als Argument wurde akzeptiert")
    config_only = process(["python3", "andere.py", "--config", "tuner.py", "--port", "8790"])
    if start_helper.process_matches(config_only, ROOT, 8790):
        findings.append("eine Config-Datei mit dem Namen tuner.py wurde als Startskript akzeptiert")
    return findings


def stop_existing_stops_only_a_verified_helper() -> list[str]:
    findings: list[str] = []
    info = process()
    with patch.object(start_helper, "identify", return_value=(True, False, 4711)), \
            patch.object(start_helper, "matching_processes", side_effect=[[info], []]) as matching, \
            patch.object(start_helper, "_terminate", return_value=True) as terminate, \
            patch.object(start_helper, "port_free", return_value=True):
        result = start_helper.stop_existing("http://127.0.0.1:8790", PIDFILE, ROOT, 8790, False)
    if result != 0:
        findings.append(f"der kontrollierte Neustart wurde abgelehnt: {result}")
    if terminate.call_count != 1:
        findings.append(f"der eigene Helfer wurde nicht genau einmal beendet: {terminate.call_count}")
    if matching.call_count < 1:
        findings.append("die Prozessprüfung wurde nicht ausgeführt")
    return findings


def stop_existing_leaves_a_foreign_server() -> list[str]:
    findings: list[str] = []
    with patch.object(start_helper, "identify", return_value=(False, None, None)), \
            patch.object(start_helper, "matching_processes", return_value=[]), \
            patch.object(start_helper, "_terminate") as terminate, \
            patch.object(start_helper, "port_free", return_value=False):
        result = start_helper.stop_existing("http://127.0.0.1:8790", PIDFILE, ROOT, 8790, False)
    if result == 0:
        findings.append("ein fremder, belegter Port wurde als frei akzeptiert")
    if terminate.called:
        findings.append("ein fremder Server wurde beendet")
    return findings


def stop_existing_refuses_a_mode_change() -> list[str]:
    findings: list[str] = []
    with patch.object(start_helper, "identify", return_value=(True, True, 4711)), \
            patch.object(start_helper, "matching_processes") as matching, \
            patch.object(start_helper, "_terminate") as terminate:
        result = start_helper.stop_existing("http://127.0.0.1:8790", PIDFILE, ROOT, 8790, False)
    if result == 0:
        findings.append("der LAN-/Lokal-Moduswechsel wurde ohne Abfrage akzeptiert")
    if matching.called or terminate.called:
        findings.append("bei einem Moduswechsel wurde der Prozess untersucht oder beendet")
    return findings


def stop_existing_refuses_a_wrong_mode_process() -> list[str]:
    findings: list[str] = []
    info = process(["python3", "tuner.py", "--port", "8790", "--lan"])
    with patch.object(start_helper, "identify", return_value=(False, None, None)), \
            patch.object(start_helper, "matching_processes", return_value=[info]), \
            patch.object(start_helper, "_terminate") as terminate:
        result = start_helper.stop_existing("http://127.0.0.1:8790", PIDFILE, ROOT, 8790, False)
    if result == 0:
        findings.append("ein Prozess mit falschem Modus wurde akzeptiert")
    if terminate.called:
        findings.append("ein Prozess mit falschem Modus wurde beendet")
    return findings


def stop_existing_allows_a_free_port() -> list[str]:
    findings: list[str] = []
    with patch.object(start_helper, "identify", return_value=(False, None, None)), \
            patch.object(start_helper, "matching_processes", return_value=[]), \
            patch.object(start_helper, "_terminate") as terminate, \
            patch.object(start_helper, "port_free", return_value=True):
        result = start_helper.stop_existing("http://127.0.0.1:8790", PIDFILE, ROOT, 8790, False)
    if result != 0 or terminate.called:
        findings.append(f"ein freier Port wurde nicht unverändert gestartet: {result}")
    return findings


def main() -> int:
    findings = 0
    for name, probe in (
        ("Start erkennt eigenen Prozess", process_matching_uses_this_installation),
        ("Start beendet eigenen Helfer", stop_existing_stops_only_a_verified_helper),
        ("Start lässt fremden Server", stop_existing_leaves_a_foreign_server),
        ("Start verhindert Moduswechsel", stop_existing_refuses_a_mode_change),
        ("Start verhindert falschen Modus", stop_existing_refuses_a_wrong_mode_process),
        ("Start bei freiem Port", stop_existing_allows_a_free_port),
    ):
        try:
            reasons = probe()
        except Exception as exc:  # noqa: BLE001 - ein Prüfstück darf nicht still scheitern
            reasons = [f"{type(exc).__name__}: {exc}"]
        if reasons:
            findings += len(reasons)
            print(f"  {name}: FEHLER")
            for reason in reasons:
                print(f"    {reason}")
        else:
            print(f"  {name}: in Ordnung")
    print(f"Funde: {findings}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
