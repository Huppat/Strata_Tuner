"""Der automatisierte Tuning-Lauf: die geänderten Werte gemeinsam messen.

Ablauf eines Laufes:

  1. Die Basis messen (mehrere Runden; Median und beste Runde daraus).
  2. Die Gruppe der geänderten Werte gemeinsam einstellen und messen. Ein Wertebereich variiert
     dabei genau diese eine Option; die übrigen Änderungen bleiben in jedem Kandidaten gesetzt.
  3. Am Ende die Ergebnisse nebeneinander stellen und eine Gesamtbewertung schicken (Tempo,
     Antwortqualität, Empfehlung). Ein positiver Gewinn ist eine Empfehlung; Rauschen ist nur ein
     Hinweis und sperrt weder eine Empfehlung noch die manuelle Auswahl. Angewendet wird erst auf
     Knopfdruck.

Gemessen wird gegen das laufende Modell auf dem freien Port — die Engine wird nicht für die Basis
angehalten, sondern erst für die Kandidaten. Das Modell aus einem früheren Tuner-Lauf wird dabei
ebenfalls angehalten (das Terminal kennt es nicht), und ein Lauf bricht ab, wenn ein Server auf dem
Port dient, den der Tuner nicht anhalten darf.

Knöpfe, die keine Neustarts brauchen (Sampling, Denken, Grafikspeicher zurückgeben), werden immer
zuerst und ohne jede Unterbrechung durchlaufen.
"""
from __future__ import annotations

import copy
import itertools
import math
import os
import re
import json
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import measure
import strata_io
import catalog
import language

WORK_FOLDER = Path(__file__).resolve().parent / "laeufe"
CANDIDATES_LIMIT = 24


def _finite_float(value: Any, default: float = 0.0) -> float:
    """Eine endliche Zahl aus Metadaten; kaputte Altwerte bekommen den Standard."""
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _same_config_file(first: Any, second: Any) -> bool:
    """Zwei Config-Pfade auf dieselbe Datei prüfen: aufgelöst und auf dem eigenen System. Ein
    Vergleich von Wörtern reicht nicht, weil dieselbe Datei anders dastehen kann (ein Ordner
    über ein Symbol-Link, auf Windows die Groß- und Kleinschreibung anders)."""
    if not first or not second:
        return False
    return (os.path.normcase(os.path.realpath(str(first)))
            == os.path.normcase(os.path.realpath(str(second))))


def _current_results(base: Any, results: Any) -> list[dict[str, Any]]:
    """Laufblöcke für die Anzeige mit den aktuellen Messregeln neu bewerten.

    Die geladene Datei wird nicht verändert. Ein altes ``nimmt`` oder eine alte
    Schwelle darf eine neue Empfehlung nicht erfinden; ein fehlender Messblock
    bekommt dagegen kein altes positives Urteil mehr.
    """
    if not isinstance(results, list):
        return []
    base = base if isinstance(base, dict) else {}
    current = []
    for entry in results:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        measurement = item.get("messung")
        if isinstance(measurement, dict) and not measurement.get("fehler"):
            item["urteil"] = measure.current_verdict(base, measurement, item.get("urteil"))
        else:
            stored = item.get("urteil") if isinstance(item.get("urteil"), dict) else {}
            reasons = stored.get("gruende") if isinstance(stored.get("gruende"), list) else []
            item["urteil"] = {"gewinn": None, "nimmt": False, "gruende": reasons, "felder": {}}
        current.append(item)
    return current


# --------------------------------------------------------------------------- der Plan

@dataclass
class Change:
    """Eine feste Änderung der Gruppe: ein Name, ein Wert, eine Wirkungsklasse."""
    name: str
    class_name: str                     # live | anfrage | engine
    value: Any = None
    action: str = ""                # anfrage | settings | vram (nur bei live/anfrage)

    def description(self) -> str:
        return f"{self.name} = {self.value}"


@dataclass
class Knopf:
    """Ein Wertebereich, der innerhalb der Gruppe durchprobiert wird."""
    name: str
    class_name: str                     # live | anfrage | engine
    values: list[Any] = field(default_factory=list)
    action: str = ""                # anfrage | settings | vram (nur bei live/anfrage)

    def description(self) -> str:
        return f"{self.name} = {', '.join(str(v) for v in self.values)}"


def candidate_number(vary: list[Knopf]) -> int:
    """Wie viele Kandidaten die Wertebereiche ergeben: das Produkt, mindestens einer."""
    if not vary:
        return 1
    count = 1
    for knopf in vary:
        count *= max(1, len(knopf.values))
    return count


def values_range(min_value: float, max_value: float, steps: int, *, ganzzahlig: bool = False) -> list[Any]:
    """Die Werte zwischen von und bis, gleichmäßig verteilt, ohne Duplikate."""
    steps = max(1, int(steps))
    out: list[Any] = []
    for i in range(steps):
        value = min_value + (max_value - min_value) * (i / (steps - 1) if steps > 1 else 0)
        out.append(int(round(value)) if ganzzahlig else round(value, 6))
    clear: list[Any] = []
    for w in out:
        if w not in clear:
            clear.append(w)
    return clear


def values_from_text(value: Any, typ: str) -> list[Any]:
    """Textlisten ohne Verlust von Dezimalkommas in eine Wertemenge umwandeln.

    Zahlenlisten werden mit dem Zahlenmuster gelesen: ``0,7; 1,0`` und ``0,7, 1,0`` ergeben zwei
    Werte. Benannte Reasoning-Werte und Enums trennen sich dagegen an Semikolon, neuer Zeile oder
    Komma. Kartenlisten (`pfadliste`) akzeptieren zusätzlich Komma als Trenner.
    """
    if isinstance(value, (list, tuple)):
        return list(value)
    text = str(value or "")
    if typ in ("int", "number"):
        return re.findall(r"[-+]?\d+(?:[.,]\d+)?", text)
    if typ == "reasoning":
        if re.search(r"[;\n]", text):
            return [t.strip() for t in re.split(r"[;\n]+", text) if t.strip()]
        if re.search(r"[A-Za-z]", text):
            return [t.strip() for t in text.split(",") if t.strip()]
        return re.findall(r"[-+]?\d+(?:[.,]\d+)?", text)
    if typ == "path_list":
        return [t.strip() for t in re.split(r"[;,\n]+", text) if t.strip()]
    parts = [t.strip() for t in re.split(r"[;\n]+", text) if t.strip()]
    if len(parts) == 1 and "," in text:
        parts = [t.strip() for t in text.split(",") if t.strip()]
    return parts


# --------------------------------------------------------------------------- der Lauf

# Die Runden je Kandidat stehen an einer Stelle: die Seite holt die Vorgabe vom Helfer, der Lauf
# nimmt sie als Standard. Mehr Runden glätten die Messung; das Rauschen bleibt eine Information
# und ist keine Vergleichsschwelle.
ROUNDS_DEFAULT_VALUE = 5


class Run:
    """Ein Sweep. Liefert Fortschritt als Wörterbuch, damit die Oberfläche ihn abfragen kann."""

    # Die Stände eines Laufes sind Daten, keine Texte: sie stehen in `laeufe/lauf-*.json` und werden
    # auf der Bildschirmseite verglichen (`ui/ergebnis.js`, `LAUF_STATUS`). Verglichen wird hier nur
    # über diese Namen, damit kein Prüfstück und keine Seite einen Satz festschreibt. Ein Grund für
    # eine Störung kommt zusätzlich als `status_code` in die Datei — der Text daneben ist Anzeige.
    # Die Werte heißen seit der englischen Stufe englisch; Läufe vor diesem Stand stehen noch mit
    # den deutschen Werten in der Datei und werden beim Lesen umgestellt (`ALT_STAND`).
    STATUS_WAITS = "waiting"
    STATUS_RUNNING = "running"
    STATUS_ABORT = "aborted"
    STATUS_DONE = "done"
    # Der Grund, warum ein Lauf nicht gemessen hat — stable Wörter, damit die Ergebnisseite nicht
    # in einem Satz liest. (22.12.2026: die Seite prüfte `startswith("Port belegt")`, seit der
    # englischen Sprachdatei lautete der Satz „port occupied …“ und der Grund blieb leer.)
    REASON_PORT = "port_busy"
    REASON_NO_SERVER = "no_server"
    REASON_BASE = "baseline_failed"
    REASON_START = "engine_start"
    REASON_ERRORS = "errors"
    # Die Betriebsarten des Laufes als Datenwert.
    MODE_APPLY_CHANGES = "apply_changes"
    MODE_LIVE_SERVER = "live_server"
    MODE_RECHECK = "recheck"
    # Die Werte der gespeicherten Läufe vor der englischen Stufe: beim Lesen gestellt, damit
    # alte Dateien erhalten bleiben, wie sie sind (22.12.2026, Nutzerentscheid).
    OLD_STATE = {"wartet": STATUS_WAITS, "läuft": STATUS_RUNNING,
                 "abgebrochen": STATUS_ABORT, "fertig": STATUS_DONE}
    OLD_MODE = {"übernehmen": MODE_APPLY_CHANGES, "laufender Server": MODE_LIVE_SERVER,
                 "Nachmessung": MODE_RECHECK}
    OLD_REASON = {"port_belegt": REASON_PORT, "kein_server": REASON_NO_SERVER,
                 "basis_feht": REASON_BASE, "fehler": REASON_ERRORS}

    @classmethod
    def old_values(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Stellt die deutschen Werte eines alten Laufes auf die neuen Namen um; neu geschrieben
        wird die Datei nicht — sie bleibt, wie sie gemessen wurde."""
        if not isinstance(data, dict):
            return {}
        data["status"] = cls.OLD_STATE.get(data.get("status"), data.get("status"))
        data["modus"] = cls.OLD_MODE.get(data.get("modus"), data.get("modus"))
        data["status_code"] = cls.OLD_REASON.get(data.get("status_code"),
                                                 data.get("status_code"))
        # Nur im Speicher normalisieren: alte Dateien bleiben unveraendert. So kann
        # eine kaputte Struktur die Bildschirmdarstellung nicht zum Absturz bringen.
        for key in ("ergebnisse", "gruppe", "variiere", "knopfe", "ereignisse"):
            if key in data and not isinstance(data[key], list):
                data[key] = []
        # Ein Laufblock muss ein Objekt sein; Ereignisse sind Textzeilen. Diese
        # Bereinigung gilt nur für die gelesene Kopie, nicht für die Datei.
        if isinstance(data.get("ergebnisse"), list):
            data["ergebnisse"] = [entry for entry in data["ergebnisse"] if isinstance(entry, dict)]
        if isinstance(data.get("ereignisse"), list):
            data["ereignisse"] = [entry for entry in data["ereignisse"] if isinstance(entry, str)]
        for key in ("basis", "bewertung"):
            if key in data and not isinstance(data[key], dict):
                data[key] = {}
        return data

    @classmethod
    def current_values(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Altformat lesen und Urteile im Speicher aktuell berechnen."""
        data = cls.old_values(data)
        if not isinstance(data, dict):
            return {}
        data["ergebnisse"] = _current_results(data.get("basis"), data.get("ergebnisse"))
        return data

    def __init__(self, *, config_path: str, group: list[Change], vary: list[Knopf] | None = None,
                 mode: str = MODE_APPLY_CHANGES,
                 rounds: int = ROUNDS_DEFAULT_VALUE, threshold: float = 3.0, keys: str | None = None,
                 time_budget_s: float | None = None,
                 profil: str | None = None, pauses_s: float = 1.5) -> None:
        self.config_path = str(config_path)
        self.group = group                      # die geänderten Werte, immer gemeinsam gesetzt
        self.vary = vary or []            # Wertebereiche, die innerhalb der Gruppe durchlaufen
        self.mode = mode
        self.rounds = int(rounds)
        # `threshold` bleibt für alte API-Aufrufer lesbar, ist aber keine Entscheidungsgrenze.
        try:
            self.threshold = float(threshold)
        except (TypeError, ValueError):
            self.threshold = 3.0
        self.keys = keys
        self.profil = profil
        self.pauses_s = float(pauses_s)
        self.status = self.STATUS_WAITS
        self.status_code = ""
        self.step = ""
        self.fortschritt = 0.0
        self.results: list[dict[str, Any]] = []
        self.base: dict[str, Any] = {}
        self.noise_percent = 0.0
        self.events: list[str] = []
        self.time_budget_s = None            # Sekunden; None = so viele Kandidaten wie passen
        self.candidates_whole = candidate_number(self.vary)
        self.time_budget_s = (float(time_budget_s) * 60.0 if time_budget_s else None)
        self.candidates_duration_s: list[float] = []
        self._abort = threading.Event()
        self._worker: strata_io.Worker | None = None
        # Ob der Lauf die echte Config-Datei verändert hat und ob er das laufende Modell angehalten
        # hat: beides entscheidet am Ende über Zurücksetzen und Wiederhochfahren (und nicht die
        # Betriebsart, die ein Automatiklauf nie bekommt — Lauf vom 20.12.2026, 19:17).
        self._config_written = False
        self._worker_taken_over = False
        self._port_applied = 0
        self.config_base = strata_io.read_config(self.config_path)
        self.start_time = time.time()
        # Jeder Lauf bleibt für die Ergebnisseite erhalten: ein Lauf wird dazugeschrieben, nicht
        # überschrieben, und lässt sich dort einzeln wieder löschen.
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.name = Path(self.config_path).stem

    # ------------------------------------------------------------------ Fortschritt

    def state(self) -> dict[str, Any]:
        results = _current_results(self.base, self.results)
        return {"lauf_id": self.run_id, "name": self.name, "pfad": self.config_path,
                "zeitpunkt": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.start_time)),
                "status": self.status, "status_code": self.status_code,
                "schritt": self.step, "fortschritt": round(self.fortschritt, 3),
                "laufzeit_s": round(time.time() - self.start_time, 1), "basis": self.base,
                "rauschen_warnt": measure.noise_warns(self.noise_percent),
                "rauschen_prozent": round(_finite_float(self.noise_percent), 2),
                "ergebnisse": results,
                "ereignisse": self.events[-40:], "modus": self.mode,
                "kandidaten": self.candidates_whole,
                "bewertung": measure.whole_verdict(self.base, results),
                "gruppe": [a.description() for a in self.group],
                "variiere": [k.description() for k in self.vary],
                "knopfe": [a.description() for a in self.group] + [k.description() for k in self.vary]}

    def cancel(self) -> None:
        self._abort.set()

    def _sage(self, text: str) -> None:
        self.events.append(f"{time.strftime('%H:%M:%S')} {text}")

    # ------------------------------------------------------------------ der Kern

    def durchlauf(self) -> None:
        self.status = self.STATUS_RUNNING
        try:
            self._run()
            if self._abort.is_set():
                self.status = self.STATUS_ABORT
            elif self.status == self.STATUS_RUNNING:
                self.status = self.STATUS_DONE
        except strata_io.PortBusyError as exc:
            self.status_code = self.REASON_PORT
            self.status = language.t("sweep.log.port_busy", values={"grund": exc})
            self._sage(self.status)
        except Exception as exc:                                     # noqa: BLE001 - der Grund gehört in den Bildschirm
            self.status_code = self.REASON_ERRORS
            self.status = language.t("sweep.log.error", values={"grund": exc})
            self._sage(self.status)
        finally:
            self._on_clear()
            self._write_state()

    def _run(self) -> None:
        port = self._start_base()
        if port is None:
            return
        self._sage(language.t("sweep.log.baseline_start"))
        self.base = self._measure(port, "Basis", None)
        if self.base.get("fehler"):
            self.status_code = self.REASON_BASE
            self.status = language.t("sweep.log.baseline_failed", values={"grund": self.base["fehler"]})
            return
        spread = _finite_float(self.base.get("decode_streuung"))
        decode = _finite_float(self.base.get("decode_tok_s"))
        self.noise_percent = (spread / decode * 100.0) if decode > 0 else 0.0
        # Das Rauschen wird nur gemeldet. Es gibt keine Mindestschwelle und keine Rausch-Sperre.
        self._sage(language.t("sweep.log.baseline_summary", values={
            "decode": f"{decode:.1f}", "rauschen": f"{self.noise_percent:.1f}"}))
        if measure.noise_warns(self.noise_percent):
            self._sage(language.t("sweep.log.noise_warning", values={
                "rauschen": f"{self.noise_percent:.1f}" }))

        # Die Kandidaten werden der Reihe nach geholt, nicht vorab gesammelt: ein Automatiklauf
        # fuegt seinen Kandidaten (die gewonnene Gruppe) erst hinzu, wenn die Einzelmessungen da sind.
        variants_all_items = self._candidates()
        whole = self.candidates_whole
        remaining = None
        for candidate_nr, variants in enumerate(variants_all_items, 1):
            if self.time_budget_s and not self._fits_in_the_budget(candidate_nr, whole):
                self._sage(language.t("sweep.log.budget_drop",
                                     values={"minuten": f"{self.time_budget_s / 60.0:.0f}"}))
                break
            if self._abort.is_set():
                break
            self.fortschritt = candidate_nr / max(1, whole)
            self.step = ", ".join(a.description() for a in variants) or language.t("sweep.log.unchanged")
            beginning = time.time()
            mess, new_port = self._candidate_measure(variants, port)
            self.candidates_duration_s.append(time.time() - beginning)
            port = new_port or port
            description = ", ".join(a.description() for a in variants) or language.t("sweep.log.unchanged")
            result = {"knopf": description, "wert": description, "klasse": self._classes(variants),
                        "aenderungen": [a.description() for a in variants],
                        "anderungen": [{"name": a.name, "wert": a.value, "klasse": a.class_name, "aktion": a.action}
                                      for a in variants],
                        "messung": mess}
            if mess.get("fehler"):
                result["urteil"] = {"gewinn": None, "nimmt": False, "gruende": [mess.get("fehler", "")],
                                      "felder": {}}
            else:
                # Keine Schwelle: ein positiver Gewinn ist eine Empfehlung, Rauschen nur ein Hinweis.
                result["urteil"] = measure.compare(self.base, mess)
            # Die Speicher- und Expertenzahlen dieses Kandidaten: die Engine schreibt sie in ihre
            # eigene Ausgabe, der Rechnerstand kommt von dort, wo der Kandidat gerade misst.
            result["speicher"] = dict(strata_io.memory_state())
            if self._worker:
                result["speicher"].update(strata_io.memory_from_log(self._worker.log))
            self.results.append(result)
            self._candidate_scored(variants, result["urteil"])
            if (result["urteil"].get("nimmt") and self.base
                    and not self._abort.is_set() and result["urteil"].get("gewinn", 0) is not None):
                self._change_at_the_gain(variants)
            if mess.get("fehler"):
                self._sage(language.t("sweep.log.candidate_failed",
                                 values={"beschreibung": description, "fehler": mess["fehler"]}))
            else:
                self._sage(language.t("sweep.log.candidate_result", values={
                    "beschreibung": description, "antworten": mess.get("decode_tok_s"),
                    "lesen": mess.get("prompt_tok_s"), "reaktion": mess.get("ttft_ms"),
                    "gewinn": result["urteil"].get("gewinn")}))
            self._write_state()

    def _fits_in_the_budget(self, candidate_nr: int, whole: int) -> bool:
        """Ob die verbleibende Zeit für einen weiteren Kandidaten reicht. Gerechnet wird mit der
        mittleren Dauer der bisherigen Kandidaten, sonst mit 95 Sekunden (Engine-Neustart 22 s plus
        Messblock 70 s, gemessen an den Läufen am 20.12.2026 auf diesem Rechner)."""
        rest = self.time_budget_s - (time.time() - self.start_time)
        durchschnitt = (sum(self.candidates_duration_s) / len(self.candidates_duration_s)
                        if self.candidates_duration_s else 95.0)
        return rest >= durchschnitt * 1.3

    def _candidate_scored(self, variants: list[Change], verdict: dict[str, Any]) -> None:
        """Nach jedem Kandidaten, unabhängig vom „nehmen"-Urteil: hier entscheidet, was mit dem
        gemessenen Gewinn weiter geschieht. Im normalen Messlauf geschieht nichts — die Gruppe steht
        schon fest und wird nur durchlaufen."""

    def _change_at_the_gain(self, variants: list[Change]) -> None:
        """Ein angenommener Kandidat verstärkt die Gruppe. Im normalen Messlauf tut das nichts: dort
        steht die Gruppe schon fest und wird nur durchlaufen."""

    def _own_restart(self) -> bool:
        """Ob die Kandidaten des Laufes die Engine neu starten, obwohl Gruppe und Wertebereiche leer
        sind. Ein normaler Messlauf verneint das; ein Automatiklauf weiß es aus seinen Optionen."""
        return False

    def _classes(self, variants: list[Change]) -> str:
        """Die höchste Wirkung aller Änderungen des Kandidaten: engine vor anfrage vor live."""
        for search in ("engine", "server", "anfrage", "live"):
            if any(a.class_name == search for a in variants):
                return search
        return "live"

    # ------------------------------------------------------------------ ein Kandidat

    def _candidates(self):
        """Jede Kombination der Wertebereiche, immer mit der ganzen Gruppe darunter."""
        if not self.vary:
            if self.group:
                yield list(self.group)
            return
        ranges = [(k.values or [None]) for k in self.vary]
        for kombination in itertools.product(*ranges):
            variants = list(self.group)
            for knopf, value in zip(self.vary, kombination):
                variants.append(Change(name=knopf.name, class_name=knopf.class_name, value=value, action=knopf.action))
            yield variants

    def _chat_defaults(self) -> dict[str, Any]:
        """Die Wort-Auswahl und den Reasoning-Grund, die der laufende Server hat (Datei neben der
        Config). Der Messblock schreibt sie in jede Anfrage, damit die Messung das einstellt, was
        der Nutzer sonst über POST /settings einstellt."""
        return strata_io.request_defaults(self.config_base)

    def _measure(self, port: int, config: str, extra: dict[str, Any] | None,
                quality: bool = True) -> dict[str, Any]:
        """Der Messblock in drei Stufen und danach die drei Testanfragen. Die Kontrollmessung der
        Basis lässt die Testanfragen weg: sie fragt nur das Tempo ab, nicht die Antwort erneut ab."""
        block = measure.messblock(port, config=config, rounds=self.rounds,
                                  keys=self.keys, pauses_s=self.pauses_s, extra=extra,
                                  defaults=self._chat_defaults())
        if quality:
            block["qualitaet"] = measure.quality_measure(port, config=config,
                                                          keys=self.keys, pauses_s=self.pauses_s,
                                                          extra=extra, defaults=self._chat_defaults())
        return block

    def _candidate_measure(self, variants: list[Change], port: int) -> tuple[dict[str, Any], int | None]:
        """Die ganze Gruppe einstellen und messen. Gibt die Messung und den (neuen) Port zurück."""
        description = ", ".join(a.description() for a in variants) or language.t("sweep.log.unchanged")
        failed = {"fehler": "", "konfiguration": description}

        engine = [a for a in variants if a.class_name in ("engine", "server")]
        if engine:
            new_port, reason = self._engine_start(engine)
            if new_port is None:
                failed["fehler"] = f"Engine startete nicht: {reason[:400]}"
                return failed, port
            port = new_port

        vram = [a for a in variants if a.action == "vram"]
        for change in vram:
            code, answer = strata_io.frage(port, "/v1/vram", methode="POST",
                                            data={"reserve_mib": int(change.value)}, keys=self.keys)
            if code not in (200, 201):
                failed["fehler"] = language.t("sweep.log.vram_return_failed",
                                                      values={"wert": change.value,
                                                              "antwort": json.dumps(answer)[:300]})
                return failed, port

        extra = request_extra(variants, self.config_base) or None
        mess = self._measure(port, description, extra)
        for change in vram:
            strata_io.frage(port, "/v1/vram", methode="POST", data={"reserve_mib": None}, keys=self.keys)
        return mess, port

    def _engine_start(self, engine: list[Change]) -> tuple[int | None, str]:
        """Die Engine mit allen Engine-Änderungen der Gruppe starten. Gibt Port und Grund zurück."""
        description = ", ".join(a.description() for a in engine)
        if self._worker:
            self._worker.stop()
            self._worker = None
        port = int(self.config_base.get("port") or 8080)
        self._port_applied = port
        data = copy.deepcopy(self.config_base)
        self._changes_on(data, engine)
        strata_io.write_config(data, backup=False)     # die echte Datei; am Ende wird zurückgesetzt
        self._config_written = True
        self._worker_taken_over = True
        worker = strata_io.Worker(self.config_path, port)
        worker.profil = self.profil
        self._worker = worker
        self._sage(language.t("sweep.log.engine_start", values={"port": port, "beschreibung": description}))
        ready, reason = worker.start(reporter=self._sage)
        if not ready:
            worker.stop()
            self._worker = None
            return None, reason
        return port, ""

    # ------------------------------------------------------------------ Helfer

    def _serving_model(self, port: int) -> str:
        """Das Modell, das der Server auf dem Port gerade angibt (`/status` nennt es, die Config-
        Datei nicht). Leer heißt: der Server ist nicht zu befragen."""
        code, status = strata_io.frage(port, "/status", keys=_keys_from_config(self.config_base))
        if code != 200 or not isinstance(status, dict):
            return ""
        return str(status.get("model") or "")

    def _foreign_reason(self, port: int) -> str:
        """Warum der Server auf diesem Port **nicht** das Modell dieser Config ist. Leer heißt: er
        ist es.

        Die Config-Datei ist der Maßstab: der Bildschirm wählt sie oben im Feld „Configuration“, und
        ein Messlauf soll genau das Modell messen, das zu ihr gehört. Der Arbeiter auf dem Port nennt
        seine Datei in seiner Befehlszeile (`config_on_port`), weil `/health` und `/status` das Modell
        nennen, aber nicht die Datei: zwei Configs mit demselben Modell können sich in einer Option
        unterscheiden.

        Gelesen am 30.12.2026, 04:30 Uhr: die angewählte `ornith-q6k-test.json` (Port 8080) sollte
        gemessen werden, es diente aber `iq3_s-256k-dflash2.json` auf demselben Port — die Basis lief
        gegen ein andres Modell, weil der Lauf bis dahin nur fragte, ob die Datei jünger ist als der
        Arbeiter, und nie, welche Config dort dient."""
        serving = strata_io.config_on_port(port)
        if serving:
            if _same_config_file(serving, self.config_path):
                return ""
            return language.t("helper.other_config", values={
                "port": port, "datei": Path(serving).name, "eigene": Path(self.config_path).name})
        expected = str(self.config_base.get("model_name") or "")
        model = self._serving_model(port)
        if model and expected and model.lower() == expected.lower():
            return ""
        return language.t("helper.other_model", values={
            "port": port, "modell": model or "?",
            "eigene": expected or Path(self.config_path).name})

    def _base_port(self) -> int:
        """Der Port dieses Laufes: die Config sagt ihn. Die laufende Instanz wird nur gefragt, wenn
        die Config gar keinen Port nennt — sonst läuft der Lauf gegen das Modell einer andren Config
        und misst etwas, das der Bildschirm gerade nicht ausgewählt hat."""
        port = self.config_base.get("port")
        if port:
            return int(port)
        pending = strata_io.run_info()
        return int(pending[0]["port"]) if pending else 8080

    def _base_restart_reason(self, port: int) -> str:
        """Warum die Basis nicht einfach gegen den laufenden Server gemessen werden kann. Leer heißt:
        sie kann. Der laufende Arbeiter zählt nur dann als Basis, wenn er **diese** Config-Datei liest
        und die Datei unverändert ist, seit er gestartet wurde — der Tuner schreibt bei jedem
        Kandidaten in diese Datei, und dann wäre eine Messung gegen diesen Server eine Messung mit
        Kandidaten-Werten.

        Gemessen am 20.12.2026: ein Modell aus einem früheren Tuner-Lauf (Start 15:29:17) lief über
        drei Messläufe mit, obwohl die Datei längst Kandidaten-Werte trug; kein Neustart kam zustande,
        weil `strata launch --stop` ein Tuner-Modell nicht kennt."""
        if strata_io.port_free(port):
            return language.t("helper.port_the_nothing", values={"port": port})
        pid = strata_io.worker_on_port(port)
        if pid is None:
            return language.t("helper.without_worker", values={"port": port})
        grund = self._foreign_reason(port)
        if grund:
            return grund
        start = strata_io.process_start_time(pid)
        if start is None:
            return language.t("helper.start_time_unknown", values={"port": port})
        try:
            file = Path(self.config_path).stat().st_mtime
        except OSError:
            return language.t("helper.config_not_readable", values={"pfad": self.config_path})
        if file > start:
            return language.t("helper.config_late", values={"pid": pid})
        return ""

    def _start_base(self) -> int | None:
        """Den Port bestimmen, gegen den gemessen wird.

        Gemessen wird immer das Modell der Config, die der Bildschirm ausgewählt hat: der laufende
        Server zählt nur dann als Basis, wenn er genau diese Config-Datei liest (sonst sagt
        `_foreign_reason` den Grund). Eine zweite Instanz ist nur nötig, wenn der Port ein andres
        Modell trägt oder die Datei seit seinem Start geändert wurde.

        Änderungen, die keinen Engine-Neustart brauchen, werden gegen den laufenden Server gemessen,
        wenn er zu dieser Config gehört: eine zweite Instanz wäre verschwendeter Speicher und eine
        andere Messgrundlage als die Kandidaten sie später vorfinden."""
        all_items = list(self.group) + [Change(k.name, k.class_name, None, k.action) for k in self.vary]
        port = self._base_port()
        if not any(a.class_name in ("engine", "server") for a in all_items) and not self._own_restart():
            if not self._foreign_reason(port):
                self.mode = Run.MODE_LIVE_SERVER
                if not strata_io.wait_for_ready(port, 30.0):
                    self.status_code = self.REASON_NO_SERVER
                    self.status = language.t("sweep.log.no_server", values={"port": port})
                    return None
                self.keys = self.keys or _keys_from_config(self.config_base)
                self._sage(language.t("sweep.log.server_measure", values={"port": port}))
                return port
            # Ein andres Modell auf dem Port: auch ein Lauf ohne Engine-Änderung bekommt deshalb
            # eine eigene Engine, sonst maß er das Modell einer andren Config.
            self._sage(language.t("sweep.log.server_other", values={"port": port}))
        reason = self._base_restart_reason(port)
        if not reason:
            self._port_applied = port
            self.keys = self.keys or _keys_from_config(self.config_base)
            self._sage(language.t("sweep.log.baseline_against_server", values={"port": port}))
            return port
        self._sage(language.t("sweep.log.baseline_mismatch", values={"grund": reason}))
        self._port_applied = port
        self._worker_taken_over = True          # auch ein fehlender Start wird zurückgeholt
        self.keys = self.keys or _keys_from_config(self.config_base)
        self._sage(language.t("sweep.log.stop_and_start", values={"port": port}))
        self._sage(language.t("sweep.log.stop_frees_vram"))
        worker = strata_io.Worker(self.config_path, port)
        worker.profil = self.profil
        self._worker = worker
        ready, reason = worker.start(reporter=self._sage)
        if not ready:
            self.status_code = self.REASON_START
            self.status = language.t("sweep.log.engine_start_failed", values={"grund": reason[:400]})
            return None
        return port

    def _changes_on(self, data: dict[str, Any], changes: list[Change]) -> None:
        """Eine Gruppe in die Config-Abschrift schreiben — ohne die drei Ziele zu vermischen.

        ``server`` ist ein Top-Level-Schlüssel, den serve/runconfig.py bzw. der Server liest.
        ``environment`` ist ein Eintrag in cfg["env"], den server.child_env an den Engine-Prozess
        übergibt. Engine-Flags stehen in args/user_args und werden von engine_args zu argv. Nur
        drafting ist eine logische Server-Option: bei einem Pack wird sie ausdrücklich auf den
        Server-Schlüssel nemochonk_dmtp5 abgebildet und das Engine-Flag dabei entfernt.
        """
        for change in changes:
            change = normalize_change(data, change)
            pack = strata_io.is_nemochonk_pack(data)
            if pack and change.class_name == "engine" and change.action != "environment" and \
                    change.name.startswith("--") and change.name not in strata_io.pack_engine_flags(
                        data, strata_io.engine_info(data).get("backend", "")):
                raise ValueError(language.t("apply.pack_flag_unsupported", values={"flag": change.name}))

            # Diese Ausnahme betrifft den Server-Schlüssel drafting, nicht einen beliebigen
            # Engine- oder Umgebungsnamen. Für andere Server-Variablen gilt die normale Regel.
            if pack and change.name == "drafting" and change.class_name in ("server", "engine"):
                strata_io.set_draft(data, change.value)
                if self is not None:
                    self._sage(language.t("sweep.log.draft_not_flag", values={"name": change.name}))
                continue
            if change.class_name == "server":
                strata_io.set_config(data, change.name, change.value)
            elif change.action == "environment":
                strata_io.set_env(data, change.name, change.value)
            elif change.class_name == "engine":
                if change.name in ("--draft", "drafting"):
                    drafted = strata_io.set_draft(data, change.value)
                    if drafted and self is not None:
                        self._sage(language.t("sweep.log.draft_not_flag", values={"name": change.name}))
                    elif not drafted and change.name.startswith("--"):
                        strata_io.set_value(data, change.name, change.value)
                elif change.name.startswith("--"):
                    strata_io.set_value(data, change.name, change.value)
                else:
                    # Eine Engine-Variable ohne -- ist eine Umgebungsvariable, kein argv-Eintrag.
                    strata_io.set_env(data, change.name, change.value)
            # live/anfrage werden durch request_extra in die Messanfrage geschrieben, nicht in
            # die Start-Config. _engine_start erhält solche Änderungen ohnehin nicht.

    def _on_clear(self) -> None:
        """Dem Modell Port und Config zurückgeben: die Datei auf die Basis setzen und das Modell
        wieder hochfahren.

        Nicht die Betriebsart entscheidet mit, sondern was der Lauf tatsächlich getan hat: ein
        Automatiklauf läuft in der Betriebsart „laufender Server“, hat aber die Engine neu gestartet
        und die Config-Datei verändert. Ohne das hier bliebe das Modell mit den Kandidatenwerten
        stehen und gar nicht mehr laufen ( Lauf vom 20.12.2026, 19:17 Uhr)."""
        if self._worker:
            self._worker.stop()
            self._worker = None
        if not (self._config_written or self._worker_taken_over):
            return
        if self._config_written:
            strata_io.write_config(copy.deepcopy(self.config_base), backup=False)
            self._sage(language.t("sweep.log.config_reset"))
        else:
            self._sage(language.t("sweep.log.config_untouched"))
        port = int(self._port_applied or self.config_base.get("port") or 8080)
        self._sage(language.t("sweep.log.model_restart"))
        worker = strata_io.Worker(self.config_path, port)
        worker.profil = self.profil
        try:
            ready, reason = worker.start(timeout=900.0, reporter=self._sage)
        except strata_io.PortBusyError as exc:
            self._sage(language.t("sweep.log.model_failed", values={"grund": exc}))
            return
        if not ready:
            self._sage(language.t("sweep.log.model_failed", values={"grund": reason[:400]}))


    def after_measure(self, variants: list[Change]) -> dict[str, Any]:
        """Einen Kandidaten nach dem laufenden Messblock anfügen: derselbe Lauf, dieselbe Basis.

        Eine frei gewählte Zusammenmessung entsteht aus Kandidaten eines abgeschlossenen Laufes — sie wird
        deshalb in dessen Tabelle gehängt und nicht als eigener Lauf abgelegt (Nutzer am 22.12.2026:
        „der muss aber unten zu den anderen vorher ausgeführten hinzugefügt werden")."""
        self.status = self.STATUS_RUNNING
        description = ", ".join(a.description() for a in variants)
        self.step = language.t("sweep.log.remeasure_step", values={"beschreibung": description})
        self._sage(language.t("sweep.log.remeasure", values={"beschreibung": description}))
        port = int(self.config_base.get("port") or 8080)
        mess, new_port = self._candidate_measure(variants, port)
        result = {"knopf": description, "wert": description, "klasse": self._classes(variants),
                    "aenderungen": [a.description() for a in variants],
                    "anderungen": [{"name": a.name, "wert": a.value, "klasse": a.class_name, "aktion": a.action}
                                   for a in variants],
                    "messung": mess, "nachtrag": True}
        if mess.get("fehler"):
            result["urteil"] = {"gewinn": None, "nimmt": False, "gruende": [mess.get("fehler", "")],
                                  "felder": {}}
        else:
            result["urteil"] = measure.compare(self.base, mess)
            result["speicher"] = dict(strata_io.memory_state())
            if self._worker:
                result["speicher"].update(strata_io.memory_from_log(self._worker.log))
        self.results.append(result)
        self.candidates_whole = len(self.results)
        self.status = self.STATUS_DONE
        self._on_clear()
        self._write_state()
        return result

    def _write_state(self) -> None:
        """Den laufenden Stand zweimal ablegen: einmal für die Steuerseite (überschrieben) und einmal
        unter seiner eigenen Kennung (für die Ergebnisseite, die alle Läufe nebeneinander zeigt).

        Der Pfad in der Ablage ist home-relativ (`~/.local/state/…`): ein wörtlicher Hausordner wäre
        nach einem Umzug oder auf einem anderen Rechner falsch. `path_after_carry` macht daraus
        wieder einen echten Pfad, wenn ein gespeicherter Lauf gelesen wird."""
        WORK_FOLDER.mkdir(parents=True, exist_ok=True)
        abgelegt = dict(self.state())
        abgelegt["pfad"] = strata_io.heim_relative(abgelegt.get("pfad") or self.config_path)
        text = json.dumps(abgelegt, indent=1, ensure_ascii=False)
        (WORK_FOLDER / "letzter-lauf.json").write_text(text, encoding="utf-8")
        (WORK_FOLDER / f"lauf-{self.run_id}.json").write_text(text, encoding="utf-8")


def number_value(value: Any) -> Any:
    """Zahlen aus dem Bildschirm als Zahlen: liegt bei strata_io, damit Config und Anfrage dasselbe tun."""
    return strata_io.number_value(value)


def request_extra(variants: list["Aenderung"], data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Die Prüfwerte, die in die Messanfrage gehören.

    Die Anfragen einer Messung nennen ihre Wort-Auswahl und den Reasoning-Grund selbst (sonst
    wechselte die Grundlage zwischen den Runden, und eine „sofort"-Option wäre nie dieselbe, die
    der Nutzer einstellt). Was die Klasse nach „pro Anfrage" dorthin stellt, ebenso wie die
    „sofort"-Optionen: die über POST /settings zu stellen wäre zweierlei — die Anfrage hätte es
    doch nicht, und der Server behielte den letzten Prüfwert als Vorgabe (20.12.2026)."""
    extra: dict[str, Any] = {}
    for change in variants:
        if change.action in ("anfrage", "settings"):
            if data is not None:
                change = normalize_change(data, change)
            extra[_request_extra(change.name)] = number_value(change.value)
    return extra


def normalize_change(data: dict[str, Any], change: Change) -> Change:
    """Bekannte Werte vor einem Config- oder Anfrage-Schreiben prüfen.

    Die Automatik kann zusätzlich Flags aus ihrer eigenen Tabelle liefern. Solche unbekannten
    Namen bleiben unverändert; bei Reasoning ist eine fehlende passende Option jedoch ein Fehler,
    weil dort ein fremder Dialekt nicht still geschrieben werden darf.
    """
    info = strata_io.engine_info(data)
    opt = catalog.option_for(change.name, change.class_name, family=info["familie"],
                              model_family=info.get("modellfamilie", ""))
    if opt is None:
        if change.name == "reasoning_effort":
            raise ValueError(language.t("helper.reasoning_option_missing", values={"name": change.name}))
        return change
    value, errors = strata_io.normalize_value(opt, change.value)
    if errors:
        raise ValueError(errors)
    return Change(name=change.name, class_name=change.class_name, value=value, action=change.action)


def _request_extra(name: str) -> str:
    """Der Schlüssel, den die Anfrage selbst bekommt: ohne das sampling.-Voran gestellt."""
    return name.split(".", 1)[1] if name.startswith("sampling.") else name


def _keys_from_config(data: dict[str, Any]) -> str | None:
    keys = data.get("api_key") or (data.get("auth") or {}).get("api_key") if isinstance(data.get("auth"), dict) \
        else data.get("api_key")
    return str(keys) if keys else None


# --------------------------------------------------------------------------- der Betrieb

RUNS: dict[str, Run] = {}



def run_restore(run_id: str, *, run_class: type = Run) -> Run:
    """Ein gespeicherter Lauf als Object, um ihn fortzusetzen: Kennung, Basis und die bisherigen
    Kandidaten kommen aus der Ablage-Datei zurück."""
    saved = run_read(run_id)
    if not saved:
        raise ValueError(f"kein Lauf mit der Kennung {run_id}")
    config_path = str(saved.get("pfad") or "")
    if not config_path:
        raise ValueError(f"der gespeicherte Lauf {run_id} hat keinen Config-Pfad")
    basis = saved.get("basis") if isinstance(saved.get("basis"), dict) else {}
    try:
        rounds = int(basis.get("runden") or ROUNDS_DEFAULT_VALUE)
    except (TypeError, ValueError, OverflowError):
        rounds = ROUNDS_DEFAULT_VALUE
    run = run_class(config_path=config_path, group=[], vary=[],
                    mode=Run.MODE_RECHECK, rounds=rounds)
    run.run_id = str(saved.get("lauf_id") or run_id)
    run.base = basis
    ergebnisse = saved.get("ergebnisse")
    run.results = list(ergebnisse) if isinstance(ergebnisse, list) else []
    run.noise_percent = _finite_float(saved.get("rauschen_prozent"))
    run.candidates_whole = len(run.results)
    return run


def anhaengen(run_id: str, *, knopfe: list[Change], run_class: type = Run) -> Run:
    """Kandidaten gemeinsam in den bereits gespeicherten Lauf messen (Wunsch des Nutzers).

    Der gespeicherte Lauf bleibt erhalten: Kennung, Basis und die bisherigen Kandidaten werden
    übernommen, die Nachmessung kommt als weiterer Kandidat daneben."""
    run = run_restore(run_id, run_class=run_class)
    RUNS[run.config_path] = run
    run.after_measure(list(knopfe))
    return run


def start(**kwargs: Any) -> Run:
    run = Run(**kwargs)
    RUNS[run.config_path] = run
    faden = threading.Thread(target=run.durchlauf, daemon=True)
    faden.start()
    return run


def _run_path(run_id: str) -> Path:
    """Der Ablagepfad eines Laufes; die Kennung ist auf Ziffern, Buchstaben, Punkt und Bindestrich
    beschränkt, damit ein Bildschirmwert niemals einen Pfad ergibt."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", str(run_id)):
        raise ValueError(language.t("helper.run_id", values={"kennung": repr(run_id)}))
    return WORK_FOLDER / f"lauf-{run_id}.json"


def runs_read() -> list[dict[str, Any]]:
    """Alle gespeicherten Messläufe, der neueste zuerst — die Ergebnisseite zeigt sie untereinander.

    Eine kaputte oder falsch strukturierte Altdatei wird übersprungen. Sie wird nicht
    umgeschrieben und blockiert keine der anderen, noch lesbaren Läufe.
    """
    found = []
    try:
        paths = sorted(WORK_FOLDER.glob("lauf-*.json"), reverse=True)
    except OSError:
        return []
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue
            data.setdefault("lauf_id", path.stem[len("lauf-"):])
            data = Run.current_values(data)
            found.append(_run_short(data))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return found


def _run_short(data: dict[str, Any]) -> dict[str, Any]:
    """Das Nötigste aus einem Lauf für die Liste: Kopfzeile, kein Messblock."""
    data = data if isinstance(data, dict) else {}
    ergebnisse = data.get("ergebnisse") if isinstance(data.get("ergebnisse"), list) else []
    gains = []
    for entry in ergebnisse:
        if not isinstance(entry, dict):
            continue
        verdict = entry.get("urteil") if isinstance(entry.get("urteil"), dict) else {}
        gain = measure._finite_number(verdict.get("gewinn"))
        if gain is not None:
            gains.append(gain)
    status = str(data.get("status", ""))
    # Der Grund eines Port-Streffers kommt aus `status_code`; der Satz daneben ist Anzeige. Läufe vor
    # diesem Stand kannten nur den Satz und seine deutsche Vorgabe.
    reason = status if (data.get("status_code") == Run.REASON_PORT
                       or status.startswith("Port belegt")) else ""
    gruppe = data.get("gruppe") if isinstance(data.get("gruppe"), list) else []
    bewertung = data.get("bewertung") if isinstance(data.get("bewertung"), dict) else {}
    return {"lauf_id": data.get("lauf_id"), "name": data.get("name", ""),
            "zeitpunkt": data.get("zeitpunkt", ""), "status": status,
            "status_code": data.get("status_code", ""),
            "modus": data.get("modus", ""), "kandidaten": data.get("kandidaten"),
            "gruppe": gruppe, "ergebnisse": len(ergebnisse),
            "grund": reason, "gewinn": max(gains, default=None),
            "bewertung": bewertung.get("kurz", "")}


def path_after_carry(state: dict[str, Any]) -> dict[str, Any]:
    """Den Pfad eines gespeicherten Laufes wieder benutzbar machen.

    In der Ablage steht er home-relativ (`~/.local/state/…`), damit ein wörtlicher Hausordner nach
    einem Umzug nicht falsch bleibt. Der Name eines gespeicherten Laufes ist der Stamm seiner
    Config-Datei; läuft ein Stand ohne das Pfad-Feld ein, wird die Datei über den Namen
    nachgetragen. Ohne Pfad kann die Ergebnisseite gewonnene Werte nicht übernehmen."""
    if not isinstance(state, dict):
        return {}
    if state.get("pfad"):
        state["pfad"] = strata_io.heim_lesen(str(state["pfad"]))
    elif state.get("name"):
        found = strata_io.config_for_name(str(state["name"]))
        if found:
            state["pfad"] = found
    return state


def run_read(run_id: str) -> dict[str, Any]:
    """Den ganzen Inhalt eines gespeicherten Laufes."""
    path = _run_path(run_id)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return path_after_carry(Run.current_values(data))
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def run_delete(run_id: str) -> bool:
    """Einen gespeicherten Lauf von der Ergebnisseite nehmen."""
    if not _run_path(run_id).is_file():
        return False
    return runs_delete([run_id])["geloescht"] == 1


def runs_delete(ids: list[str]) -> dict[str, Any]:
    """Mehrere gespeicherte Läufe von der Ergebnisseite nehmen — der Knopf für alle, die gerade zu
    sehen sind. Ein Messlauf, der gerade läuft, bleibt stehen: er schreibt seinen Stand alle paar
    Sekunden neu, ein Löschen wäre wirkungslos. Mit der Datei fällt auch der zuletzt gezeigte Stand
    weg, sonst holte die Seite den Lauf beim nächsten Neuladen wieder aus der Ablage."""
    wanted = [str(item) for item in ids if str(item)]
    removed = 0
    running = 0
    for run_id in wanted:
        path = _run_path(run_id)                    # die Kennung prüft auf erlaubte Zeichen
        if any(run.run_id == run_id and run.status == Run.STATUS_RUNNING for run in RUNS.values()):
            running += 1
            continue
        if path.is_file():
            path.unlink()
            removed += 1
    for key, run in list(RUNS.items()):             # ein fertiger Lauf darf nicht aus dem Kopf zurückkommen
        if run.run_id in wanted and run.status != Run.STATUS_RUNNING:
            del RUNS[key]
    marker = WORK_FOLDER / "letzter-lauf.json"
    if marker.is_file():
        try:
            marker_data = json.loads(marker.read_text(encoding="utf-8"))
            shown = str(marker_data.get("lauf_id", "")) if isinstance(marker_data, dict) else ""
        except (OSError, ValueError, TypeError, AttributeError):
            shown = ""
        if shown in wanted:
            marker.unlink()
    return {"geloescht": removed, "laufend_uebersprungen": running}


def last_state() -> dict[str, Any]:
    path = WORK_FOLDER / "letzter-lauf.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return {}
            return path_after_carry(Run.current_values(data))
        except (OSError, ValueError, TypeError, AttributeError):
            return {}
    return {}
