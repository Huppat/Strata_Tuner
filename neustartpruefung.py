#!/usr/bin/env python3
"""Prüft den erzwungenen Neustart — ohne ein Modell zu starten.

Vier Tests, alle am 20.12.2026 falsch:

  1. `strata_io.neu_starten(..., zwingen=True)` macht den Port frei, bevor es startet. Ohne das
    läuft `strata launch --restart` ins Leere: „Port 8080 is already in use by another program."
    Ein Arbeiter, den das Terminal nicht kennt (zum Beispiel der vom Tuner gestartete), lässt sich
    über `--stop` nicht anhalten.
  2. Das Anwenden mit Neustart startet mit dem Port der Config und lässt sich nicht abwählen:
    sonst steht in der Datei, was erst ab dem nächsten Start gilt, und nichts startet neu.

Es wird kein Modell gestartet: die Befehle werden nur aufgezeichnet, der PortHelfer nur gestellt.

Aufruf:  python3 neustartpruefung.py [mit_ordner]    (Vorgabe: der eigene Ordner)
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


def _Import_vorlegen(with_folder: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


# --------------------------------------------------------------------------- 1. Port frei, dann starten


def neustart_macht_den_Port_frei() -> list[str]:
    import strata_io

    order: list[str] = []
    commands: list[list[str]] = []

    class No_helper:
        """Der Port ist belegt, der Strata-Arbeiter darauf lässt sich anhalten."""

    def port_belegt(port: int) -> bool:
        return False

    def inhabter(port: int) -> int | None:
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

    port_wird_frei_ursprung = strata_io.port_wird_frei
    keep_origin = strata_io.stop
    strata_io.port_wird_frei = lambda port, timeout=30.0: False      # das Anhalten braucht danach den direkten Weg
    strata_io.stop = keep
    port_frei_ursprung, inhabter_ursprung = strata_io.port_frei, strata_io.arbeiter_auf_port
    stop_origin, run_origin = strata_io.worker_stop, strata_io._run
    strata_io.port_frei, strata_io.arbeiter_auf_port = port_belegt, inhabter
    strata_io.worker_stop, strata_io._run = stop, record
    try:
        result = strata_io.new_start("mein-profil", port=8080, force=True)
    finally:
        (strata_io.port_frei, strata_io.arbeiter_auf_port) = port_frei_ursprung, inhabter_ursprung
        (strata_io.worker_stop, strata_io._run) = stop_origin, run_origin
        strata_io.port_wird_frei = port_wird_frei_ursprung
        strata_io.stop = keep_origin

    findings: list[str] = []
    # Die Folge hat sich am 21.12.2026 geändert: mit bekanntem Startvorgang wird zuerst das
    # Terminal angehalten (`launch --stop`), bevor ein Prozess direkt beendet wird. Frei muss der
    # Port vor dem letzten Start sein — deshalb zählt hier beides.
    letzter_start = max(i for i, e in enumerate(order) if e == "starten")
    if "anhalten" not in order[:letzter_start] and not any("--stop" in c for c in commands):
        findings.append(f"der Port wurde nicht vor dem Start frei gemacht: {order}")
    if not any("--restart" in c for c in commands):
        findings.append(f"der Startbefehl fehlt oder startet nicht neu: {commands}")
    if not result.get("ok"):
        findings.append(f"der aufgezeichnete Neustart meldet einen Fehler: {result}")
    return findings


# --------------------------------------------------------------------------- 2. Anwenden startet mit


def anwenden_startet_mit_der_config() -> list[str]:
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


def neustart_nimmt_die_Config_Datei() -> list[str]:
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
    release_origin = strata_io.port_freimachen
    strata_io.Worker = Worker
    strata_io.port_freimachen = lambda port, reporter=None, profil=None: (False, "")
    strata_io._run = lambda cmd, timeout=900: (called.__setitem__("befehl", cmd),
                                                     {"ok": True, "befehl": "", "ausgabe": ""})[1]
    try:
        result = strata_io.new_start("mein-profil", config="/tmp/example.json", port=8080, force=True)
    finally:
        strata_io.Worker, strata_io._run = worker_origin, run_origin
        strata_io.port_freimachen = release_origin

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


def arbeiter_auf_port_erkennt_das_Terminal() -> list[str]:
    """Der Tuner muss den Server auf seinem Port wiedererkennen, egal wer ihn gestartet hat. Am
    21.12.2026, 00:36 Uhr: das Modell lief vom Terminal (`strata launch`), der Tuner fand es nicht —
    sein Neustart brach mit „Port 8080 dient ein Server, der kein Strata-Arbeiter ist" ab, die
    Config war geschrieben, das Modell blieb unverändert an."""
    import strata_io

    findings: list[str] = []
    arbeiter_form = ("/usr/bin/python3 /home/hubi/.local/share/strata/install/serve/server.py "
                     "--engine strata --config /home/hubi/.local/state/strata/launch/a.json "
                     "--host 0.0.0.0 --port 8080")
    control_form = ("/home/hubi/.local/share/strata/components/control/0.1.87/python/bin/python3.12 "
                    "-m serve.server --engine strata --config /home/hubi/.local/state/strata/launch/"
                    "iq3_s-256k-dflash2.json --host 0.0.0.0 --port 8080 --ready-file /tmp/x.ready.json "
                    "--shutdown-timeout 30.0 --owner-fd 18")
    for name, command_line in ((" Arbeiterform", arbeiter_form), ("Controlform des Terminals", control_form)):
        if not strata_io.server_befehl_erkannt(command_line, 8080):
            findings.append(f"der Server in der{name} wird nicht erkannt")
    for reason, command_line in (
        ("anderer Port", arbeiter_form.replace("--port 8080", "--port 8081")),
        ("fremder Server", "firefox --port 8080"),
        ("Engine ohne Server", "strata-dsv41 --port 8080"),
    ):
        if strata_io.server_befehl_erkannt(command_line, 8080):
            findings.append(f"die Probe „{reason}“ wird als Strata-Server angesprochen")
    return findings


def portfreigabe_haelt_das_Terminal_an() -> list[str]:
    """Ein Modell, das vom Terminal (oder der App) gestartet wurde, gehört über dessen eigenen
    Befehl angehalten: die Control-Aufsicht sonst startet das Modell gleich wieder hoch."""
    import strata_io

    order: list[str] = []
    commands: list[list[str]] = []
    counter: dict[str, int] = {}

    def port_belegt(port: int) -> bool:
        """Beim ersten Mal nicht frei (der laufende Server), danach frei (nach dem Halt-Befehl)."""
        counter["aufrufe"] = counter.get("aufrufe", 0) + 1
        return counter["aufrufe"] != 1

    def inhabter(port: int) -> int | None:
        return 526330

    def stop(port: int, timeout: float = 30.0, reporter=None) -> bool:
        order.append("direkt beendet")
        return True

    profine: list[str] = []

    def keep(profil: str | None = None) -> dict:
        profine.append(str(profil or ""))
        return {"ok": True, "befehl": "angehalten", "ausgabe": ""}

    origins = (strata_io.port_frei, strata_io.arbeiter_auf_port, strata_io.worker_stop,
                  strata_io.stop, strata_io.port_wird_frei)
    strata_io.port_frei, strata_io.arbeiter_auf_port = port_belegt, inhabter
    strata_io.worker_stop, strata_io.stop = stop, keep
    strata_io.port_wird_frei = lambda port, timeout=30.0: True
    try:
        stopped, reason = strata_io.port_freimachen(8080, profil="iq3_s-256k-dflash2")
    finally:
        (strata_io.port_frei, strata_io.arbeiter_auf_port, strata_io.worker_stop,
         strata_io.stop, strata_io.port_wird_frei) = origins
    findings: list[str] = []
    if profine != ["iq3_s-256k-dflash2"]:
        findings.append(f"das Terminal wurde nicht zuerst gefragt: {profine}")
    if order:
        findings.append(f"der Prozess wurde direkt beendet, obwohl das Terminal den Port frei gemacht "
                     f"hat: {order}")
    if not stopped:
        findings.append(f"die Portfreigabe meldet einen Fehler: {reason!r}")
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
        raise strata_io.PortBelegtError(reason)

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


def arbeiter_sucht_ohne_Optionsfall() -> list[str]:
    """Der Suchbefehl darf sein Muster nicht als Option verderben: `pgrep -f "--port 8080"` meldet
    einen Benutzungsfehler und damit „kein Prozess" — der Tuner hielt das laufende Modell des
    Terminals für einen fremden Server und ließ den Neustart bleiben (21.12.2026, 00:36 Uhr)."""
    import strata_io

    argv = strata_io.pgrep_server_argv(8080)
    muster = [i for i, a in enumerate(argv) if a.startswith("--port")]
    if not muster:
        return ["der Suchbefehl nennt den Port nicht als Muster: " + " ".join(argv)]
    if "--" not in argv[:muster[0]]:
        return ["pgrep liest sein Muster als Option, weil das Abzeichen -- fehlt: " + " ".join(argv)]
    return []


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("Neustart macht den Port frei", neustart_macht_den_Port_frei),
                       ("Neustart nimmt die Config-Datei", neustart_nimmt_die_Config_Datei),
                       ("Neustart aus der Kopfzeile", restart_off_the_head_line),
                       ("Terminal-Server auf dem Port erkennen", arbeiter_auf_port_erkennt_das_Terminal),
                       ("Suchbefehl ohne Optionsfall", arbeiter_sucht_ohne_Optionsfall),
                       ("Portfrei über das Terminal", portfreigabe_haelt_das_Terminal_an),
                       ("Anwenden meldet fehlenden Neustart", apply_reports_a_missing_restart),
                       ("Anwenden startet mit der Config", anwenden_startet_mit_der_config)):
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
