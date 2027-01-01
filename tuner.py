#!/usr/bin/env python3
"""Der Tuner: eine HTML-Seite im Browser und ein kleiner Helfer dahinter.

    python3 tuner.py [--port 8790] [--lan]

Der Helfer sitzt standardmäßig auf 127.0.0.1, redet mit dem laufenden Strata-Server (Live-Option,
Messung), liest und schreibt die Laufzeit-Konfiguration und startet die Engine neu, wenn eine Option
das verlangt. Mit --lan sitzt er auf 0.0.0.0 und bietet nur die reduzierte Lese-/Neustart-Seite ohne
Authentifizierung. Er braucht keine Fremdpakete, nur die Standardbibliothek.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse
import urllib.request

import catalog
import install
import measure
import language
import strata_io
import lan_discovery
import auto_tune
import options_extract
import score
import sweep
import tabelle
from usage import Environment, check

WURZEL = Path(__file__).resolve().parent
UI = WURZEL / "ui"

# Die Fassung des Helfers: dieselbe Zahl wie das Git-Stichwort („v0.1.4"). Sie erscheint im Fuß der
# Seiten und im `/api/helper`, damit eine Person ohne Terminal sehen kann, welche Fassung läuft.
FASSUNG = "0.1.89"

#: Nach dem Update schaut der Tuner so lange nach Stratas eigenem Neustart, bevor er selbst
#: startet (Sekunden). Prüfer setzen die Werte auf 0, um ohne echte Wartezeit zu testen.
UPDATE_WATCH_SECONDS = 45
UPDATE_WATCH_POLL_SECONDS = 3

EXTRA_FOLDER: list[str] = []
LAN_MODE = False
LAN_SEARCH_LOCK = threading.Lock()

# Der Messplan gehört zur Config und bleibt über ein Neuladen der Seite erhalten: ohne das sind
# eingetragene Testwerte und Wertebereiche nach einem Neuladen weg (die erste Rückmeldung dazu kam
# am 20. Dezember 2026: „sind die Daten einfach weg, das ist, als wenn die Seite neu geladen wäre").
NOTE_FOLDER = WURZEL / "daten" / "merke"


def _note_path(path: str) -> Path:
    keys = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:16]
    return NOTE_FOLDER / f"plan-{keys}.json"


def plan_read(path: str) -> dict:
    file = _note_path(path)
    if not file.is_file():
        return {"ok": True, "pfad": path, "plan": {}}
    try:
        return {"ok": True, "pfad": path, "plan": json.loads(file.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"ok": True, "pfad": path, "plan": {}, "fehler": language.t("helper.plan_unreadable")}


def plan_write(path: str, plan: dict) -> dict:
    if not path:
        return {"fehler": language.t("helper.no_config")}
    NOTE_FOLDER.mkdir(parents=True, exist_ok=True)
    sauber = {"messplan": plan.get("messplan") or {}, "bereiche": plan.get("bereiche") or {},
             "korb": plan.get("korb") or {}}
    file = _note_path(path)
    file.write_text(json.dumps(sauber, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "pfad": path, "datei": str(file)}


# --------------------------------------------------------------------------- Strata-Update

#: Der Stand der Update-Auskunft; läuft beim Helfer-Start im Hintergrund.
UPDATE: dict[str, Any] = {"bericht": None, "laufend": False, "pruefung_laeuft": False,
                          "protokoll": "", "meldung": "", "status": None, "geprüft_am": 0.0}


def update_sort(report: dict) -> dict:
    """Die Update-Auskunft um die Startdateien erweitern, denen eine Vorlage fehlt.

    Strata nennt in `shape_engines` jede Modellform mit ihrer Startdatei. Bringt ein Update eine
    neue Startdatei, fehlt dem Tuner die zugehörige Vorlage — die Meldung in der Oberfläche sagt
    das, statt stillschweigend die Qwen-Regeln für ein anderes Modell zu benutzen.
    """
    report = dict(report)
    report["fehlende_vorlagen"] = catalog.templates_lack(report.get("komponenten", []))
    if (report.get("engine") or {}).get("installiert"):
        # Die Engine gilt je Plattform und Backend: „aktuell" ohne die Karte wäre zu wenig,
        # weil der Feed für cuda13 eine neuere Fassung haben kann, die es nur für Metal gibt.
        report["engine_zeile"] = strata_io.engine_line(report["engine"])
    return report


def update_check() -> dict:
    """Die Update-Auskunft holen und ablegen; ändert an Strata selbst nichts."""
    UPDATE["pruefung_laeuft"] = True
    try:
        UPDATE["bericht"] = update_sort(strata_io.update_check())
        UPDATE["geprüft_am"] = time.time()
    finally:
        UPDATE["pruefung_laeuft"] = False
    return UPDATE["bericht"]


def update_start(*, model_stop: bool, port: int | None = None) -> dict:
    """`strata update` anstoßen; die Ausgabe läuft mit und ist unter /api/update zu lesen.

    `model_stop` ist der Haken auf der Seite. Strata hält ein Modell nur an, wenn es der eigenen
    Aufsicht (`strata launch`) gehört — ein Server, der woher gestartet wurde, bleibt stehen und
    Strata meldet Fehler 7. Deshalb macht der Tuner den Port in diesem Fall selbst frei und
    startet danach dieselbe Config-Datei wieder an.
    """
    if UPDATE["laufend"]:
        return {"fehler": language.t("helper.update_running_already")}
    UPDATE["laufend"] = True
    UPDATE["protokoll"] = ""
    UPDATE["meldung"] = ""
    UPDATE["status"] = None
    try:
        threading.Thread(target=_update_run, kwargs={"model_stop": model_stop, "port": port},
                         daemon=True).start()
    except Exception as exc:  # noqa: BLE001 - a failed start must not leave a permanent run state
        UPDATE["laufend"] = False
        UPDATE["status"] = -1
        UPDATE["meldung"] = language.t("helper.update_aborted", values={"exc": exc})
        return {"fehler": UPDATE["meldung"]}
    return {"ok": True, "laufend": True}


def _same_config(path: str, current: str) -> bool:
    """Ist der nach dem Update laufende Server noch dieselbe Config?"""
    if not path or not current:
        return False
    try:
        return Path(path).resolve() == Path(current).resolve()
    except (OSError, ValueError):
        return path == current


def _update_run(*, model_stop: bool, port: int | None) -> None:
    lines: list[str] = []

    def notify(text: str) -> None:
        lines.append(str(text))
        UPDATE["protokoll"] = "\n".join(lines)

    path = ""
    stopped = False
    keep_messages = False
    try:
        if model_stop and port:
            path = strata_io.config_on_port(port)
            notify(language.t("helper.update_stop_server", values={"port": port}))
            stopped, reason = strata_io.port_make_free(
                port, reporter=notify, profil=_profil_for(path) if path else None)
            notify(language.t("helper.update_model_stopped") if stopped else
                   language.t("helper.update_model_not_stopped", values={"grund": reason}))
        notify(language.t("helper.update_running"))
        result = subprocess.run(strata_io.update_command(model_stop=not stopped),
                                  capture_output=True, text=True, timeout=3600)
        state = strata_io.update_success(result.stdout)
        UPDATE["status"] = result.returncode
        UPDATE["meldung"] = state["meldung"]
        if state["ok"]:
            notify(language.t("helper.update_through"))
        else:
            notify(language.t("helper.update_answer",
                              values={"meldung": state["meldung"] or language.t("helper.update_no_reason")}))
            if state["code"] == 7:
                notify(language.t("helper.update_reason_7"))
        if result.stderr:
            notify((result.stderr or "").strip()[-2000:])
        if state["ok"]:
            # Ein Update richtet neue Paketordner ein und räumt alte weg. Vor jedem Neustart
            # stehen deshalb die Startdateien auf Pakten, die es wirklich gibt (23.12.2026:
            # das cwd einer Nemochonk-Datei zeigte auf control/0.1.90 — der Helfer von 0.1.93
            # fand den Ordner nicht und begann nicht).
            for pfad in strata_io.update_fix_configs(EXTRA_FOLDER):
                notify(pfad)
        if stopped and path:
            # Strata kann den Server beim Update selbst wieder starten. Dieser eigene Neustart
            # braucht einen Moment: Gleich am Ende des Update-Laufs ist sein Arbeiter oft noch
            # gar nicht gestartet oder lädt gerade. Eine einzelne Portprüfung in diesem Fenster
            # zählt den Port als frei, und der Tuner startet eine zweite Server-Instanz quer
            # darüber — die erste geht unter, die zweite kommt hoch (am 24.12.2026 dreimal
            # beobachtet). Findet die erste Prüfung niemanden, schaut der Tuner kurz zu, ob
            # Stratas Server noch auftaucht; nur wenn in der Wartezeit nichts erscheint,
            # startet er selbst.
            current = strata_io.config_on_port(port)
            pid = strata_io.worker_on_port(port)
            if pid is None:
                notify(language.t("helper.update_waits_own_restart", values={"name": Path(path).name}))
                horizon = time.monotonic() + UPDATE_WATCH_SECONDS
                while time.monotonic() < horizon:
                    time.sleep(UPDATE_WATCH_POLL_SECONDS)
                    pid = strata_io.worker_on_port(port)
                    if pid is not None:
                        current = strata_io.config_on_port(port)
                        break
            occupied = pid is not None
            if occupied and _same_config(path, current):
                notify(language.t("helper.update_server_already_running",
                                  values={"port": port, "name": Path(path).name}))
            elif occupied:
                # Ein fremder oder unbekannter Server wird nicht beendet. Der Update-Stand bleibt
                # sichtbar; der Nutzer kann ihn selbst prüfen, statt dass der Tuner ihn killt.
                keep_messages = True
                notify(language.t("helper.update_server_left_alone",
                                  values={"port": port, "current": current or "unknown"}))
            else:
                notify(language.t("helper.update_starts_again", values={"name": Path(path).name}))
                new = strata_io.new_start(_profil_for(path), config=path, port=port, force=True,
                                            reporter=notify)
                if not new.get("ok"):
                    keep_messages = True
                notify(language.t("helper.model_serves_again") if new.get("ok") else
                       language.t("helper.restart_failed", values={"neu": new}))
        if result.returncode == 0 and state["ok"] and not keep_messages:
            # Nach einem erfolgreichen Update gehören die alten Ablaufzeilen nicht mehr auf die
            # Seite. Auch das interne Protokoll wird geleert, damit ein Neuladen sie nicht wieder
            # aus /api/update liest. Ein späterer Prüf- oder Neustartfehler bleibt sichtbar.
            lines.clear()
            UPDATE["protokoll"] = ""
            UPDATE["meldung"] = ""
    except (OSError, subprocess.SubprocessError) as exc:
        UPDATE["status"] = -1
        UPDATE["meldung"] = language.t("helper.update_aborted", values={"exc": exc})
        notify(UPDATE["meldung"])
    except Exception as exc:  # noqa: BLE001 - the page must always get a terminal state
        UPDATE["status"] = -1
        UPDATE["meldung"] = language.t("helper.update_aborted", values={"exc": exc})
        notify(UPDATE["meldung"])
    finally:
        UPDATE["laufend"] = False
        try:
            update_check()        # danach neu prüfen: neue Fassungen, neue Startdateien
        except Exception as exc:  # noqa: BLE001 - a refresh error must not stick either
            UPDATE["meldung"] = language.t("helper.update_aborted", values={"exc": exc})
            notify(UPDATE["meldung"])


# --------------------------------------------------------------------------- Tuner-Selbstupdate

#: Der Port, auf dem der Helfer läuft; der Selbstupdate-startet ihn wieder so.
SERVER_PORT = 8790

#: Die Marke dieses Helfer-Laufs: die Seite wartet auf den Neustart, indem sie auf eine
#: andere Marke wartet — die ändert sich nur beim neuen Prozess.
HELFER_MARKE = f"{int(time.time() * 1000)}-{os.getpid()}"

#: Die Standdatei des Selbstupdates: sie merkt den GitHub-Zweigpunkt (commit), aus dem der
#: Ordner stammt. Ein Git-Arbeitsordner nennt ihn beim Start selbst, ein heruntergeladenes Paket
#: (install.py) bekommt ihn erst nach dem ersten Selbstupdate.
SELBSTUPDATE_DATEN = WURZEL / "daten" / "selbstupdate.json"

#: Der Zweigpunkt des laufenden Helfer-Prozesses. Er wird beim Start einmal gelesen und bleibt
#: für diesen Prozess unverändert. Sonst würde ein späterer Git-Stand im selben Ordner den alten
#: Prozess fälschlich als aktuell aussehen lassen.
HELFER_START_COMMIT: str | None = None

#: Der Stand des Selbstupdates; es läuft immer nur einer. `grund` nennt, warum GitHub
#: nicht geantwortet hat — die Meldung auf der Seite soll den Grund zeigen, nicht nur „geht nicht".
#: `neuer_stand` ist die Farbfrage des Knopfs: True (neue Fassung liegt da), False (aktuell)
#: oder None (unkannt — GitHub antwortete nicht, der Knopf bleibt neutral).
TUNER_UPDATE: dict[str, Any] = {"laufend": False, "meldung": "", "protokoll": "",
                                "status": None, "geprüft_am": 0.0, "grund": "",
                                "neuer_stand": None, "commit_fern": "", "prüfung_laeuft": False}

#: Eine zu lang laufender Helfer holt sich die GitHub-Auskunft für die Knopffarbe wieder,
#: wenn eine Seite sie anfragt und die Auskunft älter ist als hier angegeben (Sekunden).
#: 10 Minuten (29.12.2026, Benutzer: ein gerade erst hochgeladenes Update soll bald als
#: roter Knopf zu sehen sein; die freie GitHub-Antwort reicht mit zwei Anfragen pro Stunde
#: leicht, 6 Stunden waren zu träge).
TUNER_PRUEF_ALTER = 10 * 60


def tuner_commit_fern() -> str:
    """Der neueste Zweigpunkt auf GitHub (`main`); leer, wenn GitHub nicht antwortet.
    Der Grund dafür steht dann in `grund` — sonst sucht man die Ursache blind."""
    anfrage = urllib.request.Request(
        f"https://api.github.com/repos/{install.REPOSITORY}/commits/main",
        headers={"User-Agent": "Strata-Tuner-Selbstupdate",
                 "Accept": "application/vnd.github+json"})
    TUNER_UPDATE["grund"] = ""
    try:
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:
            return str(json.loads(antwort.read().decode("utf-8", "replace")).get("sha") or "")
    except (URLError, OSError, ValueError) as exc:
        TUNER_UPDATE["grund"] = f"{type(exc).__name__}: {exc}"
        return ""


def _tuner_commit_aus_ordner() -> str:
    """Liest die Standdatei, sonst den Git-HEAD; leer, wenn beides unbekannt ist."""
    try:
        return str(json.loads(SELBSTUPDATE_DATEN.read_text(encoding="utf-8")).get("commit") or "")
    except (OSError, ValueError):
        pass
    try:
        ruf = subprocess.run(["git", "-C", str(WURZEL), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return ruf.stdout.strip() if ruf.returncode == 0 else ""


def tuner_commit_lokal() -> str:
    """Der Zweigpunkt, mit dem dieser Helfer-Prozess gestartet wurde.

    Beim Start wird die Standdatei, sonst der Git-HEAD gelesen und in
    `HELFER_START_COMMIT` festgehalten. Ein späterer Git-Stand des Ordners ändert diesen
    Vergleich nicht. Ohne Standdatei und ohne Git-Ordner bleibt er leer — dann holt der
    Selbstupdate sicherheitshalber das ganze Paket.
    """
    if HELFER_START_COMMIT is not None:
        return HELFER_START_COMMIT
    return _tuner_commit_aus_ordner()


def tuner_start_commit() -> str:
    """Merk den Commit dieses Prozessstarts einmal für alle späteren Vergleiche."""
    global HELFER_START_COMMIT
    if HELFER_START_COMMIT is None:
        HELFER_START_COMMIT = _tuner_commit_aus_ordner()
    return HELFER_START_COMMIT


def tuner_update_pruefen() -> None:
    """Den eigenen Stand mit GitHub vergleichen, ohne etwas zu ändern: der „Update"-Knopf
    der Seite wird danach grün (aktuell) oder rot (neue Fassung liegt da) gezeichnet.
    Der Helfer holt die Auskunft beim Start im Hintergrund — dieselbe Regel wie beim
    Strata-Update; GitHub muss dafür nicht erreicht werden, dann bleibt der Knopf neutral."""
    TUNER_UPDATE["prüfung_laeuft"] = True
    try:
        fern = tuner_commit_fern()
        TUNER_UPDATE["geprüft_am"] = time.time()
        if not fern:
            TUNER_UPDATE["neuer_stand"] = None
            return
        TUNER_UPDATE["commit_fern"] = fern
        TUNER_UPDATE["neuer_stand"] = tuner_commit_lokal() != fern
    finally:
        TUNER_UPDATE["prüfung_laeuft"] = False


def tuner_update_start() -> dict:
    """Nachschauen, ob es auf GitHub einen neueren Tuner gibt, und ihn in den eigenen Ordner
    installieren; danach startet der Starter das neue Programm. Ohne neuen Stand bleibt die
    Seite unversehrt, mit neuen Dateien startet sie automatisch neu."""
    if TUNER_UPDATE["laufend"]:
        return {"fehler": language.t("helper.tuner_update_running")}
    fern = tuner_commit_fern()
    if not fern:
        return {"fehler": language.t("helper.tuner_update_no_remote",
                                     values={"exc": TUNER_UPDATE["grund"] or "no reason given"})}
    lokal = tuner_commit_lokal()
    TUNER_UPDATE["commit_fern"] = fern
    TUNER_UPDATE["neuer_stand"] = lokal != fern
    if lokal == fern:
        return {"ok": True, "gleich": True, "commit": fern}
    TUNER_UPDATE.update({"laufend": True, "meldung": "", "protokoll": "", "status": None})
    try:
        threading.Thread(target=tuner_update_run, args=(fern,), daemon=True).start()
    except Exception as exc:  # noqa: BLE001 - ein fehlgestellter Start darf nicht nachklingen
        TUNER_UPDATE.update({"laufend": False, "status": -1,
                             "meldung": language.t("helper.tuner_update_failed",
                                                   values={"exc": exc})})
        return {"fehler": TUNER_UPDATE["meldung"]}
    return {"ok": True, "gleich": False, "lokal": lokal, "neu": fern}


def tuner_update_run(fern: str) -> None:
    """Das neue Paket von GitHub holen, in den eigenen Ordner legen und den Helfer neu
    starten. Der laufende Python-Prozess bleibt bis zum Neustart bei seiner alten Fassung;
    die Dateien auf der Platte sind danach schon die neuen."""
    zeilen: list[str] = []

    def notiz(text: str) -> None:
        zeilen.append(text)
        TUNER_UPDATE["protokoll"] = "\n".join(zeilen[-200:])

    try:
        with tempfile.TemporaryDirectory(prefix="strata-tuner-update-") as temporar:
            ordner = Path(temporar)
            notiz(language.t("helper.tuner_update_downloading"))
            paket = ordner / "strata-tuner.zip"
            anfrage = urllib.request.Request(install.ARCHIVE_URL,
                                             headers={"User-Agent": "Strata-Tuner-Selbstupdate"})
            with urllib.request.urlopen(anfrage, timeout=300) as antwort, paket.open("wb") as speicher:
                shutil.copyfileobj(antwort, speicher)
            entpackt = ordner / "entpackt"
            entpackt.mkdir()
            quell = install.extract_archive(paket, entpackt)
            notiz(language.t("helper.tuner_update_installing"))
            # Dieselbe Regel wie beim Installer: Laufzeitdaten bleiben am Platz, das Paket
            # berührt sie nie — und der Ordner bleibt, wo der laufende Helfer ihn hat.
            shutil.copytree(quell, WURZEL, ignore=install.ignore_files, dirs_exist_ok=True)
            # Beim Übersiedeln geht gern mal das Ausführungsrecht verloren: Das Starter-Skript
            # behält es mindestens, sonst steht am Ordner kein Weg mehr zum Neustart.
            start_skript = WURZEL / "start.sh"
            if start_skript.is_file():
                start_skript.chmod(0o755)
                # The archive carries no modes: every script with a shebang gets its bit
                # back, not only the starter (2026-12-31: 58 scripts lost it at an update).
                install.keep_executable_bit(WURZEL)
        SELBSTUPDATE_DATEN.parent.mkdir(parents=True, exist_ok=True)
        SELBSTUPDATE_DATEN.write_text(json.dumps({"commit": fern}), encoding="utf-8")
        TUNER_UPDATE["commit_fern"] = fern
        TUNER_UPDATE["neuer_stand"] = False    # der neue Helfer bringt denselben Stand
        TUNER_UPDATE["status"] = 0
        # Ein laufender Download würde den Helfer-Neustart als Verwaister überleben und ohne
        # Tracker weiterladen; der Resume-Knopf würde ihn dann doppelt starten. Deshalb vorher
        # anhalten (killt den Prozess sauber) und den Pause-Merkzettel schreiben — die Models-
        # Seite zeigt ihn nach dem Neustart mit Resume (29.12.2026, Benutzer).
        if INSTALL.get("laufend"):
            install_pause()
            notiz(language.t("helper.update_paused_install"))
        notiz(language.t("helper.tuner_update_restart"))
        tuner_neustart()
    except Exception as exc:  # noqa: BLE001 - der Grund gehört auf die Seite
        TUNER_UPDATE["status"] = -1
        TUNER_UPDATE["meldung"] = language.t("helper.tuner_update_failed", values={"exc": exc})
        notiz(TUNER_UPDATE["meldung"])
    finally:
        TUNER_UPDATE["laufend"] = False
        TUNER_UPDATE["geprüft_am"] = time.time()


def tuner_neustart() -> None:
    """Den neuen Helfer über das Starter-Skript holen: es beendet den alten auf seinem Port
    und startet denselben Ordner neu. `--no-open` hält den Starter ohne Browserfenster — die
    Seite steht schon offen und lädt sich selbst neu, sobald der neue Helfer da ist."""
    subprocess.Popen(["sh", str(WURZEL / "start.sh"), "--port", str(SERVER_PORT), "--no-open"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


# --------------------------------------------------------------------------- Modellverwaltung

#: Der Stand eines laufenden Einstands. Es läuft immer nur einer: Stras Anlage teilt sich den
#: Downloadordner, und zwei zugleich würden einander ins Protokoll schreiben. `fortschritt` hält
#: die letzte Fortschrittszeile (Prozent, haben/sind GB).
INSTALL: dict[str, Any] = {"laufend": False, "familie": "", "modell": "", "titel": "",
                           "protokoll": "", "meldung": "", "status": None,
                           "fortschritt": None, "fertig_am": 0.0, "beginn_am": 0.0,
                           "pausiert": False, "gguf_dir": "", "models_dir": ""}

#: Der laufende Einstands-Prozess — der Pause-Knopf hält ihn an, der Resume-Knopf startet
#: denselben Befehl neu (Strata setzt den Download dann bei den halbfertigen Dateien fort).
_INSTALL_PROC: "subprocess.Popen | None" = None

#: Der Merkzettel eines angehaltenen Downloads (29.12.2026, Benutzer: nach einem Update war von
#: einem pausierten Download nichts mehr zu sehen — der Helfer-Neustart wirft den Speicherzustand
#: weg). Er liegt in `daten/`, das jedes Selbstupdate unangetastet lässt (install.py
#: EXCLUDED_FOLDERS). Liegt die Datei, zeigt die Models-Seite den Lauf mit Resume-Knopf; liegt
#: sie nicht, ist nichts aktiv.
INSTALL_DATEN = WURZEL / "daten" / "install.json"

#: The last finished run (31.12.2026, user: an update that stopped halfway left no word
#: on the page — the answer line was in memory only and was gone after the next helper
#: start). The tail of that run stays on the disk; the Models page shows it until the
#: next run begins, so "failed" and "incomplete" survive a helper restart.
ZULETZT_DATEN = WURZEL / "daten" / "zuletzt_gelaufen.json"

#: Das Menü der Control-Fassung zu lesen braucht Sekunden — der Stand bleibt deshalb stehen und
#: wird nach jedem Einstand, jeder Löschung und auf den Knopf „Liste auffrischen" neu geholt.
MODELLE = {"menue": None, "zeit": 0.0}

#: Die Funde der gewählten Modellordner (Ordner-Wahl, Scan auf zwei Ebenen): der Scan hängt
#: wenige Sekunden pro Ordner, deshalb bleibt der Stand stehen; er wird neu geholt, wenn sich
#: die Ordnerliste ändert, beim Auffrischen oder nach einer Viertelstunde.
MODELLFONDE: dict[str, Any] = {"zeit": 0.0, "ordner": None, "stand": None}

#: the last layout plan shown on the models page (28.12.2026): the page asks for the plan,
#: the confirm button runs it — kept here so the execute call needs no scan of its own
_LAYOUTPLAN: dict[str, Any] = {}

#: Stratas Inspektion je installiertem Modell (`strata models inspect`): sie hört, was fehlt,
#: und fragt das Terminal — deshalb pro Modell höchstens einmal je Viertelstunde.
INSPECT: dict[str, dict[str, Any]] = {}
INSPECT_ALT = 900


def models_menu_cached(max_alters: int = 1800) -> dict:
    """Das Family-Menü der Control-Fassung, höchstens einmal je halber Stunde neu gelesen.
    Der Knopf „Jetzt neu prüfen" (models_refresh) holt es jederzeit sofort nach."""
    if MODELLE["menue"] is None or time.time() - MODELLE["zeit"] > max_alters:
        MODELLE["menue"] = strata_io.models_menu()
        MODELLE["zeit"] = time.time()
    menue = MODELLE["menue"]
    return menue if isinstance(menue, dict) and "fehler" not in menue else {}


def models_refresh() -> None:
    """Nach einem Einstand, einer Löschung oder per Knopfdruck: Menü und Inspektionen neu holen."""
    MODELLE["menue"] = None
    INSPECT.clear()
    MODELLFONDE["stand"] = None
    strata_io.vergesse_vorrat()
    models_menu_cached()


def modell_ordner_auto(installriert: list[dict]) -> list[str]:
    """The model folders Strata knows without being told: the folders that hold the model files
    of the install records plus the standard model folders under the home folder. Folders of
    packs, tokenizers and caches stay out — they hold no model file of their own."""
    ordner = set()
    for datensatz in installriert:
        for pfad in datensatz.get("pfade") or []:
            p = Path(str(pfad))
            kandidat = p.parent if p.name.lower().endswith((".gguf", ".safetensors")) else p
            if not kandidat.is_dir():
                continue
            try:
                modelldateien = any(x.suffix.lower() in (".gguf", ".safetensors")
                                    for x in kandidat.iterdir() if x.is_file())
            except OSError:
                continue
            if modelldateien:
                ordner.add(str(kandidat))
    for kandidat in (strata_io.HOME / "models", strata_io.HOME / ".local/share/strata/models"):
        if kandidat.is_dir():
            ordner.add(str(kandidat))
    return sorted(ordner)


def modell_fonde_lesen(installriert: list[dict] | None = None) -> dict:
    """Die Funde der gewählten Modellordner (see `strata_io.model_funde`), höchstens einmal je
    Viertelstunde und immer dann neu gescannt, wenn sich die Ordnerliste geändert hat. What the
    install records and the home folder already name (the auto list) is searched just as well —
    on a fresh PC that is the folder Strata set up by itself."""
    ordner = list(dict.fromkeys(strata_io.modell_ordner_lesen()
                                + modell_ordner_auto(installriert or
                                                     strata_io.models_installed())))
    wenn = (MODELLFONDE["stand"] is not None and MODELLFONDE["ordner"] == ordner
            and time.time() - MODELLFONDE["zeit"] < 900)
    if not wenn:
        menue = models_menu_cached()
        try:
            MODELLFONDE["stand"] = strata_io.model_funde(ordner, menue)
        except Exception as exc:                            # noqa: BLE001 - page keeps working
            MODELLFONDE["stand"] = {"funde": [], "uebersprungen": 0,
                                    "fehler": f"{type(exc).__name__}: {exc}"}
        MODELLFONDE["ordner"] = ordner
        MODELLFONDE["zeit"] = time.time()
    return MODELLFONDE["stand"] or {"funde": [], "uebersprungen": 0}


def _inspect_zustand(name: str) -> dict:
    """Stratas Gesundheitsauskunft zu einem Modell, höchstens einmal je Viertelstunde gefragt."""
    eintrag = INSPECT.get(name)
    if eintrag and time.time() - eintrag["zeit"] < INSPECT_ALT:
        return eintrag["stand"]
    stand = strata_io.models_inspect(name)
    INSPECT[name] = {"zeit": time.time(), "stand": stand}
    return stand


def _baut_name(spec: dict, bau: str) -> list[str]:
    """Die Modellnamen, die ein Installationsdatensatz für eine Family und Baugröße trägt."""
    name, tag = str(spec.get("name") or ""), str(spec.get("tag") or "")
    kandidaten = []
    if name:
        kandidaten.append(f"{name}-{bau.lower()}")
    if tag:
        kandidaten.append(f"{tag}{bau.lower()}")
    return kandidaten


def _familie_bau_fuer(name: str) -> tuple[str, str, str]:
    """Familie, Bau-Größe und Weg eines installierten Modellnamens aus dem Menü: der längste
    Menü-Kandidat, der dem Namen vorangestellt ist (dasselbe Muster wie `_baut_name`). Leere
    Felder, wenn das Menü den Namen nicht führt — dann entscheidet keine Katalog-Prüfung."""
    text = str(name or "")
    best = ("", "", "", "")          # (kandidat, familie, baugroesse, weg)
    for schluessel, spec in models_menu_cached().items():
        name_p, tag = str(spec.get("name") or ""), str(spec.get("tag") or "")
        for bau in spec.get("bauten") or []:
            groesse = str(bau.get("size") or "")
            kandidaten = ([f"{name_p}-{groesse.lower()}"] if name_p else []) + \
                         ([f"{tag}{groesse.lower()}"] if tag else [])
            for kandidat in kandidaten:
                ruhe = text[len(kandidat):]
                if (text.startswith(kandidat) and (not ruhe or ruhe[0] in "-_.")
                        and len(kandidat) > len(best[0])):
                    best = (kandidat, schluessel, groesse, str(bau.get("weg") or ""))
    return best[1], best[2], best[3]


def models_state() -> dict:
    """Alles für die Modellseite: Familien mit ihren Baugrößen und ihren Quellen, was installiert
    ist (dank `strata models inspect` auch: defekt oder noch brauchbar), der Einstands-Lauf und
    der freie Platz auf der Platte der Modellordner. Defekte und Nicht-Ausgewähltes stehen
    zusätzlich gesammelt in `defekt` und `andere`."""
    menue = models_menu_cached()
    installiert = strata_io.models_installed()
    scan = modell_fonde_lesen(installriert=installiert)
    funde = [dict(f) for f in scan.get("funde") or []]
    #: Files an install record already covers count as installed for the found list too.
    Deckblatt = {Path(p).name for datensatz in installiert for p in datensatz.get("pfade") or []}
    Fondkarte: dict[tuple[str, str], dict] = {}
    for fond in funde:
        if any(datei in Deckblatt for datei in fond.get("dateien") or []):
            fond["installiert"] = True
        if fond.get("familie") and not fond.get("installiert"):
            Fondkarte.setdefault((str(fond["familie"]), str(fond["modell"])), fond)
    andere_namen: dict[str, dict] = {}     # Modellname -> {familie, modell, weg, defekt}
    #: the table's better knowledge per build (31.12.2026, user: the Models page offers the
    #: update later too — the chip, the update and the second-folder way live on the row)
    aktualisierungen = {(str(e.get("familie")), str(e.get("modell"))): e
                        for e in model_updates().get("modelle") or []}
    #: the helper's own list of known cases (31.12.2026, user: the case is known exactly —
    #: no guessing). The Models page keeps its buttons even after the one-time hint was
    #: answered, and for a model that runs from its cut view the table check says nothing
    faelle = {(str(f["familie"]), str(f["modell"]).lower()): f for f in update_faelle(False)}
    familien = []
    for schluessel, spec in sorted(menue.items(), key=lambda e: str(e[1].get("title") or e[0])):
        bauten = []
        for bau in spec.get("bauten") or []:
            eintrag = dict(bau)
            gefunden = None
            for kandidat in _baut_name(spec, str(bau.get("size") or "")):
                for datensatz in installiert:
                    name = str(datensatz["modellname"])
                    # equal, or a suffix like "-v31" behind the candidate — but not another size
                    # whose name merely continues the candidate (IQ3_S and IQ3_XXS in one).
                    ruhe = name[len(kandidat):]
                    if name.startswith(kandidat) and (not ruhe or ruhe[0] in "-_."):
                        gefunden = datensatz
                        break
                if gefunden:
                    break
            if gefunden:
                eintrag["installiert"] = gefunden["modellname"]
                eintrag["bytes"] = gefunden["gesamt_bytes"]
                meta = aktualisierungen.get((schluessel, str(bau.get("size") or "")))
                fall = faelle.get((schluessel, str(bau.get("size") or "").lower()))
                if fall:
                    # the helper knows this build exactly: the folders that still hold the
                    # older revision are named only once the model runs the newer one, so
                    # the page can ask about freeing them
                    ordner_alt = (sorted({str(Path(pfad).parent) for pfad in fall["alt_dateien"]})
                                  if fall.get("aktuell") else [])
                    meta = {**(meta or {}), "bytes": int(fall["neue_bytes"]),
                            "dateien": list(fall["dateien"]), "ordner": "",
                            "alt_ordner": ordner_alt, "aktuell": bool(fall.get("aktuell")),
                            "fall_id": str(fall["id"]),
                            "uebernehmen": bool(fall["uebernehmen"]),
                            "alt_bytes": int(fall["alt_bytes"]),
                            "alt_dateien": list(fall["alt_dateien"]),
                            "neu_dateien": list(fall["neu_dateien"]),
                            "teil_bytes": int(fall["teil_bytes"] or 0),
                            "teil_ordner": str(fall["teil_ordner"] or ""),
                            "teil_am": float(fall["teil_am"] or 0.0)}
                if meta:
                    eintrag["update"] = {"bytes": int(meta.get("bytes") or 0),
                                         "dateien": list(meta.get("dateien") or []),
                                         "ordner": str(meta.get("ordner") or ""),
                                         "alt_ordner": list(meta.get("alt_ordner") or []),
                                         "aktuell": bool(meta.get("aktuell")),
                                         "fall_id": str(meta.get("fall_id") or ""),
                                         "uebernehmen": bool(meta.get("uebernehmen")),
                                         "alt_bytes": int(meta.get("alt_bytes") or 0),
                                         "alt_dateien": list(meta.get("alt_dateien") or []),
                                         "neu_dateien": list(meta.get("neu_dateien") or []),
                                         "teil_bytes": int(meta.get("teil_bytes") or 0),
                                         "teil_ordner": str(meta.get("teil_ordner") or ""),
                                         "teil_am": float(meta.get("teil_am") or 0.0)}
                andere_namen[str(gefunden["modellname"])] = {"familie": schluessel,
                                                             "modell": str(bau.get("size") or ""),
                                                             "weg": str(bau.get("weg") or "strata"),
                                                             "defekt": None}
            else:
                fond = Fondkarte.get((schluessel, str(bau.get("size") or "")))
                if fond:      # the family row shows: a file for this build stands on the disk
                    eintrag["gefunden"] = {"ordner": str(fond["ordner"]),
                                           "bytes": int(fond.get("bytes") or 0)}
            bauten.append(eintrag)
        familien.append({"schlussel": schluessel, "titel": str(spec.get("title") or schluessel),
                         "by": str(spec.get("by") or ""), "about": str(spec.get("about") or ""),
                         "hf": list(spec.get("hf") or []), "bauten": bauten})

    defekte = []
    # Die fremden Paket-Referenzen aller Modelle in einem Durchgang — je Modell die
    # Config-Liste neu zu lesen, kostet auf der Seite zwanzig Sekunden (27.12.2026).
    fremde_packs = strata_io.alle_pack_ordner()
    for datensatz in installiert:
        name = str(datensatz["modellname"])
        zuordnung = andere_namen.get(name)
        gruende, teile = [], []
        if datensatz.get("fehlend"):
            gruende.append(language.t("helper.model_paths_missing",
                                      values={"zahl": datensatz["fehlend"]}))
        # Die Paket-Metadaten auf dem Laufwerk kennen manchmal Pfade von einem anderen System
        # (anderer Mountpunkt, umgezogener Ordner) — die Größenprüfung sieht das nicht.
        packs = fremde_packs.get(name) or {}
        if packs:
            gruende.append(language.t("helper.model_pack_foreign",
                                      values={"zahl": sum(len(w) for w in packs.values())}))
        # Zeigt die Config auf eine vorhandene, aber falsche Hauptdatei (Größe/Prüfumme weicht vom
        # Katalog ab), meldet das die Größenprüfung nicht — die Datei existiert ja. Der Katalog ist
        # die Richtschnur: er führt sie als Defekt, damit der Reparatiren-Kopf die echte Datei holt.
        if (zuordnung and str(zuordnung.get("weg") or "") in ("strata", "strata_name")
                and strata_io.haupt_datei_abweichung(name, str(zuordnung["familie"]),
                                                     str(zuordnung["modell"]))):
            falsch = strata_io.haupt_datei_abweichung(name, str(zuordnung["familie"]),
                                                      str(zuordnung["modell"]))
            gruende.append(language.t("helper.model_haupt_datei_falsch",
                                      values={"datei": Path(str(falsch[0])).name}))
        # die Inspektion hört, was die Größenprüfung nicht sieht: fehlende Engine, alte Teile.
        stand = _inspect_zustand(str(datensatz.get("id") or name)) if (
            datensatz.get("fehlend") or not zuordnung or
            str((zuordnung or {}).get("weg") or "") in ("alt", "datei")) else {}
        modell = stand.get("model") or {}
        if stand.get("fehler"):
            gruende.append(language.t("helper.model_inspect_failed"))
        elif stand.get("ok") is False and not modell:
            grund = str(((stand.get("error") or {}).get("message")) or "")
            gruende.append(grund or language.t("helper.model_inspect_failed"))
        if str(modell.get("component_status") or "") not in ("", "present"):
            gruende.append(language.t("helper.model_components_broken",
                                      values={"status": modell.get("component_status")}))
            for fehl in modell.get("missing") or []:
                teile.append(f'{fehl.get("part", "?")} — {fehl.get("file", "?")}'
                             f' ({fehl.get("status", "?")})')
        defekt = bool(gruende or teile)
        if zuordnung is not None:
            zuordnung["defekt"] = {"gruende": gruende, "teile": teile} if defekt else None
        if defekt:
            reparierbar = None
            if zuordnung and str(zuordnung.get("weg") or "") in ("strata", "strata_name"):
                reparierbar = {"familie": zuordnung["familie"], "modell": zuordnung["modell"]}
            fehl_bytes = 0
            if reparierbar:
                # die Rückfrage des Reparatiren-Kopfs nennt die Download-Größe (29.12.2026,
                # Benutzer: „will der was runterladen und sagt mir nicht, wie groß")
                try:
                    orte = list(dict.fromkeys(str(Path(str(p)).parent)
                                              for p in datensatz.get("pfade") or []))
                    vergleich = tabelle.abgleich(tabelle.laden(str(reparierbar["familie"])),
                                                 str(reparierbar["modell"]), orte)
                    fehl_bytes = sum(int(f.get("bytes") or 0)
                                     for f in vergleich.get("fehlt") or [])
                except Exception:                    # noqa: BLE001 - ohne Größe trotzdem heilbar
                    fehl_bytes = 0
            defekte.append({"modellname": name, "groessen": datensatz.get("gesamt_bytes"),
                            "gruende": gruende, "teile": teile, "reparat": reparierbar,
                            "fehl_bytes": fehl_bytes,
                            "pfad_reparat": bool(packs) or bool(datensatz.get("fehlend"))})
    andere = []
    for datensatz in installiert:
        name = str(datensatz["modellname"])
        if name in {str(f["modellname"]) for f in defekte}:
            continue
        if name not in andere_namen:
            andere.append(datensatz)
    # die Familienzeilen bekommen denselben Defektstand wie die Defektkarte unten
    defekt_namen = {str(e["modellname"]): e for e in defekte}
    for karte in familien:
        for bau in karte["bauten"]:
            if bau.get("installiert") in defekt_namen:
                bau["defekt"] = defekt_namen[str(bau["installiert"])]

    frei = 0
    anker = ([Path(p) for p in reversed(strata_io.modell_ordner_lesen())]
             + [Path(str(p)).parent for datensatz in installiert for p in datensatz.get("pfade") or []])
    anker += [strata_io.HOME / "models", strata_io.HOME]
    for pfad in anker:
        try:
            frei = shutil.disk_usage(str(pfad)).free
            break
        except OSError:
            continue
    return {"familien": familien, "andere": andere, "defekt": defekte, "freier_platz": frei,
            "heim": str(strata_io.HOME),
            "modell_ordner": strata_io.modell_ordner_lesen(), "funde": funde,
            "scan_uebersprungen": int(scan.get("uebersprungen") or 0),
            "install": {feld: INSTALL[feld] for feld in
                        ("laufend", "familie", "modell", "titel", "meldung", "status",
                         "fortschritt", "fertig_am", "beginn_am", "pausiert", "gguf_dir")},
            "protokoll": INSTALL["protokoll"]}


def _fond_haelt_hauptdatei(ordner: str, familie: str, modell: str) -> bool:
    """True, wenn der Fundordner die Hauptdatei dieses Baus wirklich enthält.

    Der Fond-Scanner erkennt ein Modell an Größe und gemeinsamen Worten ("35b"/"a3b" + "Q6_K"),
    nicht am Namen: so hält er eine Qwen3.6-Datei für Ornith Q6_K (29.12.2026, Benutzer — die
    Reparatur der Ornith-Config richtete aus dem Qwen-Ordner ein und lud die echte Ornith nie).
    Der Katalog ist die Richtschnur: fehlt die Hauptdatei des Baus im Ordner (`tabelle.
    ordner_pruefen` meldet sie als fehlend), ist der Fund eine fremde Datei — die Reparatur muss
    herunterladen, statt aus dem Ordner einzurichten. Eine unbekannte Tabelle hält den alten Weg."""
    stand = tabelle.ordner_pruefen(tabelle.laden(familie), modell, ordner)
    if not stand:
        return True
    return not any(str(f.get("art") or "") == "haupt" for f in (stand.get("fehlt") or []))


def _install_ziele(familie: str, modell: str) -> tuple[str, str]:
    """Wo die Installation liest und schreibt, wenn der Knopf ohne eigenen Ordner gedrückt wird.
    Stehen die Dateien im gewählten Modellordner, wird daraus eingerichtet --gguf-dir, nichts
    wird nachgeladen) — auch dann, wenn ein Installationsdatensatz existiert: ohne den Ordner
    würde setup die fehlenden Teile in seinen Standardordner nachladen, obwohl sie längst
    dastehen. Die Vorbereitungsdateien, die setup daneben schreibt, kommen in denselben
    gewählten Ordner, nicht auf die Systempartition. Ein Datensatz ohne Funddateien repariert
    an seinen Pins — ohne jeden Ordner. Steht das Modell nirgends: das neue Modell kommt in den
    ersten gewählten Modellordner — was oben angegeben ist, zählt immer zuerst."""
    spec = models_menu_cached().get(familie) or {}
    kandidaten = set(_baut_name(spec, modell))
    record = any(str(d.get("modellname") or "") in kandidaten for d in strata_io.models_installed())
    gewaehlt = strata_io.modell_ordner_lesen()
    ziel = str(gewaehlt[0]) if gewaehlt else ""
    for fond in modell_fonde_lesen().get("funde") or []:
        if str(fond.get("familie") or "") == familie and str(fond.get("modell") or "") == modell:
            # Der Fundordner ist immer erstens lesenswert (nichts wird nachgeladen) und
            # zweitens auch beim Reparieren eines gemeldeten Modells die richtige Quelle:
            # sonst lädt setup die fehlenden Teile in seinen Standardordner, obwohl dieselben
            # Dateien im angegebenen Modellordner schon dastehen (26.12.2026, Benutzer).
            # Aber der Scanner irrt beim Namen: hält der Ordner die Katalog-Hauptdatei nicht,
            # ist er eine fremde Datei (Qwen3.6 für Ornith) — nicht einrichten, nachladen.
            if _fond_haelt_hauptdatei(str(fond.get("ordner") or ""), familie, modell):
                return str(fond.get("ordner") or ""), ziel
    if record:
        return "", ""
    return "", ziel


def _install_befehl(familie: str, modell: str, gguf_dir: str, models_dir: str) -> list[str]:
    """Der Befehl für den Einstands-Lauf: mit Ordner aus dem Fund richtet setup die vorhandenen
    Dateien ein (--gguf-dir); ohne Fund lädt er in den gewählten Modellordner (--models-dir).
    Das `--no-start` hält setup davon ab, nach der Reparatur selbst den Server zu starten —
    läuft hier schon ein Modell, wäre der zweite Start Fehler 2 und der Reparaturlauf bricht ab
    (Benutzerweg, 26.12.2026). Der Tuner startet das Modell ohnehin über die Knöpfe der Seite."""
    befehl = strata_io.strata_command() + ["install", "--family", familie,
                                            "--model", modell, "--yes", "--no-start"]
    if gguf_dir:
        befehl += ["--gguf-dir", gguf_dir]
    if models_dir:
        befehl += ["--models-dir", models_dir]
    return befehl


def _setup_ordner_pruefen(familie: str, modell: str, gguf_dir: str) -> dict:
    """Der Ordner sagt es nicht, die Datei selbst: `strata models import … --plan` nennt die
    Baugröße, die die Dateien wirklich sind. Ist es eine andere Feinheit mit sonst
    übereinstimmendem Grund — UkisAI-… gegen … — als die gerade gewählte, hilft die
    Meldung mit dem richtigen Zeilenvorschlag. Sonst darf setup wie gewünscht laufen."""
    plan = strata_io.models_import_plan(gguf_dir)
    waehler = plan.get("candidate_selection") or {}
    if not isinstance(waehler, dict):
        return {}
    wahl, wahlfamilie = str(waehler.get("model") or ""), str(waehler.get("family") or "")
    if not wahl or wahlfamilie != familie or wahl == modell:
        return {}
    grundgleich = (wahl.lower().endswith("-" + modell.lower())
                   or modell.lower().endswith("-" + wahl.lower()))
    if not grundgleich:
        return {}        # der Ordner vertritt einen ganz anderen Typ: setup findet sich zurecht
    return {"fehler": language.t("helper.setup_other_build",
                                 values={"ordner": gguf_dir, "werklich": wahl, "gewaehlt": modell})}


def _models_ziel(models_dir: str, familie: str) -> str:
    """Stratas Zielordner für ein vorgegebenes Modellordner-Ziel: `setup` schreibt in
    `<models-dir>/<familie>/…`, nennt also die Modellebene über dem Familienordner. Die
    Update-Knöpfe nennen den Ordner, in dem die Datei steht (der Familienordner heisst bei
    einer eigenen Aufstellung auch `<hersteller>-<familie>`) — dieser Pfad wird hier auf
    dieselbe Ebene gebracht. Ohne erkennbaren Familienordner bleibt der genannte Ordner
    stehen; dann gilt wie bei jedem andern Knopf die Regel des leeren Zieles nicht."""
    ordner = Path(str(models_dir or ""))
    if not str(models_dir or "").strip():
        return ""
    for kandidat in (ordner, *ordner.parents):
        # the family folder itself, or the person's own `<hersteller>-<familie>` folder
        name = kandidat.name.lower()
        if name == familie or name.endswith(f"-{familie}"):
            return str(kandidat.parent)
    return str(ordner)


def install_start(familie: str, modell: str, gguf_dir: str = "", *,
                  trotz_download: bool = False, models_dir: str = "") -> dict:
    """`strata install --family … --model … --yes` anstoßen (auch als Reparatur eines defekten
    Modells: Strata prüft die vorhandenen Dateien an ihren Pins und lädt nur die fehlenden
    nach); mit `gguf_dir` wird dasselbe Setup aus einem eigenen Ordner gebaut — die Dateien,
    die schon dastehen, werden erkannt, nichts wird nachgeladen. Ein `models_dir` von außen
    setzt das Ziel des Nachladens: die Datei-Erneuerung holt die neue Fassung in den Ordner,
    in dem das Modell selbst steht, und der Weg „neue Fassung neben der alten" legt die
    bytegleichen Dateien zuerst dorthin (31.12.2026). Stand und Protokoll liest
    die Modellseite, der Kopf der Optionsseite zeigt denselben Lauf, egal auf welcher Seite
    man steht."""
    menue = models_menu_cached()
    spec = menue.get(familie)
    if not isinstance(spec, dict):
        return {"fehler": language.t("helper.model_family_unknown", values={"familie": familie})}
    gewahlt = next((b for b in spec.get("bauten") or [] if str(b.get("size") or "") == modell),
                   None)
    if gewahlt is None:
        return {"fehler": language.t("helper.model_build_unknown", values={"modell": modell})}
    models_dir = str(models_dir or "").strip()
    if models_dir and not Path(models_dir).is_dir():
        return {"fehler": f"folder is gone: {models_dir}"}
    grund = _models_ziel(models_dir, familie)
    # `setup` writes at `<models-dir>/<family>`; the update buttons name the folder the
    # file stands in, so the shared files go beside the folder setup will read
    neben = str(Path(grund) / familie) if grund and grund != models_dir else ""
    models_dir = grund
    if not gguf_dir:
        if trotz_download:
            if models_dir:
                pass     # the caller names the target: the update downloads right there
            else:
                # Das Angebot nach einem gestoppten Setup: Strata lädt selbst herunter — in den
                # ersten gewählten Modellordner, nicht in den Fundordner. Das ist Stratas eigener
                # Rat aus der eigenen Meldung („drop --gguf-dir to download it“), und der
                # Fundordner würde sonst sofort wieder abbrechen (Benutzer, 28.12.2026: Setup
                # stoppt bei fehlender Shard, ohne etwas anzubieten).
                gewaehlt = strata_io.modell_ordner_lesen()
                models_dir = str(gewaehlt[0]) if gewaehlt else ""
        else:
            gguf_dir, models_dir = _install_ziele(familie, modell)
    if str(gewahlt.get("weg") or "") in ("datei", "alt") and not gguf_dir:
        return {"fehler": language.t("helper.model_no_download", values={"modell": modell})}
    if gguf_dir and not Path(gguf_dir).is_dir():
        return {"fehler": f"folder is gone: {gguf_dir}"}
    if gguf_dir:
        # Was der Ordner wirklich ist, weiß Strata aus dem Dateiinneren: Feinabnahmen
        # tragen den Namen des Grundmodells, ohne es zu sein. Passt der gewählte Typ zum
        # Ordner nicht, hilft die Meldung weiter, statt setup mit unverständlichen
        # Fehlermeldungen ("shard missing") laufen zu lassen.
        antwort = _setup_ordner_pruefen(familie, modell, gguf_dir)
        if antwort:
            return antwort
    if INSTALL["laufend"]:
        return {"fehler": language.t("helper.install_running_already",
                                     values={"titel": INSTALL["titel"]})}
    _install_daten_loeschen()   # ein frischer Lauf beginnt: der alte Pause-Merkzettel ist hinfällig
    _zuletzt_schreiben(unterbrochen=True)   # bricht der Helfer hier ab, findet der nächste Start den Stand
    INSTALL.update({"laufend": True, "familie": familie, "modell": modell,
                    "titel": f"{spec.get('title') or familie} · {modell}",
                    "protokoll": "", "meldung": "", "status": None, "fortschritt": None,
                    "fertig_am": 0.0, "beginn_am": time.time(), "pausiert": False,
                    "gguf_dir": gguf_dir, "models_dir": models_dir})
    try:
        threading.Thread(target=_install_run,
                         kwargs={"familie": familie, "modell": modell, "gguf_dir": gguf_dir,
                                 "models_dir": models_dir, "shared_dir": neben},
                         daemon=True).start()
    except Exception as exc:  # noqa: BLE001 - a failed start must not leave a permanent run state
        INSTALL.update({"laufend": False, "status": -1,
                        "meldung": language.t("helper.install_aborted", values={"exc": exc})})
        return {"fehler": INSTALL["meldung"]}
    return {"ok": True, "laufend": True}


def install_pause() -> dict:
    """Den laufenden Einstands-Lauf anhalten: der Prozess wird beendet, die halbfertigen
    Dateiteile bleiben stehen — Resume startet denselben Befehl und Strata setzt den Download
    bei den vorhandenen Teilen fort. Ein Neustart danach ist sicher (Benutzer, 27.12.2026)."""
    if not INSTALL["laufend"]:
        return {"fehler": language.t("helper.install_no_run")}
    INSTALL["pausiert"] = True
    proc = _INSTALL_PROC
    if proc and proc.poll() is None:
        # der Starter ist eine eigene Prozessgruppe: auch sein Downloader-Kind (setup.py)
        # soll beim Pause weg sein — sonst läuft der Download still weiter (27.12.2026)
        strata_io.prozess_anhalten(proc, 15)
    _install_daten_schreiben()   # der Pause steht jetzt auf der Platte — ein Update überlebt sie
    return {"ok": True, "pausiert": True}


def install_resume() -> dict:
    """Den angehaltenen Lauf weitersagen: derselbe Befehl, dieselben Ordner — die halben
    Dateien im Zielordner bleiben stehen und werden weitergefüllt."""
    if INSTALL["laufend"]:
        return {"fehler": language.t("helper.install_running_already",
                                     values={"titel": INSTALL["titel"]})}
    if not INSTALL.get("pausiert"):
        return {"fehler": language.t("helper.install_no_run")}
    return install_start(str(INSTALL.get("familie") or ""), str(INSTALL.get("modell") or ""),
                         str(INSTALL.get("gguf_dir") or ""))


def _install_daten_schreiben() -> None:
    """Den angehaltenen Lauf als Datei merken, damit der Resume-Knopf auch nach einem
    Helfer-Neustart (Update) weitermacht. Nur die Felder, die Resume braucht; die Meldung setzt
    der Lesevorgang. Scheitern beim Schreiben ist egal — ohne Datei gilt schlicht „nichts aktiv"."""
    try:
        INSTALL_DATEN.parent.mkdir(parents=True, exist_ok=True)
        INSTALL_DATEN.write_text(json.dumps({
            "familie": INSTALL.get("familie") or "", "modell": INSTALL.get("modell") or "",
            "titel": INSTALL.get("titel") or "", "gguf_dir": INSTALL.get("gguf_dir") or "",
            "models_dir": INSTALL.get("models_dir") or "", "zeit": time.time()},
            ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _install_daten_loeschen() -> None:
    """Den Merkzettel entfernen: der Lauf ist fertig, fehlgeschlagen, neu gestartet oder per
    Resume weitergegangen — eine fehlende Datei heißt auf der Seite „nichts aktiv"."""
    try:
        INSTALL_DATEN.unlink()
    except OSError:
        pass


def _zuletzt_schreiben(*, unterbrochen: bool = False) -> None:
    """Vom Lauf auf der Platte zurückbehalten: Titel, Stand, Meldung und der Schwanz des
    Protokolls. Die Modelleseite zeigt das, bis ein neuer Lauf anfängt — ein Update, das
    halb stehen blieb, durfte bisher nichts zurücklassen (31.12.2026, Benutzer: „keine
    Rückmeldung"). `unterbrochen` setzt der Start: endet der Helfer mitten im Lauf, findet
    der nächste Start diesen Stand und sagt es."""
    try:
        ZULETZT_DATEN.parent.mkdir(parents=True, exist_ok=True)
        ZULETZT_DATEN.write_text(json.dumps({
            "familie": str(INSTALL.get("familie") or ""),
            "modell": str(INSTALL.get("modell") or ""),
            "titel": str(INSTALL.get("titel") or ""),
            "status": INSTALL.get("status"),
            "meldung": str(INSTALL.get("meldung") or ""),
            "protokoll": "\n".join(str(INSTALL.get("protokoll") or "").splitlines()[-12:]),
            "unterbrochen": bool(unterbrochen),
            "am": time.time()}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _zuletzt_lesen() -> None:
    """Beim Helfer-Start: der letzte Lauf, damit die Seite nicht schweigt. Ein Lauf, der beim
    Helfer-Neustart mitten inne stand, meldet das; ein beendeter meldet seine eigene Antwort.
    Ein noch angehaltener Lauf (Resume-Knopf) überdeckt das."""
    try:
        stand = json.loads(ZULETZT_DATEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(stand, dict) or not str(stand.get("familie") or ""):
        return
    if INSTALL.get("laufend") or INSTALL.get("pausiert"):
        return
    titel = str(stand.get("titel") or f"{stand.get('familie')} · {stand.get('modell')}")
    meldung = str(stand.get("meldung") or "")
    if stand.get("unterbrochen"):
        meldung = language.t("helper.install_interrupted", values={"titel": titel})
    INSTALL.update({"laufend": False, "familie": str(stand["familie"]),
                    "modell": str(stand["modell"]), "titel": titel,
                    "protokoll": str(stand.get("protokoll") or ""), "meldung": meldung,
                    "status": stand.get("status"), "fortschritt": None,
                    "fertig_am": float(stand.get("am") or 0.0), "beginn_am": 0.0,
                    "pausiert": False})


def _install_daten_wiederherstellen() -> None:
    """Beim Helfer-Start: liegt die Datei, den angehaltenen Lauf in `INSTALL` zurückholen, damit
    die Models-Seite ihn mit Resume-Knopf zeigt. Liegt sie nicht (oder taugt sie nichts), bleibt
    `INSTALL` leer — die Seite sagt dann, es sei nichts aktiv."""
    try:
        stand = json.loads(INSTALL_DATEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    familie, modell = str(stand.get("familie") or ""), str(stand.get("modell") or "")
    if not familie or not modell:
        _install_daten_loeschen()
        return
    titel = str(stand.get("titel") or f"{familie} · {modell}")
    zeit = float(stand.get("zeit") or 0.0)
    INSTALL.update({"laufend": False, "familie": familie, "modell": modell, "titel": titel,
                    "protokoll": "", "meldung": language.t("helper.install_paused",
                                                           values={"titel": titel}),
                    "status": None, "fortschritt": None, "fertig_am": zeit, "beginn_am": zeit,
                    "pausiert": True, "gguf_dir": str(stand.get("gguf_dir") or ""),
                    "models_dir": str(stand.get("models_dir") or "")})


#: Was setup sagt, wenn eine gefundene Datei nicht die veröffentlichte ist (Größen- oder
#: SHA-256-Abweichung, die Meldung steht im Protokoll). Der Tuner lädt dann nach statt stehen
#: zu bleiben: „gefunden" darf nie heißen, Name und Größe genommen zu haben — die Prüfsumme
#: muss stimmen (26.12.2026, Benutzer).
VERWERFUNG_MERKMALE = ("does not match the pinned SHA-256",
                       "does not match the published file",
                       "the published file is")


def _setup_verwirft_datei(protokoll: str) -> bool:
    """Ja, wenn setup die Datei aus dem Ordner verworfen hat: andere Größe oder abweichende
    SHA-256 gegen das veröffentlichte Paket. Ein vollständiges Feinabnahme-GGUF lässt setup
    dagegen laufen (Stratas Regel: Feinabnahmen sind immer anders als ihre Veröffentlichung) —
    daran erkennt die Prüfung die zwei Warnungswege („uses it as it is“) und lädt nicht nach."""
    if "uses it as it is" in protokoll:
        return False
    return any(m in protokoll for m in VERWERFUNG_MERKMALE)


def _tabelle_ordner_note(familie: str, modell: str, gguf_dir: str) -> str:
    """Der Vorcheck für setup aus eigenem Ordner: die Tabelle kennt den Soll-Zustand des
    Baus. Fehlende Dateien nennen das HF-Repo, abweichende melden Grund (Größe, Prüfumme
    aus dem Marker) — die Zeilen stehen im Protokoll, bevor setup sich verhakt."""
    daten = tabelle.laden(familie)
    if not daten:
        return ""
    bericht = tabelle.ordner_pruefen(daten, modell, gguf_dir)
    #: a cut view counts as its shards: the folder is complete for this build (30.12.2026)
    if not bericht or (bericht["da"] + len(bericht.get("not_needed") or []) >= bericht["ganz"]
                       and not bericht["fehlt"] and not bericht["abweichungen"]):
        return ""
    zeilen = [language.t("helper.install_tabelle_ordner",
                         values={"da": bericht["da"], "ganz": bericht["ganz"]})]
    for satz in bericht["fehlt"]:
        zeilen.append(language.t("helper.install_tabelle_fehlt",
                                 values={"datei": satz["name"], "hf": satz["hf"] or "?"}))
    for satz in bericht["abweichungen"]:
        zeilen.append(language.t("helper.install_tabelle_abweichung",
                                 values={"datei": satz["name"], "grund": satz["grund"]}))
    return "\n".join(zeilen)


def nach_install_pruefung(familie: str, modell: str, notify) -> None:
    """Nach gelungener Installation die eigene Kontrolle (29.12.2026, Benutzer: erst
    installieren, dann schauen, ob eine Config vorliegt — und ob sie die Mindest-
    voraussetzungen der Engine hält; wenn nicht, wird sie gesetzt). Abgelehnte Zahlen
    werden auf die bewährten Werte gestellt, Flag-Dopplungen gelöst und die Datei
    zurückgeschrieben; jede Regelmeldung steht im Installationsprotokoll. Eine Config
    fehlt: gemeldet, sie entsteht erst mit dem ersten Start."""
    name = f"{str(familie)}-{str(modell).lower()}"
    dateien: list[str] = []
    try:
        configs = list(strata_io.RUN_FOLDER.glob("*.json")) + \
            list(strata_io.INSTALL_FOLDER.glob("strata-*.json"))
    except OSError:
        configs = []
    for cfg in configs:
        try:
            daten = strata_io.read_config(cfg)
        except (OSError, ValueError):
            continue
        model = str(daten.get("model_name") or "").lower()
        if model == name or cfg.stem.removeprefix("strata-").lower() == name:
            dateien.append(str(cfg))
    if not dateien:
        notify(language.t("helper.install_pruefung_ohne"))
        return
    for pfad in dateien:
        try:
            daten = strata_io.read_config(pfad)
            meldungen = (strata_io.heal_dopplungen(daten) + strata_io.heal_grenzen(daten)
                         + strata_io.heal_foreign_flags(daten) + strata_io.heal_parallel_slots(daten))
            if meldungen:
                strata_io.write_config(daten)
                for zeile in meldungen:
                    notify(zeile)
            stand = strata_io.start_check(pfad)
            regeln = [f for f in stand.get("prüfung") or []
                      if f.get("art") in ("regeln", "flags")
                      and f.get("befund") in ("fehler", "warnung")]
            for fund in regeln:
                notify(language.t("helper.install_pruefung_fund",
                                  values={"datei": Path(pfad).name,
                                          "text": str(fund.get("text") or "")}))
            if not meldungen and not regeln:
                notify(language.t("helper.install_pruefung_ok", values={"datei": Path(pfad).name}))
        except (OSError, ValueError):
            continue


def _install_run(*, familie: str, modell: str, gguf_dir: str = "", models_dir: str = "",
                 shared_dir: str = "") -> None:
    """Den Einstands-Lauf beim Terminal mitlesen: jede Zeile ins Protokoll, die Prozentzahl in
    den Fortschritt. Strata schreibt seinen Download-Fortschritt mit \r — im Textmodus werden
    daraus eigene Zeilen, und die letzte Fortschrittszeile hält im Protokoll nur eine Zeile.
    Verwirft setup die gefundene Datei (Prüfsumme oder Größe weichen ab), läuft der Befehl ein
    Mal ohne Ordner nach — herunterladen statt den Fund zu erzwingen."""
    lines: list[str] = []
    fortschritt_letzte = False
    global _INSTALL_PROC

    def notify(zeile: str) -> None:
        nonlocal fortschritt_letzte
        if fortschritt_letzte and lines:
            lines[-1] = zeile
        else:
            lines.append(zeile)
            if len(lines) > 300:
                del lines[:len(lines) - 300]
        fortschritt_letzte = False
        INSTALL["protokoll"] = "\n".join(lines)

    try:
        status = None
        if gguf_dir:
            notiz = _tabelle_ordner_note(familie, modell, gguf_dir)
            if notiz:
                notify(notiz)
        # was ein andrer Bau derselben Familie bytegleich hat, steht schon da: vor dem
        # Setup in den Zielordner legen — die Tabelle entscheidet mit den Prüfummen
        # (29.12.2026, Benutzer: geteilte Shards und mmproj-Dateien nicht doppelt laden)
        if models_dir:
            such = list(dict.fromkeys(strata_io.modell_ordner_lesen()
                                      + modell_ordner_auto(strata_io.models_installed())))
            if gguf_dir and gguf_dir not in such:
                such.insert(0, gguf_dir)
            for satz in strata_io.gemeinsame_dateien(familie, modell, shared_dir or models_dir,
                                                    such):
                notify(language.t("helper.install.gemeinsam_geholt",
                                  values={"datei": satz["name"], "ort": satz["von"],
                                          "weg": satz["weg"],
                                          "groesse": f"{satz['bytes'] / 1e9:.1f} GB"}))
        for versuch in (1, 2):
            befehl = _install_befehl(familie, modell,
                                     gguf_dir if versuch == 1 else "", models_dir)
            if versuch == 2:
                notify(language.t("helper.install_wrong_file",
                                  values={"titel": INSTALL["titel"]}))
            notify(language.t("helper.install_running", values={"befehl": " ".join(befehl)}))
            proc = subprocess.Popen(befehl, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1,
                                    env=dict(os.environ, PYTHONUNBUFFERED="1"),
                                    start_new_session=True)
            _INSTALL_PROC = proc
            for zeile in proc.stdout:
                zeile = zeile.strip()
                if not zeile:
                    continue
                treffer = re.search(r"(\d+)\s*%", zeile)
                if treffer:
                    # setup.py, progress_figures: „1.23 / 5.04 GB (24%)“ — mit den Zahlen bleibt die
                    # Anzeige am Bildschirm nicht bei Prozent stehen, sondern zeigt GB, Rest und Zeit.
                    groessen = re.search(r"([\d.]+)\s*/\s*([\d.]+)\s*GB", zeile)
                    INSTALL["fortschritt"] = {"prozent": int(treffer.group(1)), "zeile": zeile,
                                              "haben": float(groessen.group(1)) if groessen else None,
                                              "ganz": float(groessen.group(2)) if groessen else None}
                    fortschritt_letzte = True
                notify(zeile)
            status = proc.wait(timeout=4 * 3600)
            if (status == 0 or INSTALL.get("pausiert") or versuch == 2
                    or not gguf_dir or not _setup_verwirft_datei("\n".join(lines))):
                break
        if INSTALL.get("pausiert"):
            # der Pause-Knopf: halbe Dateien bleiben stehen, Resume setzt den Download dort fort
            INSTALL["status"] = None
            INSTALL["meldung"] = language.t("helper.install_paused",
                                            values={"titel": INSTALL["titel"]})
        elif status == 0:
            INSTALL["status"] = 0
            INSTALL["meldung"] = language.t("helper.install_done", values={"titel": INSTALL["titel"]})
            models_refresh()
            try:
                nach_install_pruefung(familie, modell, notify)
            except Exception as exc:  # noqa: BLE001 - die Nachkontrolle soll die Installation aufhalten nicht
                notify(language.t("helper.install_pruefung_fehler", values={"exc": exc}))
        else:
            INSTALL["status"] = status
            INSTALL["meldung"] = language.t("helper.install_failed", values={"zahl": status})
    except (OSError, subprocess.SubprocessError) as exc:
        INSTALL["status"] = -1
        INSTALL["meldung"] = language.t("helper.install_aborted", values={"exc": exc})
    except Exception as exc:  # noqa: BLE001 - the page must always get a terminal state
        INSTALL["status"] = -1
        INSTALL["meldung"] = language.t("helper.install_aborted", values={"exc": exc})
    finally:
        _INSTALL_PROC = None
        INSTALL["laufend"] = False
        INSTALL["fertig_am"] = time.time()
        if not INSTALL.get("pausiert"):
            _install_daten_loeschen()   # fertig oder fehlgeschlagen: kein ausstehender Download mehr
            _zuletzt_schreiben()        # die Antwort bleibt auf der Platte stehen


def models_delete(name: str, bestaetigt: bool) -> dict:
    """Ein Modell löschen lassen: erst nachfragen (der Plan zeigt, was weg wäre), dann löschen.
    Engine-Bestandteile bleiben immer stehen, weil sie mehreren Modellen dienen."""
    report = strata_io.model_loeschen(name, bestaetigt=bool(bestaetigt))
    if bestaetigt and "geloescht" in report:
        models_refresh()
    return report


def model_ordner_aktion(body: dict) -> dict:
    """Der grüne Knopf auf der Modellseite: „Model folders“ — einmal das Ordner-Fenster des
    Systems öffnen und einen Ordner hinzuwählen, jedes Mal einer mehr; entfernen geht auch.
    Die Liste bleibt in den Helfer-Einstellungen über den Neuststart erhalten."""
    aktion = str(body.get("aktion") or "")
    if aktion == "waehlen":
        pfad = strata_io.ordner_dialog()
        if not pfad:
            return {"ok": False, "abgebrochen": True}       # dialog closed without a choice
        ordner = strata_io.modell_ordner_lesen()
        if pfad not in ordner:
            ordner.append(pfad)
        return {"ok": True, "wahl": pfad, "ordner": strata_io.modell_ordner_setzen(ordner)}
    if aktion == "entfernen":
        ordner = [p for p in strata_io.modell_ordner_lesen() if p != str(body.get("pfad") or "")]
        return {"ok": True, "ordner": strata_io.modell_ordner_setzen(ordner)}
    return {"fehler": language.t("helper.update_action", values={"aktion": aktion})}


# --------------------------------------------------------------------------- die Antworten

def update_state() -> dict:
    """Was der Bildschirm über den Update-Stand braucht: Prüfung, Lauf, Protokoll."""
    return {"bericht": UPDATE["bericht"], "pruefung_laeuft": UPDATE["pruefung_laeuft"],
            "laufend": UPDATE["laufend"], "protokoll": UPDATE["protokoll"],
            "meldung": UPDATE["meldung"], "status": UPDATE["status"],
            "geprüft_am": UPDATE["geprüft_am"]}


def last_sweep() -> dict:
    """Der Stand des laufenden Messlaufs, sonst der zuletzt gespeicherte."""
    if sweep.RUNS:
        return list(sweep.RUNS.values())[-1].state()
    state = sweep.last_state()
    if state.get("status") == sweep.Run.STATUS_RUNNING:   # eine abgebrochene Sitzung hinterlässt diesen Stand
        state["status"] = language.t("helper.status_after_restart")
    return state


def beginning() -> dict:
    try:
        pending = strata_io.run_info()
    except Exception:                                        # noqa: BLE001 - die Seite soll auch ohne Terminal laden
        pending = []
    configs = strata_io.configs(EXTRA_FOLDER)
    return {"gruppen": catalog.groups_text(),
            "runden_vorgabe": sweep.ROUNDS_DEFAULT_VALUE,
            "rauschen_warnung": measure.NOISE_WARNING,
            "antwortklassen": {k: {"titel": language.t(t), "text": language.t(x)}
                               for k, (t, x) in catalog.ANSWER.items()},
            "klassen": {class_name: language.t(f"ui.class.{class_name}.long")
                        for class_name in catalog.CLASSES_VALUES},
            "configs": configs,
            #: das Haus dieses Rechners, damit die Seite einen Hauspfad als `~/.…` zeigen kann
            "heim": str(strata_io.HOME),
            "laufende": pending,
            "terminal": " ".join(strata_io.strata_command()),
            "fassung": FASSUNG,
            "sweep": last_sweep(),
            }


def options_for(path: str) -> dict:
    data = strata_io.read_config(path)
    if not isinstance(data.get("args"), list) and not isinstance(data.get("user_args"), list):
        # Eine Datei ohne args ist keine Startdatei: sie hat keine Optionen, und der Tuner darf
        # sie nicht beschreiben (24.12.2026: ein Serving-Profil zeigte 259 leere Zeilen, und
        # Anwenden hätte die Optionen in die Profildatei geschrieben). Gezeigt und geschrieben
        # wird die Startdatei derselben Konfiguration.
        grund = strata_io.config_aus_datei(path)
        ziel = str(grund.get("lauf_config") or "")
        if ziel and ziel != str(path):
            haus = str(grund.get("haus") or "")
            eigen = strata_io.config_for_name(str(grund.get("slug") or "")) if haus and haus != str(strata_io.HOME) else ""
            if eigen:
                # Die gewählte Datei liegt auf einem anderen Laufwerk, aber dieselbe Konfiguration
                # ist hier übernommen: geschrieben wird die eigene Fassung, nie die dort.
                antwort = options_for(eigen)
                antwort["grund_datei"] = str(path)
                antwort["hinweis"] = language.t("helper.config_shows_own",
                                                values={"datei": Path(eigen).name})
                return antwort
            antwort = options_for(ziel)
            antwort["grund_datei"] = str(path)
            antwort["hinweis"] = language.t("helper.config_shows_start",
                                            values={"datei": Path(ziel).name})
            return antwort
        raise ValueError(language.t("helper.config_no_run_file",
                                    values={"datei": Path(str(path)).name}))
    info = strata_io.engine_info(data)
    environment = Environment(family=info["familie"], model_family=info.get("modellfamilie", ""),
                        backend=info["backend"], cards=_cards(data),
                        engine_path=info["pfad"], engine_version=info["version"],
                        vision_program=info["vision_programm"],
                        flags_of_engine=strata_io.akzeptierte_flags(data),
                        umgebung_of_engine=strata_io.akzeptierte_umgebung(data),
                        args=info["args"], env=info["env"], konfig=data)
    # Nur die Optionen des passenden Templates anzeigen: die Vorlage nennt ihre Familien,
    # und eine Option gehört dazu, wenn eine ihrer Familien in der Liste steht. So kommen
    # NemoChonk-Schalter nicht auf die Qwen-Seite und umgekehrt. Ohne bekannte Vorlage
    # (oder ohne options in der Vorlage) bleibt der Katalog vollständig.
    relevante_optionen = catalog.options_for_template(data.get("exe", ""),
                                                       info.get("modellfamilie", ""))
    # The q4exp compile names its own, narrower flag set (the --help of the installed
    # binary; control 0.1.99 qwen4_family.py: ENGINE_FILE_FLAGS hands it only
    # --native, --ple-gguf, --mtp, --vision, --loop-*). An option this engine
    # binary does not name is not this engine's option at all, so the page drops
    # the row instead of grey-listing a foreign switch. Without a known flag set
    # (engine not installed) the template palette stays complete.
    if info.get("modellfamilie") == "qwen4" and environment.flags_of_engine:
        relevant = environment.flags_of_engine
        relevante_optionen = tuple(o for o in relevante_optionen
                                  if not o.name.startswith("--")
                                  or o.name in relevant)
    zeilen: list[tuple] = []
    for opt in relevante_optionen:
        # Auch pro Anfrage einstellbare Werte werden mit ihrer eigenen Familie und Werteliste
        # angezeigt; nur das direkte Schreiben in die Config bleibt für diese Klasse gesperrt.
        verdict = check(opt, environment)
        current = _current_value(opt, data, info)
        zeilen.append((opt, verdict, current))
    # Zwei Zeilen für dieselbe Flag sind eine Doppeleinladung: der Katalog hat den Schalter pro
    # Familie, und eine Config mit feiner Familie kennt denselben Namen doppelt (q36 und die
    # allgemeine Qwen-Engine sagen beide „--max-context“ und beide „--mtp“, nur mit anderer
    # Bedeutung: 0.1.71 fand die q36-Seite zwei --mtp-Zeilen, einer mit einem Pfad als Werteliste).
    # Die konkrete Familie gewinnt — dieselbe Regel, die catalog.option_for beim Anwenden und im
    # Messlauf benutzt. Eine Zeile, die diese Prüfung nicht besteht, fällt nie für eine andere weg.
    je_name: dict[tuple[str, str], list[int]] = {}
    for lauf, (opt, urteil, _) in enumerate(zeilen):
        if opt.class_name != "anfrage" and urteil.applicable:
            je_name.setdefault((opt.name, opt.class_name), []).append(lauf)
    verwerfen: set[int] = set()
    for (name, klasse), laufbahnen in je_name.items():
        if len(laufbahnen) < 2:
            continue
        beste = catalog.option_for(name, klasse, info["familie"], info.get("modellfamilie", ""))
        siegreich = [lauf for lauf in laufbahnen if zeilen[lauf][0] is beste]
        if len(laufbahnen) > 1 and siegreich:
            verwerfen.update(lauf for lauf in laufbahnen if lauf != siegreich[0])
    lines = [{"opt": opt.to_dict(), "urteil": urteil.to_dict(), "aktuell": wert}
             for lauf, (opt, urteil, wert) in enumerate(zeilen) if lauf not in verwerfen]
    # Messlauf und Korb führen Werte beim Anfrage-Schlüssel: Was als „sampling.top_p" in die
    # Config schreibt und was „top_p" in die Messanfrage setzt, misst dieselbe Einstellung
    # (sweep.py::_request_extra stellt beide auf denselben Schlüssel), und Reasoning steht mit
    # demselben Namen in beiden Klassen da. Zwei Zeilen wären Doppelmessungen auf einem Wert —
    # die Anfrage-Zeile fällt deshalb weg, solange es die passende Config-Zeile gibt. Im Katalog
    # bleibt sie, damit Prüflauf und Messlauf ihre Werte weiter erreichen.
    config_grund = {l["opt"]["name"].split(".", 1)[-1] for l in lines
                    if l["opt"]["klasse"] in ("live", "server") and l["urteil"].get("anwendbar")}
    if config_grund:
        lines = [l for l in lines if not (l["opt"]["klasse"] == "anfrage"
                                          and l["urteil"].get("anwendbar")
                                          and l["opt"]["name"] in config_grund)]
    return {"config": {k: v for k, v in data.items() if not k.startswith("_")},
            "pfad": path, "engine": {k: v for k, v in info.items() if k not in ("args", "env")},
            "karten": environment.cards, "optionen": lines,
            "laufende": strata_io.run_info()}


def _lan_config_entries() -> list[dict]:
    """Known, writable run configs; arbitrary paths are never accepted in LAN mode."""
    try:
        entries = strata_io.configs()
    except Exception:  # the page must still answer if the terminal is unavailable
        return []
    return [entry for entry in entries if entry.get("pfad") and entry.get("schreibbar")]


def _lan_config_entry(path: str) -> dict | None:
    if not path:
        return None
    try:
        wanted = Path(path).resolve()
    except (OSError, ValueError):
        return None
    for entry in _lan_config_entries():
        try:
            known = Path(entry["pfad"]).resolve()
        except (KeyError, OSError, ValueError):
            continue
        if known == wanted:
            return entry
    return None


def _lan_same_path(first: str, second: str) -> bool:
    try:
        return Path(first).resolve() == Path(second).resolve()
    except (OSError, ValueError, TypeError):
        return False


def _lan_current_path(port: int) -> str:
    """The config file of the worker actually listening on this port."""
    try:
        return strata_io.config_on_port(int(port))
    except Exception:  # a missing terminal/procfs must not make the page fail
        return ""


def _lan_public(value):
    """Do not expose credentials in the reduced LAN config view."""
    sensitive = {"api_key", "apikey", "auth", "authorization", "token", "secret",
                 "password", "env", "environment", "headers", "cookie", "cookies"}
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            lowered = str(key).lower().replace("-", "_")
            if lowered in sensitive or lowered.endswith(
                    ("_key", "_token", "_secret", "_password")):
                result[key] = "***"
            else:
                result[key] = _lan_public(item)
        return result
    if isinstance(value, list):
        return [_lan_public(item) for item in value]
    return value


def lan_state() -> dict:
    """The small read-only state used by the LAN page and discovery check."""
    local = lan_discovery.strata_health("127.0.0.1", timeout=0.5)
    configs = []
    running = []
    current = ""
    if local:
        configs = [{key: entry.get(key) for key in
                    ("slug", "pfad", "anzeige", "familie", "modell", "port", "laeuft", "schreibbar")}
                   for entry in _lan_config_entries()]
        try:
            running = strata_io.run_info()
        except Exception:
            running = []
        port = int((local or {}).get("port") or 8080)
        for item in running:
            try:
                if item.get("config") and int(item.get("port") or port) == port:
                    current = str(item["config"])
                    break
            except (TypeError, ValueError):
                continue
        if not current:
            current = _lan_current_path(port)
        # Use the same spelling as the config dropdown, including symlinks.
        current = next((entry["pfad"] for entry in configs
                        if _lan_same_path(entry["pfad"], current)), current)
    return {"lan_modus": True, "strata_lokal": bool(local), "strata": _lan_public(local),
            "configs": configs, "laufende": running, "current": current}


def lan_ping() -> dict:
    """A fast discovery answer without reading configs or calling the terminal."""
    return {"lan_modus": True}


def lan_config(path: str) -> dict:
    entry = _lan_config_entry(path)
    if not entry:
        raise PermissionError("This config is not known to the LAN helper")
    # Deliberately do not call options_for(): the LAN page needs only the file,
    # not the option catalogue, engine --help probes, or chat-default writes.
    known_path = entry["pfad"]
    data = strata_io.read_config(known_path)
    public = {key: value for key, value in data.items() if not key.startswith("_")}
    return {"config": _lan_public(public), "pfad": known_path,
            "engine": {"model": data.get("model_name") or data.get("model") or "",
                       "family": data.get("family") or ""},
            "karten": [], "laufende": []}


def lan_restart(body: dict) -> dict:
    if body.get("aktion") == "alle_stoppen":
        # The LAN helper stops running models without starting one afterwards.  A stop is not a
        # tuning action: the page stays usable, the model just stops serving.
        return strata_io.stop_every_instance(ports=[int(body.get("port") or 0)]
                                             if body.get("port") else None,
                                             reporter=lambda message: print(message, flush=True))
    if body.get("aktion") != "neu_starten":
        raise PermissionError("Only restart is allowed in LAN mode")
    requested = str(body.get("pfad") or "")
    entry = _lan_config_entry(requested)
    if not entry:
        raise PermissionError("This config is not known to the LAN helper")
    path = entry["pfad"]
    data = strata_io.read_config(path)
    port = int(data.get("port") or 8080)
    current = _lan_current_path(port)
    if not current or not _lan_same_path(current, path):
        raise PermissionError("Only the currently running config can be restarted in LAN mode")
    # Worker.start() frees the port and starts this exact file.  No config is
    # written here: the LAN mode is a read/restart view, not the tuning UI.
    return strata_io.new_start(_profil_for(path), config=path, port=port, force=True,
                               reporter=lambda message: print(message, flush=True))


def lan_search() -> dict:
    """Run one bounded LAN search; concurrent searches are not allowed."""
    if not LAN_SEARCH_LOCK.acquire(blocking=False):
        return {"fehler": "A LAN search is already running", "code": 409}
    try:
        return lan_discovery.discover()
    except Exception as exc:  # a discovery failure belongs in the small LAN page
        return {"fehler": f"{type(exc).__name__}: {exc}", "code": 500}
    finally:
        LAN_SEARCH_LOCK.release()


def _cards(data: dict) -> int:
    gpus = str(data.get("gpus") or data.get("gpu") or "")
    parts = [t for t in gpus.replace(";", ",").split(",") if t.strip()]
    if len(parts) > 1:
        return len(parts)
    args = strata_io.arguments(data)
    roles = str(args.get("--gpu-roles") or args.get("--gpus") or "")
    n = len([t for t in roles.replace(";", ",").split(",") if t.strip()])
    return max(1, n)


def _flag(frage: dict, name: str, standard: bool = True) -> bool:
    """Ein Query-Schalter: „1“/„an“/„true“ ist an, „0“/„aus“/„false“ ist aus; fehlt er, gilt die Vorgabe.
    """
    rohtext = (frage.get(name) or [""])[0]
    if rohtext == "":
        return standard
    return str(rohtext).lower() in ("1", "an", "true", "ja")


_ChatDefaults: dict[str, dict] = {}


def _chat_defaults(data: dict) -> dict:
    """Die Chat-Vorgaben zu dieser Config, einmal gelesen."""
    path = str(data.get("_pfad") or "")
    if path not in _ChatDefaults:
        _ChatDefaults[path] = strata_io.read_chat_defaults(path)
    return _ChatDefaults[path]


def _current_value(opt, data: dict, info: dict):
    """Der Wert, der in der Spalte „Aktuelle Einstellung" steht. Ein Schalter, den die Config nicht
    nennt, liefert None: was ohne Angabe gilt, steht in der Spalte „Vorgabe". Die Werte sind nur für
    den Bildschirm, zurückgeschrieben wird über sie nichts."""
    name = opt.name
    if name.startswith("--"):
        if opt.typ == "bool":
            # Eine Boolean-Flag steht in der Config als leerer String: vorhanden heißt an.
            return "an" if name in info["args"] else None
        value = info["args"].get(name)
        if value is None and name == "--draft":
            # Control baut --draft aus dem Config-Schlüssel drafting; in der Datei steht kein Flag.
            value = data.get("drafting")
        if value is None and name == "--prefill":
            # q36 nennt --chunk und --prefill dasselbe Wort (src/qwen35/q36_engine.cu:3744): die
            # Seite zeigt --prefill, die Config kann --chunk geschrieben haben.
            value = info["args"].get("--chunk")
        elif value is None and name == "--chunk":
            value = info["args"].get("--prefill")
        return value
    if name == "drafting" and strata_io.is_nemochonk_pack(data):
        return strata_io.nemo_drafting_mode(data)
    if not name.startswith("--") and name.isupper():
        return info["env"].get(name)
    if name.startswith("sampling."):
        block = data.get("sampling")
        value = block.get(name.split(".", 1)[1]) if isinstance(block, dict) else None
    else:
        value = data.get(name)
    if value is None:
        # Was der laufende Server einstellt, steht nicht in der Config, sondern in den Chat-Vorgaben
        # daneben (POST /settings schreibt sie). Ohne diesen Blick wäre die Spalte für eine
        # „sofort"-Option immer leer (20.12.2026: reasoning_effort stand auf low, gezeigt wurde nichts).
        value = _chat_defaults(data).get(name)
    if opt.typ == "bool":
        if isinstance(value, bool):
            return "an" if value else "aus"
        if isinstance(value, str) and value.strip().lower() in ("an", "ein", "ja", "true", "on", "1"):
            return "an"
        if isinstance(value, str) and value.strip().lower() in ("aus", "nein", "false", "off", "0"):
            return "aus"
    return value


# --------------------------------------------------------------------------- sofort einstellen

#: Die Felder, die `POST /settings` annimmt. Alles andere weist der Server ab
#: (serve/server_parts/http_api.py::SHARED_KEYS der installierten Control-Fassung 0.1.87).
SETTINGS_FIELDS: tuple[str, ...] = (
    "reasoning_effort", "reasoning_budget_tokens", "temperature", "top_p", "top_k",
    "seed", "max_tokens", "experimental_speed_projection",
)


def settings_values(path: str, data: dict) -> tuple[dict, list[dict]]:
    """Die Live-Werte so, wie `POST /settings` sie haben will — vorher gegen den Katalog geprüft.

    Der Bildschirm schreibt `sampling.temperature`, der Server will `temperature`. Was `POST
    /settings` gar nicht annimmt (`min_p`, Penalties) und was die Modellfamilie nicht darf
    (ein Reasoning-Wert einer anderen Familie), bleibt mit Grund in `funde` stehen.
    """
    family = model_family = ""
    if path:
        try:
            info = strata_io.engine_info(strata_io.read_config(path))
            family, model_family = info["familie"], info.get("modellfamilie", "")
        except Exception:                                       # noqa: BLE001 - ohne Pfad nur Typ-Prüfung
            pass
    findings: list[dict] = []
    values: dict[str, Any] = {}
    for name, value in data.items():
        field = name.split(".", 1)[1] if name.startswith("sampling.") else name
        if field not in SETTINGS_FIELDS:
            findings.append({"name": name,
                          "grund": language.t("helper.live_field", values={"feld": field})})
            continue
        opt = (catalog.option_for(name, "live", family=family, model_family=model_family)
               or catalog.option_for(field, "live", family=family, model_family=model_family))
        if opt is None:
            findings.append({"name": name, "grund": language.t("apply.option_unknown")})
            continue
        value, errors = strata_io.normalize_value(opt, value)
        if errors:
            findings.append({"name": name, "grund": errors})
            continue
        values[field] = value
    return values, findings


# --------------------------------------------------------------------------- anwenden

def _flag_wert(data: dict, flag: str) -> str | None:
    """Der wirksame Wert eines Flags: user_args gewinnt über args, wie Control sie legt."""
    for listing in (data.get("user_args") or [], data.get("args") or []):
        for i, token in enumerate(listing[:-1]):
            if str(token) == flag and not str(listing[i + 1]).startswith("--"):
                return str(listing[i + 1])
    return None


def _gelernte_save_anlegen(data: dict) -> None:
    """#477: Lädt eine Config ein Expert-Profil, gehört daneben eine Save-Datei mit dem
    gleichen Namen: die Engine schreibt die gelernte Tabelle hin und Control lädt sie beim
    nächsten Start, sobald ihre Form passt. Ein selbst gesetztes Save-Flag gewinnt; die Datei
    selbst legt hier niemand an, das macht die Engine."""
    profil = _flag_wert(data, "--expert-profile")
    if not profil or _flag_wert(data, "--expert-profile-save"):
        return
    pfad = Path(profil)
    strata_io.set_value(data, "--expert-profile-save",
                        str(pfad.with_name(f"{pfad.stem}-new{pfad.suffix}")))


def apply(path: str, änderungen: list[dict], *, new_start: bool) -> dict:
    data = strata_io.read_config(path)
    if not isinstance(data.get("args"), list) and not isinstance(data.get("user_args"), list):
        # Derselbe Schutz wie in options_for: eine Datei ohne args ist keine Startdatei und
        # bekommt keine Optionen geschrieben.
        grund = strata_io.config_aus_datei(path)
        ziel = str(grund.get("lauf_config") or "")
        if ziel and ziel != str(path):
            return apply(ziel, änderungen, new_start=new_start) | {"grund_datei": str(path)}
        return {"fehler": language.t("helper.config_no_run_file",
                                     values={"datei": Path(str(path)).name})}
    haus = strata_io.haus_wurzel(path)
    if haus and haus != str(strata_io.HOME):
        # Eine Konfiguration auf einem anderen Laufwerk wird übernommen, aber nicht dort
        # beschrieben: ihre Dateien nennen die Ordner der Installation, die sie geschrieben hat.
        grund = language.t("helper.config_foreign_write", values={"datei": Path(str(path)).name})
        eigen = strata_io.config_for_name(Path(str(path)).stem)
        if eigen:
            grund += ", " + language.t("helper.config_foreign_use",
                                       values={"datei": Path(eigen).name})
        return {"fehler": grund}
    info = strata_io.engine_info(data)
    environment = Environment(family=info["familie"], model_family=info.get("modellfamilie", ""),
                        backend=info["backend"], cards=_cards(data),
                        engine_path=info["pfad"], engine_version=info["version"],
                        vision_program=info["vision_programm"],
                        flags_of_engine=strata_io.flags_of_engine(info["pfad"]),
                        args=info["args"], env=info["env"], konfig=data)
    protokol: list[dict] = []
    for change in änderungen:
        name = change["name"]
        class_name = change.get("klasse", "engine")
        action = str(change.get("aktion") or change.get("action") or "")
        opt = catalog.option_for(name, class_name, family=environment.family,
                                  model_family=environment.model_family)
        value = change.get("wert")
        if opt is None:
            protokol.append({"name": name, "erg": language.t("apply.rejected",
                                         values={"grund": language.t("apply.option_unknown")})})
            continue
        if not opt.can_apply:
            protokol.append({"name": name,
                             "erg": language.t("apply.not_in_config", values={"name": name})})
            continue
        verdict = check(opt, environment, action=action)
        if not verdict.applicable:
            protokol.append({"name": name, "erg": language.t("apply.rejected", values={"grund": verdict.text()})})
            continue
        value, errors = strata_io.normalize_value(opt, value)
        if errors:
            protokol.append({"name": name, "erg": errors})
            continue
        if name == "ui_vision_enabled":
            # Die Bildlese-Schaltfläche: die Serve-Schicht prüft wörtlich
            # `cfg.get("ui_vision_enabled") is False` (serve/muse_kind.py, serve/server_parts/
            # http_api.py). Ein Weglassen des Schlüssels wäre wieder „an", deshalb steht hier
            # ausdrücklich falsch in der Datei, wenn das Bildlesen aus ist, und der Schlüssel
            # fällt, wenn es an ist.
            if value is False:
                data["ui_vision_enabled"] = False
            else:
                data.pop("ui_vision_enabled", None)
            protokol.append({"name": name, "wert": value,
                             "erg": language.t("apply.set"),
                             "warnung": verdict.warning_text()})
            continue
        if opt.class_name == "engine" and name in ("--draft", "drafting"):
            try:
                drafted = strata_io.set_draft(data, value)
            except ValueError as exc:
                protokol.append({"name": name, "wert": value,
                                 "erg": language.t("apply.rejected", values={"grund": str(exc)})})
                continue
            if drafted:
                protokol.append({"name": name, "wert": value,
                                 "erg": language.t("helper.set_drafting"),
                                 "warnung": verdict.warning_text()})
                continue
        if opt.class_name == "engine" and name != "drafting" and \
                (action == "environment" or not name.startswith("--")):
            # Nur echte Engine-Umgebungsvariablen gehören in cfg["env"]. drafting ist dagegen
            # ein Server-Schlüssel und darf auch ohne bereits vorhandenen Schlüssel nicht dort
            # landen; der Fallback unten schreibt ihn oben in die Config.
            env = dict(data["env"]) if isinstance(data.get("env"), dict) else dict(info["env"])
            if value in (None, "", False, "off"):
                env.pop(name, None)
            else:
                env[name] = str(value)
            data["env"] = env
        elif opt.class_name == "engine" and name.startswith("--") and action != "environment":
            if value in (None, "") or value is False:
                if not strata_io.remove_value(data, name):
                    # Die Start-Schalter bleiben stehen: ohne sie fährt die Engine nicht.
                    protokol.append({"name": name, "wert": value,
                                     "erg": language.t("apply.remove_protected",
                                                       values={"name": name})})
                    continue
                if name == "--mmproj" and str(data.get("family") or "") == "glimmer":
                    # Die Serve-Schicht liest den Bildleser-Pfad zuerst im Config-Schlüssel nach:
                    # strata_control/pictures.py:474 und serve/ds_pictures.py:103 nehmen
                    # `cfg["glimmer_mmproj"]` und fallen erst danach auf das Argument zurück. Ohne
                    # diesen Schlüssel bliebe der alte Pfad stehen, und beide Leser widersprächen sich.
                    data.pop("glimmer_mmproj", None)
            else:
                strata_io.set_value(data, name, value)
                if name == "--mmproj" and str(data.get("family") or "") == "glimmer":
                    data["glimmer_mmproj"] = str(value)
        else:
            _set_keys(data, name, value)
        # Ein leerer Wert ist kein „gesetzt", sondern das Verschwinden der Option — das Protokoll
        # soll auf dem Bildschirm genau das sagen (Benutzer, 28.12.2026).
        entfernt = value in (None, "") or value is False
        protokol.append({"name": name, "wert": value,
                         "erg": language.t("apply.removed" if entfernt else "apply.set"),
                         "warnung": verdict.warning_text()})
    _gelernte_save_anlegen(data)
    # Der neue Wert steht in user_args: dieselbe Gruppe in args wäre ein zweiter Wert
    # derselben Flag, und der Check meldet „the same flag stands twice with different
    # values" (28.12.2026: --adapt-decay 0,75 in args, 0,85 in user_args). heal_dopplungen
    # läßt die alte Gruppe in args fallen — user_args gewinnt beim Start ohnehin — und
    # zieht den Snapshot mit nach, damit Control die Gruppe nicht als Handentfernung liest.
    strata_io.heal_dopplungen(data)
    strata_io.heal_chunk_kontext(data)
    written_files = strata_io.write_config(data)
    result = {"pfad": written_files, "protokoll": protokol}
    if new_start:
        profil = _profil_for(path)
        port = int(data.get("port") or 8080)
        try:
            result["neustart"] = strata_io.new_start(profil, config=path, port=port, force=True,
                                                         reporter=lambda message: protokol.append(
                                                             {"name": "neustart", "erg": message}))
        except Exception as exc:                                   # noqa: BLE001 - der Grund gehört auf den Bildschirm
            # Die Config ist geschrieben: ohne das hier wäre der Fehler ein HTTP-Fehler und der
            # Bildschirm zeigte nichts, obwohl die Datei geändert ist (21.12.2026, 00:36 Uhr).
            result["neustart"] = {"ok": False, "fehler": f"{type(exc).__name__}: {exc}", "ausgabe": ""}
    return result


def _switch(value):
    """an/aus in echte Schalterwerte, wie Strata sie in der Konfiguration erwartet.
    Der Bildschirm trägt Schalter als Wort ein; Zahlen und Text bleiben, wie sie sind."""
    if isinstance(value, str):
        w = value.strip().lower()
        if w in ("an", "ein", "ja", "true", "on", "1"):
            return True
        if w in ("aus", "nein", "false", "off", "0"):
            return False
    return value


def _check_range(opt, value) -> str | None:
    """Kompatibler Prüfaufruf; die Normalisierung steht zentral in strata_io."""
    _, errors = strata_io.normalize_value(opt, value)
    return errors or None


def _set_keys(data: dict, name: str, value) -> None:
    if name.startswith("sampling."):
        block = data.get("sampling") if isinstance(data.get("sampling"), dict) else {}
        if value in (None, "", False):
            block.pop(name.split(".", 1)[1], None)
        else:
            block[name.split(".", 1)[1]] = value
        data["sampling"] = block
        return
    if value in (None, "", False):
        data.pop(name, None)
    else:
        data[name] = value


def serving_port() -> int:
    """Der Port des Modells, das gerade dient. Leer heißt 0: kein Modell läuft.

    Der Beobachter braucht ihn, weil er das Modell misst, das ein andrer gerade antreibt — eine
    eigne Config hat dieser Lauf nicht."""
    for eintrag in strata_io.run_info():
        if eintrag.get("port"):
            return int(eintrag["port"])
    return 0


def serving_key(port: int) -> str | None:
    """Der Schlüssel des Servers auf diesem Port: die Config-Datei, die er liest, kennt ihn. Ohne das
    wäre die Beobachtung bei einem Modell mit API-Schlüssel blind (die Seite schickt keinen)."""
    datei = strata_io.config_on_port(port)
    if not datei:
        return None
    try:
        daten = strata_io.read_config(datei)
    except Exception:                                       # noqa: BLE001 - die Auskunft bleibt leer
        return None
    return sweep._keys_from_config(daten) if isinstance(daten, dict) else None


def _profil_for(path: str) -> str | None:
    """Zum Config-Pfad die Preset- oder Profilverbindung, damit der Neustart dasselbe Modell trifft."""
    p = Path(path)
    if p.parent == strata_io.RUN_FOLDER:
        return p.stem
    for l in strata_io.run_info():
        if str(l.get("config") or "") == str(p):
            return l.get("profile") or l.get("name")
    # Eine Installations-Config hat kein eigenes Startprofil: über die zugehörige Konfiguration gehen.
    for k in strata_io.configs():
        if k["slug"] == p.stem and "Lauf-Config" in k["dateien"]:
            return k["slug"]
    return None


def helper_state() -> dict:
    """Read-only identity used by start.sh to recognize its own helper."""
    return {"service": "strata-tuner", "lan": LAN_MODE, "pid": os.getpid(), "fassung": FASSUNG}


# --------------------------------------------------------------------------- prüfen

def datei_aufnehmen(pfad: str) -> dict:
    """Eine gewählte Datei zu einer Konfiguration machen, die die Liste zeigen und speichern kann.

    Der Dateidialog zeigt oft eine Datei, die nicht die Startdatei ist: ein Serving-Profil, eine
    Startvorgabe, gewählte Werte oder eine Modellinstallation. Diese Dateien tragen keine Optionen —
    die Seite zeigte sie bisher als leere Optionswand, und die Konfigurationsliste behielt ihren
    alten Eintrag. Der Helfer sucht deshalb die zugehörige Startdatei und holt sie, wenn sie in
    einem anderen Haus liegt (anderes Laufwerk, alte Installation), als Kopie in die eigenen
    Ordner. Das Original bleibt dabei unangetastet.
    """
    if not pfad:
        return {"fehler": language.t("helper.no_config")}
    grund = strata_io.config_aus_datei(pfad)
    if not grund.get("ok"):
        return grund
    if str(grund.get("haus") or "") == str(strata_io.HOME):
        ziel = grund.get("lauf_config") or ""
        if not ziel:
            return {"fehler": language.t("helper.config_no_run_file",
                                         values={"datei": Path(str(pfad)).name}),
                    "pfad": str(pfad)}
        return {"pfad": ziel, "slug": grund["slug"], "dateien": sorted(grund["dateien"].values()),
                "hinweis": (language.t("helper.config_from_file",
                                       values={"datei": Path(str(pfad)).name})
                            if ziel != str(pfad) else "")}
    return strata_io.config_importieren(pfad)


def check_config(path: str) -> dict:
    """Der Prüfbericht zu einer Startdatei: derselbe Stand, den `start_check` meldet, mit dem
    Anzeigenamen der Liste daneben, damit die Oberfläche einen Titel hat."""
    if not path:
        return {"fehler": language.t("helper.no_config")}
    bericht = strata_io.start_check(path)
    eintrag = next((k for k in strata_io.configs(EXTRA_FOLDER) if k["pfad"] == str(path)), None)
    bericht["anzeige"] = (eintrag or {}).get("anzeige") or Path(str(path)).stem
    return bericht


def haupt_datei_meldung(name: str) -> list[dict]:
    """Wrong main file of an installed model: which config points to which foreign file, and
    which catalog file the build expects instead. Empty when the menu or the catalog does not
    know the build, or when everything matches. Read-only: no search, no download."""
    familie, modell, weg = _familie_bau_fuer(name)
    if not familie or not modell or weg not in ("strata", "strata_name"):
        return []
    return strata_io.haupt_datei_abweichung_detail(name, familie, modell)


def check_model(name: str) -> dict:
    """Der Prüfbericht zu einem installierten Modell: jede Startdatei, die es startet, einzeln.
    Dazu `reparat`: Familie und Baugröße, die der Downloadlauf der Repatur nachlädt — derselbe
    Weg, den die Defektkarte unten geht. Ohne ihn zeigt der Bericht keinen Download-Knopf.
    Und `tabelle`: der Soll-Ist-Vergleich der Datei-Tabelle (28.12.2026: was fehlt, was die
    Platte hergibt, was die .done-Marker an Prüfummen melden)."""
    if not name:
        return {"fehler": language.t("helper.model_name_missing")}
    # die Prüfung heilt selbst, bevor sie meldet (29.12.2026, Benutzer: die Katze beißt sich
    # in den Schwanz — jede Prüfung betet tote Pfade und fremde Pack-Verweise, die sie selbst
    # richten kann; gemeldet wird danach nur noch, was echte Lücken sind)
    try:
        _heilung_ohne_download(name)
    except Exception:                                # noqa: BLE001 - die Karte prüft weiter
        pass
    bericht = strata_io.model_start_check(name)
    reparat = reparat_info(name)
    if reparat:
        bericht["reparat"] = reparat
        orte: list[str] = []
        wurzeln = {str(Path(str(r))) for r in strata_io.such_ordner()}
        for p in bericht.get("modell_dateien") or []:
            vater = Path(str(p)).parent
            orte.append(str(vater))
            if str(vater) not in wurzeln:            # die Familienordner daneben mitlesen:
                orte.append(str(vater.parent))       # dort stehen mmproj und Tokenizer
        try:
            #: which files the start files of this model name themselves (30.12.2026): a
            #: checksum deviation of a file no start file reads is information, not a
            #: download offer — the cut-view exemption alone left this hole open.
            read: set[str] = set()
            #: `modell_dateien` are the referenced model/pack paths, not the start files:
            #: reading those as JSON would open the GGUFs (and could read a 40 GB shard).
            #: The actual inputs are this model's run configs and install records.
            for p in strata_io._dateien_eines_modells(name):
                try:
                    cfg = strata_io.read_config(p)
                except (OSError, ValueError):
                    continue
                for wert in strata_io._pfad_stellen(cfg):
                    read.add(Path(str(wert)).name.lower())
            bericht["tabelle"] = tabelle.abgleich(
                tabelle.laden(str(reparat["familie"])), str(reparat["modell"]),
                list(dict.fromkeys(orte)), read=read or None)
        except Exception:                            # noqa: BLE001 - die Karte prüft weiter
            pass
    # A config that points to an existing but foreign main file is not a dead path: the path
    # checks stay silent about it, so the catalog decides and the card says so.
    abweichung = haupt_datei_meldung(name)
    if abweichung:
        bericht["haupt_datei"] = abweichung
    fehlt_haupt = any(str(f.get("art") or "") == "haupt"
                      for f in (bericht.get("tabelle") or {}).get("fehlt") or [])
    if abweichung or fehlt_haupt:
        bericht["befund"] = "datei_fehlt"
    return bericht


def table_refresh(familie: str, *, bestaetigt: bool = False) -> dict:
    """Hows current one Family of the Table is: Hugging Faces own File-List gets read
    (a few KB per Folder — Sizes and LFS-Checksums, never Model-Data), and with
    `bestaetigt` the new Values are written into the Family-File and `as_of` is set to
    today. Without it nothing is written: the Caller sees the Diff first.

    The Model-Check never calls this — going online is an explicit Action (30.12.2026:
    unsloth re-uploaded the UD-Q8_K_XL Shard on 28.12.2026, 1069 MB larger; the Table
    follows that, the Disk holds the older Revision, and only a fresh Read can say so).
    """
    if not familie:
        return {"fehler": language.t("helper.table_family_missing")}
    try:
        out = tabelle.refresh(str(familie), apply=bool(bestaetigt))
    except Exception as exc:                       # noqa: BLE001 - a broken connection says so
        return {"fehler": f"{type(exc).__name__}: {exc}"}
    if not out:
        return {"fehler": language.t("helper.table_family_unknown",
                                     values={"familie": str(familie)})}
    return out


def reparat_info(name: str) -> dict:
    """Familie und Baugröße einer möglichen Reparatur: welcher Menübau zu diesem Modellnamen
    gehört. Wie die Defektkarte zuordnet: der Bauname als Modellname, Anhang nur mit Trenner."""
    menue = models_menu_cached()
    for schluessel, spec in menue.items():
        for bau in spec.get("bauten") or []:
            for kandidat in _baut_name(spec, str(bau.get("size") or "")):
                ruhe = str(name)[len(kandidat):]
                if str(name).startswith(kandidat) and (not ruhe or ruhe[0] in "-_."):
                    if str(bau.get("weg") or "") in ("strata", "strata_name"):
                        return {"familie": schluessel, "modell": str(bau.get("size") or ""),
                                "titel": str(spec.get("title") or schluessel)}
    return {}


def model_updates() -> dict:
    """Which installed models the file table knows a newer revision for (31.12.2026,
    user: the helper asks right after its restart — yes starts the update, no says the
    model page offers it later). Read-only like the table check: nothing heals, nothing
    downloads; the buttons named by the answer do the work.

    Every family folder of the build is compared on its own: a folder that still holds a
    known older revision lands in `alt_ordner`. A model whose own folder already holds
    the current revision keeps the note only (`aktuell` true) — the older revision just
    stays beside it and is startable from its Start files (31.12.2026, user: keep every
    revision selectable). Without a current folder the entry carries `ordner` and both
    update ways, the same the check page and the Models page offer."""
    modelle: list[dict] = []
    gesehen: set = set()
    installiert = strata_io.models_installed()
    such_roots: list[Path] = []
    for datensatz in installiert:
        such_roots.extend(Path(str(pfad)).parent for pfad in datensatz.get("pfade") or [])
    such_roots += [Path(str(p)) for p in (strata_io.modell_ordner_lesen()
                                          + modell_ordner_auto(installriert=installiert))]
    for datensatz in installiert:
        name = str(datensatz.get("modellname") or "")
        if not name or name in gesehen:
            continue
        gesehen.add(name)
        reparat = reparat_info(name)
        if not reparat:
            continue
        schluessel = str(reparat["familie"])
        roots: list[Path] = []
        for grund in such_roots:
            if not grund.is_dir():
                continue
            kind = grund if grund.name.lower() == schluessel else grund / schluessel
            if kind.is_dir() and kind not in roots:
                roots.append(kind)
        daten = tabelle.laden(schluessel)
        if not daten or not roots:
            continue
        aktuell, alt, dateien, groessen = False, [], [], 0
        for grund in roots:
            try:
                vergleich = tabelle.abgleich(daten, str(reparat["modell"]), [str(grund)])
            except Exception:                            # noqa: BLE001 - one model per row
                continue
            if not vergleich:
                continue
            if not (vergleich.get("fehlt") or vergleich.get("pruefsummen")
                    or vergleich.get("variant")):
                aktuell = True
            for satz in vergleich.get("variant") or []:
                if not satz.get("update"):
                    continue
                if str(satz.get("ordner")) not in alt:
                    alt.append(str(satz.get("ordner")))
                if satz.get("name") not in dateien:
                    dateien.append(str(satz.get("name")))
                    groessen += int(satz.get("soll_bytes") or 0)
        if not alt:
            continue
        modelle.append({"modellname": name, "familie": schluessel,
                        "modell": str(reparat["modell"]),
                        "titel": str(reparat.get("titel") or name),
                        "dateien": dateien, "bytes": groessen,
                        "alt_ordner": alt if aktuell else [],
                        "aktuell": aktuell, "ordner": alt[0]})
    return {"modelle": modelle}


#: Bekannte Modell-Update-Faelle (31.12.2026, Benutzer: der Tuner weiss Bescheid — welches
#: Modell, welche neue und alte Pruefumme, gueltiges Fenster; pro Runde eine Zeile, kein
#: Raten). Der Helfer fragt einmal je Rechner im Gueltigkeitsfenster: „ja" startet den
#: eingebauten Setup-Lauf, „spaeter" ueberlaesst die Modellseite. Die Antwort bleibt in
#: daten/update_antworten.json und uebersteht jedes Tuner-Update; das Fenster endet von
#: selbst, das Modell ist ja nur eine Weile neu.
UPDATE_FAELLE: tuple = (
    {
        "id": "q4-ud-q8_k_xl-v35",
        "familie": "qwen4-35b-a3b", "modell": "UD-Q8_K_XL",
        "titel": "Qwen Qwen4-35B-A3B · UD-Q8_K_XL (Unsloth Dynamic v3.5)",
        "dateien": ("Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf",),
        "neu": ("2a199b175fe27557ead317ce53982960ea8c9d507fa35cee965664155fe572de",
                41_651_081_312),
        "alt": ("30782cc438e6bf541166a1794252426276413fcb038ad1acd742ebc543011ee8",
                40_530_169_952),
        "ab": (0, 1, 84), "bis": (0, 1, 99),
        # das Fenster bleibt offen: der Hinweis steht nur direkt an der Modellzeile und
        # fragt nirgends dazwischen (01.01.2027, Benutzer: „kann erstmal drin bleiben")
    },
)

UPDATE_ANTWORTEN_DATEN = WURZEL / "daten" / "update_antworten.json"


def _fassung_punkte(fassung: str) -> tuple:
    try:
        return tuple(int(part) for part in str(fassung).split("."))
    except ValueError:
        return (0,)


def _fall_ordner(familie: str, modell: str) -> list[Path]:
    """Die Ordner, die Dateien dieses Baus halten koennen — der Reihe nach: die Ordner der
    Installationsdatensaetze (Strata richtet in `<modellordner>/<hersteller>-<familie>/<bau>`
    ein, Weg B legt die neue Fassung gern daneben), die Familienordner neben ihnen und ihre
    Bauordner. Nur die Ordner mit diesem Familiennamen oder diesem Baunamen werden angesehen
    — ein Durchsuchen aller Modellordner ist auf grossen Platten zu teuer."""
    installiert = strata_io.models_installed()
    grund = [Path(str(pfad)).parent for datensatz in installiert
             for pfad in datensatz.get("pfade") or []]
    grund += [Path(str(p)) for p in strata_io.modell_ordner_lesen()
              + modell_ordner_auto(installriert=installiert)]
    baust = str(modell).lower()

    def passend(name: str) -> bool:
        nied = str(name).lower()
        return nied == baust or nied == familie or nied.endswith(familie)

    out: list[Path] = []

    def aufnahme(pfad: Path) -> None:
        if pfad.is_dir() and pfad not in out:
            out.append(pfad)

    for p in grund:
        if not p.is_dir():
            continue
        name = p.name.lower()
        if passend(name):                             # the build's own or the family folder
            aufnahme(p)
            try:
                for kind in p.iterdir():              # the build folder beside it
                    if kind.is_dir() and passend(kind.name):
                        aufnahme(kind)
            except OSError:
                continue
            continue
        aufnahme(p / familie)                         # <modellordner>/<familie>/<bau>
        try:                                          # <modellordner>/<hersteller>-familie
            for kind in p.iterdir():
                kinder = kind.name.lower()
                if not kind.is_dir() or not (kinder == familie or kinder.endswith(familie)):
                    continue
                aufnahme(kind)
                for unter in kind.iterdir():
                    if unter.is_dir() and passend(unter.name):
                        aufnahme(unter)
        except OSError:
            continue
    return out


def _fall_fassung(pfad: Path, fall: dict) -> str:
    """("neu") | ("alt") | (""): welche Fassung dieses Blatt auf der Platte haelt — die Datei
    selbst, ihr `.done`-Marker, ihre Groesse, und bei einer Ansich der Quellstempel
    `*.prepared.json`, den Strata beim Schneiden daneben legt (31.12.2026, Benutzer)."""
    nied = str(pfad.name).lower()
    if nied.endswith(".prepared.json"):
        pass                                   # Strata's own view stamp: it names its source
    elif nied.endswith(".gguf"):
        pass
    else:                                      # markers, half files, notes: never a revision
        return ""
    grund = pfad
    if nied.endswith(".prepared.json"):
        grund = Path(str(pfad)[: -len(".prepared.json")])
    if not grund.is_file():
        return ""
    summe = tabelle.marker_pruefumme(grund)
    if not summe:
        try:
            stempel = json.loads(Path(str(grund) + ".prepared.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stempel = {}
        quelle = stempel.get("source") if isinstance(stempel, dict) else None
        summe = str((quelle or {}).get("sha256") or "").lower()
    if summe:
        if summe == str(fall["neu"][0]).lower():
            return "neu"
        if summe == str(fall["alt"][0]).lower():
            return "alt"
        return ""
    try:                              # no marker and no stamp: the size says which revision
        groesse = grund.stat().st_size
    except OSError:
        return ""
    if groesse == int(fall["neu"][1]):
        return "neu"
    if groesse == int(fall["alt"][1]):
        return "alt"
    return ""


def _fall_gelesen(fall: dict) -> dict:
    """Was die Startdateien des Baus wirklich lesen — ueber die Datei-Ordnung decides the
    model which revision it runs, not which file was last downloaded (31.12.2026, Benutzer:
    the update had landed and the page still started the older one). The run configs and the
    install records name the paths the engine reads; their markers say which revision
    each of those files holds."""
    name = f"{fall['familie']}-{str(fall['modell']).lower()}"
    gealternate: list[Path] = []
    geleseneue: list[Path] = []
    for cfg in strata_io._dateien_eines_modells(name):
        try:
            daten = strata_io.read_config(cfg)
        except (OSError, ValueError):
            continue
        for wert in strata_io._pfad_stellen(daten):
            fassung = _fall_fassung(Path(wert), fall)
            if fassung == "alt" and Path(wert) not in gealternate:
                gealternate.append(Path(wert))
            elif fassung == "neu" and Path(wert) not in geleseneue:
                geleseneue.append(Path(wert))
    return {"alt": gealternate, "neu": geleseneue}


def _fall_scan(fall: dict) -> tuple[list[Path], list[Path], dict]:
    """Die Blaetter dieses Falls auf der Platte: [alte Fassung], [neue Fassung], und der
    halbe Download. `*.part` nebst `*.part.src`, das denselben Bau nennt, steht dort die
    Haelfte der neuen Fassung — der naechste Setup-Lauf setzt dort fort (Strata: „the
    download resumes where it stopped", 31.12.2026, Benutzer: die Seite sagte dazu nichts)."""
    dateien = {str(name).lower() for name in fall.get("dateien") or ()}
    alt: list[Path] = []
    neu: list[Path] = []
    teil: dict = {}
    for grund in _fall_ordner(str(fall["familie"]), str(fall["modell"])):
        try:
            for pfad in grund.iterdir():
                if not pfad.is_file():
                    continue
                nied = pfad.name.lower()
                if nied.endswith(".part") and not teil and nied[: -len(".part")] in dateien:
                    teil = _fall_teil(pfad, dateien)
                    continue
                if nied.endswith((".prepared.json", ".done")):
                    continue      # the stamps beside a file: its own Blatt names the revision
                fassung = _fall_fassung(pfad, fall)
                if fassung == "neu" and pfad not in neu:
                    neu.append(pfad)
                elif fassung == "alt" and pfad not in alt:
                    alt.append(pfad)
        except OSError:
            continue
    return alt, neu, teil


def _fall_zustand(fall: dict) -> dict:
    """Der Stand des Falls — zuerst danach, was die Startdateien lesen, denn eine herunter-
    geladene neue Fassung ist nicht dasselbe wie ein Start aus ihr (31.12.2026, Benutzer:
    das Update war geladen, das Modell lief weiter auf der alten Fassung):

    („aktuell", ordner): die Startdateien lesen die neue Fassung.
    („alt", ordner): sie lesen die alte — auch dann, wenn die neue schon auf der Platte
    steht; dann ist `uebernehmen` wahr und die Modellseite bietet das Uebernehmen an.
    Ohne Startdateien entscheidet der Plattenstand (wie bisher).
    („fehlt", ""): der Bau ist nicht installiert; sein Einstands-Menue bietet ihn an.

    Der Bericht haelt ausserdem die alten und neuen Blaetter auf der Platte (Groessen und
    Wege), damit die Seite sagen kann, was Platz kostet und was uebernommen werden kann."""
    alt, neu, teil = _fall_scan(fall)
    gelesen = _fall_gelesen(fall)
    gealternate = gelesen["alt"]
    geleseneue = gelesen["neu"]

    def bericht(zustand: str, ordner: str, uebernehmen: bool) -> dict:
        groessen = {str(pfad): int(pfad.stat().st_size) for pfad in alt if pfad.is_file()}
        return {"zustand": zustand, "ordner": ordner, "teil": teil,
                "alt": [str(pfad) for pfad in alt], "neu": [str(pfad) for pfad in neu],
                "gelesen_alt": [str(pfad) for pfad in gealternate],
                "alt_bytes": sum(groessen.values()), "uebernehmen": uebernehmen}

    if gealternate:
        # the older revision wins the question: a start file that still reads it means the
        # model can start from it, no matter how many newer files the same file also names
        # (31.12.2026, Benutzer: Strata stellte `vision.model` auf die neue Ansicht, die
        # `--native`-Zeile blieb auf der alten — das Modell lief weiter auf V2)
        return bericht("alt", str(gealternate[0].parent), bool(neu))
    if geleseneue:
        return bericht("aktuell", str(geleseneue[0].parent), False)
    if neu:
        return bericht("aktuell", str(neu[0].parent), False)
    if alt:
        return bericht("alt", str(alt[0].parent), False)
    for datensatz in strata_io.models_installed():
        reparat = reparat_info(str(datensatz.get("modellname") or ""))
        if (reparat.get("familie") == str(fall["familie"])
                and reparat.get("modell") == str(fall["modell"])):
            return bericht("alt", "", False)  # installiert, aber ohne Dateistand: auch ein Fall
    return bericht("fehlt", "", False)


def _fall_teil(part: Path, dateien: set) -> dict:
    """Der Stand eines halben Downloads: nur wenn `*.part.src` denselben Bau nennt, ist die
    halbe Datei fuer diesen Fall brauchbar — eine alte Restdatei eines andern Zweiges nicht."""
    try:
        groesse = part.stat().st_size
    except OSError:
        return {}
    quell = Path(str(part) + ".src")
    try:
        quelle = json.loads(quell.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    url = str(quelle.get("url") or "").lower()
    if not url or not any(name in url for name in dateien):
        return {}
    return {"bytes": int(groesse), "ordner": str(part.parent),
            "am": part.stat().st_mtime}


def update_faelle(antworten: bool = True) -> list[dict]:
    """Die bekannten Update-Faelle, die dieser Rechner noch nicht beantwortet hat und
    die zur laufenden Helfer-Fassung passen (Gueltigkeitsfenster). Ein Fall meldet sich
    nur, wenn die alte Fassung auf der Platte steht — die neue ist schon da, dann ist
    nichts zu fragen; ohne Modell kuettert sich das Einstands-Menue der Modellseite.
    Die Modellseite (`antworten=False`) bietet den Fall weiter an, auch nachdem die
    Frage beantwortet ist — dort ist der Hinweis nur der bequeme Einstieg. Und die
    Modellseite sieht den Fall auch, wenn die neue Fassung schon laeuft und die alten
    Blaetter noch Platz kosten: dort fragt die Seite nach dem Aufraeumen (0.1.86).
    Steht die neue Fassung schon auf der Platte, fragt der Start nicht mehr: die
    Modellseite uebernimmt sie dann ohne Befehl dazwischen (01.01.2027, Benutzer)."""
    try:
        antworten_stand = json.loads(UPDATE_ANTWORTEN_DATEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        antworten_stand = {}
    jetzt = _fassung_punkte(FASSUNG)
    out = []
    for fall in UPDATE_FAELLE:
        if antworten and str(fall["id"]) in antworten_stand:
            continue
        if not (tuple(fall["ab"]) <= jetzt <= tuple(fall["bis"])):
            continue
        lage = _fall_zustand(fall)
        aktuell = lage["zustand"] == "aktuell"
        if aktuell and (antworten or not lage["alt"]):
            continue                      # the page only wants the leftover files
        if antworten and lage["uebernehmen"]:
            continue                      # nothing to download: the model row takes it
        if lage["zustand"] not in ("aktuell", "alt"):
            continue
        out.append({"id": str(fall["id"]), "titel": str(fall["titel"]),
                    "familie": str(fall["familie"]), "modell": str(fall["modell"]),
                    "dateien": [str(name) for name in fall.get("dateien") or ()],
                    "neue_bytes": int(fall["neu"][1]), "ordner": str(lage["ordner"]),
                    "aktuell": aktuell,
                    "uebernehmen": bool(lage["uebernehmen"]),
                    "alt_bytes": int(lage["alt_bytes"]),
                    "alt_dateien": [str(pfad) for pfad in lage["alt"]],
                    "neu_dateien": [str(pfad) for pfad in lage["neu"]],
                    "teil_bytes": int((lage["teil"] or {}).get("bytes") or 0),
                    "teil_ordner": str((lage["teil"] or {}).get("ordner") or ""),
                    "teil_am": float((lage["teil"] or {}).get("am") or 0.0)})
    return out


def update_faelle_antwort(fall_id: str, aktion: str) -> dict:
    """Die Antwort auf einen Update-Fall speichern: „ja" oder „spaeter" — danach fragt
    dieser Rechner nie wieder nach diesem Fall (die Modellseite bietet weiter an)."""
    if not any(str(fall["id"]) == str(fall_id) for fall in UPDATE_FAELLE):
        return {"fehler": f"unknown update case: {fall_id}"}
    if str(aktion) not in ("ja", "spaeter"):
        return {"fehler": f"unknown answer: {aktion}"}
    try:
        try:
            alt = json.loads(UPDATE_ANTWORTEN_DATEN.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            alt = {}
        alt[str(fall_id)] = {"antwort": str(aktion), "am": int(time.time())}
        UPDATE_ANTWORTEN_DATEN.parent.mkdir(parents=True, exist_ok=True)
        UPDATE_ANTWORTEN_DATEN.write_text(json.dumps(alt, ensure_ascii=False),
                                          encoding="utf-8")
    except OSError as exc:
        return {"fehler": str(exc)}
    return {"ok": True}


def _fall_markierer(quelle: Path) -> list[Path]:
    """Die Begleitblaetter einer Datei, die beim Umzug mit muessen: der `.done`-Marker (er
    nennt die Pruefumme, damit die Tabelle die Datei nicht erneut laden will) und Strata's
    Quellstempel einer Ansich."""
    neben: list[Path] = []
    for anhang in (".done", ".prepared.json"):
        pfad = Path(str(quelle) + anhang)
        if anhang == ".prepared.json" and not pfad.is_file():
            pfad = Path(str(quelle)[: -len(".gguf")] + anhang) if str(quelle).endswith(".gguf") \
                else pfad
        if pfad.is_file():
            neben.append(pfad)
    return neben


def update_uebernehmen(fall_id: str) -> dict:
    """Die neue Fassung da hin legen, wo das Modell wohnt, und seine Startdateien darauf
    stellen: kein Download, keine neue Modellmapse — die Dateien stehen schon auf der Platte
    (31.12.2026, Benutzer: der Update-Lauf lud nach Strata's Familienordner, das Modell
    startete weiter aus dem eigenen Ordner auf der alten Fassung).

    Auf derselben Platte wird hart verknuepft (kein zweiter Datenblock), sonst kopiert — vor
    dem Kopieren fragt die Platzpruefung nach, ob der Zielordner die Datei aufnimmt. Danach
    meldet der Bericht, welche alten Blaetter Platz freigeben koennen."""
    fall = next((f for f in UPDATE_FAELLE if str(f["id"]) == str(fall_id)), None)
    if fall is None:
        return {"fehler": f"unknown update case: {fall_id}"}
    stand = _fall_zustand(fall)
    if stand["zustand"] == "aktuell":
        return {"fehler": "this model already runs the newer revision"}
    quellen = [Path(pfad) for pfad in stand["neu"] if not str(pfad).endswith(".prepared.json")]
    if not quellen:
        return {"fehler": "the newer revision is not on the disk yet — run the update first"}
    gealternate = [Path(pfad) for pfad in stand["gelesen_alt"]]
    ziel_ordner = gealternate[0].parent if gealternate else quellen[0].parent
    verschoben: list[dict] = []
    karten: dict[str, Path] = {}
    try:
        ziel_geraat = ziel_ordner.stat().st_dev
    except OSError:
        return {"fehler": f"folder is gone: {ziel_ordner}"}
    for quelle in quellen:
        karten.setdefault(quelle.name.lower(), quelle)
        if quelle.parent == ziel_ordner:
            continue
        ziel = ziel_ordner / quelle.name
        if ziel.exists():
            # the model's own folder holds the older file under the very same name: the new
            # file is left where it is and the start files are pointed there — replacing the
            # name is the freeing step's job, and nothing is overwritten here (0.1.87)
            continue
        try:
            groesse = int(quelle.stat().st_size)
            if quelle.stat().st_dev == ziel_geraat:
                ziel_ordner.mkdir(parents=True, exist_ok=True)
                os.link(quelle, ziel)              # same drive: one block, two names
                art = "verknüpft"
            else:
                frei = int(shutil.disk_usage(str(ziel_ordner)).free)
                if frei < groesse:
                    return {"fehler": language.t(
                        "helper.update_no_space", values={
                            "datei": quelle.name, "groesse": f"{groesse / 1e9:.1f} GB",
                            "frei": f"{frei / 1e9:.1f} GB"})}
                shutil.copy2(quelle, ziel)
                art = "kopiert"
        except OSError as exc:
            return {"fehler": str(exc)}
        verschoben.append({"datei": str(ziel), "weg": art, "bytes": groesse})
        karten[quelle.name.lower()] = ziel
        for neben in _fall_markierer(quelle):
            ziel_neben = ziel_ordner / neben.name
            if not ziel_neben.exists():
                try:
                    shutil.copy2(neben, ziel_neben)
                except OSError:
                    pass
    name = f"{fall['familie']}-{str(fall['modell']).lower()}"
    geaendert: list[dict] = []
    for cfg in strata_io._dateien_eines_modells(name):
        try:
            daten = strata_io.read_config(cfg)
        except (OSError, ValueError):
            continue
        tut: list[str] = []
        for schluessel in ("args", "user_args"):
            folgen = daten.get(schluessel)
            if not isinstance(folgen, list):
                continue
            for lauf, token in enumerate(folgen):
                text = str(token)
                if "/" not in text or text.startswith("--"):
                    continue
                if _fall_fassung(Path(text), fall) != "alt":
                    continue
                ziel = karten.get(Path(text).name.lower())
                if not ziel or str(ziel) == text:
                    continue
                folgen[lauf] = str(ziel)
                tut.append(f"{Path(text).name} → {ziel}")
        for schluessel, wert in list(daten.items()):
            # the same rule for the plain fields: `vision.model` and its kin name the
            # very files the engine reads (31.12.2026, Benutzer)
            if schluessel in ("args", "user_args", "_pfad") or not isinstance(wert, str):
                continue
            if _fall_fassung(Path(wert), fall) != "alt":
                continue
            ziel = karten.get(Path(wert).name.lower())
            if not ziel or str(ziel) == wert:
                continue
            daten[schluessel] = str(ziel)
            tut.append(f"{Path(wert).name} → {ziel}")
        bild = daten.get("vision")
        if isinstance(bild, dict):
            for schluessel, wert in list(bild.items()):
                if not isinstance(wert, str) or _fall_fassung(Path(wert), fall) != "alt":
                    continue
                ziel = karten.get(Path(wert).name.lower())
                if not ziel or str(ziel) == wert:
                    continue
                bild[schluessel] = str(ziel)
                tut.append(f"{Path(wert).name} → {ziel}")
        if not tut:
            continue
        try:
            strata_io.write_config(daten)
        except OSError as exc:
            return {"fehler": str(exc)}
        geaendert.append({"datei": str(cfg), "stellen": tut})
    if not geaendert:
        return {"fehler": "no start file of this model names the older revision"}
    # what no start file reads any more: the older revision's files, asked again after the
    # rewrite, so a file the model still uses is never offered for the freeing step
    noch_gelesen = {str(pfad) for pfad in _fall_gelesen(fall)["alt"]}
    befreit = [str(pfad) for pfad in stand["alt"] if str(pfad) not in noch_gelesen]
    befund: dict[str, str] = {}
    for satz in geaendert:                        # the same check the Models page runs
        try:
            stand_prf = strata_io.start_check(satz["datei"])
        except Exception as exc:                  # noqa: BLE001 - the report must stay plain
            befund[satz["datei"]] = f"fehler: {exc}"
        else:
            befund[satz["datei"]] = str(stand_prf.get("befund") or "")
    return {"ok": True, "ordner": str(ziel_ordner), "verschoben": verschoben,
            "configs": geaendert, "pruefung": befund,
            "frei_geben": befreit,
            "frei_bytes": sum(int(Path(pfad).stat().st_size) for pfad in befreit
                              if Path(pfad).is_file())}


def update_freigeben(fall_id: str, *, bestaetigt: bool = False) -> dict:
    """Die alten Blaetter des Falls von der Platte nehmen — nur was danach keine Startdatei
    mehr liest (31.12.2026, Benutzer: der Update-Lauf liess 79 GB alte Fassung liegen, ohne
    ein Wort davon zu verlieren). Ohne ausdrueckliche Zustimmung geschieht nichts."""
    fall = next((f for f in UPDATE_FAELLE if str(f["id"]) == str(fall_id)), None)
    if fall is None:
        return {"fehler": f"unknown update case: {fall_id}"}
    if not bestaetigt:
        return {"fehler": "freeing the older revision needs an explicit answer"}
    stand = _fall_zustand(fall)
    # every start file on this machine: a shared file of another build must never be
    # deleted because one model finished its update (0.1.87, user: the older revision
    # cost 79 GB and the page said nothing)
    gelesen: set[str] = set()
    for eintrag in strata_io.configs():
        pfad = str(eintrag.get("pfad") or "")
        if not pfad:
            continue
        try:
            daten = strata_io.read_config(pfad)
        except (OSError, ValueError):
            continue
        for wert in strata_io._pfad_stellen(daten):
            gelesen.add(str(Path(wert)))
            gelesen.add(str(Path(wert).resolve()))
    if gelesen & {str(Path(pfad).resolve()) for pfad in stand["alt"]}:
        return {"fehler": "a start file still reads the older revision — take it over first"}
    geloescht: list[dict] = []
    Bytes = 0
    for pfad in stand["alt"]:
        quelle = Path(pfad)
        if quelle.parent not in _fall_ordner(str(fall["familie"]), str(fall["modell"])):
            continue
        try:
            groesse = int(quelle.stat().st_size)
            quelle.unlink()
        except OSError:
            continue
        Bytes += groesse
        geloescht.append({"datei": str(quelle), "bytes": groesse})
        for neben in _fall_markierer(quelle):
            try:
                neben.unlink()
            except OSError:
                pass
    return {"ok": True, "geloescht": geloescht, "bytes": Bytes}


def model_startdateien() -> dict:
    """Die Startdateien zu jedem installierten Modell — dieselben Einträge, die die Optionsseite
    zeigt, nur nach Modellname sortiert: die Modellseite holt das nach dem Rendern und füllt
    damit ihre Start-Auswahl. Gehört zu einem Modell keine Lauf-Config, ist die Installations-
    datei selbst die eine Startdatei (27.12.2026, Benutzer)."""
    eintraege = strata_io.configs(EXTRA_FOLDER)
    dienende = sorted(strata_io._dienende_modellnamen())
    modelle: dict[str, list[dict[str, Any]]] = {}
    for name, daten in strata_io._install_records().items():
        dateien = [{"pfad": str(k["pfad"]), "anzeige": str(k.get("anzeige") or ""),
                    "port": k.get("port"), "laeuft": bool(k.get("laeuft"))}
                   for k in eintraege if str(k.get("modell") or "") == name and k.get("pfad")]
        if not dateien:
            datei = strata_io.INSTALL_FOLDER / f"strata-{daten.get('_datei') or name}.json"
            if datei.is_file():
                dateien = [{"pfad": str(datei), "anzeige": name,
                            "port": daten.get("port"), "laeuft": name in dienende}]
        modelle[name] = dateien
    return {"modelle": modelle, "dienende": dienende}


def model_dienen(name: str, pfad: str) -> dict:
    """Ein installiertes Modell direkt von der Modellseite dienen lassen: die gewählte Startdatei
    muss nachweislich zu diesem Modell gehören, dann startet sie der Arbeiter auf ihrem Port —
    derselbe Weg wie der Startknopf der Hauptseite. Das Modell auf dem Port wird vorher
    angehalten; die Rückfrage der Seite sagt das ausdrücklich."""
    if not name:
        return {"fehler": language.t("helper.model_name_missing")}
    dateien = model_startdateien()["modelle"].get(str(name)) or []
    datei = next((k for k in dateien if k["pfad"] == str(pfad)), None)
    if not datei:
        return {"fehler": language.t("helper.model_start_no_file",
                                     values={"datei": str(pfad) or "—"})}
    return strata_io.new_start(config=datei["pfad"], port=int(datei.get("port") or 8080),
                               force=True, reporter=lambda s: print(s, flush=True))


def model_layout(aktion: str) -> dict:
    """Der Umzugsplan für gemischte Modellordner und, nach Rückfrage, der Umzug selbst
    (28.12.2026, Benutzer: zwei Qwen-Modelle in einem Ordner — Strata meckert beim Start).
    Dient gerade eine Familie, bleibt sie stehen; nach dem Umzug heilt die Pfadheilung."""
    dienende = []
    try:
        dienende = sorted(strata_io._dienende_modellnamen())
    except Exception:                                  # noqa: BLE001 - ohne Lauf geht der Plan auch
        pass
    ordner = list(dict.fromkeys(strata_io.modell_ordner_lesen()
                                + modell_ordner_auto(strata_io.models_installed())))
    menue = models_menu_cached()
    if aktion == "ausfuehren":
        bericht = strata_io.layout_ausfuehren(_LAYOUTPLAN)
        # nach dem Umzug heilt der Lauf auch die Pack-Verweise (29.12.2026, Benutzer: die
        # Modellseite meldete weiter „Pack zeigt auf fremde Pfade”, weil nur die Configs
        # folgten, die Packs aber nicht gebaut wurden)
        for name in list(_LAYOUTPLAN.get("modelle") or []):
            try:
                for meldung in _heilung_ohne_download(str(name)):
                    bericht.setdefault("meldungen", []).append(meldung)
            except Exception:                        # noqa: BLE001 - der Umzug bleibt gelten
                pass
        models_refresh()
        return bericht
    _LAYOUTPLAN.clear()
    _LAYOUTPLAN.update(strata_io.layout_plan(ordner, menue, dienende=dienende))
    return {"plan": _LAYOUTPLAN}


def model_pfade(name: str, *, bestaetigt: bool) -> dict:
    """Pfade eines Modells berichtigen: ohne Rückfrage der Plan (welche Datei, welcher Pfad,
    wo die Datei wirklich liegt), mit Rückfrage das Umschreiben — jede Datei behält eine
    Vorher-Kopie, gestartet wird danach nie automatisch."""
    if not name:
        return {"fehler": language.t("helper.model_name_missing")}
    if not bestaetigt:
        return {"plan": strata_io.pfad_wiederherstellung(name)}
    bericht = strata_io.pfad_anwenden(name)
    if bericht.get("geaendert"):
        models_refresh()
    return bericht


def _heilung_ohne_download(name: str) -> list[str]:
    """Was der Tuner ohne jeden Download selbst richten kann (29.12.2026, Benutzer: die Katze
    beißt sich in den Schwanz — die Prüfung soll heilen, bevor sie meldet; und: hier lädt nie
    etwas aus dem Netz). Pfade der Configs auf die wahren Orte stellen, und die toten
    Referenzen der Paket-Metadaten mit derselben Karte umschreiben — kein Strata-Lauf, kein
    Setup, kein Download. Gibt die Meldungen über jede Heilung zurück."""
    meldungen: list[str] = []
    memo: dict[str, Any] = {}
    plan = strata_io.pfad_wiederherstellung(name, suche=memo)
    if plan:
        angewandt = strata_io.pfad_anwenden(name, suche=memo)
        meldungen.append(language.t("helper.repair.pfade",
                                    values={"zahl": int(angewandt.get("geaendert") or 0)}))
    umbau = strata_io.pack_pfade_heilen(name)
    for ordner, tau in umbau.items():
        meldungen.append(language.t("helper.repair.pack_pfade",
                                    values={"zahl": len(tau), "ordner": ordner}))
    # Eine vorhandene, aber falsche Hauptdatei (Größe/Prüfumme weicht vom Katalog ab): der
    # gewöhnliche tote-Pfad-Zweig stellt sie nicht um, weil ihr Pfad lebt. Der Katalog ist die
    # Richtschnur — found er die echte Katalogdatei, stellt er die Config darauf um (29.12.2026,
    # Benutzer: die Ornith-Config zeigte auf die Qwen3.6-Datei). Nie ein Download.
    familie, modell, weg = _familie_bau_fuer(name)
    if familie and modell and weg in ("strata", "strata_name"):
        tausche, _ = strata_io.haupt_datei_umschreibung(name, familie, modell)
        if tausche:
            strata_io.haupt_datei_anwenden(tausche)
            meldungen.append(language.t("helper.repair.haupt_datei_um",
                                        values={"datei": Path(str(tausche[0]["neu"])).name}))
    return meldungen


def model_reparatur(name: str) -> dict:
    """Der Reparatiren-Kopf eines Modells, ohne Download: Pin-Pfade, die dieser Rechner nicht
    kennt, werden auf die Orte umgeschrieben, an denen die Dateien wirklich liegen (jede Config
    behält ihre Vorher-Kopie), und die toten Referenzen der Paket-Metadaten werden mit derselben
    Karte umgeschrieben — kein Strata-Lauf, kein Setup, nie ein Download. Echte Lücken — Dateien,
    die nirgends zu finden sind — bleiben zurück und melden, dass der Download sie holt;
    gestartet wird danach nie."""
    if not name:
        return {"fehler": language.t("helper.model_name_missing")}
    meldungen = _heilung_ohne_download(name)
    status = 0
    rest = strata_io.pfad_pruefung(name)
    if rest.get("fehlend"):
        meldungen.append(language.t("helper.repair.download_noetig",
                                    values={"zahl": len(rest["fehlend"])}))
        status = status or 1
    if rest.get("packs"):
        zahl = sum(len(v) for v in rest["packs"].values())
        meldungen.append(language.t("helper.repair.pack_offen",
                                    values={"zahl": zahl}))
        status = status or 1
    # Bleibt die Hauptdatei falsch (keine echte Katalogdatei auf dieser Platte gefunden): als
    # Lücke melden, damit der Download die richtige Datei holt — nie stillschweigend stehen lassen.
    familie, modell, weg = _familie_bau_fuer(name)
    if familie and modell and weg in ("strata", "strata_name"):
        falsch = strata_io.haupt_datei_abweichung(name, familie, modell)
        if falsch:
            meldungen.append(language.t("helper.repair.haupt_datei_fehlt",
                                        values={"datei": Path(str(falsch[0])).name}))
            status = status or 1
    models_refresh()
    return {"ok": not status, "status": status, "meldungen": meldungen}


def model_reparatur_all() -> dict:
    """Der Reparatiren-Kopf oben auf der Seite: für jedes installierte Modell dasselbe wie
    sein Einzelknopf. Modelle, deren Dateien echt fehlen, werden nur gemeldet — ihr Download
    bleibt dem Einzelknopf überlassen, kein Sammelknopf läutet ungefragt große Downloads an."""
    modelle = []
    for datensatz in strata_io.models_installed():
        name = str(datensatz["modellname"])
        stand = strata_io.pfad_pruefung(name)
        familie, modell, weg = _familie_bau_fuer(name)
        falsch_haupt = bool(familie and modell and weg in ("strata", "strata_name")
                            and strata_io.haupt_datei_abweichung(name, familie, modell))
        if not stand["fehlend"] and not stand["packs"] and not falsch_haupt:
            continue
        bericht = model_reparatur(name)
        modelle.append({"modellname": name, "status": bericht.get("status"),
                        "meldungen": bericht.get("meldungen") or []})
    models_refresh()
    return {"ok": all(not e["status"] for e in modelle), "modelle": modelle}


# ------------------------------------------------------------------ die Engine einer Modellform

#: Stand des Nachholens einer Formen-Engine. Es läuft immer nur einer: Stratas update-Lock sitzt im
#: Komponentenordner, und zwei Läufe würden einander ins Protokoll schreiben. `prozent` ist -1,
#: solange der Download keine Prozent kennt (eine Form, die gerade geprüft wird).
FORMHOLUNG: dict[str, Any] = {"laufend": False, "form": "", "prozent": -1, "meldung": "",
                              "status": None, "text": "", "protokoll": "", "fertig_am": 0.0}


def form_info(form: str) -> dict:
    """Was für eine Form hier installiert ist und was der Feed für sie bereit hält — das ist die
    Information, die vor dem Download fragt („0.9 GB herunterladen?“). Geladen wird dabei nichts."""
    if not form:
        return {"fehler": language.t("helper.engine_no_shape")}
    stand = strata_io.engine_form_info(form)
    stand["form"] = form
    stand["holung"] = dict(FORMHOLUNG)
    return stand


def form_start(form: str, *, bestaetigt: bool = False) -> dict:
    """Die Formen-Engine nachholen, im eigenen Thread; der Stand dazu steht in FORMHOLUNG.

    Geladen wird nur, wenn der Bildschirm ausdrücklich zugesagt hat: der Schirm holt sich zuerst
    die Größe des Pakets (`form_info`) und fragt, ob heruntergeladen werden soll.
    """
    if not form:
        return {"fehler": language.t("helper.engine_no_shape")}
    if not bestaetigt:
        return {"fehler": language.t("helper.engine_needs_yes")}
    if FORMHOLUNG["laufend"]:
        return {"fehler": language.t("helper.engine_fetch_running",
                                     values={"form": FORMHOLUNG["form"]})}
    if not strata_io.steuerung_ordner().is_dir():
        return {"fehler": language.t("helper.engine_no_control")}
    FORMHOLUNG.update({"laufend": True, "form": form, "prozent": -1, "meldung": "", "status": None,
                       "text": "", "fertig_am": 0.0,
                       "protokoll": language.t("helper.engine_fetch_started",
                                               values={"form": form})})
    try:
        threading.Thread(target=_form_holen, args=(form,), daemon=True).start()
    except Exception as exc:  # noqa: BLE001 - ein fehlgeschlagener Start darf keinen Lauf stehen lassen
        FORMHOLUNG.update({"laufend": False, "status": -1, "text": f"{type(exc).__name__}: {exc}"})
        return {"fehler": FORMHOLUNG["text"]}
    return {"ok": True, "laufend": True}


def _form_holen(form: str) -> None:
    """Stratas eigenen Weg laufen lassen (`shape_engine.refresh`): jede Zeile der Steuerung ins
    Protokoll, die Prozent des Downloads in FORMHOLUNG, am Ende der Grundtext der Steuerung."""
    zeilen: list[str] = []

    def melden(text: str) -> None:
        text = str(text).strip()
        if not text:
            return
        zeilen.append(text)
        FORMHOLUNG["meldung"] = text
        FORMHOLUNG["protokoll"] = "\n".join(zeilen[-40:])

    def fortschritt(haben: int, sind: int) -> None:
        FORMHOLUNG["prozent"] = int(haben * 100 / sind) if sind > 0 else -1

    try:
        rueckgabe, ergebnis = strata_io.engine_holen(form, reporter=melden,
                                                     fortschritt=fortschritt)
    except Exception as exc:                                   # noqa: BLE001 - der Lauf endet immer
        rueckgabe, ergebnis = -1, {"ok": False, "note": f"{type(exc).__name__}: {exc}"}
    FORMHOLUNG["status"] = rueckgabe
    FORMHOLUNG["text"] = str(ergebnis.get("note") or "")
    if ergebnis.get("ok"):
        FORMHOLUNG["prozent"] = 100
        strata_io.engine_vorrat_vergessen()      # die neue Engine liegt jetzt auf der Platte
        # Ein Paket, das gerade erst da ist, zieht die Pfade nach: eine Config, die noch auf
        # einen Bau derselben Form zeigte, den es hier nie gab, zeigt jetzt auf das neue Paket.
        # Am 25.12.2026 hielt eine q4_lite-Config an shapes/q4_lite/engine/0.1.89-…/strata-vision
        # fest, die Prüfung meldete ein fehlendes Bildprogramm, und nichts wurde übernommen.
        for pfad in strata_io.update_fix_configs(EXTRA_FOLDER):
            melden(pfad)
    # Die Steuerung sagt in ihrem eigenen Satz, was sie getan hat — der steht da, wo es hingeht.
    FORMHOLUNG["meldung"] = FORMHOLUNG["text"] or language.t(
        "helper.engine_fetch_done" if ergebnis.get("ok") else "helper.engine_fetch_failed",
        values={"form": form})
    FORMHOLUNG["laufend"] = False
    FORMHOLUNG["fertig_am"] = time.time()


# --------------------------------------------------------------------------- der Server

class Treatment(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, form: str, *args) -> None:                  # kein Protokoll-Rauschen im Terminal
        return

    def handle_error(self) -> None:
        # Der Browser bricht ab, während der Helfer noch sendet (Neuladen, Tab-Wechsel,
        # ersetzter Poll): socketserver würde zu jedem abgebrochenen Request das ganze
        # Traceback ins Protokell schreiben (Log der Neuinstallation vom 29.12.2026,
        # zwei BrokenPipeError). Die Antwort war schon unterwegs — kein Fehlerfall.
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError,
                                          ConnectionAbortedError)):
            return
        super().handle_error()

    # ------------------------------------------------------------------ einfach
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path, frage = parsed.path, parse_qs(parsed.query)
        if LAN_MODE:
            self._lan_get(path, frage)
            return
        if path in ("/", "/index.html"):
            self._file(UI / "index.html", "text/html; charset=utf-8")
        elif path in ("/ergebnis", "/ergebnis.html"):
            self._file(UI / "ergebnis.html", "text/html; charset=utf-8")
        elif path in ("/models", "/models.html"):
            self._file(UI / "models.html", "text/html; charset=utf-8")
        elif path in ("/app.js", "/ergebnis.js", "/models.js", "/style.css", "/app.css"):
            self._file(UI / path.lstrip("/"), "text/javascript; charset=utf-8" if path.endswith(".js")
                        else "text/css; charset=utf-8")
        elif path in ("/favicon.svg", "/favicon.ico"):
            # The tab icon. One source: the SVG the page links is the package's icon.svg,
            # so the tab and the desktop icon cannot drift apart. The .ico route answers the
            # request a browser makes when it does not honour the link element; there the
            # small PNG (ui/favicon.png, 64 px, made by tools/make_icon.py) is served,
            # because a 1024 px picture costs 320 KB in a tab for nothing.
            self._file(WURZEL / "icon.svg" if path.endswith(".svg") else UI / "favicon.png",
                       "image/svg+xml" if path.endswith(".svg") else "image/png")
        elif path == "/api/beginning":
            self._json(beginning())
        elif path == "/api/models":
            self._json(models_state())
        elif path == "/api/models/startdateien":
            self._json(model_startdateien())
        elif path == "/api/model_updates":
            self._json({"modelle": model_updates().get("modelle") or [],
                        "faele": update_faelle()})
        elif path == "/api/config":
            oneself = frage.get("pfad", [""])[0]
            try:
                self._json(options_for(oneself))
            except FileNotFoundError:
                self._json({"fehler": language.t("helper.no_file", values={"datei": oneself})}, 404)
            except Exception as exc:                                   # noqa: BLE001
                self._json({"fehler": f"{oneself}: {type(exc).__name__}: {exc}"}, 400)
        elif path == "/api/run":
            self._json({"laufende": strata_io.run_info()})
        elif path == "/api/runs":
            self._json(sweep.runs_read())
        elif path.startswith("/api/run/"):
            try:
                content = sweep.run_read(path[len("/api/run/"):])
            except ValueError as exc:
                self._json({"fehler": str(exc)}, 400)
                return
            self._json(content or {"fehler": language.t("helper.no_saved_run")}, 200 if content else 404)
        elif path == "/api/plan":
            oneself = frage.get("pfad", [""])[0]
            self._json(plan_read(oneself) if oneself else {"fehler": language.t("helper.no_config")},
                       200 if oneself else 400)
        elif path == "/api/sweep":
            self._json(last_sweep())
        elif path == "/api/auswertung":
            # Read-only: rechnet nur die gespeicherten Läufe einer Config zusammen.
            oneself = frage.get("pfad", [""])[0]
            if not oneself:
                self._json({"fehler": language.t("helper.no_config")}, 400)
            else:
                self._json(score.auswertung(oneself))
        elif path == "/api/lexicon":
            # Die Seite holt sich ihre Texte; fehlende Schlüssel bleiben sichtbar.
            self._json({"sprache": language.LANGUAGE,
                        "woerter": language.lexicon(),
                        "fehlend": language.missing_keys(language.LANGUAGE)})
        elif path == "/api/helper":
            self._json(helper_state())
        elif path == "/api/update":
            self._json(update_state())
        elif path == "/api/tuner_update":
            if (not TUNER_UPDATE["prüfung_laeuft"] and not TUNER_UPDATE["laufend"]
                    and time.time() - TUNER_UPDATE["geprüft_am"] > TUNER_PRUEF_ALTER):
                threading.Thread(target=tuner_update_pruefen, daemon=True).start()
            self._json({"ok": True, "marke": HELFER_MARKE, "fassung": FASSUNG,
                        "laufend": TUNER_UPDATE["laufend"], "meldung": TUNER_UPDATE["meldung"],
                        "protokoll": TUNER_UPDATE["protokoll"], "status": TUNER_UPDATE["status"],
                        "neuer_stand": TUNER_UPDATE["neuer_stand"],
                        "geprüft_am": TUNER_UPDATE["geprüft_am"]})
        elif path == "/api/engine/run":
            self._json({"holung": dict(FORMHOLUNG)})
        elif path == "/api/options":
            oneself = frage.get("pfad", [""])[0]
            grund = self._options_lay_out(
                    oneself,
                    erlaubt_platzierung=_flag(frage, "erlaubt_platzierung"),
                    erlaubt_nicht_wiederholbar=_flag(frage, "erlaubt_nicht_wiederholbar")) \
                if oneself else {"fehler": language.t("helper.no_config")}
            self._json(grund, 200 if oneself else 400)
        else:
            self._json({"fehler": language.t("helper.address_unknown")}, 404)

    def _lan_get(self, path: str, frage: dict) -> None:
        """Only the reduced, read-only LAN page and its two read APIs."""
        if path in ("/", "/index.html", "/lan", "/lan.html"):
            self._file(UI / "lan.html", "text/html; charset=utf-8")
        elif path in ("/lan.js", "/lan.css", "/style.css"):
            name = path.lstrip("/")
            typ = "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8"
            self._file(UI / name, typ)
        elif path in ("/favicon.svg", "/favicon.ico"):
            # Same tab icon as the full page; static, read-only, no state.
            self._file(WURZEL / "icon.svg" if path.endswith(".svg") else UI / "favicon.png",
                       "image/svg+xml" if path.endswith(".svg") else "image/png")
        elif path == "/api/helper":
            self._json(helper_state())
        elif path == "/api/lan/state":
            self._json(lan_state())
        elif path == "/api/lan/ping":
            self._json(lan_ping())
        elif path == "/api/lexicon":
            self._json({"sprache": language.LANGUAGE, "woerter": language.lexicon(),
                        "fehlend": language.missing_keys(language.LANGUAGE)})
        elif path == "/api/config":
            oneself = frage.get("pfad", [""])[0]
            try:
                self._json(lan_config(oneself))
            except PermissionError as exc:
                self._json({"fehler": str(exc)}, 403)
            except FileNotFoundError:
                self._json({"fehler": language.t("helper.no_file", values={"datei": oneself})}, 404)
            except Exception as exc:  # noqa: BLE001 - show the reason in the LAN page
                self._json({"fehler": f"{type(exc).__name__}: {exc}"}, 400)
        else:
            # In particular /api/beginning, /api/options, /api/run and all
            # measurement/update routes are not reachable in LAN mode.
            self._json({"fehler": "This route is not available in LAN mode"}, 403)

    def _lan_post(self, path: str, body: dict) -> None:
        """The only LAN writes are a search and a restart of a known config."""
        if path == "/api/lan/suchen":
            result = lan_search()
            code = int(result.pop("code", 200))
            self._json(result, code)
            return
        if path == "/api/lan/restart":
            try:
                self._json(lan_restart(body))
            except PermissionError as exc:
                self._json({"fehler": str(exc)}, 403)
            except Exception as exc:  # noqa: BLE001 - show the restart error
                self._json({"fehler": f"{type(exc).__name__}: {exc}"}, 400)
            return
        # This also rejects /api/apply, /api/live, /api/measure, /api/sweep,
        # /api/auto, /api/update, /api/engine and every other old route.
        self._json({"fehler": "This route is not available in LAN mode"}, 403)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._body()
        if LAN_MODE:
            self._lan_post(path, body)
            return
        # Ein Stop ist für jede Fassung gleich: er ändert nichts an einer Datei und startet nichts
        # neu — nur der laufende Betrieb endet. In der kleinen LAN-Seite steht derselbe Schritt.
        if path == "/api/engine" and body.get("aktion") == "alle_stoppen":
            self._json(strata_io.stop_every_instance(
                reporter=lambda message: print(message, flush=True)))
            return
        try:
            if path == "/api/apply":
                self._json(apply(body["pfad"], body.get("aenderungen", []),
                                    new_start=bool(body.get("neu_starten"))))
            elif path == "/api/live":
                self._json(self._live(body))
            elif path == "/api/measure":
                dauer = int(body.get("zeit") or 0)
                anlage = int(body.get("port") or 0) or serving_port()
                if dauer:
                    # Die Beobachtung: der Zeitraum wird zugeschaut, keine eigne Anfrage gesendet.
                    if not anlage:
                        self._json({"fehler": language.t("helper.watch.no_port")})
                    else:
                        self._json(measure.beobachtung(anlage, dauer_s=dauer,
                                                        keys=body.get("schluessel") or serving_key(anlage)))
                else:
                    self._json(measure.messblock(int(body["port"]), config="Schnellmessung",
                                                 rounds=int(body.get("runden", 2)),
                                                 keys=body.get("schluessel")))
            elif path == "/api/sweep":
                self._json(self._sweep_start(body))
            elif path == "/api/recheck":
                self._json(self._after_measure(body))
            elif path == "/api/models/install":
                self._json(install_start(str(body.get("familie", "")), str(body.get("modell", "")),
                                            trotz_download=bool(body.get("download")),
                                            models_dir=str(body.get("ordner") or "")))
            elif path == "/api/models/install/pause":
                self._json(install_pause())
            elif path == "/api/models/install/resume":
                self._json(install_resume())
            elif path == "/api/models/refresh":
                models_refresh()
                self._json({"ok": True})
            elif path == "/api/models/delete":
                self._json(models_delete(str(body.get("modellname", "")),
                                            bestaetigt=bool(body.get("bestaetigt"))))
            elif path == "/api/models/folders":
                self._json(model_ordner_aktion(body))
            elif path == "/api/models/setup":
                self._json(install_start(str(body.get("familie", "")), str(body.get("modell", "")),
                                            gguf_dir=str(body.get("ordner", ""))))
            elif path == "/api/models/start":
                self._json(model_dienen(str(body.get("modellname", "")),
                                        str(body.get("pfad", ""))))
            elif path == "/api/models/check":
                self._json(check_model(str(body.get("modellname", ""))))
            elif path == "/api/models/table":
                self._json(table_refresh(str(body.get("familie", "")),
                                         bestaetigt=bool(body.get("bestaetigt"))))
            elif path == "/api/models/layout":
                self._json(model_layout(str(body.get("aktion", "plan"))))
            elif path == "/api/models/paths":
                self._json(model_pfade(str(body.get("modellname", "")),
                                          bestaetigt=bool(body.get("bestaetigt"))))
            elif path == "/api/models/repair":
                self._json(model_reparatur(str(body.get("modellname", ""))))
            elif path == "/api/models/repair_all":
                self._json(model_reparatur_all())
            elif path == "/api/model_updates/antwort":
                self._json(update_faelle_antwort(str(body.get("fall") or ""),
                                                 str(body.get("aktion") or "")))
            elif path == "/api/model_updates/uebernehmen":
                self._json(update_uebernehmen(str(body.get("fall") or "")))
            elif path == "/api/model_updates/freigeben":
                self._json(update_freigeben(str(body.get("fall") or ""),
                                            bestaetigt=bool(body.get("bestaetigt"))))
            elif path == "/api/check":
                self._json(check_config(str(body.get("pfad", ""))))
            elif path == "/api/repair":
                self._json({"meldungen": strata_io.heal_config_file(str(body.get("pfad", "")))})
            elif path == "/api/engine/info":
                self._json(form_info(str(body.get("form", ""))))
            elif path == "/api/engine/fetch":
                self._json(form_start(str(body.get("form", "")),
                                      bestaetigt=body.get("bestaetigt") is True))
            elif path == "/api/update":
                action = body.get("aktion")
                if action == "pruefen":
                    threading.Thread(target=update_check, daemon=True).start()
                    self._json({"ok": True, "pruefung_laeuft": True})
                elif action == "update":
                    port = body.get("port")
                    self._json(update_start(model_stop=bool(body.get("modell_stopp")),
                                              port=int(port) if port else None))
                else:
                    self._json({"fehler": language.t("helper.update_action", values={"aktion": action})}, 400)
            elif path == "/api/tuner_update":
                if body.get("aktion") == "update":
                    self._json(tuner_update_start())
                else:
                    self._json({"fehler": language.t("helper.update_action",
                                                     values={"aktion": body.get("aktion")})}, 400)
            elif path == "/api/auto":
                self._json(self._auto_start(body))
            elif path == "/api/run/delete":
                try:
                    self._json({"geloescht": sweep.run_delete(str(body.get("id", "")))})
                except ValueError as exc:
                    self._json({"fehler": str(exc)}, 400)
            elif path == "/api/runs/delete":
                # Alle Läufe, die die Ergebnisseite gerade zeigt; ein laufender Messlauf bleibt.
                try:
                    self._json(sweep.runs_delete(list(body.get("ids") or [])))
                except ValueError as exc:
                    self._json({"fehler": str(exc)}, 400)
            elif path == "/api/sweep/abort":
                for run in sweep.RUNS.values():
                    run.cancel()
                self._json({"ok": True})
            elif path == "/api/engine":
                self._json(self._engine(body))
            elif path == "/api/pick":
                answer = self._pick(body)
                if answer.get("pfad"):
                    answer = datei_aufnehmen(answer["pfad"]) | {
                        "configs": strata_io.configs(EXTRA_FOLDER)}
                self._json(answer)
            elif path == "/api/plan":
                self._json(plan_write(body.get("pfad", ""), body.get("plan") or {}))
            elif path == "/api/folder":
                EXTRA_FOLDER.extend([p for p in body.get("pfade", []) if p])
                self._json({"configs": strata_io.configs(EXTRA_FOLDER)})
            else:
                self._json({"fehler": language.t("helper.address_unknown")}, 404)
        except Exception as exc:                                       # noqa: BLE001 - der Grund gehört in den Bildschirm
            self._json({"fehler": f"{type(exc).__name__}: {exc}"}, 400)

    # ------------------------------------------------------------------ Bausteine
    def _live(self, k: dict) -> dict:
        port = int(k["port"])
        action = k.get("aktion")
        if action == "settings":
            path = k.get("pfad") or strata_io.config_on_port(port)
            values, findings = settings_values(path, k.get("daten", {}))
            if findings:
                return {"fehler": language.t("helper.live_fits_not"), "fund": findings}
            if not values:
                return {"code": 200, "antwort": {"ok": True}, "uebersprungen": True}
            code, answer = strata_io.frage(port, "/settings", methode="POST",
                                            data={"defaults": values}, keys=k.get("schluessel"))
            return {"code": code, "antwort": answer}
        if action == "vram":
            code, answer = strata_io.frage(port, "/v1/vram", methode="POST",
                                            data={"reserve_mib": k.get("reserve_mib")}, keys=k.get("schluessel"))
            return {"code": code, "antwort": answer}
        if action == "status":
            code, answer = strata_io.frage(port, "/status", keys=k.get("schluessel"))
            return {"code": code, "antwort": answer}
        if action == "config":
            code, answer = strata_io.frage(port, "/config", keys=k.get("schluessel"))
            return {"code": code, "antwort": answer}
        return {"fehler": language.t("helper.live_action", values={"aktion": action})}

    def _after_measure(self, k: dict) -> dict:
        """Die gewählten Kandidaten gemeinsam messen — in dem Lauf, aus dem sie hervorgehen.

        Ein eigener Lauf wäre eine zweite Antwort auf dieselbe Frage; der Nutzer will den gemeinsamen
        Messblock als weiteren Kandidaten des früheren Laufes (22.12.2026)."""
        run_id = str(k.get("id") or "")
        try:
            run = sweep.run_restore(run_id)
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return {"fehler": language.t("helper.run_not_found", values={"id": run_id,
                                                            "fehler": str(exc)})}
        if run_id in [l.run_id for l in sweep.RUNS.values()] and run.status == sweep.Run.STATUS_RUNNING:
            return {"fehler": language.t("helper.run_still_running", values={"id": run_id})}
        nodes: list[sweep.Change] = []
        combined_values: dict[str, Any] = {}
        for anderung in k.get("aenderungen", []):
            name = str(anderung.get("name") or "")
            value = anderung.get("wert")
            if name in combined_values and str(combined_values[name]) != str(value):
                return {"fehler": language.t("helper.combination_conflict",
                                             values={"name": name, "ersten": combined_values[name],
                                                     "zweiten": value})}
            combined_values[name] = value
            nodes.append(sweep.Change(name=name, class_name=str(anderung.get("klasse") or "engine"),
                                          value=value, action=str(anderung.get("aktion") or "")))
        if not nodes:
            return {"fehler": language.t("helper.no_change")}
        sweep.RUNS[run.config_path] = run
        threading.Thread(target=run.after_measure, args=(nodes,), daemon=True).start()
        return {"ok": True, "lauf_id": run.run_id, "name": run.name,
                "gruppe": [a.description() for a in nodes]}

    def _sweep_start(self, k: dict) -> dict:
        """Die Gruppe fester Änderungen und die Wertebereiche, die darin durchlaufen werden.

        Ein Eintrag mit mehreren Werten ist ein Bereich: er variiert genau diese eine Option, die
        übrigen Änderungen der Gruppe bleiben in jedem Kandidaten gesetzt. Vor dem Start werden
        Familie, Typ und jeder einzelne Wert gegen denselben Katalog geprüft wie beim Anwenden.
        """
        try:
            data = strata_io.read_config(k["pfad"])
        except (KeyError, OSError, ValueError) as exc:
            return {"fehler": language.t("helper.config_readable", values={"fehler": str(exc)})}
        info = strata_io.engine_info(data)
        environment = Environment(family=info["familie"], model_family=info.get("modellfamilie", ""),
                            backend=info["backend"], cards=_cards(data),
                            engine_path=info["pfad"], engine_version=info["version"],
                            vision_program=info["vision_programm"],
                            flags_of_engine=strata_io.flags_of_engine(info["pfad"]),
                            args=info["args"], env=info["env"], konfig=data)
        group: list[sweep.Change] = []
        vary: list[sweep.Knopf] = []
        set_names: dict[tuple[str, str], Any] = {}
        for knopf in k.get("knopfe", []):
            name = knopf.get("name", "")
            class_name = knopf.get("klasse", "engine")
            opt = catalog.option_for(name, class_name, family=environment.family,
                                      model_family=environment.model_family)
            if opt is None:
                return {"fehler": language.t("helper.family_unknown", values={"name": name})}
            action = str(knopf.get("aktion") or "")
            verdict = check(opt, environment, action=action)
            if not verdict.applicable:
                return {"fehler": f"{name}: {verdict.text()}"}
            if knopf.get("werte") is None:
                return {"fehler": language.t("helper.no_values", values={"name": name})}
            values = sweep.values_from_text(knopf.get("werte"), opt.typ)
            normalisierte = []
            for value in values:
                value, errors = strata_io.normalize_value(opt, value)
                if errors:
                    return {"fehler": f"{name}: {errors}"}
                normalisierte.append(value)
            if not normalisierte:
                return {"fehler": language.t("helper.no_values", values={"name": name})}
            if len(normalisierte) == 1:
                # Zwei Kandidaten zusammen gemessen, aber zwei setzen dieselbe Stelle auf einen
                # anderen Wert: der Lauf darf nicht entscheiden, welcher Wert gewinnt.
                before = set_names.get((name, class_name))
                if before is not None and str(before) != str(normalisierte[0]):
                    return {"fehler": language.t("helper.combination_conflict",
                                                 values={"name": name, "ersten": before,
                                                         "zweiten": normalisierte[0]})}
                set_names[(name, class_name)] = normalisierte[0]
                group.append(sweep.Change(name=name, class_name=class_name, value=normalisierte[0],
                                              action=knopf.get("aktion", "")))
            else:
                vary.append(sweep.Knopf(name=name, class_name=class_name, values=normalisierte,
                                            action=knopf.get("aktion", "")))
        if not group and not vary:
            return {"fehler": language.t("helper.no_change")}
        count = sweep.candidate_number(vary)
        if count > sweep.CANDIDATES_LIMIT:
            return {"fehler": language.t("helper.candidates_to_many",
                                        values={"anzahl": count, "grenze": sweep.CANDIDATES_LIMIT})}
        run = sweep.start(config_path=k["pfad"], group=group, vary=vary,
                            mode=sweep.Run.MODE_APPLY_CHANGES, rounds=int(k.get("runden", sweep.ROUNDS_DEFAULT_VALUE)),
                            keys=k.get("schluessel"), profil=k.get("profil") or _profil_for(k["pfad"]))
        return {"ok": True, "kandidaten": count, "gruppe": [a.description() for a in group],
                "variiere": [x.description() for x in vary],
                "knopfe": [x.description() for x in vary] + [a.description() for a in group]}

    def _options_lay_out(self, path: str, erlaubt_platzierung: bool = True,
                         erlaubt_nicht_wiederholbar: bool = True) -> dict:
        """Die ankreuzbaren Tempo-Optionen dieser Config, mit dem Grund für jeden, der nicht geht."""
        try:
            data = strata_io.read_config(path)
        except (OSError, ValueError) as exc:
            return {"fehler": f"{path}: {exc}"}
        chosen, left_out = auto_tune.tips(
            data, allowed_placement=erlaubt_platzierung,
            allowed_not_repeatable=erlaubt_nicht_wiederholbar,
            extras=auto_tune.extra_option(data))
        table = options_extract.load()
        control_version = strata_io.engine_info(data).get("version") or ""
        return {"fassung": table.get("fassung", ""),
                "tabelle_unpassend": bool(table.get("tabelle_unpassend")),
                "control_fassung": control_version,
                "familie": auto_tune.family_of_config(data),
                "backend": auto_tune.backend_of_config(data),
                "optionen": [self._options_words(v) for v in chosen],
                "ausgelassen": [{"id": identifier, "grund": reason} for identifier, reason in left_out]}

    @staticmethod
    def _options_words(tip) -> dict:
        return {"id": tip.options_id, "etikett": tip.etikett,
                "antwort": auto_tune.ANSWER_TXT.get(tip.answer, tip.answer),
                "herkunft": tip.origin,
                "aenderungen": [{"name": a.name, "wert": a.value,
                                 "klasse": a.class_name, "aktion": a.action}
                                for a in tip.changes],
                "varianten": [[{"name": a.name, "wert": a.value,
                                 "klasse": a.class_name, "aktion": a.action}
                               for a in variant]
                              for variant in tip.candidates()],
                "kandidaten": [", ".join(str(a.value) for a in variant)
                               for variant in tip.candidates()],
                "bedingungen": list(tip.conditions), "ungeprueft": list(tip.unchecked)}

    def _auto_start(self, k: dict) -> dict:
        """Der Einzeln-Lauf: jeder Wert aus dem Messplan für sich, am Ende die Gewinne gemeinsam.

        Der Messplan kommt seit dem Umbau am 25.12.2026 von der rechten Karte: Ein Eintrag mit
        `werte` gehört zu einer Katalog-Option (pro Wert ein Kandidat, einer nach dem anderen);
        ein Eintrag mit `flaggen` ist ein Paket aus der Strata-Tabelle (ein Kandidat, alle
        Flaggen zusammen). Die Zeit ist das Maß, nicht die Kandidatenzahl."""
        path = k.get("pfad") or ""
        plan = list(k.get("plan") or [])
        if not path or not plan:
            return {"fehler": language.t("helper.no_config_no_option")}
        try:
            data = strata_io.read_config(path)
        except (OSError, ValueError) as exc:
            return {"fehler": f"{path}: {exc}"}
        time = float(k.get("zeit_min") or 60.0)
        info = strata_io.engine_info(data)
        environment = Environment(family=info["familie"], model_family=info.get("modellfamilie", ""),
                                  backend=info["backend"], cards=_cards(data),
                                  engine_path=info["pfad"], engine_version=info["version"],
                                  vision_program=info["vision_programm"],
                                  flags_of_engine=strata_io.flags_of_engine(info["pfad"]),
                                  args=info["args"], env=info["env"], konfig=data)
        chosen = []
        for eintrag in plan:
            if eintrag.get("flaggen"):
                # Ein Paket: die Flaggen gehören zusammen und werden als ein Kandidat gemessen.
                # Der Katalog prüft jede Flagge mit, was er über sie weiß; er kennt sie nicht,
                # kommt das Paket aus Stratas eigener Tabelle und darf trotzdem messen.
                changes = []
                for flag in eintrag["flaggen"]:
                    name = str(flag.get("name") or "")
                    class_name = str(flag.get("klasse") or "engine")
                    action = str(flag.get("aktion") or "")
                    opt = catalog.option_for(name, class_name, family=environment.family,
                                             model_family=environment.model_family)
                    if opt is not None:
                        verdict = check(opt, environment, action=action)
                        if not verdict.applicable:
                            return {"fehler": f"{name}: {verdict.text()}"}
                    else:
                        opt = catalog.option_for(name, class_name)
                    try:
                        wert, errors = strata_io.normalize_value(opt, flag.get("wert")) if opt \
                            else (flag.get("wert"), "")
                    except Exception:
                        wert, errors = flag.get("wert"), ""
                    if errors:
                        return {"fehler": f"{name}: {errors}"}
                    changes.append(sweep.Change(name=name, class_name=class_name, value=wert,
                                                action=action))
                chosen.append(auto_tune.Optionsvorschlag(
                    options_id=str(eintrag.get("name") or "paket"),
                    etikett=str(eintrag.get("etikett") or eintrag.get("name") or ""),
                    answer="exact", changes=changes, mehrere=[],
                    origin=language.t("auto.answer.measured")))
                continue
            name = str(eintrag.get("name") or "")
            class_name = str(eintrag.get("klasse") or "engine")
            action = str(eintrag.get("aktion") or "")
            opt = catalog.option_for(name, class_name, family=environment.family,
                                     model_family=environment.model_family)
            if opt is None:
                return {"fehler": language.t("helper.family_unknown", values={"name": name})}
            verdict = check(opt, environment, action=action)
            if not verdict.applicable:
                return {"fehler": f"{name}: {verdict.text()}"}
            mehrere = []
            for wert in eintrag.get("werte") or []:
                wert, errors = strata_io.normalize_value(opt, wert)
                if errors:
                    return {"fehler": f"{name}: {errors}"}
                mehrere.append([sweep.Change(name=name, class_name=class_name, value=wert,
                                             action=action)])
            if not mehrere:
                return {"fehler": language.t("helper.no_values", values={"name": name})}
            chosen.append(auto_tune.Optionsvorschlag(
                options_id=name, etikett=name, answer="exact", changes=[], mehrere=mehrere,
                origin=language.t("auto.answer.measured")))
        if not chosen:
            return {"fehler": language.t("helper.chosen_options_none")}
        run = auto_tune.AutoRun(
            options=chosen, config_path=path, group=[], vary=[],
            mode=sweep.Run.MODE_APPLY_CHANGES, rounds=int(k.get("runden", sweep.ROUNDS_DEFAULT_VALUE)),
            keys=k.get("schluessel"), time_budget_s=time,
            profil=k.get("profil") or _profil_for(path))
        sweep.RUNS[run.config_path] = run
        faden = threading.Thread(target=run.durchlauf, daemon=True)
        faden.start()
        return {"ok": True, "optionen": [v.options_id for v in chosen], "zeit_min": time,
                "kandidaten": run.candidates_whole}

    def _engine(self, k: dict) -> dict:
        action = k.get("aktion")
        profil = k.get("profil")
        if action == "stop":
            return strata_io.stop(profil)
        if action in ("start", "neu_starten"):
            # Auch von hier aus gilt: der laufende Arbeiter muss vorher weg sein, sonst endet der
            # Start bei „Port already in use" (20.12.2026, 23:30 Uhr). Ist die Config-Datei bekannt,
            # startet sie selbst — das Preset kennt die abgestimmten Flags nicht und schreibt die
            # Datei neu (21.12.2026).
            path = str(k.get("pfad") or "")
            port = k.get("port")
            if path and not port:
                try:
                    port = int(strata_io.read_config(path).get("port") or 8080)
                except (OSError, ValueError):
                    port = None
            beginning = profil or (_profil_for(path) if path else None)
            try:
                return strata_io.new_start(beginning, config=path or None, port=port, force=True,
                                             reporter=lambda s: print(s, flush=True))
            except Exception as exc:                               # noqa: BLE001 - der Grund gehört auf den Bildschirm
                return {"ok": False, "fehler": f"{type(exc).__name__}: {exc}", "ausgabe": ""}
        return {"fehler": f"unbekannte Engine-Aktion {action}"}

    def _pick(self, k: dict) -> dict:
        """Ein echtes Dateiauswahlfenster (zenity, kdialog oder qarma), damit auch Configs außerhalb
        der bekannten Ordner geladen werden können."""
        beginning = k.get("anfang") or str(Path.home() / ".local/share/strata/install")
        for program in (["zenity", "--file-selection", f"--filename={beginning}/", "--title=Config wählen"],
                         ["kdialog", "--getopenfilename", beginning, "*.json"],
                         ["qarma", "--title=Config wählen"]):
            try:
                proc = subprocess.run(program, capture_output=True, text=True, timeout=600)
            except (OSError, subprocess.SubprocessError):
                continue
            path = (proc.stdout or "").strip()
            if proc.returncode == 0 and path and Path(path).is_file():
                return {"pfad": path}
            if proc.returncode != 0 and program[0] in {"zenity", "kdialog", "qarma"} and not path:
                continue
        return {"fehler": language.t("helper.no_file_dialog")}

    # ------------------------------------------------------------------kleinzeug
    def _body(self) -> dict:
        length = int(self.headers.get("content-length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            return {}

    def _json(self, data, code: int = 200) -> None:
        text = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def _file(self, path: Path, typ: str) -> None:
        if not path.is_file():
            self._json({"fehler": f"{path.name} fehlt"}, 404)
            return
        text = path.read_bytes()
        self.send_response(200)
        self.send_header("content-type", typ)
        self.send_header("content-length", str(len(text)))
        # Der Helfer ändert ui/app.js mitten im Betrieb: ohne diese Zeile liefert der Browser
        # stundenlang die alte Bildschirmdatei und zeigt Knöpfe, die es nicht mehr gibt
        # (20.12.2026, 23:40 Uhr: „nur zum Messen" statt „übernehmen").
        self.send_header("cache-control", "no-store")
        self.send_header("pragma", "no-cache")
        self.end_headers()
        self.wfile.write(text)


def hauptlauf() -> int:
    global LAN_MODE, SERVER_PORT
    parser = argparse.ArgumentParser(description=language.t("helper.cli_description"))
    parser.add_argument("--port", type=int, default=8790, help=language.t("helper.cli_port"))
    parser.add_argument("--config", default="", help=language.t("helper.cli_config"))
    parser.add_argument("--lan", action="store_true", help=language.t("helper.cli_lan"))
    args = parser.parse_args()
    LAN_MODE = args.lan
    SERVER_PORT = args.port
    # Der Prozess vergleicht später immer mit diesem Startstand, nicht mit einem Git-HEAD,
    # der sich im Ordner inzwischen geändert haben kann.
    tuner_start_commit()
    if LAN_MODE and args.config:
        parser.error("--config is only available without --lan")
    host = "0.0.0.0" if LAN_MODE else "127.0.0.1"
    server = ThreadingHTTPServer((host, args.port), Treatment)
    if LAN_MODE:
        print(f"Strata-Tuner (LAN, ohne Authentifizierung): http://{host}:{args.port}/")
        for address in lan_discovery.local_ipv4():
            print(f"Strata-Tuner (LAN): http://{address}:{args.port}/")
        print("Nur Config lesen/laden, LAN-Suche und Neustart sind freigegeben.")
    else:
        print(f"Strata-Tuner: http://127.0.0.1:{args.port}")
        # Gleich beim Start die Startdateien prüfen: ein System kann tagelang Configs mit
        # toten oder veralteten Paketpfaden mit sich tragen, ohne dass jemand ein Update
        # klickt — die Heilung darf nicht am Update-Lauf hängen (24.12.2026).
        for nachricht in strata_io.update_fix_configs():
            print(f"Startdateien: {nachricht}")
        # Ein angehaltener Download (Pause oder Update-Unterbrechung) steht in `daten/install.json`:
        # beim Start zurückholen, damit die Models-Seite ihn gleich mit Resume-Knopf zeigt — nach
        # einem Update sonst verloren (29.12.2026, Benutzer).
        _install_daten_wiederherstellen()
        # Und der letzte beendete Lauf: eine Antwort, die nur im Speicher stand, war nach
        # einem Helfer-Neustart verloren (31.12.2026, Benutzer: „keine Rückmeldung").
        _zuletzt_lesen()
        # Das Start-Icon heilt sich selbst: ein übergeschiebener Ordner verliert gern die
        # Ausführungsrechte, und ein altes Icon zeigte schon mal auf einen anderen Ordner.
        # Der Helfer schreibt beim Start denselben Starter, den der Installer schreibt —
        # mit `sh` vor dem Pfad, damit die Rechtefrage dem Icon egal ist.
        try:
            install.install_desktop(WURZEL)
        except Exception as exc:  # noqa: BLE001 - die Icon-Heilung darf den Helfer nicht aufhalten
            print(f"Start-Icon: {exc}")
        # Beim Start nach einem Strata-Update fragen: die Auskunft nennt auch die Startdatei je
        # Modellform, und neue Startdateien ohne Vorlage fallen erst hier auf. Der Start wartet
        # nicht darauf — die Seite zeigt den Stand, sobald die Prüfung da ist.
        threading.Thread(target=update_check, daemon=True).start()
        # Dieselbe Regel für den Tuner selbst: der „Update"-Knopf der Kopfzeile wird beim Start
        # grün (aktuell) oder rot (neue Fassung) gezeichnet, ohne dass jemand klickt.
        # Seit 0.1.38 liegen die Config-Kopien im Sicherungsordner `Backup`; was vorher neben
        # den Configs lag (bis zu 32 Stück), wandert beim Start einmalig um.
        umgezogen = strata_io.backen_umzug()
        if umgezogen:
            print(f"Sicherung: {umgezogen} alte Config-Kopie(en) nach {strata_io.BACKEN_FOLDER} gelegt")
        threading.Thread(target=tuner_update_pruefen, daemon=True).start()
    if args.config:
        print(f"geöffnete Config: {args.config}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbeendet")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(hauptlauf())
