#!/usr/bin/env python3
"""Prüft das Aufräumen am Laufende und die Gewinner des Automatiklaufes — ohne zu starten.

Zwei Tests. Beide gehen auf einen Fehler im Lauf vom 20.12.2026, 19:17 Uhr zurück:

  1. Ein Lauf, der die Config-Datei für seine Kandidaten geschrieben hat, setzt sie am Ende auf die
     Basis zurück und fährt das Modell wieder hoch — auch dann, wenn er in der Betriebsart
     „laufender Server“ gemessen hat. Vorher blieb die Datei mit den Kandidatenwerten stehen und
     das Modell blieb unten.
  2. Die Gewinner des Automatiklaufes stehen in der Gruppe, die „Gruppe speichern“ anbietet, und
     die Gruppennachmessung am Schluss zählt nicht noch einmal als Gewinner.

Der Engine-Start wird in diesem Prüfstück nur aufgezeichnet: es startet nichts. Geschrieben wird in
eine wegwerfbare Abschrift der Config, die echte Datei bleibt unberührt.

Dazu die Kopplungen, die bei der englischen Umbenennung (Stand 3) leicht zerbrechen: die Stände eines
Laufes müssen in Helfer und Ergebnisseite gleich heißen, und die Hebeltabelle muss in denselben Feldern
lesen wie der Übersetzer.

Aufruf:  python3 laufpruefung.py [mit_ordner]      (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Kein Prüfstück darf ein laufendes Modell anhalten: es fährt es nicht wieder hoch.
os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

WURZEL = Path(__file__).parent
ECHTE_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"


def _Import_vorlegen(with_folder: str | None) -> None:
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


def auraumen_gibt_die_Config_zurueck() -> None:
    """1. Nach einem Kandidaten-Lauf: Config zurück auf die Basis, Modell wieder hoch."""
    import strata_io
    import sweep

    folder = Path(tempfile.mkdtemp(prefix="laufpruefung-"))
    tries = folder / "probe.json"
    shutil.copy(ECHTE_CONFIG, tries)
    base = strata_io.lies_config(str(tries))

    started = []

    class KeinStart:
        def __init__(self, config, port, **kwargs):
            self.port = port

        def start(self, timeout=0.0, reporter=None):
            started.append(self.port)
            return True, ""

        def stop(self):
            pass

    old = getattr(strata_io, "Worker", None)
    strata_io.Worker = KeinStart
    try:
        laeufer = sweep.Run(config_pfad=str(tries), group=[], vary=[], modus=sweep.Run.MODUS_LIVE,
                             rounds=3, threshold=3.0)
        laeufer.config_base = base
        laeufer._port_uebernommen = int(base.get("port") or 8080)
        laeufer._config_geschrieben = True
        laeufer._adopted_chosen = True
        # Ein Kandidatenwert, der in der Datei stehen geblieben ist.
        data = copy.deepcopy(base)
        strata_io.set_value(data, "--kv-grow", True)
        strata_io.schreibe_config(data, backup=False)
        laeufer._on_clear()
        back = strata_io.lies_config(str(tries))
    finally:
        if old is not None:
            strata_io.Worker = old
        shutil.rmtree(folder, ignore_errors=True)

    if "--kv-grow" in (back.get("user_args") or []):
        raise AssertionError("--kv-grow aus dem Kandidaten steht noch in der Config")
    if (back.get("user_args") or []) != (base.get("user_args") or []):
        raise AssertionError("die user_args sind nicht auf der Basis")
    if not started:
        raise AssertionError("das Modell wurde nach dem Lauf nicht wieder hochgefahren")
    if started[-1] != int(base.get("port") or 8080):
        raise AssertionError(f"auf Port {started[-1]} gestartet, erwartet {base.get('port')}")


def gewinner_stehen_in_der_Gruppe() -> None:
    """2. Gewonnene Hebel werden Gruppe; die Gruppennachmessung zählt nicht doppelt."""
    import auto_tune
    import sweep

    data = strata_io_lies()
    offers, _ = auto_tune.tips(data)
    if not offers:
        raise AssertionError("diese Config bietet keine Option an")
    run = auto_tune.AutoLauf(options=offers[:1], config_pfad=str(ECHTE_CONFIG), group=[],
                              vary=[], modus=sweep.Run.MODUS_UEBERNEHMEN, rounds=3, threshold=3.0)
    tip = offers[0]
    run._aktuelle_option = tip
    run._change_at_the_gain(list(tip.candidates()[0]))
    if not run.group:
        raise AssertionError("„Gruppe speichern“ bekommt nach einem Gewinner nichts angeboten")
    if run.auto_gewinner != [tip.options_id]:
        raise AssertionError(f"Gewinner-Liste ist {run.auto_gewinner}, erwartet [einmal]")
    run._group_after_measured = True
    run._change_at_the_gain(list(run.group))
    if run.auto_gewinner != [tip.options_id]:
        raise AssertionError(f"doppelt gezählt: {run.auto_gewinner}")


def strata_io_lies():
    import strata_io
    return strata_io.lies_config(str(ECHTE_CONFIG))


def live_Kandidaten_gehen_in_die_Anfage() -> list[str]:
    """Ein Prüfwert einer „sofort"-Option gehört in die Messanfrage, nicht auf den Server: die
    Anfrage nennt ihre Auswahl immer selbst, und POST /settings ließe den letzten Prüfwert als
    Vorgabe zurück."""
    import sweep

    findings: list[str] = []
    probe = [sweep.Change(name="reasoning_effort", class_name="live", value="high", action="settings"),
             sweep.Change(name="sampling.temperature", class_name="live", value="0.3", action="settings"),
             sweep.Change(name="presence_penalty", class_name="anfrage", value="1.1", action="anfrage")]
    mixed = sweep.request_extra(probe)
    if mixed.get("reasoning_effort") != "high":
        findings.append(f"reasoning_effort in der Anfrage: {mixed.get('reasoning_effort')!r}")
    if mixed.get("temperature") != 0.3:
        findings.append(f"sampling.temperature in der Anfrage: {mixed.get('temperature')!r}")
    if mixed.get("presence_penalty") != 1.1:
        findings.append(f"presence_penalty in der Anfrage: {mixed.get('presence_penalty')!r}")
    return findings


def lauf_ohne_Pfad_nennt_die_Config() -> list[str]:
    """Ein gespeicherter Lauf nennt keinen Config-Pfad, wenn er vor diesem Feld geschrieben wurde.
    Über seinen Namen (der Datei-Stamm) muss die Datei nachgetragen werden, sonst kann die
    Ergebnisseite gewonnene Werte nicht übernehmen (21.12.2026, Lauf von 23:46 Uhr)."""
    import sweep

    findings: list[str] = []
    state = sweep.path_after_carry({"name": ECHTE_CONFIG.stem, "status": "done"})
    if not str(state.get("pfad") or "").endswith(f"{ECHTE_CONFIG.stem}.json"):
        findings.append(f"der Config-Pfad wird nicht nachgetragen: {state}")
    elif not Path(str(state["pfad"])).is_file():
        findings.append(f"der nachgetragene Pfad existiert nicht: {state['pfad']}")
    unknown = sweep.path_after_carry({"name": "DieseConfigGibtEsNicht"})
    if unknown.get("pfad"):
        findings.append(f"ein unbekannter Name bekommt einen Pfad: {unknown}")
    present = sweep.path_after_carry({"name": "anderer", "pfad": "/sonst/eine/Config.json"})
    if present.get("pfad") != "/sonst/eine/Config.json":
        findings.append(f"ein vorhandener Pfad wird überschrieben: {present}")
    return findings


def optionstabelle_einer_Anderen_Fassung() -> list[str]:
    """Die Hebeltabelle darf nicht an einer bestimmten Fassung hängen: die meisten Optionen sind
    durchgängig gültig. Am 21.12.2026, 00:17 Uhr stellte Strata sein Control-Paket auf 0.1.87 um —
    die Tabelle stammte von 0.1.85, und die Auto-Liste zeigte nur noch zwei von Hand gesetzte
    Optionen statt der 16 gemessenen Hebel."""
    import optionen_extract

    findings: list[str] = []
    hit = optionen_extract.table_for("0.0.0")          # eine Fassung ohne eigene Tabelle
    if not (hit.get("optionen") or []):
        findings.append(f"für eine neue Fassung gibt es keine Hebel: {hit.get('fassung')!r}")
    if not str(hit.get("fassung") or ""):
        findings.append("die benutzte Tabelle nennt keine Fassung")
    if hit.get("tabelle_unpassend") is not True:
        findings.append(f"die Tabelle einer anderen Fassung wird nicht gemeldet: {hit}")

    aktive = optionen_extract.load()
    if not (aktive.get("optionen") or []):
        findings.append(f"die laufende Fassung bekommt keine Hebel: {aktive.get('fassung')!r}")
    if aktive.get("tabelle_unpassend") is True:
        findings.append(f"die eigene Tabelle gilt als unpassend: {aktive.get('fassung')}")
    return findings


def rounds_default_value_and_noise_warn() -> list[str]:
    """Fünf Runden statt drei: das Rauschen der Basis ist die Vergleichsschwelle, also macht eine
    mittlere Basis den Lauf brauchbar. Die Vorgabe steht an einer Stelle im Programm
    (`sweep.RUNDEN_VORGABE`), die Seite holt sie sich vom Helfer — nicht noch einmal im Bildschirm.
    Dazu die Rauschwarnung im Lauf-stand, damit beide Seiten sie zeigen können."""
    import inspect

    import sweep
    import tuner

    findings: list[str] = []
    if sweep.ROUNDS_DEFAULT_VALUE != 5:
        findings.append(f"die Runden-Vorgabe ist {sweep.ROUNDS_DEFAULT_VALUE}, erwartet 5")
    defaults = inspect.signature(sweep.Run.__init__).parameters
    if defaults["rounds"].default != sweep.ROUNDS_DEFAULT_VALUE:
        findings.append(f"der Messlauf nimmt als Vorgabe {defaults['rounds'].default} Runden")
    if tuner.beginning().get("runden_vorgabe") != sweep.ROUNDS_DEFAULT_VALUE:
        findings.append(f"der Helfer meldet der Seite keine Runden-Vorgabe: {tuner.beginning().get('runden_vorgabe')!r}")

    run = sweep.Run(config_pfad=str(ECHTE_CONFIG), group=[], vary=[], modus=sweep.Run.MODUS_UEBERNEHMEN)
    run.noise_percent = 36.5
    state = run.state()
    if state.get("rauschen_warnt") is not True:
        findings.append(f"36,5 % Rauschen warnen im Lauf-stand nicht: {state.get('rauschen_warnt')}")
    run.noise_percent = 4.0
    if run.state().get("rauschen_warnt") is not False:
        findings.append("4 % Rauschen warnen im Lauf-stand")
    return findings


def lauf_stand_und_bildschirm_gleich_namig() -> list[str]:
    """Die Stände eines Laufes sind Daten: Python vergleicht sie, die Ergebnisseite vergleicht sie
    nach. Stimmt beides nicht überein, hält die Seite einen laufenden Lauf für beendet. Geprüft wird
    deshalb der Wortvorrat aus `sweep.Lauf` gegen das, was `ui/ergebnis.js` festschreibt — und dass
    ein alter Lauf mit dem deutschen Satz seinen Grund weiterhin nennt."""
    import re

    import sweep

    text = (WURZEL / "ui" / "ergebnis.js").read_text(encoding="utf-8")
    findings: list[str] = []
    running = re.search(r'const LAUF_STATUS = "([^"]+)"', text)
    kurzel = re.search(r"const STATUS_KUERZEL = \{(.*?)\};", text, re.S)
    if not running or not kurzel:
        return ["die Ergebnisseite nennt keinen klaren Lauf-Stand (LAUF_STATUS, STATUS_KUERZEL)"]
    names = set(re.findall(r'"?([a-zäöüß]+)"?:', kurzel.group(1)))
    defaults = {sweep.Run.STATUS_WARTET, sweep.Run.STATUS_LAEUFT,
                sweep.Run.STATUS_ABBRUCH, sweep.Run.STATUS_FERTIG}
    if running.group(1) != sweep.Run.STATUS_LAEUFT:
        findings.append(f"die Seite hält {running.group(1)!r} für den laufenden Stand, "
                      f"der Helfer schreibt {sweep.Run.STATUS_LAEUFT!r}")
    if names != defaults:
        findings.append(f"die Seite kennt diese Stände nicht: {sorted(names)}")

    new = sweep._run_short({"lauf_id": "1", "status": "port belegt: fremd",
                            "status_code": sweep.Run.GRUND_PORT})
    old = sweep._run_short({"lauf_id": "2", "status": "Port belegt: ein fremder Server"})
    if not new["grund"]:
        findings.append("ein Lauf mit dem Grund-Wort nennt der Ergebnisseite keinen Grund")
    if not old["grund"]:
        findings.append("ein gespeicherter Lauf vor dem Grund-Wort nennt keine Ursache")
    return findings


def hebeltabelle_und_uebersetzer_gleich_feld() -> list[str]:
    """Die Hebeltabelle des mitgelieferten Tuners wird ausgelesen (`optionen_extract`) und in
    Änderungen übersetzt (`auto_tune`). Heißt ein Feld dort anders als hier, fällt eine Änderung still
    aus. Geprüft wird das Feld für Umgebungs-Variablen in beiden Schreibweisen — Tabellen vor der
    englischen Umbenennung schreiben `umgebung`, neue schreiben `environment`. (22.12.2026: gelesen
    wurde nur `environment`, die Tabelle auf der Platte schrieb `umgebung`.)"""
    import auto_tune
    import optionen_extract

    findings: list[str] = []
    reason = {"id": "probe", "flags": {}, "familien": ["flash-next"], "backends": ["cuda"],
             "antwort": "exact", "bedingungen": [], "klassen": ["B"], "dynamic": {}, "messgroesse": ""}
    for field in ("environment", "umgebung"):
        entry = dict(reason, **{field: {"STRATA_PIN_BY_NEED": "1"}})
        changes, sag = auto_tune.changes_off(entry, {})
        if not any(a.action == "environment" for a in changes):
            findings.append(f"eine Änderung aus dem Feld {field!r} wird nicht gesetzt: {sag!r}")
        if optionen_extract.umgebungswerte(entry) != {"STRATA_PIN_BY_NEED": "1"}:
            findings.append(f"das Feld {field!r} wird beim Auslesen nicht gefunden")

    import compare_versions
    if "environment" not in compare_versions.FIELDS:
        findings.append("der Fassungs-Vergleich übersieht das Feld environment")
    for file in (WURZEL / "data").glob("optionen-*.json"):
        data = json.loads(file.read_text(encoding="utf-8"))
        for entry in data.get("optionen") or []:
            if optionen_extract.umgebungswerte(entry) and \
                    not any(a.action == "environment"
                            for a in auto_tune.changes_off(entry, {})[0]):
                findings.append(f"{file.name}: die Umgebungs-Änderung von {entry.get('id')} kommt nicht an")
    return findings


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("Prüfwerte in der Messanfrage", live_Kandidaten_gehen_in_die_Anfage),
                       ("Tabelle einer anderen Fassung", optionstabelle_einer_Anderen_Fassung),
                       ("Lauf ohne Pfad nennt die Config", lauf_ohne_Pfad_nennt_die_Config),
                       ("Runden-Vorgabe und Rauschwarnung", rounds_default_value_and_noise_warn),
                       ("Lauf-Stände wie auf der Ergebnisseite", lauf_stand_und_bildschirm_gleich_namig),
                       ("Hebeltabelle und Übersetzer gleich Feld", hebeltabelle_und_uebersetzer_gleich_feld),
                       ("Aufräumen: Config zurück, Modell hoch", auraumen_gibt_die_Config_zurueck),
                       ("Gewinner werden Gruppe", gewinner_stehen_in_der_Gruppe)):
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
