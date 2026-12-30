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

Aufruf:  python3 check_run.py [mit_ordner]      (Vorgabe: der eigene Ordner)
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
REAL_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"


def _Import_prepare(with_folder: str | None) -> None:
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


def base_measures_the_opened_config() -> list[str]:
    """Ein Messlauf misst das Modell **der geöffneten Config**, nicht das Modell, das gerade dient.

    Der Bildschirm schickt die Config-Datei des Laufes (ui/app.js → /api/sweep); der Helfer darf
    deshalb nicht der laufenden Instanz hinterherlaufen. Geprüft wird an einer wegwerfbaren
    Abschrift, gestartet wird nichts:

      1. Der Port kommt aus der Config, nicht aus `run_info` — sonst misst der Lauf gegen die
         Config einer andren Datei.
      2. Dient eine andre Config auf dem Port, meldet `_foreign_reason` sie beim Namen und die
         Basis bekommt eine eigene Engine.
      3. Dient dieselbe Config und die Datei ist seither unverändert, bleibt die laufende Engine
         stehen — zwei Läufe hintereinander kosten kein zweites Laden.
      4. Ein Lauf ohne Engine-Änderung misst nicht gegen ein fremdes Modell.

    Gelesen am 30.12.2026, 04:30 Uhr: die angewählte `ornith-q6k-test.json` (Port 8080) wurde gegen
    das laufende `iq3_s-256k-dflash2.json` gemessen; die Basis-Stelle fragte nur, ob die Datei
    jünger ist als der Arbeiter, und nie, welche Config dort dient."""
    import time

    import strata_io
    import sweep

    findings: list[str] = []
    folder = Path(tempfile.mkdtemp(prefix="check_basis-"))
    tries = folder / "probe.json"
    andere = folder / "andere-config.json"
    shutil.copy(REAL_CONFIG, tries)
    andere.write_text(REAL_CONFIG.read_text(encoding="utf-8"), encoding="utf-8")

    alt = {nam: getattr(strata_io, nam) for nam in
           ("run_info", "config_on_port", "port_free", "worker_on_port", "process_start_time",
            "wait_for_ready", "frage", "Worker")}

    def umschalten(**werte):
        for nam, wert in werte.items():
            setattr(strata_io, nam, wert)

    def zurueck():
        for nam, wert in alt.items():
            setattr(strata_io, nam, wert)

    started: list[int] = []

    class keineEngine:
        def __init__(self, config, port, **kwargs):
            self.port = port
            self.profil = None

        def start(self, timeout=0.0, reporter=None):
            started.append(self.port)
            return True, ""

        def stop(self):
            pass

    try:
        laeufer = sweep.Run(config_path=str(tries), group=[sweep.Change("--kv-grow", "engine", True)],
                            vary=[])
        port = int(laeufer.config_base.get("port") or 0)
        if not port:
            raise AssertionError("die Abschrift nennt keinen Port")

        # 1. Der Port der Config gilt, auch wenn eine andre Instanz auf einem andren Port dient.
        umschalten(run_info=lambda: [{"port": 9999}])
        if laeufer._base_port() != port:
            findings.append(f"der Lauf läuft auf Port {laeufer._base_port()}, erwartet {port} aus der Config")
        laeufer_ohne = sweep.Run(config_path=str(tries), group=[], vary=[])
        laeufer_ohne.config_base = {}
        if laeufer_ohne._base_port() != 9999:
            findings.append("eine Config ohne Port bekommt keinen Port von der laufenden Instanz")
        zurueck()

        # 2. Eine andre Config auf dem Port: sie wird beim Namen genannt.
        umschalten(config_on_port=lambda p: str(andere), port_free=lambda p: False,
                   worker_on_port=lambda p: 111, process_start_time=lambda p: time.time())
        grund = laeufer._foreign_reason(port)
        if "andere-config.json" not in grund:
            findings.append(f"die fremde Config auf dem Port wird nicht gemeldet: {grund!r}")
        if not laeufer._base_restart_reason(port):
            findings.append("bei einer andren Config auf dem Port bleibt die Basis ohne eigenen Start")

        # 3. Dieselbe Config, Datei unverändert: die laufende Engine bleibt stehen.
        umschalten(config_on_port=lambda p: str(tries))
        if laeufer._base_restart_reason(port):
            findings.append(f"die eigene Config zwingt zu einem Neustart: {laeufer._base_restart_reason(port)!r}")

        # 3b. Die Befehlszeile nennt keine Config-Datei: das Modell aus /status entscheidet.
        umschalten(config_on_port=lambda p: "",
                   frage=lambda p, weg, **kw: (200, {"model": "ein-andres-modell"}))
        if not laeufer._foreign_reason(port):
            findings.append("ein Server ohne Config-Angabe in der Zeile wird als eigenes Modell gezählt")
        eigenes = str(laeufer.config_base.get("model_name") or "")
        if not eigenes:
            findings.append("die Abschrift nennt kein model_name für den Rückfall auf /status")
        umschalten(frage=lambda p, weg, **kw: (200, {"model": eigenes}))
        if laeufer._foreign_reason(port):
            findings.append(f"das eigene Modell ({eigenes}) gilt als fremd: {laeufer._foreign_reason(port)!r}")

        # 4. Ein Lauf ohne Engine-Änderung bekommt eine eigene Engine, wenn ein fremdes Modell dient.
        umschalten(config_on_port=lambda p: str(andere), Worker=keineEngine)
        sofort = sweep.Run(config_path=str(tries),
                           group=[sweep.Change("reasoning_effort", "live", "high", "settings")], vary=[])
        if sofort._start_base() != port or started != [port]:
            findings.append(f"ein Lauf gegen ein fremdes Modell startet keine eigene Engine: {started}")
        if sofort.mode == sweep.Run.MODE_LIVE_SERVER:
            findings.append("der Lauf gegen ein fremdes Modell gilt als Lauf gegen den laufenden Server")

        # 4b. Dient dieselbe Config, wird keine zweite Instanz gestartet.
        started.clear()
        umschalten(config_on_port=lambda p: str(tries), wait_for_ready=lambda *a, **kw: True)
        gleich = sweep.Run(config_path=str(tries),
                           group=[sweep.Change("reasoning_effort", "live", "high", "settings")], vary=[])
        if gleich._start_base() != port:
            findings.append("der Lauf gegen die eigene Config bekommt keinen Port")
        if started:
            findings.append(f"für die eigene Config wird eine zweite Engine gestartet: {started}")
        if gleich.mode != sweep.Run.MODE_LIVE_SERVER:
            findings.append(f"die eigene Config läuft nicht gegen den laufenden Server: {gleich.mode}")
        return findings
    finally:
        zurueck()
        shutil.rmtree(folder, ignore_errors=True)


def clean_returns_the_config() -> None:
    """1. Nach einem Kandidaten-Lauf: Config zurück auf die Basis, Modell wieder hoch."""
    import strata_io
    import sweep

    folder = Path(tempfile.mkdtemp(prefix="check_run-"))
    tries = folder / "probe.json"
    shutil.copy(REAL_CONFIG, tries)
    base = strata_io.read_config(str(tries))

    started = []

    class noStart:
        def __init__(self, config, port, **kwargs):
            self.port = port

        def start(self, timeout=0.0, reporter=None):
            started.append(self.port)
            return True, ""

        def stop(self):
            pass

    old = getattr(strata_io, "Worker", None)
    strata_io.Worker = noStart
    try:
        laeufer = sweep.Run(config_path=str(tries), group=[], vary=[], mode=sweep.Run.MODE_LIVE_SERVER,
                             rounds=3, threshold=3.0)
        laeufer.config_base = base
        laeufer._port_applied = int(base.get("port") or 8080)
        laeufer._config_written = True
        laeufer._worker_taken_over = True
        # Ein Kandidatenwert, der in der Datei stehen geblieben ist.
        data = copy.deepcopy(base)
        strata_io.set_value(data, "--kv-grow", True)
        strata_io.write_config(data, backup=False)
        laeufer._on_clear()
        back = strata_io.read_config(str(tries))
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


def winners_end_up_in_the_group() -> None:
    """2. Gewonnene Hebel werden Gruppe; die Gruppennachmessung zählt nicht doppelt."""
    import auto_tune
    import sweep

    data = strata_io_read()
    offers, _ = auto_tune.tips(data)
    if not offers:
        raise AssertionError("diese Config bietet keine Option an")
    run = auto_tune.AutoRun(options=offers[:1], config_path=str(REAL_CONFIG), group=[],
                              vary=[], mode=sweep.Run.MODE_APPLY_CHANGES, rounds=3, threshold=3.0)
    tip = offers[0]
    run._current_option = tip
    run._candidate_scored(list(tip.candidates()[0]), {"nimmt": True, "gewinn": 0.5})
    if not run.kombination:
        raise AssertionError("ein kleiner positiver Gewinn kommt nicht in die Combination")
    run.kombination.clear()
    run._candidate_scored(list(tip.candidates()[0]), {"nimmt": False, "gewinn": 50.0})
    if run.kombination:
        raise AssertionError("ein nicht empfohlener Kandidat kommt in die Combination")
    run._candidate_scored(list(tip.candidates()[0]), {"nimmt": True, "gewinn": float("nan")})
    if run.kombination:
        raise AssertionError("ein NaN-Gewinn kommt in die Combination")
    run._candidate_scored(list(tip.candidates()[0]), {"nimmt": True, "gewinn": 10 ** 10000})
    if run.kombination:
        raise AssertionError("ein überlaufender Gewinn kommt in die Combination")
    run._change_at_the_gain(list(tip.candidates()[0]))
    if not run.group:
        raise AssertionError("„Gruppe speichern“ bekommt nach einem Gewinner nichts angeboten")
    if run.auto_winners != [tip.options_id]:
        raise AssertionError(f"Gewinner-Liste ist {run.auto_winners}, erwartet [einmal]")
    run._group_after_measured = True
    run._change_at_the_gain(list(run.group))
    if run.auto_winners != [tip.options_id]:
        raise AssertionError(f"doppelt gezählt: {run.auto_winners}")


def strata_io_read():
    import strata_io
    return strata_io.read_config(str(REAL_CONFIG))


def live_candidates_go_into_the_request() -> list[str]:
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


def run_without_path_names_the_Config() -> list[str]:
    """Ein gespeicherter Lauf nennt keinen Config-Pfad, wenn er vor diesem Feld geschrieben wurde.
    Über seinen Namen (der Datei-Stamm) muss die Datei nachgetragen werden, sonst kann die
    Ergebnisseite gewonnene Werte nicht übernehmen (21.12.2026, Lauf von 23:46 Uhr)."""
    import sweep

    findings: list[str] = []
    state = sweep.path_after_carry({"name": REAL_CONFIG.stem, "status": "done"})
    if not str(state.get("pfad") or "").endswith(f"{REAL_CONFIG.stem}.json"):
        findings.append(f"der Config-Pfad wird nicht nachgetragen: {state}")
    elif not Path(str(state["pfad"])).is_file():
        findings.append(f"der nachgetragene Pfad existiert nicht: {state['pfad']}")
    unknown = sweep.path_after_carry({"name": "DieseConfigGibtEsNicht"})
    if unknown.get("pfad"):
        findings.append(f"ein unbekannter Name bekommt einen Pfad: {unknown}")
    present = sweep.path_after_carry({"name": "anderer", "pfad": "/sonst/eine/Config.json"})
    if present.get("pfad") != "/sonst/eine/Config.json":
        findings.append(f"ein vorhandener Pfad wird überschrieben: {present}")
    # Der Pfad in der Ablage ist home-relativ (`~/.…`): ein wörtlicher Hausordner wäre nach einem
    # Umzug falsch. Beim Lesen muß wieder ein benutzbarer Pfad herauskommen.
    with tempfile.TemporaryDirectory() as ordner:
        ablage, ordner_alt = Path(ordner), sweep.WORK_FOLDER
        try:
            sweep.WORK_FOLDER = ablage
            sweep.Run(config_path=str(REAL_CONFIG), group=[])._write_state()
            abgelegt = json.loads((ablage / "letzter-lauf.json").read_text(encoding="utf-8"))
            zurueck = sweep.last_state()
        finally:
            sweep.WORK_FOLDER = ordner_alt
    if not str(abgelegt.get("pfad") or "").startswith("~/"):
        findings.append(f"der Pfad in der Ablage ist nicht home-relativ: {abgelegt.get('pfad')}")
    if zurueck.get("pfad") != str(REAL_CONFIG):
        findings.append(f"der Ablage-Pfad löst nicht auf die Config auf: {zurueck.get('pfad')}")
    return findings


def option_table_of_other_version() -> list[str]:
    """Die Hebeltabelle darf nicht an einer bestimmten Fassung hängen: die meisten Optionen sind
    durchgängig gültig. Am 21.12.2026, 00:17 Uhr stellte Strata sein Control-Paket auf 0.1.87 um —
    die Tabelle stammte von 0.1.85, und die Auto-Liste zeigte nur noch zwei von Hand gesetzte
    Optionen statt der 16 gemessenen Hebel."""
    import options_extract

    findings: list[str] = []
    hit = options_extract.table_for("0.0.0")          # eine Fassung ohne eigene Tabelle
    if not (hit.get("optionen") or []):
        findings.append(f"für eine neue Fassung gibt es keine Hebel: {hit.get('fassung')!r}")
    if not str(hit.get("fassung") or ""):
        findings.append("die benutzte Tabelle nennt keine Fassung")
    if hit.get("tabelle_unpassend") is not True:
        findings.append(f"die Tabelle einer anderen Fassung wird nicht gemeldet: {hit}")

    active = options_extract.load()
    if not (active.get("optionen") or []):
        findings.append(f"die laufende Fassung bekommt keine Hebel: {active.get('fassung')!r}")
    if active.get("tabelle_unpassend") is True:
        findings.append(f"die eigene Tabelle gilt als unpassend: {active.get('fassung')}")
    return findings


def rounds_default_value_and_noise_warn() -> list[str]:
    """Fünf Runden als Standard; Rauschen ist nur ein Hinweis im Lauf-stand.

    Die Vorgabe steht an einer Stelle im Programm (`sweep.ROUNDS_DEFAULT_VALUE`), die Seite holt
    sie sich vom Helfer. Eine wirksame Schwelle wird im neuen Stand nicht mehr erzeugt."""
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

    run = sweep.Run(config_path=str(REAL_CONFIG), group=[], vary=[], mode=sweep.Run.MODE_APPLY_CHANGES)
    run.noise_percent = 36.5
    state = run.state()
    if "schwelle_wirksam" in state:
        findings.append("der neue Lauf-stand enthält noch eine wirksame Schwelle")
    if state.get("rauschen_warnt") is not True:
        findings.append(f"36,5 % Rauschen warnen im Lauf-stand nicht: {state.get('rauschen_warnt')}")
    run.noise_percent = 4.0
    if run.state().get("rauschen_warnt") is not False:
        findings.append("4 % Rauschen warnen im Lauf-stand")
    return findings


def run_state_and_screen_same_names() -> list[str]:
    """Die Stände eines Laufes sind Daten: Python vergleicht sie, die Ergebnisseite vergleicht sie
    nach. Stimmt beides nicht überein, hält die Seite einen laufenden Lauf für beendet. Geprüft wird
    deshalb der Wortvorrat aus `sweep.Lauf` gegen das, was `ui/ergebnis.js` festschreibt — und dass
    ein alter Lauf mit dem deutschen Satz seinen Grund weiterhin nennt."""
    import re

    import sweep

    text = (WURZEL / "ui" / "ergebnis.js").read_text(encoding="utf-8")
    findings: list[str] = []
    running = re.search(r'const RUN_STATUS = "([^"]+)"', text)
    kurzel = re.search(r"const STATUS_SHORT = \{(.*?)\};", text, re.S)
    if not running or not kurzel:
        return ["die Ergebnisseite nennt keinen klaren Lauf-Stand (RUN_STATUS, STATUS_SHORT)"]
    names = set(re.findall(r'"?([a-zäöüß]+)"?:', kurzel.group(1)))
    defaults = {sweep.Run.STATUS_WAITS, sweep.Run.STATUS_RUNNING,
                sweep.Run.STATUS_ABORT, sweep.Run.STATUS_DONE}
    if running.group(1) != sweep.Run.STATUS_RUNNING:
        findings.append(f"die Seite hält {running.group(1)!r} für den laufenden Stand, "
                      f"der Helfer schreibt {sweep.Run.STATUS_RUNNING!r}")
    if names != defaults:
        findings.append(f"die Seite kennt diese Stände nicht: {sorted(names)}")

    new = sweep._run_short({"lauf_id": "1", "status": "port belegt: fremd",
                            "status_code": sweep.Run.REASON_PORT})
    old = sweep._run_short({"lauf_id": "2", "status": "Port belegt: ein fremder Server"})
    if not new["grund"]:
        findings.append("ein Lauf mit dem Grund-Wort nennt der Ergebnisseite keinen Grund")
    if not old["grund"]:
        findings.append("ein gespeicherter Lauf vor dem Grund-Wort nennt keine Ursache")
    return findings


def lever_table_and_translator_same_field() -> list[str]:
    """Die Hebeltabelle des mitgelieferten Tuners wird ausgelesen (`options_extract`) und in
    Änderungen übersetzt (`auto_tune`). Heißt ein Feld dort anders als hier, fällt eine Änderung still
    aus. Geprüft wird das Feld für Umgebungs-Variablen in beiden Schreibweisen — Tabellen vor der
    englischen Umbenennung schreiben `umgebung`, neue schreiben `environment`. (22.12.2026: gelesen
    wurde nur `environment`, die Tabelle auf der Platte schrieb `umgebung`.)"""
    import auto_tune
    import options_extract

    findings: list[str] = []
    reason = {"id": "probe", "flags": {}, "familien": ["flash-next"], "backends": ["cuda"],
             "antwort": "exact", "bedingungen": [], "klassen": ["B"], "dynamic": {}, "messgroesse": ""}
    for field in ("environment", "umgebung"):
        entry = dict(reason, **{field: {"STRATA_PIN_BY_NEED": "1"}})
        changes, sag = auto_tune.changes_off(entry, {})
        if not any(a.action == "environment" for a in changes):
            findings.append(f"eine Änderung aus dem Feld {field!r} wird nicht gesetzt: {sag!r}")
        if options_extract.umgebungswerte(entry) != {"STRATA_PIN_BY_NEED": "1"}:
            findings.append(f"das Feld {field!r} wird beim Auslesen nicht gefunden")

    import compare_versions
    if "environment" not in compare_versions.FIELDS:
        findings.append("der Fassungs-Vergleich übersieht das Feld environment")
    for file in (WURZEL / "data").glob("optionen-*.json"):
        data = json.loads(file.read_text(encoding="utf-8"))
        for entry in data.get("optionen") or []:
            if options_extract.umgebungswerte(entry) and \
                    not any(a.action == "environment"
                            for a in auto_tune.changes_off(entry, {})[0]):
                findings.append(f"{file.name}: die Umgebungs-Änderung von {entry.get('id')} kommt nicht an")
    return findings


def heim_zeigt_als_welle() -> list[str]:
    """Das Haus dieses Rechners steht dem Bildschirm als `heim` zur Verfügung, damit er einen
    Hauspfad als `~/.…` zeigt (`~` ist auf jedem System dasselbe Haus). In den Dateien bleibt der
    ganze Pfad stehen: Strata und die Engine lesen `args`, `cwd` und `vision.exe` wortwörtlich
    (strata_control 0.1.94: serve/server.py `args = list(cfg["args"])`, drafting.py
    `Path(cfg.get("cwd") or ".")`, kein expanduser in server.py)."""
    import strata_io
    import tuner

    findings: list[str] = []
    heim = str(strata_io.HOME)
    stand = tuner.beginning()
    if stand.get("heim") != heim:
        findings.append(f"der Helfer meldet der Seite kein Haus: {stand.get('heim')!r}")
    if tuner.models_state().get("heim") != heim:
        findings.append("die Modellseite bekommt kein Haus")
    for eintrag in stand.get("configs") or []:
        pfad = str(eintrag.get("pfad") or "")
        if pfad.startswith("~"):
            findings.append(f"die Config-Liste schreibt einen Pfad mit ~: {pfad}")
    return findings


def saved_run_reading_is_tolerant() -> list[str]:
    """Kaputte Altdateien werden uebersprungen, lesbare bleiben sichtbar."""
    import sweep

    findings: list[str] = []
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        old_folder = sweep.WORK_FOLDER
        try:
            sweep.WORK_FOLDER = folder
            (folder / "lauf-gut.json").write_text(json.dumps({
                "lauf_id": "gut", "status": "done", "pfad": "/pfad/config.json",
                "ergebnisse": [], "gruppe": [], "bewertung": {},
            }), encoding="utf-8")
            (folder / "lauf-struktur.json").write_text(json.dumps({
                "lauf_id": "struktur", "status": "done", "pfad": "/pfad/config.json",
                "ergebnisse": None, "gruppe": None, "bewertung": [],
            }), encoding="utf-8")
            (folder / "lauf-kaputt.json").write_text("{kaputt", encoding="utf-8")
            (folder / "lauf-liste.json").write_text("[]", encoding="utf-8")
            kaputte_eintraege = {
                "lauf_id": "eintraege", "status": "done", "pfad": "/pfad/config.json",
                "ergebnisse": [None, 4, {"knopf": "gut", "messung": {}, "urteil": {}}],
                "ereignisse": [None, "ok"], "gruppe": None, "basis": [],
            }
            (folder / "lauf-eintraege.json").write_text(json.dumps(kaputte_eintraege), encoding="utf-8")
            (folder / "letzter-lauf.json").write_text("[]", encoding="utf-8")
            listed = sweep.runs_read()
            identifiers = {entry.get("lauf_id") for entry in listed}
            if not {"gut", "struktur"}.issubset(identifiers):
                findings.append(f"lesbare Altlaeufe fehlen in der Liste: {identifiers}")
            if "kaputt" in identifiers or "liste" in identifiers:
                findings.append(f"kaputte Altdatei wurde nicht uebersprungen: {identifiers}")
            if not isinstance(sweep.run_read("gut"), dict) or sweep.run_read("gut").get("lauf_id") != "gut":
                findings.append("eine lesbare Altdatei liest sich nicht als Dictionary")
            if sweep.run_read("liste"):
                findings.append("eine JSON-Liste wird als Lauf gelesen")
            bereinigt = sweep.run_read("eintraege")
            if len(bereinigt.get("ergebnisse", [])) != 1 or bereinigt.get("ereignisse") != ["ok"]:
                findings.append("kaputte Laufblöcke werden nicht im Speicher bereinigt")
            if json.loads((folder / "lauf-eintraege.json").read_text(encoding="utf-8")) != kaputte_eintraege:
                findings.append("das Lesen hat eine alte Laufdatei umgeschrieben")
            if sweep.last_state():
                findings.append("ein kaputter letzter Stand wird als Lauf gelesen")
        finally:
            sweep.WORK_FOLDER = old_folder
    return findings


def main() -> int:
    _Import_prepare(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("Prüfwerte in der Messanfrage", live_candidates_go_into_the_request),
                       ("Kaputte Altlaeufe werden uebersprungen", saved_run_reading_is_tolerant),
                       ("Tabelle einer anderen Fassung", option_table_of_other_version),
                       ("Lauf ohne Pfad nennt die Config", run_without_path_names_the_Config),
                       ("Basis misst die geöffnete Config", base_measures_the_opened_config),
                       ("Runden-Vorgabe und Rauschwarnung", rounds_default_value_and_noise_warn),
                       ("Lauf-Stände wie auf der Ergebnisseite", run_state_and_screen_same_names),
                       ("Hebeltabelle und Übersetzer gleich Feld", lever_table_and_translator_same_field),
                       ("Das Haus zeigt als ~", heim_zeigt_als_welle),
                       ("Aufräumen: Config zurück, Modell hoch", clean_returns_the_config),
                       ("Gewinner werden Gruppe", winners_end_up_in_the_group)):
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
