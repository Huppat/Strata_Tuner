#!/usr/bin/env python3
"""Prüft den erzwungenen Neustart — ohne ein Modell zu starten.

Vier Tests, alle am 20.12.2026 falsch:

  1. `strata_io.new_start(..., force=True)` macht den Port frei, bevor es startet. Ohne das
    läuft `strata launch --restart` ins Leere: „Port 8080 is already in use by another program."
    Worker und Engine werden sofort beendet; erst danach wartet die Portprüfung.
  2. Das Anwenden mit Neustart startet mit dem Port der Config und lässt sich nicht abwählen:
    sonst steht in der Datei, was erst ab dem nächsten Start gilt, und nichts startet neu.

Es wird kein Modell gestartet: die Befehle werden nur aufgezeichnet, der PortHelfer nur gestellt.

Aufruf:  python3 check_restart.py [mit_ordner]    (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import language

# Kein Prüfstück darf ein laufendes Modell anhalten: es fährt es nicht wieder hoch. `strata_io`
# prüft diese Variable bei jedem Anhalten (`pruefung_sichert`).
os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

WURZEL = Path(__file__).parent


def _Import_prepare(with_folder: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


# --------------------------------------------------------------------------- 1. Port frei, dann starten


def restart_makes_the_port_free() -> list[str]:
    import strata_io

    order: list[str] = []
    commands: list[list[str]] = []

    class No_helper:
        """Der Port ist belegt, der Strata-Arbeiter darauf lässt sich anhalten."""

    def port_busy(port: int) -> bool:
        return False

    def owner(port: int) -> int | None:
        return 4711

    def stop(port: int, reporter=None) -> bool:
        order.append("anhalten")
        return True

    def record(cmd, timeout: int = 900):
        order.append("starten")
        commands.append(list(cmd))
        return {"ok": True, "befehl": " ".join(cmd), "ausgabe": ""}

    def keep(profil: str | None = None) -> dict:
        order.append("über das Terminal angehalten")
        commands.append(["launch", "--stop", "--preset", str(profil or "")])
        return {"ok": True, "befehl": "angehalten", "ausgabe": ""}

    port_becomes_free_origin = strata_io.port_becomes_free
    keep_origin = strata_io.stop
    strata_io.port_becomes_free = lambda port, timeout=30.0: True       # nach dem sofortigen Stopp wird der Port geprüft
    strata_io.stop = keep
    port_free_origin, owner_origin = strata_io.port_free, strata_io.worker_on_port
    stop_origin, run_origin = strata_io.worker_stop, strata_io._run
    strata_io.port_free, strata_io.worker_on_port = port_busy, owner
    strata_io.worker_stop, strata_io._run = stop, record
    try:
        result = strata_io.new_start("mein-profil", port=8080, force=True)
    finally:
        (strata_io.port_free, strata_io.worker_on_port) = port_free_origin, owner_origin
        (strata_io.worker_stop, strata_io._run) = stop_origin, run_origin
        strata_io.port_becomes_free = port_becomes_free_origin
        strata_io.stop = keep_origin

    findings: list[str] = []
    # Worker und Engine werden zuerst direkt beendet; danach wird der Port geprüft. Frei muss der
    # Port vor dem letzten Start sein — deshalb zählt hier beides.
    last_start = max(i for i, e in enumerate(order) if e == "starten")
    if "anhalten" not in order[:last_start] and not any("--stop" in c for c in commands):
        findings.append(f"der Port wurde nicht vor dem Start frei gemacht: {order}")
    if not any("--restart" in c for c in commands):
        findings.append(f"der Startbefehl fehlt oder startet nicht neu: {commands}")
    if not result.get("ok"):
        findings.append(f"der aufgezeichnete Neustart meldet einen Fehler: {result}")
    return findings


# --------------------------------------------------------------------------- 2. Anwenden startet mit


def apply_starts_with_the_config() -> list[str]:
    import shutil
    import tempfile

    import strata_io
    import tuner

    ECHte_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"
    geschaht: dict = {}
    new_start_origin = strata_io.new_start

    def record(profil=None, config=None, port=None, *, force=False, reporter=None):
        geschaht.update({"profil": profil, "port": port, "zwingen": force})
        return {"ok": True, "befehl": "aufgezeichnet", "ausgabe": ""}

    strata_io.new_start = record
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "probe.json"
            shutil.copy2(ECHte_CONFIG, path)
            result = tuner.apply(str(path), [{"name": "--kv-grow", "klasse": "engine", "wert": True}],
                                      new_start=True)
    finally:
        strata_io.new_start = new_start_origin

    findings: list[str] = []
    if not geschaht:
        return ["das Anwenden mit Neustart startet nichts"]
    if geschaht.get("zwingen") is not True:
        findings.append(f"der Neustart erzwingt den Port nicht: {geschaht}")
    # Eine Abschrift außerhalb des Startordners hat kein Startprofil; innerhalb muss es gesetzt sein.
    if geschaht.get("profil") is not None and not geschaht.get("profil"):
        findings.append(f"das Startprofil fehlt: {geschaht}")
    if str(geschaht.get("port") or "") != "8080":
        findings.append(f"der Port der Config wird nicht genannt: {geschaht.get('port')!r}")
    if not (result.get("neustart") or {}).get("ok"):
        findings.append(f"der Neustart wird nicht gemeldet: {result.get('neustart')}")
    return findings


def restart_takes_the_config_file() -> list[str]:
    """Ist die Config-Datei bekannt, muss der Neustart sie starten — nicht das Preset: das Preset
    kennt die abgestimmten Flags nicht und würde die Datei neu schreiben (20.12.2026, 23:40 Uhr)."""
    import strata_io

    called: dict = {}

    class Worker:
        def __init__(self, config, port):
            called["config"], called["port"] = config, port

        def start(self, timeout=900.0, reporter=None):
            return True, ""

    worker_origin, run_origin = strata_io.Worker, strata_io._run
    release_origin = strata_io.port_make_free
    strata_io.Worker = Worker
    strata_io.port_make_free = lambda port, reporter=None, profil=None: (False, "")
    strata_io._run = lambda cmd, timeout=900: (called.__setitem__("befehl", cmd),
                                                     {"ok": True, "befehl": "", "ausgabe": ""})[1]
    try:
        result = strata_io.new_start("mein-profil", config="/tmp/example.json", port=8080, force=True)
    finally:
        strata_io.Worker, strata_io._run = worker_origin, run_origin
        strata_io.port_make_free = release_origin

    findings: list[str] = []
    if called.get("config") != "/tmp/example.json":
        findings.append(f"die Config-Datei wird nicht gestartet: {called.get('config')!r}")
    if "befehl" in called:
        findings.append(f"der Start läuft über das Preset: {' '.join(called['befehl'])}")
    if not result.get("ok"):
        findings.append(f"der Neustart meldet einen Fehler: {result}")
    return findings


def restart_off_the_head_line() -> list[str]:
    """Der Knopf oben auf der Seite startet die Engine mit der geöffneten Config-Datei — nicht mit
    dem Preset: das Preset kennt die abgestimmten Flags nicht und schreibt die Datei neu."""
    import strata_io
    import tuner

    ECHte_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"
    called: dict = {}
    new_start_origin = strata_io.new_start

    def record(profil=None, config=None, port=None, *, force=False, reporter=None):
        called.update({"profil": profil, "config": config, "port": port, "zwingen": force})
        return {"ok": True, "befehl": "aufgezeichnet", "ausgabe": ""}

    handler = tuner.Treatment.__new__(tuner.Treatment)
    strata_io.new_start = record
    try:
        result = handler._engine({"aktion": "neu_starten", "pfad": str(ECHte_CONFIG)})
    finally:
        strata_io.new_start = new_start_origin

    findings: list[str] = []
    if not called:
        return [f"der Knopf oben startet nichts: {result}"]
    if Path(str(called.get("config") or "")).name != ECHte_CONFIG.name:
        findings.append(f"die geöffnete Config wird nicht gestartet: {called.get('config')!r}")
    if called.get("zwingen") is not True:
        findings.append(f"der Neustart erzwingt den Port nicht: {called}")
    if str(called.get("port") or "") != "8080":
        findings.append(f"der Port der Config wird nicht genannt: {called.get('port')!r}")
    if not result.get("ok"):
        findings.append(f"der Neustart meldet einen Fehler: {result}")
    return findings


def worker_on_port_recognizes_the_terminal() -> list[str]:
    """Der Tuner muss den Server auf seinem Port wiedererkennen, egal wer ihn gestartet hat. Am
    21.12.2026, 00:36 Uhr: das Modell lief vom Terminal (`strata launch`), der Tuner fand es nicht —
    sein Neustart brach mit „Port 8080 dient ein Server, der kein Strata-Arbeiter ist" ab, die
    Config war geschrieben, das Modell blieb unverändert an."""
    import strata_io

    findings: list[str] = []
    # Der Hausordner wird nicht wörtlich geschrieben: der Prüflauf gilt auf jeder Installation.
    haus = str(strata_io.HOME)
    worker_form = (f"/usr/bin/python3 {haus}/.local/share/strata/install/serve/server.py "
                   f"--engine strata --config {haus}/.local/state/strata/launch/a.json "
                   "--host 0.0.0.0 --port 8080")
    control_form = (f"{haus}/.local/share/strata/components/control/0.1.87/python/bin/python3.12 "
                    "-m serve.server --engine strata --config "
                    f"{haus}/.local/state/strata/launch/iq3_s-256k-dflash2.json "
                    "--host 0.0.0.0 --port 8080 --ready-file /tmp/x.ready.json "
                    "--shutdown-timeout 30.0 --owner-fd 18")
    for name, command_line in ((" Arbeiterform", worker_form), ("Controlform des Terminals", control_form)):
        if not strata_io.server_command_recognized(command_line, 8080):
            findings.append(f"der Server in der{name} wird nicht erkannt")
    for reason, command_line in (
        ("anderer Port", worker_form.replace("--port 8080", "--port 8081")),
        ("fremder Server", "firefox --port 8080"),
        ("Engine ohne Server", "strata-dsv41 --port 8080"),
    ):
        if strata_io.server_command_recognized(command_line, 8080):
            findings.append(f"die Probe „{reason}“ wird als Strata-Server angesprochen")
    return findings


def port_release_stops_before_waiting() -> list[str]:
    """Zuerst sofort Worker/Engine beenden, dann erst auf den freien Port warten."""
    import strata_io

    order: list[str] = []
    counter: dict[str, int] = {}

    def port_busy(port: int) -> bool:
        counter["aufrufe"] = counter.get("aufrufe", 0) + 1
        return counter["aufrufe"] != 1

    def owner(port: int) -> int | None:
        return 526330

    def stop(port: int, reporter=None) -> bool:
        order.append("Worker und Engine sofort beendet")
        return True

    def keep(profil: str | None = None) -> dict:
        order.append("Terminal-Stopp verwendet")
        return {"ok": True, "befehl": "angehalten", "ausgabe": ""}

    def free(port: int, timeout: float = 30.0) -> bool:
        order.append(f"Port geprüft (Frist {timeout})")
        return True

    origins = (strata_io.port_free, strata_io.worker_on_port, strata_io.worker_stop,
               strata_io.stop, strata_io.port_becomes_free)
    strata_io.port_free, strata_io.worker_on_port = port_busy, owner
    strata_io.worker_stop, strata_io.stop = stop, keep
    strata_io.port_becomes_free = free
    try:
        stopped, reason = strata_io.port_make_free(8080, profil="iq3_s-256k-dflash2")
    finally:
        (strata_io.port_free, strata_io.worker_on_port, strata_io.worker_stop,
         strata_io.stop, strata_io.port_becomes_free) = origins
    findings: list[str] = []
    if order != ["Worker und Engine sofort beendet", "Port geprüft (Frist 30.0)"]:
        findings.append(f"Stopp und Portprüfung stehen in der falschen Reihenfolge: {order}")
    if not stopped:
        findings.append(f"die Portfreigabe meldet einen Fehler: {reason!r}")
    return findings


def worker_stop_kills_only_its_own_engine_immediately() -> list[str]:
    """SIGKILL beendet Worker und eigene Engine ohne Drain-Zeit; fremde Engines bleiben stehen."""
    import signal
    from unittest.mock import patch

    import strata_io

    events: list[tuple[int, int]] = []
    sessions = {4711: 4711, 4712: 4711, 9999: 9999}

    def kill(pid: int, sig: int) -> None:
        events.append((pid, sig))

    with patch.object(strata_io, "check_safe", return_value=False), \
            patch.object(strata_io, "worker_on_port", return_value=4711), \
            patch.object(strata_io, "engine_process", return_value=[4712, 9999]), \
            patch.object(strata_io.os, "getsid", side_effect=sessions.__getitem__, create=True), \
            patch.object(strata_io.os, "kill", side_effect=kill):
        stopped = strata_io.worker_stop(8080)

    findings: list[str] = []
    if not stopped:
        findings.append("der sofortige Stopp meldet einen Fehler")
    expected = [(4711, signal.SIGKILL), (4712, signal.SIGKILL)]
    if events != expected:
        findings.append(f"falsche Prozesse oder Signal: {events}; erwartet {expected}")
    return findings


def apply_reports_a_missing_restart() -> list[str]:
    """Ein Neustart, der fehlschlägt, darf das Ergebnis nicht verschwinden lassen: die Config ist
    geschrieben, und der Bildschirm muss beides sehen (21.12.2026, 00:36 Uhr)."""
    import shutil
    import tempfile

    import strata_io
    import tuner

    ECHte_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"
    reason = "auf Port 8080 dient ein Server, der kein Strata-Arbeiter ist"

    def fehlschlagen(*args, **kwargs):
        raise strata_io.PortBusyError(reason)

    new_start_origin = strata_io.new_start
    strata_io.new_start = fehlschlagen
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "probe.json"
            shutil.copy2(ECHte_CONFIG, path)
            result = tuner.apply(str(path), [{"name": "--max-context", "klasse": "engine",
                                                   "wert": "256000"}], new_start=True)
    finally:
        strata_io.new_start = new_start_origin

    findings: list[str] = []
    # Das Protokoll trägt den Erfolg als Text der eingestellten Sprache, nicht als eigenes Wort.
    # Verglichen wird deshalb über denselben Sprachschlüssel, den der Helfer schreibt.
    if not any(e.get("erg") == language.t("apply.set") for e in result.get("protokoll") or []):
        findings.append(f"das Schreiben der Config geht verloren: {result.get('protokoll')}")
    restart = result.get("neustart") or {}
    if restart.get("ok"):
        findings.append(f"der fehlgeschlagene Neustart meldet Erfolg: {restart}")
    if reason not in str(restart.get("fehler") or ""):
        findings.append(f"der Grund des Neustarts fehlt: {restart}")
    return findings


def worker_searches_without_option_case() -> list[str]:
    """Der Suchbefehl darf sein Muster nicht als Option verderben: `pgrep -f "--port 8080"` meldet
    einen Benutzungsfehler und damit „kein Prozess" — der Tuner hielt das laufende Modell des
    Terminals für einen fremden Server und ließ den Neustart bleiben (21.12.2026, 00:36 Uhr)."""
    import strata_io

    argv = strata_io.pgrep_server_argv(8080)
    pattern = [i for i, a in enumerate(argv) if a.startswith("--port")]
    if not pattern:
        return ["der Suchbefehl nennt den Port nicht als Muster: " + " ".join(argv)]
    if "--" not in argv[:pattern[0]]:
        return ["pgrep liest sein Muster als Option, weil das Abzeichen -- fehlt: " + " ".join(argv)]
    return []


def stop_all_ends_every_instance() -> list[str]:
    """Der Knopf „Stop engine“ muss jede Strata-Instanz beenden, auch die des eigenen Helfers.

    Der Nutzer fand am 23.12.2026 den Fall: ein Modell, das über die Tuner-Oberfläche startete, wird
    von `strata launch --stop` nicht erkannt („Nothing from `strata launch` is running“). Der Tuner
    muss deshalb direkt aufhören — der Standard-Port allein, die Ports aus `own_runs()` und die
    Ports der Seite werden gehalten, jeder fremde Prozess bleibt stehen.

    Die echten Stopp-Schritte gehören `worker_stop`: der Prüfer stellt sie dar und prüft die
    Auswahl. Die Prüfsicherung von `strata_io` (Variable `STRATA_TUNER_PRUEFUNG`) darf dabei nicht
    greifen — sie soll das echte Anhalten in einem Prüfstück verhindern, nicht die Auswahl selbst."""
    import strata_io

    befehle: list[str] = []

    def owner(port: int) -> int | None:
        return {8080: 111, 8081: 222}.get(port)

    def worker_stop(port: int, reporter=None) -> bool:
        befehle.append(f"arbeiter {port}")
        return True

    def laufende():
        return [{"port": 8081, "name": "zweite"}, {"name": "ohne Port"}]

    origins = (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
               strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe)
    try:
        strata_io.worker_on_port = owner
        strata_io.worker_stop = worker_stop
        strata_io.own_runs = laufende
        strata_io.port_free = lambda port: True
        strata_io.port_becomes_free = lambda port, timeout=30.0: True
        strata_io.check_safe = lambda: False
        bericht = strata_io.stop_every_instance()
    finally:
        (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
         strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe) = origins

    funde: list[str] = []
    if sorted(set(befehle)) != ["arbeiter 8080", "arbeiter 8081"]:
        funde.append(f"angehalten wird nur: {sorted(set(befehle))} — erwartet 8080 und 8081")
    if not bericht.get("ok") or bericht.get("anzahl") != 2:
        funde.append(f"die Auskunft meldet zu wenig: {bericht}")
    if sorted(bericht.get("gefunden") or []) != [111, 222]:
        funde.append(f"die Prozessnummern fehlen: {bericht.get('gefunden')}")

    # Ein Modell, das nirgends als laufend gilt, muss trotzdem auf der Standard-Adresse enden.
    befehle.clear()
    origins = (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
               strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe)
    try:
        strata_io.check_safe = lambda: False
        strata_io.worker_on_port = lambda port: 333 if port == 8080 else None
        strata_io.worker_stop = lambda port, reporter=None: (befehle.append(f"arbeiter {port}"),
                                                             True)[1]
        strata_io.own_runs = lambda: []
        strata_io.port_free = lambda port: True
        strata_io.port_becomes_free = lambda port, timeout=30.0: True
        bericht = strata_io.stop_every_instance()
    finally:
        (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
         strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe) = origins
    if befehle != ["arbeiter 8080"]:
        funde.append(f"die eigene Instanz auf 8080 wird nicht beendet: {befehle}")

    # Nichts laufend: nichts anhalten, und die Seite bekommt eine klare Auskunft.
    befehle.clear()
    origins = (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
               strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe)
    try:
        strata_io.check_safe = lambda: False
        strata_io.worker_on_port = lambda port: None
        strata_io.worker_stop = lambda port, reporter=None: (befehle.append(f"arbeiter {port}"),
                                                             True)[1]
        strata_io.own_runs = lambda: []
        strata_io.port_free = lambda port: True
        strata_io.port_becomes_free = lambda port, timeout=30.0: True
        bericht = strata_io.stop_every_instance()
    finally:
        (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
         strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe) = origins
    if befehle or bericht.get("anzahl") != 0:
        funde.append(f"ohne laufende Instanz wird etwas angehalten: {bericht}")
    if bericht.get("ok"):
        funde.append("eine Auskunft ohne jede Instanz gilt als Erfolg")

    # Ein fremder Prozess auf einem Port bleibt stehen und wird gemeldet.
    befehle.clear()
    origins = (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
               strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe)
    try:
        strata_io.check_safe = lambda: False
        strata_io.worker_on_port = lambda port: None
        strata_io.worker_stop = lambda port, reporter=None: True
        strata_io.own_runs = lambda: []
        strata_io.port_free = lambda port: port != 9000
        strata_io.port_becomes_free = lambda port, timeout=30.0: True
        bericht = strata_io.stop_every_instance(ports=[9000], own=False)
    finally:
        (strata_io.worker_on_port, strata_io.worker_stop, strata_io.own_runs,
         strata_io.port_free, strata_io.port_becomes_free, strata_io.check_safe) = origins
    if not (bericht.get("meldung") or "").strip():
        funde.append("ein fremder Prozess auf dem Port wird ohne Grund gemeldet")
    if bericht.get("ok"):
        funde.append("ein fremder Prozess auf dem Port gilt als angehalten")
    return funde


def main() -> int:
    _Import_prepare(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("Neustart macht den Port frei", restart_makes_the_port_free),
                       ("Neustart nimmt die Config-Datei", restart_takes_the_config_file),
                       ("Neustart aus der Kopfzeile", restart_off_the_head_line),
                       ("Terminal-Server auf dem Port erkennen", worker_on_port_recognizes_the_terminal),
                       ("Suchbefehl ohne Optionsfall", worker_searches_without_option_case),
                       ("Stopp vor Portprüfung", port_release_stops_before_waiting),
                       ("Sofortiger Stopp nur der eigenen Engine", worker_stop_kills_only_its_own_engine_immediately),
                       ("Jede Strata-Instanz beenden", stop_all_ends_every_instance),
                       ("Anwenden meldet fehlenden Neustart", apply_reports_a_missing_restart),
                       ("Anwenden startet mit der Config", apply_starts_with_the_config)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError, KeyError, TypeError) as exc:
            print(f"  {nam}: {exc}")
            findings += 1
            continue
        if fehl:
            for reason in fehl:
                print(f"  {nam}: {reason}")
            findings += 1
        else:
            print(f"  {nam}: in Ordnung")
    print(f"Funde: {findings}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
