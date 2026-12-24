#!/usr/bin/env python3
"""Prüft den Update-Thread ohne ein echtes Update oder einen Modellstopp auszuführen."""
from __future__ import annotations

import os
from types import SimpleNamespace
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


def run_update_with_server(current: str, occupied: bool, *, ok: bool = True, returncode: int = 0,
                           worker_hits: list[int | None] | None = None,
                           config_hits: list[str] | None = None,
                           watch_seconds: int = 0, watch_poll: float = 0.0):
    """Führt nur den Update-Ablauf mit aufgezeichneten Prozessaufrufen aus.
    worker_hits: wenn gesetzt, gibt worker_on_port diese Werte der Reihe nach zurück —
    damit lässt sich der Anlaufkampf nach dem Update nachstellen (erst frei, dann Stratas eigener Server)."""
    tuner.UPDATE.update({"laufend": True, "status": None, "meldung": "", "protokoll": ""})
    result = SimpleNamespace(returncode=returncode, stdout="{}", stderr="")
    worker = (patch.object(tuner.strata_io, "worker_on_port", side_effect=worker_hits)
              if worker_hits is not None else
              patch.object(tuner.strata_io, "worker_on_port", return_value=4711 if occupied else None))
    configs = patch.object(tuner.strata_io, "config_on_port",
                           side_effect=config_hits or ["/tmp/test.json", current])
    with configs, worker as worker_mock, \
            patch.object(tuner.strata_io, "port_make_free", return_value=(True, "")), \
            patch.object(tuner, "_profil_for", return_value="test"), \
            patch.object(tuner.strata_io, "new_start", return_value={"ok": True}) as new_start, \
            patch.object(tuner.strata_io, "update_fix_configs", return_value=[]), \
            patch.object(tuner.subprocess, "run", return_value=result), \
            patch.object(tuner.strata_io, "update_success",
                         return_value={"ok": ok, "code": returncode or None, "meldung": "testfehler" if not ok else ""}), \
            patch.object(tuner, "update_check", return_value={}), \
            patch.object(tuner, "UPDATE_WATCH_SECONDS", watch_seconds), \
            patch.object(tuner, "UPDATE_WATCH_POLL_SECONDS", watch_poll):
        tuner._update_run(model_stop=True, port=8080)
    return new_start, tuner.UPDATE["protokoll"], worker_mock


def update_run_leaves_an_identical_server_alone() -> list[str]:
    """Strata darf den Server nach dem Update bereits gestartet haben; dann kein zweiter Stopp."""
    new_start, protocol, _ = run_update_with_server("/tmp/test.json", occupied=True)
    findings: list[str] = []
    if new_start.called:
        findings.append("der Tuner hat den bereits laufenden Server noch einmal neu gestartet")
    if protocol:
        findings.append(f"nach dem erfolgreichen Update stehen alte Meldungen im Protokoll: {protocol!r}")
    return findings


def update_run_leaves_a_foreign_server_alone() -> list[str]:
    """Eine andere Config auf dem Port wird nicht beendet oder stillschweigend übernommen."""
    new_start, protocol, _ = run_update_with_server("/tmp/other.json", occupied=True)
    findings: list[str] = []
    if new_start.called:
        findings.append("der Tuner hat den fremden Server beendet")
    if "left untouched" not in protocol:
        findings.append(f"der Hinweis auf den unangetasteten Server fehlt: {protocol!r}")
    return findings


def update_run_still_starts_a_free_port() -> list[str]:
    """Ohne Worker auf dem Port bleibt der normale Neustart der ursprünglichen Config erhalten."""
    new_start, protocol, _ = run_update_with_server("", occupied=False)
    findings: list[str] = []
    if protocol:
        findings.append(f"nach dem Neustart bleibt altes Update-Protokoll stehen: {protocol!r}")
    if not new_start.called:
        findings.append("der freie Port wurde nicht mit der ursprünglichen Config neu gestartet")
    elif new_start.call_args.kwargs.get("config") != "/tmp/test.json":
        findings.append(f"falsche Config für den Neustart: {new_start.call_args}")
    return findings


def update_run_keeps_failure_messages() -> list[str]:
    """Ein fehlgeschlagenes Update verliert seinen Grund nicht durch die Bereinigung."""
    new_start, protocol, _ = run_update_with_server("/tmp/test.json", occupied=True,
                                                 ok=False, returncode=7)
    findings: list[str] = []
    if new_start.called:
        findings.append("der bereits laufende Server wurde nach einem Fehlschlag neu gestartet")
    if "testfehler" not in protocol:
        findings.append(f"die Update-Fehlermeldung fehlt: {protocol!r}")
    if tuner.UPDATE["status"] != 7:
        findings.append(f"falscher Update-Status: {tuner.UPDATE['status']}")
    return findings


def update_run_waits_for_stratas_own_restart() -> list[str]:
    """Der Anlaufkampf: die erste Portprüfung ist noch frei, aber Strata startet gleich selbst.
    Der Tuner darf nicht quer darüber starten, sondern muss den gerade hochkommenden Server erkennen."""
    # config_on_port: einmal vor dem Update (/tmp/test.json), einmal direkt danach (noch leer),
    # einmal in der Warte-Schleife, als der eigene Server endlich zu sehen ist.
    new_start, protocol, worker = run_update_with_server(
        "", occupied=False,
        worker_hits=[None, 4711],
        config_hits=["/tmp/test.json", "", "/tmp/test.json"],
        watch_seconds=5, watch_poll=0.0)
    findings: list[str] = []
    if new_start.called:
        findings.append("der Tuner startete quer, obwohl Strata gerade selbst neu startete")
    if worker.call_count < 2:
        findings.append(f"der Tuner hat nicht nach Stratas eigenem Neustart geschaut ({worker.call_count} Prüfe)")
    if tuner.UPDATE["status"] != 0:
        findings.append(f"Update-Status nach erkanntem eigenem Neustart falsch: {tuner.UPDATE['status']}")
    return findings


def main() -> int:
    findings = 0
    for name, probe in (
        ("Update-Thread Parameter", update_start_uses_the_function_parameter),
        ("Update-Thread Fehlerstatus", update_run_ends_after_an_unexpected_error),
        ("Update-Threadstart Fehlerstatus", update_start_resets_a_failed_thread_start),
        ("Update ohne doppelten Neustart", update_run_leaves_an_identical_server_alone),
        ("Update lässt fremden Server", update_run_leaves_a_foreign_server_alone),
        ("Update startet freien Port", update_run_still_starts_a_free_port),
        ("Update wartet auf eigenen Neustart", update_run_waits_for_stratas_own_restart),
        ("Update Fehler bleiben sichtbar", update_run_keeps_failure_messages),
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
