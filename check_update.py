#!/usr/bin/env python3
"""Prüft den Update-Thread ohne ein echtes Update oder einen Modellstopp auszuführen."""
from __future__ import annotations

import os
from unittest.mock import patch

os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

import tuner


def update_start_uses_the_function_parameter() -> list[str]:
    """Der Thread muss denselben Schlüssel wie _update_run erhalten."""
    called: dict = {}

    class Thread:
        def __init__(self, *, target, kwargs, daemon):
            called.update(target=target, kwargs=kwargs, daemon=daemon)

        def start(self) -> None:
            called["started"] = True

    tuner.UPDATE["laufend"] = False
    try:
        with patch.object(tuner.threading, "Thread", Thread):
            result = tuner.update_start(model_stop=True, port=8080)
    finally:
        tuner.UPDATE["laufend"] = False

    findings: list[str] = []
    if not result.get("ok"):
        findings.append(f"der Update-Start wurde abgelehnt: {result}")
    if called.get("target") is not tuner._update_run or not called.get("started"):
        findings.append(f"der Update-Thread wurde nicht gestartet: {called}")
    expected = {"model_stop": True, "port": 8080}
    if called.get("kwargs") != expected:
        findings.append(f"falsche Thread-Parameter: {called.get('kwargs')}; erwartet {expected}")
    return findings


def update_run_ends_after_an_unexpected_error() -> list[str]:
    """Auch ein unerwarteter Fehler darf den Status nicht für immer auf laufend lassen."""
    tuner.UPDATE.update({"laufend": True, "status": None, "meldung": "", "protokoll": ""})

    def fail(*args, **kwargs):
        raise RuntimeError("testfehler")

    with patch.object(tuner.strata_io, "config_on_port", return_value="/tmp/test.json"), \
            patch.object(tuner, "_profil_for", return_value="test"), \
            patch.object(tuner.strata_io, "port_make_free", side_effect=fail), \
            patch.object(tuner, "update_check", return_value={}):
        tuner._update_run(model_stop=True, port=8080)

    findings: list[str] = []
    if tuner.UPDATE["laufend"] is not False:
        findings.append("nach einem Fehler bleibt der Update-Status auf laufend")
    if tuner.UPDATE["status"] != -1:
        findings.append(f"der Fehlerstatus fehlt: {tuner.UPDATE['status']}")
    if "testfehler" not in tuner.UPDATE["meldung"]:
        findings.append(f"der Fehlergrund fehlt: {tuner.UPDATE['meldung']!r}")
    return findings


def update_start_resets_a_failed_thread_start() -> list[str]:
    """Auch ein Fehler beim Threadstart darf nicht als dauerhafter Update-Lauf stehen bleiben."""
    class Thread:
        def __init__(self, *, target, kwargs, daemon):
            pass

        def start(self) -> None:
            raise RuntimeError("threadfehler")

    tuner.UPDATE.update({"laufend": False, "status": None, "meldung": "", "protokoll": ""})
    with patch.object(tuner.threading, "Thread", Thread):
        result = tuner.update_start(model_stop=False, port=8080)

    findings: list[str] = []
    if tuner.UPDATE["laufend"] is not False:
        findings.append("nach einem Fehler beim Threadstart bleibt der Status auf laufend")
    if tuner.UPDATE["status"] != -1 or "threadfehler" not in tuner.UPDATE["meldung"]:
        findings.append(f"der Fehlerstatus fehlt: {tuner.UPDATE}")
    if "threadfehler" not in str(result.get("fehler", "")):
        findings.append(f"der Startfehler wird nicht an die Seite gemeldet: {result}")
    return findings


def main() -> int:
    findings = 0
    for name, probe in (
        ("Update-Thread Parameter", update_start_uses_the_function_parameter),
        ("Update-Thread Fehlerstatus", update_run_ends_after_an_unexpected_error),
        ("Update-Threadstart Fehlerstatus", update_start_resets_a_failed_thread_start),
    ):
        try:
            reasons = probe()
        except Exception as exc:  # noqa: BLE001 - a test must report its own failure
            print(f"  {name}: {type(exc).__name__}: {exc}")
            findings += 1
            continue
        if reasons:
            for reason in reasons:
                print(f"  {name}: {reason}")
            findings += 1
        else:
            print(f"  {name}: in Ordnung")
    print(f"Funde: {findings}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
