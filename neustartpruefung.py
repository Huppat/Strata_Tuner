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


def _Import_vorlegen(mit_ordner: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    wenn = Path(mit_ordner).resolve() if mit_ordner else WURZEL
    sys.path.insert(0, str(wenn))


# --------------------------------------------------------------------------- 1. Port frei, dann starten


def neustart_macht_den_Port_frei() -> list[str]:
    import strata_io

    reihenfolge: list[str] = []
    befehle: list[list[str]] = []

    class KeinHelfer:
        """Der Port ist belegt, der Strata-Arbeiter darauf lässt sich anhalten."""

    def port_belegt(port: int) -> bool:
        return False

    def inhabter(port: int) -> int | None:
        return 4711

    def beenden(port: int, melder=None) -> bool:
        reihenfolge.append("anhalten")
        return True

    def aufzeichnen(cmd, timeout: int = 900):
        reihenfolge.append("starten")
        befehle.append(list(cmd))
        return {"ok": True, "befehl": " ".join(cmd), "ausgabe": ""}

    def halten(profil: str | None = None) -> dict:
        reihenfolge.append("über das Terminal angehalten")
        befehle.append(["launch", "--stop", "--preset", str(profil or "")])
        return {"ok": True, "befehl": "angehalten", "ausgabe": ""}

    port_wird_frei_ursprung = strata_io.port_wird_frei
    halten_ursprung = strata_io.stop
    strata_io.port_wird_frei = lambda port, timeout=30.0: False      # das Anhalten braucht danach den direkten Weg
    strata_io.stop = halten
    port_frei_ursprung, inhabter_ursprung = strata_io.port_frei, strata_io.arbeiter_auf_port
    beenden_ursprung, ausfuehren_ursprung = strata_io.arbeiter_beenden, strata_io._ausfuehren
    strata_io.port_frei, strata_io.arbeiter_auf_port = port_belegt, inhabter
    strata_io.arbeiter_beenden, strata_io._ausfuehren = beenden, aufzeichnen
    try:
        ergebnis = strata_io.neu_starten("mein-profil", port=8080, zwingen=True)
    finally:
        (strata_io.port_frei, strata_io.arbeiter_auf_port) = port_frei_ursprung, inhabter_ursprung
        (strata_io.arbeiter_beenden, strata_io._ausfuehren) = beenden_ursprung, ausfuehren_ursprung
        strata_io.port_wird_frei = port_wird_frei_ursprung
        strata_io.stop = halten_ursprung

    funde: list[str] = []
    # Die Folge hat sich am 21.12.2026 geändert: mit bekanntem Startvorgang wird zuerst das
    # Terminal angehalten (`launch --stop`), bevor ein Prozess direkt beendet wird. Frei muss der
    # Port vor dem letzten Start sein — deshalb zählt hier beides.
    letzter_start = max(i for i, e in enumerate(reihenfolge) if e == "starten")
    if "anhalten" not in reihenfolge[:letzter_start] and not any("--stop" in c for c in befehle):
        funde.append(f"der Port wurde nicht vor dem Start frei gemacht: {reihenfolge}")
    if not any("--restart" in c for c in befehle):
        funde.append(f"der Startbefehl fehlt oder startet nicht neu: {befehle}")
    if not ergebnis.get("ok"):
        funde.append(f"der aufgezeichnete Neustart meldet einen Fehler: {ergebnis}")
    return funde


# --------------------------------------------------------------------------- 2. Anwenden startet mit


def anwenden_startet_mit_der_config() -> list[str]:
    import shutil
    import tempfile

    import strata_io
    import tuner

    ECHte_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"
    geschaht: dict = {}
    neu_starten_ursprung = strata_io.neu_starten

    def aufzeichnen(profil=None, config=None, port=None, *, zwingen=False, melder=None):
        geschaht.update({"profil": profil, "port": port, "zwingen": zwingen})
        return {"ok": True, "befehl": "aufgezeichnet", "ausgabe": ""}

    strata_io.neu_starten = aufzeichnen
    try:
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "probe.json"
            shutil.copy2(ECHte_CONFIG, pfad)
            ergebnis = tuner.anwenden(str(pfad), [{"name": "--kv-grow", "klasse": "engine", "wert": True}],
                                      neu_starten=True)
    finally:
        strata_io.neu_starten = neu_starten_ursprung

    funde: list[str] = []
    if not geschaht:
        return ["das Anwenden mit Neustart startet nichts"]
    if geschaht.get("zwingen") is not True:
        funde.append(f"der Neustart erzwingt den Port nicht: {geschaht}")
    # Eine Abschrift außerhalb des Startordners hat kein Startprofil; innerhalb muss es gesetzt sein.
    if geschaht.get("profil") is not None and not geschaht.get("profil"):
        funde.append(f"das Startprofil fehlt: {geschaht}")
    if str(geschaht.get("port") or "") != "8080":
        funde.append(f"der Port der Config wird nicht genannt: {geschaht.get('port')!r}")
    if not (ergebnis.get("neustart") or {}).get("ok"):
        funde.append(f"der Neustart wird nicht gemeldet: {ergebnis.get('neustart')}")
    return funde


def neustart_nimmt_die_Config_Datei() -> list[str]:
    """Ist die Config-Datei bekannt, muss der Neustart sie starten — nicht das Preset: das Preset
    kennt die abgestimmten Flags nicht und würde die Datei neu schreiben (20.12.2026, 23:40 Uhr)."""
    import strata_io

    aufgerufen: dict = {}

    class Arbeiter:
        def __init__(self, config, port):
            aufgerufen["config"], aufgerufen["port"] = config, port

        def starten(self, timeout=900.0, melder=None):
            return True, ""

    arbeiter_ursprung, ausfuehren_ursprung = strata_io.Arbeiter, strata_io._ausfuehren
    freigabe_ursprung = strata_io.port_freimachen
    strata_io.Arbeiter = Arbeiter
    strata_io.port_freimachen = lambda port, melder=None, profil=None: (False, "")
    strata_io._ausfuehren = lambda cmd, timeout=900: (aufgerufen.__setitem__("befehl", cmd),
                                                     {"ok": True, "befehl": "", "ausgabe": ""})[1]
    try:
        ergebnis = strata_io.neu_starten("mein-profil", config="/tmp/example.json", port=8080, zwingen=True)
    finally:
        strata_io.Arbeiter, strata_io._ausfuehren = arbeiter_ursprung, ausfuehren_ursprung
        strata_io.port_freimachen = freigabe_ursprung

    funde: list[str] = []
    if aufgerufen.get("config") != "/tmp/example.json":
        funde.append(f"die Config-Datei wird nicht gestartet: {aufgerufen.get('config')!r}")
    if "befehl" in aufgerufen:
        funde.append(f"der Start läuft über das Preset: {' '.join(aufgerufen['befehl'])}")
    if not ergebnis.get("ok"):
        funde.append(f"der Neustart meldet einen Fehler: {ergebnis}")
    return funde


def neustart_aus_der_Kopfzeile() -> list[str]:
    """Der Knopf oben auf der Seite startet die Engine mit der geöffneten Config-Datei — nicht mit
    dem Preset: das Preset kennt die abgestimmten Flags nicht und schreibt die Datei neu."""
    import strata_io
    import tuner

    ECHte_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"
    aufgerufen: dict = {}
    neu_starten_ursprung = strata_io.neu_starten

    def aufzeichnen(profil=None, config=None, port=None, *, zwingen=False, melder=None):
        aufgerufen.update({"profil": profil, "config": config, "port": port, "zwingen": zwingen})
        return {"ok": True, "befehl": "aufgezeichnet", "ausgabe": ""}

    handler = tuner.Behandlung.__new__(tuner.Behandlung)
    strata_io.neu_starten = aufzeichnen
    try:
        ergebnis = handler._engine({"aktion": "neu_starten", "pfad": str(ECHte_CONFIG)})
    finally:
        strata_io.neu_starten = neu_starten_ursprung

    funde: list[str] = []
    if not aufgerufen:
        return [f"der Knopf oben startet nichts: {ergebnis}"]
    if Path(str(aufgerufen.get("config") or "")).name != ECHte_CONFIG.name:
        funde.append(f"die geöffnete Config wird nicht gestartet: {aufgerufen.get('config')!r}")
    if aufgerufen.get("zwingen") is not True:
        funde.append(f"der Neustart erzwingt den Port nicht: {aufgerufen}")
    if str(aufgerufen.get("port") or "") != "8080":
        funde.append(f"der Port der Config wird nicht genannt: {aufgerufen.get('port')!r}")
    if not ergebnis.get("ok"):
        funde.append(f"der Neustart meldet einen Fehler: {ergebnis}")
    return funde


def arbeiter_auf_port_erkennt_das_Terminal() -> list[str]:
    """Der Tuner muss den Server auf seinem Port wiedererkennen, egal wer ihn gestartet hat. Am
    21.12.2026, 00:36 Uhr: das Modell lief vom Terminal (`strata launch`), der Tuner fand es nicht —
    sein Neustart brach mit „Port 8080 dient ein Server, der kein Strata-Arbeiter ist" ab, die
    Config war geschrieben, das Modell blieb unverändert an."""
    import strata_io

    funde: list[str] = []
    arbeiter_form = ("/usr/bin/python3 /home/hubi/.local/share/strata/install/serve/server.py "
                     "--engine strata --config /home/hubi/.local/state/strata/launch/a.json "
                     "--host 0.0.0.0 --port 8080")
    control_form = ("/home/hubi/.local/share/strata/components/control/0.1.87/python/bin/python3.12 "
                    "-m serve.server --engine strata --config /home/hubi/.local/state/strata/launch/"
                    "iq3_s-256k-dflash2.json --host 0.0.0.0 --port 8080 --ready-file /tmp/x.ready.json "
                    "--shutdown-timeout 30.0 --owner-fd 18")
    for name, befehlszeile in ((" Arbeiterform", arbeiter_form), ("Controlform des Terminals", control_form)):
        if not strata_io.server_befehl_erkannt(befehlszeile, 8080):
            funde.append(f"der Server in der{name} wird nicht erkannt")
    for grund, befehlszeile in (
        ("anderer Port", arbeiter_form.replace("--port 8080", "--port 8081")),
        ("fremder Server", "firefox --port 8080"),
        ("Engine ohne Server", "strata-dsv41 --port 8080"),
    ):
        if strata_io.server_befehl_erkannt(befehlszeile, 8080):
            funde.append(f"die Probe „{grund}“ wird als Strata-Server angesprochen")
    return funde


def portfreigabe_haelt_das_Terminal_an() -> list[str]:
    """Ein Modell, das vom Terminal (oder der App) gestartet wurde, gehört über dessen eigenen
    Befehl angehalten: die Control-Aufsicht sonst startet das Modell gleich wieder hoch."""
    import strata_io

    reihenfolge: list[str] = []
    befehle: list[list[str]] = []
    zaehler: dict[str, int] = {}

    def port_belegt(port: int) -> bool:
        """Beim ersten Mal nicht frei (der laufende Server), danach frei (nach dem Halt-Befehl)."""
        zaehler["aufrufe"] = zaehler.get("aufrufe", 0) + 1
        return zaehler["aufrufe"] != 1

    def inhabter(port: int) -> int | None:
        return 526330

    def beenden(port: int, timeout: float = 30.0, melder=None) -> bool:
        reihenfolge.append("direkt beendet")
        return True

    profine: list[str] = []

    def halten(profil: str | None = None) -> dict:
        profine.append(str(profil or ""))
        return {"ok": True, "befehl": "angehalten", "ausgabe": ""}

    urspruenge = (strata_io.port_frei, strata_io.arbeiter_auf_port, strata_io.arbeiter_beenden,
                  strata_io.stop, strata_io.port_wird_frei)
    strata_io.port_frei, strata_io.arbeiter_auf_port = port_belegt, inhabter
    strata_io.arbeiter_beenden, strata_io.stop = beenden, halten
    strata_io.port_wird_frei = lambda port, timeout=30.0: True
    try:
        angehalten, grund = strata_io.port_freimachen(8080, profil="iq3_s-256k-dflash2")
    finally:
        (strata_io.port_frei, strata_io.arbeiter_auf_port, strata_io.arbeiter_beenden,
         strata_io.stop, strata_io.port_wird_frei) = urspruenge
    funde: list[str] = []
    if profine != ["iq3_s-256k-dflash2"]:
        funde.append(f"das Terminal wurde nicht zuerst gefragt: {profine}")
    if reihenfolge:
        funde.append(f"der Prozess wurde direkt beendet, obwohl das Terminal den Port frei gemacht "
                     f"hat: {reihenfolge}")
    if not angehalten:
        funde.append(f"die Portfreigabe meldet einen Fehler: {grund!r}")
    return funde


def anwenden_meldet_einen_fehlenden_Neustart() -> list[str]:
    """Ein Neustart, der fehlschlägt, darf das Ergebnis nicht verschwinden lassen: die Config ist
    geschrieben, und der Bildschirm muss beides sehen (21.12.2026, 00:36 Uhr)."""
    import shutil
    import tempfile

    import strata_io
    import tuner

    ECHte_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"
    grund = "auf Port 8080 dient ein Server, der kein Strata-Arbeiter ist"

    def fehlschlagen(*args, **kwargs):
        raise strata_io.PortBelegtError(grund)

    neu_starten_ursprung = strata_io.neu_starten
    strata_io.neu_starten = fehlschlagen
    try:
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "probe.json"
            shutil.copy2(ECHte_CONFIG, pfad)
            ergebnis = tuner.anwenden(str(pfad), [{"name": "--max-context", "klasse": "engine",
                                                   "wert": "256000"}], neu_starten=True)
    finally:
        strata_io.neu_starten = neu_starten_ursprung

    funde: list[str] = []
    # Das Protokoll trägt den Erfolg als Text der eingestellten Sprache, nicht als eigenes Wort.
    # Verglichen wird deshalb über denselben Sprachschlüssel, den der Helfer schreibt.
    if not any(e.get("erg") == language.t("apply.set") for e in ergebnis.get("protokoll") or []):
        funde.append(f"das Schreiben der Config geht verloren: {ergebnis.get('protokoll')}")
    neustart = ergebnis.get("neustart") or {}
    if neustart.get("ok"):
        funde.append(f"der fehlgeschlagene Neustart meldet Erfolg: {neustart}")
    if grund not in str(neustart.get("fehler") or ""):
        funde.append(f"der Grund des Neustarts fehlt: {neustart}")
    return funde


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
    funde = 0
    for nam, probe in (("Neustart macht den Port frei", neustart_macht_den_Port_frei),
                       ("Neustart nimmt die Config-Datei", neustart_nimmt_die_Config_Datei),
                       ("Neustart aus der Kopfzeile", neustart_aus_der_Kopfzeile),
                       ("Terminal-Server auf dem Port erkennen", arbeiter_auf_port_erkennt_das_Terminal),
                       ("Suchbefehl ohne Optionsfall", arbeiter_sucht_ohne_Optionsfall),
                       ("Portfrei über das Terminal", portfreigabe_haelt_das_Terminal_an),
                       ("Anwenden meldet fehlenden Neustart", anwenden_meldet_einen_fehlenden_Neustart),
                       ("Anwenden startet mit der Config", anwenden_startet_mit_der_config)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError, KeyError, TypeError) as exc:
            print(f"  {nam}: {exc}")
            funde += 1
            continue
        if fehl:
            for grund in fehl:
                print(f"  {nam}: {grund}")
            funde += 1
        else:
            print(f"  {nam}: in Ordnung")
    print(f"Funde: {funde}")
    return 1 if funde else 0


if __name__ == "__main__":
    raise SystemExit(main())
