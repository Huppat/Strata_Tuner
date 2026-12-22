"""Der automatisierte Tuning-Lauf: die geänderten Werte gemeinsam messen.

Ablauf eines Laufes:

  1. Die Basis messen (mehrere Runden; Median und beste Runde daraus).
  2. Die Gruppe der geänderten Werte gemeinsam einstellen und messen. Ein Wertebereich variiert
     dabei genau diese eine Option; die übrigen Änderungen bleiben in jedem Kandidaten gesetzt.
  3. Am Ende die Ergebnisse nebeneinander stellen und eine Gesamtbewertung schicken (Tempo,
     Antwortqualität, Empfehlung); genommen wird nur, was über dem eigenen Rauschen liegt und die
     drei Testanfragen weiter beantwortet. Angewendet wird erst auf Knopfdruck.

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

ARBEITS_ORDNER = Path(__file__).resolve().parent / "laeufe"
CANDIDATES_LIMIT = 24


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


def values_range(min_wert: float, max_wert: float, steps: int, *, ganzzahlig: bool = False) -> list[Any]:
    """Die Werte zwischen von und bis, gleichmäßig verteilt, ohne Duplikate."""
    steps = max(1, int(steps))
    out: list[Any] = []
    for i in range(steps):
        value = min_wert + (max_wert - min_wert) * (i / (steps - 1) if steps > 1 else 0)
        out.append(int(round(value)) if ganzzahlig else round(value, 6))
    clear: list[Any] = []
    for w in out:
        if w not in clear:
            clear.append(w)
    return clear


def werte_aus_text(value: Any, typ: str) -> list[Any]:
    """Textlisten ohne Verlust von Dezimalkommas in eine Wertemenge umwandeln.

    Zahlenlisten werden mit dem Zahlenmuster gelesen: ``0,7; 1,0`` und ``0,7, 1,0`` ergeben zwei
    Werte. Benannte Reasoning-Werte und Enums trennen sich dagegen an Semikolon, neuer Zeile oder
    Komma. Kartenlisten (`pfadliste`) akzeptieren zusätzlich Komma als Trenner.
    """
    if isinstance(value, (list, tuple)):
        return list(value)
    text = str(value or "")
    if typ in ("int", "zahl"):
        return re.findall(r"[-+]?\d+(?:[.,]\d+)?", text)
    if typ == "reasoning":
        if re.search(r"[;\n]", text):
            return [t.strip() for t in re.split(r"[;\n]+", text) if t.strip()]
        if re.search(r"[A-Za-z]", text):
            return [t.strip() for t in text.split(",") if t.strip()]
        return re.findall(r"[-+]?\d+(?:[.,]\d+)?", text)
    if typ == "pfadliste":
        return [t.strip() for t in re.split(r"[;,\n]+", text) if t.strip()]
    parts = [t.strip() for t in re.split(r"[;\n]+", text) if t.strip()]
    if len(parts) == 1 and "," in text:
        parts = [t.strip() for t in text.split(",") if t.strip()]
    return parts


# --------------------------------------------------------------------------- der Lauf

# Die Runden je Kandidat stehen an einer Stelle: die Seite holt die Vorgabe vom Helfer, der Lauf
# nimmt sie als Standard, und ein dritter Ort in der Oberfläche ist überflüssig. Zwei Runden mehr
# als früher (Vorgabe war 3): das Rauschen der Basis ist die Vergleichsschwelle des Laufes, also
# hilft mitzählen mehr als alles andere (21.12.2026, Läufe mit 27,6 % und 36,5 % Rauschen).
ROUNDS_DEFAULT_VALUE = 5


class Run:
    """Ein Sweep. Liefert Fortschritt als Wörterbuch, damit die Oberfläche ihn abfragen kann."""

    # Die Stände eines Laufes sind Daten, keine Texte: sie stehen in `laeufe/lauf-*.json` und werden
    # auf der Bildschirmseite verglichen (`ui/ergebnis.js`, `LAUF_STATUS`). Verglichen wird hier nur
    # über diese Namen, damit kein Prüfstück und keine Seite einen Satz festschreibt. Ein Grund für
    # eine Störung kommt zusätzlich als `status_code` in die Datei — der Text daneben ist Anzeige.
    # Die Werte heißen seit der englischen Stufe englisch; Läufe vor diesem Stand stehen noch mit
    # den deutschen Werten in der Datei und werden beim Lesen umgestellt (`ALT_STAND`).
    STATUS_WARTET = "waiting"
    STATUS_LAEUFT = "running"
    STATUS_ABBRUCH = "aborted"
    STATUS_FERTIG = "done"
    # Der Grund, warum ein Lauf nicht gemessen hat — stable Wörter, damit die Ergebnisseite nicht
    # in einem Satz liest. (22.12.2026: die Seite prüfte `startswith("Port belegt")`, seit der
    # englischen Sprachdatei lautete der Satz „port occupied …“ und der Grund blieb leer.)
    GRUND_PORT = "port_busy"
    GRUND_NO_SERVER = "no_server"
    GRUND_BASIS = "baseline_failed"
    GRUND_START = "engine_start"
    GRUND_FEHLER = "errors"
    # Die Betriebsarten des Laufes als Datenwert.
    MODE_APPLY_CHANGES = "apply_changes"
    MODE_LIVE_SERVER = "live_server"
    MODE_RECHECK = "recheck"
    # Die Werte der gespeicherten Läufe vor der englischen Stufe: beim Lesen gestellt, damit
    # alte Dateien erhalten bleiben, wie sie sind (22.12.2026, Nutzerentscheid).
    ALT_STAND = {"wartet": STATUS_WARTET, "läuft": STATUS_LAEUFT,
                 "abgebrochen": STATUS_ABBRUCH, "fertig": STATUS_FERTIG}
    ALT_MODUS = {"übernehmen": MODE_APPLY_CHANGES, "laufender Server": MODE_LIVE_SERVER,
                 "Nachmessung": MODE_RECHECK}
    ALT_GRUND = {"port_belegt": GRUND_PORT, "kein_server": GRUND_NO_SERVER,
                 "basis_feht": GRUND_BASIS, "fehler": GRUND_FEHLER}

    @classmethod
    def alt_werte(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Stellt die deutschen Werte eines alten Laufes auf die neuen Namen um; neu geschrieben
        wird die Datei nicht — sie bleibt, wie sie gemessen wurde."""
        data["status"] = cls.ALT_STAND.get(data.get("status"), data.get("status"))
        data["modus"] = cls.ALT_MODUS.get(data.get("modus"), data.get("modus"))
        data["status_code"] = cls.ALT_GRUND.get(data.get("status_code"),
                                                 data.get("status_code"))
        return data

    def __init__(self, *, config_pfad: str, group: list[Change], vary: list[Knopf] | None = None,
                 modus: str = MODE_APPLY_CHANGES,
                 rounds: int = ROUNDS_DEFAULT_VALUE, threshold: float = 3.0, keys: str | None = None,
                 zeit_budget_s: float | None = None,
                 profil: str | None = None, pausen_s: float = 1.5) -> None:
        self.config_pfad = str(config_pfad)
        self.group = group                      # die geänderten Werte, immer gemeinsam gesetzt
        self.vary = vary or []            # Wertebereiche, die innerhalb der Gruppe durchlaufen
        self.modus = modus
        self.rounds = int(rounds)
        self.threshold = float(threshold)
        self.keys = keys
        self.profil = profil
        self.pausen_s = float(pausen_s)
        self.status = self.STATUS_WARTET
        self.status_code = ""
        self.step = ""
        self.fortschritt = 0.0
        self.results: list[dict[str, Any]] = []
        self.base: dict[str, Any] = {}
        self.noise_percent = 0.0
        self.events: list[str] = []
        self.zeit_budget_s = None            # Sekunden; None = so viele Kandidaten wie passen
        self.candidates_whole = candidate_number(self.vary)
        self.zeit_budget_s = (float(zeit_budget_s) * 60.0 if zeit_budget_s else None)
        self.kandidaten_dauer_s: list[float] = []
        self.swing = float(threshold)
        self._abort = threading.Event()
        self._worker: strata_io.Worker | None = None
        # Ob der Lauf die echte Config-Datei verändert hat und ob er das laufende Modell angehalten
        # hat: beides entscheidet am Ende über Zurücksetzen und Wiederhochfahren (und nicht die
        # Betriebsart, die ein Automatiklauf nie bekommt — Lauf vom 20.12.2026, 19:17).
        self._config_geschrieben = False
        self._worker_taken_over = False
        self._port_uebernommen = 0
        self.config_base = strata_io.lies_config(self.config_pfad)
        self.start_time = time.time()
        # Jeder Lauf bleibt für die Ergebnisseite erhalten: ein Lauf wird dazugeschrieben, nicht
        # überschrieben, und lässt sich dort einzeln wieder löschen.
        self.lauf_id = time.strftime("%Y%m%d-%H%M%S")
        self.name = Path(self.config_pfad).stem

    # ------------------------------------------------------------------ Fortschritt

    def state(self) -> dict[str, Any]:
        return {"lauf_id": self.lauf_id, "name": self.name, "pfad": self.config_pfad,
                "zeitpunkt": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.start_time)),
                "status": self.status, "status_code": self.status_code,
                "schritt": self.step, "fortschritt": round(self.fortschritt, 3),
                "laufzeit_s": round(time.time() - self.start_time, 1), "basis": self.base,
                "rauschen_warnt": measure.noise_warns(self.noise_percent),
                "rauschen_prozent": round(self.noise_percent, 2),
                "schwelle_wirksam": round(measure.threshold_effective(self.swing,
                                                                   self.noise_percent), 2),
                "ausschlag": round(self.swing, 2),
                "ergebnisse": self.results,
                "ereignisse": self.events[-40:], "modus": self.modus,
                "kandidaten": self.candidates_whole,
                "bewertung": measure.whole_verdict(self.base, self.results,
                                                  threshold=self.swing,
                                                  noise_percent=self.noise_percent),
                "gruppe": [a.description() for a in self.group],
                "variiere": [k.description() for k in self.vary],
                "knopfe": [a.description() for a in self.group] + [k.description() for k in self.vary]}

    def cancel(self) -> None:
        self._abort.set()

    def _sage(self, text: str) -> None:
        self.events.append(f"{time.strftime('%H:%M:%S')} {text}")

    # ------------------------------------------------------------------ der Kern

    def durchlauf(self) -> None:
        self.status = self.STATUS_LAEUFT
        try:
            self._run()
            if self._abort.is_set():
                self.status = self.STATUS_ABBRUCH
            elif self.status == self.STATUS_LAEUFT:
                self.status = self.STATUS_FERTIG
        except strata_io.PortBelegtError as exc:
            self.status_code = self.GRUND_PORT
            self.status = language.t("sweep.log.port_busy", values={"grund": exc})
            self._sage(self.status)
        except Exception as exc:                                     # noqa: BLE001 - der Grund gehört in den Bildschirm
            self.status_code = self.GRUND_FEHLER
            self.status = language.t("sweep.log.error", values={"grund": exc})
            self._sage(self.status)
        finally:
            self._on_clear()
            self._schreibe_stand()

    def _run(self) -> None:
        port = self._start_basis()
        if port is None:
            return
        self._sage(language.t("sweep.log.baseline_start"))
        self.base = self._measure(port, "Basis", None)
        if self.base.get("fehler"):
            self.status_code = self.GRUND_BASIS
            self.status = language.t("sweep.log.baseline_failed", values={"grund": self.base["fehler"]})
            return
        spread = float(self.base.get("decode_streuung") or 0.0)
        decode = float(self.base.get("decode_tok_s") or 0.0)
        self.noise_percent = (spread / decode * 100.0) if decode else 0.0
        # Verglichen wird gegen den größeren Wert aus eingetragenem Ausschlag und dem Rauschen der
        # Basis (`messung.schwelle_wirksam`): was unter der Schwankung derselben Konfiguration
        # bleibt, ist kein Gewinn. Der Ausschlag bleibt darunter die Untergrenze.
        threshold = self.threshold
        self.swing = threshold
        self._sage(language.t("sweep.log.baseline_summary", values={
            "decode": f"{decode:.1f}", "rauschen": f"{self.noise_percent:.1f}",
            "ausschlag": f"{threshold:.1f}"}))
        if measure.noise_warns(self.noise_percent):
            self._sage(language.t("sweep.log.noise_warning", values={
                "rauschen": f"{self.noise_percent:.1f}",
                "schwelle": f"{measure.threshold_effective(threshold, self.noise_percent):.1f}"}))

        # Die Kandidaten werden der Reihe nach geholt, nicht vorab gesammelt: ein Automatiklauf
        # fuegt seinen Kandidaten (die gewonnene Gruppe) erst hinzu, wenn die Einzelmessungen da sind.
        variants_all_items = self._candidates()
        whole = self.candidates_whole
        remaining = None
        for kandidat_nr, variants in enumerate(variants_all_items, 1):
            if self.zeit_budget_s and not self._passt_ins_budget(kandidat_nr, whole):
                self._sage(language.t("sweep.log.budget_drop",
                                     values={"minuten": f"{self.zeit_budget_s / 60.0:.0f}"}))
                break
            if self._abort.is_set():
                break
            self.fortschritt = kandidat_nr / max(1, whole)
            self.step = ", ".join(a.description() for a in variants) or language.t("sweep.log.unchanged")
            beginning = time.time()
            mess, neu_port = self._candidate_measure(variants, port)
            self.kandidaten_dauer_s.append(time.time() - beginning)
            port = neu_port or port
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
                # Die Schwelle ist das größer der beiden: eingetragen oder das Rauschen, das die
                # Basis in diesem Lauf selbst zeigt (`messung.schwelle_wirksam`).
                result["urteil"] = measure.compare(self.base, mess, threshold=threshold,
                                                        noise_percent=self.noise_percent)
            # Die Speicher- und Expertenzahlen dieses Kandidaten: die Engine schreibt sie in ihre
            # eigene Ausgabe, der Rechnerstand kommt von dort, wo der Kandidat gerade misst.
            result["speicher"] = dict(strata_io.speicherstand())
            if self._worker:
                result["speicher"].update(strata_io.speicher_aus_protokoll(self._worker.protokoll))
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
            self._schreibe_stand()

    def _passt_ins_budget(self, kandidat_nr: int, whole: int) -> bool:
        """Ob die verbleibende Zeit für einen weiteren Kandidaten reicht. Gerechnet wird mit der
        mittleren Dauer der bisherigen Kandidaten, sonst mit 95 Sekunden (Engine-Neustart 22 s plus
        Messblock 70 s, gemessen an den Läufen am 20.12.2026 auf diesem Rechner)."""
        rest = self.zeit_budget_s - (time.time() - self.start_time)
        durchschnitt = (sum(self.kandidaten_dauer_s) / len(self.kandidaten_dauer_s)
                        if self.kandidaten_dauer_s else 95.0)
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

    def _chat_vorgaben(self) -> dict[str, Any]:
        """Die Wort-Auswahl und den Reasoning-Grund, die der laufende Server hat (Datei neben der
        Config). Der Messblock schreibt sie in jede Anfrage, damit die Messung das einstellt, was
        der Nutzer sonst über POST /settings einstellt."""
        return strata_io.request_defaults(self.config_base)

    def _measure(self, port: int, config: str, extra: dict[str, Any] | None,
                quality: bool = True) -> dict[str, Any]:
        """Der Messblock in drei Stufen und danach die drei Testanfragen. Die Kontrollmessung der
        Basis lässt die Testanfragen weg: sie fragt nur das Tempo ab, nicht die Antwort erneut ab."""
        block = measure.messblock(port, config=config, rounds=self.rounds,
                                  keys=self.keys, pausen_s=self.pausen_s, extra=extra,
                                  defaults=self._chat_vorgaben())
        if quality:
            block["qualitaet"] = measure.quality_measure(port, config=config,
                                                          keys=self.keys, pausen_s=self.pausen_s,
                                                          extra=extra, defaults=self._chat_vorgaben())
        return block

    def _candidate_measure(self, variants: list[Change], port: int) -> tuple[dict[str, Any], int | None]:
        """Die ganze Gruppe einstellen und messen. Gibt die Messung und den (neuen) Port zurück."""
        description = ", ".join(a.description() for a in variants) or language.t("sweep.log.unchanged")
        failed = {"fehler": "", "konfiguration": description}

        engine = [a for a in variants if a.class_name in ("engine", "server")]
        if engine:
            neuer_port, reason = self._engine_starten(engine)
            if neuer_port is None:
                failed["fehler"] = f"Engine startete nicht: {reason[:400]}"
                return failed, port
            port = neuer_port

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

    def _engine_starten(self, engine: list[Change]) -> tuple[int | None, str]:
        """Die Engine mit allen Engine-Änderungen der Gruppe starten. Gibt Port und Grund zurück."""
        description = ", ".join(a.description() for a in engine)
        if self._worker:
            self._worker.stop()
            self._worker = None
        port = int(self.config_base.get("port") or 8080)
        self._port_uebernommen = port
        data = copy.deepcopy(self.config_base)
        self._changes_on(data, engine)
        strata_io.schreibe_config(data, backup=False)     # die echte Datei; am Ende wird zurückgesetzt
        self._config_geschrieben = True
        self._worker_taken_over = True
        worker = strata_io.Worker(self.config_pfad, port)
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

    def _base_restart_reason(self, port: int) -> str:
        """Warum die Basis nicht einfach gegen den laufenden Server gemessen werden kann. Leer heißt:
        sie kann. Der laufende Arbeiter zählt nur dann als Basis, wenn die Config-Datei unverändert
        ist, seit er gestartet wurde — der Tuner schreibt bei jedem Kandidaten in diese Datei, und
        dann wäre eine Messung gegen diesen Server eine Messung mit Kandidaten-Werten.

        Gemessen am 20.12.2026: ein Modell aus einem früheren Tuner-Lauf (Start 15:29:17) lief über
        drei Messläufe mit, obwohl die Datei längst Kandidaten-Werte trug; kein Neustart kam zustande,
        weil `strata launch --stop` ein Tuner-Modell nicht kennt."""
        if strata_io.port_frei(port):
            return language.t("helper.port_the_nothing", values={"port": port})
        pid = strata_io.arbeiter_auf_port(port)
        if pid is None:
            return language.t("helper.without_worker", values={"port": port})
        start = strata_io.prozess_startzeit(pid)
        if start is None:
            return language.t("helper.start_time_unknown", values={"port": port})
        try:
            file = Path(self.config_pfad).stat().st_mtime
        except OSError:
            return language.t("helper.config_not_readable", values={"pfad": self.config_pfad})
        if file > start:
            return language.t("helper.config_late", values={"pid": pid})
        return ""

    def _start_basis(self) -> int | None:
        """Den Port bestimmen, gegen den gemessen wird.

        Änderungen, die keinen Engine-Neustart brauchen, werden immer gegen den laufenden Server
        gemessen: eine zweite Instanz wäre verschwendeter Speicher und eine andere Messgrundlage als
        die Kandidaten sie später vorfinden."""
        all_items = list(self.group) + [Change(k.name, k.class_name, None, k.action) for k in self.vary]
        if not any(a.class_name in ("engine", "server") for a in all_items) and not self._own_restart():
            self.modus = Run.MODE_LIVE_SERVER
            pending = strata_io.lauf_info()
            port = int(pending[0]["port"]) if pending else int(self.config_base.get("port") or 8080)
            if not strata_io.warte_auf_bereit(port, 30.0):
                self.status_code = self.GRUND_NO_SERVER
                self.status = language.t("sweep.log.no_server", values={"port": port})
                return None
            self.keys = self.keys or _schluessel_aus_config(self.config_base)
            self._sage(language.t("sweep.log.server_measure", values={"port": port}))
            return port
        port = int(self.config_base.get("port") or 8080)
        pending = strata_io.lauf_info()
        if pending:
            port = int(pending[0]["port"])
        reason = self._base_restart_reason(port)
        if not reason:
            self._port_uebernommen = port
            self.keys = self.keys or _schluessel_aus_config(self.config_base)
            self._sage(language.t("sweep.log.baseline_against_server", values={"port": port}))
            return port
        self._sage(language.t("sweep.log.baseline_mismatch", values={"grund": reason}))
        self._port_uebernommen = port
        self._worker_taken_over = True          # auch ein fehlender Start wird zurückgeholt
        self.keys = self.keys or _schluessel_aus_config(self.config_base)
        self._sage(language.t("sweep.log.stop_and_start", values={"port": port}))
        self._sage(language.t("sweep.log.stop_frees_vram"))
        worker = strata_io.Worker(self.config_pfad, port)
        worker.profil = self.profil
        self._worker = worker
        ready, reason = worker.start(reporter=self._sage)
        if not ready:
            self.status_code = self.GRUND_START
            self.status = language.t("sweep.log.engine_start_failed", values={"grund": reason[:400]})
            return None
        return port

    def _changes_on(self, data: dict[str, Any], changes: list[Change]) -> None:
        """Eine Gruppe in die Config- Abschrift schreiben: Flags in user_args, alles andere oben.

        Die Klasse „server“ steht in serve/runconfig.py und wird beim Start des Arbeiters gelesen;
        sie fehlt sonst in der Gruppe und die Ergebnismeldung behauptet eine Änderung, die nie kam."""
        for change in changes:
            change = normalisiere_aenderung(data, change)
            if change.class_name == "server":
                strata_io.setze_config(data, change.name, change.value)
            elif change.action == "environment":
                strata_io.setze_env(data, change.name, change.value)
            elif change.name in ("--draft", "drafting") and strata_io.set_draft(data, change.value):
                self._sage(language.t("sweep.log.draft_not_flag", values={"name": change.name}))
            else:
                strata_io.set_value(data, change.name, change.value)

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
        if not (self._config_geschrieben or self._worker_taken_over):
            return
        if self._config_geschrieben:
            strata_io.schreibe_config(copy.deepcopy(self.config_base), backup=False)
            self._sage(language.t("sweep.log.config_reset"))
        else:
            self._sage(language.t("sweep.log.config_untouched"))
        port = int(self._port_uebernommen or self.config_base.get("port") or 8080)
        self._sage(language.t("sweep.log.model_restart"))
        worker = strata_io.Worker(self.config_pfad, port)
        worker.profil = self.profil
        try:
            ready, reason = worker.start(timeout=900.0, reporter=self._sage)
        except strata_io.PortBelegtError as exc:
            self._sage(language.t("sweep.log.model_failed", values={"grund": exc}))
            return
        if not ready:
            self._sage(language.t("sweep.log.model_failed", values={"grund": reason[:400]}))


    def after_measure(self, variants: list[Change]) -> dict[str, Any]:
        """Einen Kandidaten nach dem laufenden Messblock anfügen: derselbe Lauf, dieselbe Basis.

        Eine frei gewählte Zusammenmessung entsteht aus Kandidaten eines abgeschlossenen Laufes — sie wird
        deshalb in dessen Tabelle gehängt und nicht als eigener Lauf abgelegt (Nutzer am 22.12.2026:
        „der muss aber unten zu den anderen vorher ausgeführten hinzugefügt werden")."""
        self.status = self.STATUS_LAEUFT
        description = ", ".join(a.description() for a in variants)
        self.step = language.t("sweep.log.remeasure_step", values={"beschreibung": description})
        self._sage(language.t("sweep.log.remeasure", values={"beschreibung": description}))
        port = int(self.config_base.get("port") or 8080)
        mess, neuer_port = self._candidate_measure(variants, port)
        result = {"knopf": description, "wert": description, "klasse": self._classes(variants),
                    "aenderungen": [a.description() for a in variants],
                    "anderungen": [{"name": a.name, "wert": a.value, "klasse": a.class_name, "aktion": a.action}
                                   for a in variants],
                    "messung": mess, "nachtrag": True}
        if mess.get("fehler"):
            result["urteil"] = {"gewinn": None, "nimmt": False, "gruende": [mess.get("fehler", "")],
                                  "felder": {}}
        else:
            result["urteil"] = measure.compare(self.base, mess, threshold=self.threshold,
                                                    noise_percent=self.noise_percent)
            result["speicher"] = dict(strata_io.speicherstand())
            if self._worker:
                result["speicher"].update(strata_io.speicher_aus_protokoll(self._worker.protokoll))
        self.results.append(result)
        self.candidates_whole = len(self.results)
        self.status = self.STATUS_FERTIG
        self._on_clear()
        self._schreibe_stand()
        return result

    def _schreibe_stand(self) -> None:
        """Den laufenden Stand zweimal ablegen: einmal für die Steuerseite (überschrieben) und einmal
        unter seiner eigenen Kennung (für die Ergebnisseite, die alle Läufe nebeneinander zeigt)."""
        ARBEITS_ORDNER.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.state(), indent=1, ensure_ascii=False)
        (ARBEITS_ORDNER / "letzter-lauf.json").write_text(text, encoding="utf-8")
        (ARBEITS_ORDNER / f"lauf-{self.lauf_id}.json").write_text(text, encoding="utf-8")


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
                change = normalisiere_aenderung(data, change)
            extra[_request_extra(change.name)] = number_value(change.value)
    return extra


def normalisiere_aenderung(data: dict[str, Any], change: Change) -> Change:
    """Bekannte Werte vor einem Config- oder Anfrage-Schreiben prüfen.

    Die Automatik kann zusätzlich Flags aus ihrer eigenen Tabelle liefern. Solche unbekannten
    Namen bleiben unverändert; bei Reasoning ist eine fehlende passende Option jedoch ein Fehler,
    weil dort ein fremder Dialekt nicht still geschrieben werden darf.
    """
    info = strata_io.engine_info(data)
    opt = catalog.option_fuer(change.name, change.class_name, family=info["familie"],
                              model_family=info.get("modellfamilie", ""))
    if opt is None:
        if change.name == "reasoning_effort":
            raise ValueError(language.t("helper.reasoning_option_missing", values={"name": change.name}))
        return change
    value, errors = strata_io.normalisiere_wert(opt, change.value)
    if errors:
        raise ValueError(errors)
    return Change(name=change.name, class_name=change.class_name, value=value, action=change.action)


def _request_extra(name: str) -> str:
    """Der Schlüssel, den die Anfrage selbst bekommt: ohne das sampling.-Voran gestellt."""
    return name.split(".", 1)[1] if name.startswith("sampling.") else name


def _schluessel_aus_config(data: dict[str, Any]) -> str | None:
    keys = data.get("api_key") or (data.get("auth") or {}).get("api_key") if isinstance(data.get("auth"), dict) \
        else data.get("api_key")
    return str(keys) if keys else None


# --------------------------------------------------------------------------- der Betrieb

RUNS: dict[str, Run] = {}



def lauf_wiederherstellen(lauf_id: str, *, run_class: type = Run) -> Run:
    """Ein gespeicherter Lauf als Object, um ihn fortzusetzen: Kennung, Basis und die bisherigen
    Kandidaten kommen aus der Ablage-Datei zurück."""
    saved = run_read(lauf_id)
    if not saved:
        raise ValueError(f"kein Lauf mit der Kennung {lauf_id}")
    run = run_class(config_pfad=str(saved.get("pfad") or ""), group=[], vary=[],
                       modus=Run.MODE_RECHECK,
                       rounds=int((saved.get("basis") or {}).get("runden") or ROUNDS_DEFAULT_VALUE),
                       threshold=float(saved.get("ausschlag") or 3.0))
    run.lauf_id = str(saved.get("lauf_id") or lauf_id)
    run.base = saved.get("basis") or {}
    run.results = list(saved.get("ergebnisse") or [])
    run.noise_percent = float(saved.get("rauschen_prozent") or 0.0)
    run.swing = float(saved.get("ausschlag") or run.threshold)
    run.candidates_whole = len(run.results)
    return run


def anhaengen(lauf_id: str, *, knopfe: list[Change], run_class: type = Run) -> Run:
    """Kandidaten gemeinsam in den bereits gespeicherten Lauf messen (Wunsch des Nutzers).

    Der gespeicherte Lauf bleibt erhalten: Kennung, Basis und die bisherigen Kandidaten werden
    übernommen, die Nachmessung kommt als weiterer Kandidat daneben."""
    run = lauf_wiederherstellen(lauf_id, run_class=run_class)
    RUNS[run.config_pfad] = run
    run.after_measure(list(knopfe))
    return run


def starte(**kwargs: Any) -> Run:
    run = Run(**kwargs)
    RUNS[run.config_pfad] = run
    faden = threading.Thread(target=run.durchlauf, daemon=True)
    faden.start()
    return run


def _run_path(lauf_id: str) -> Path:
    """Der Ablagepfad eines Laufes; die Kennung ist auf Ziffern, Buchstaben, Punkt und Bindestrich
    beschränkt, damit ein Bildschirmwert niemals einen Pfad ergibt."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", str(lauf_id)):
        raise ValueError(language.t("helper.run_id", values={"kennung": repr(lauf_id)}))
    return ARBEITS_ORDNER / f"lauf-{lauf_id}.json"


def runs_read() -> list[dict[str, Any]]:
    """Alle gespeicherten Messläufe, der neueste zuerst — die Ergebnisseite zeigt sie untereinander."""
    found = []
    for path in sorted(ARBEITS_ORDNER.glob("lauf-*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        data.setdefault("lauf_id", path.stem[len("lauf-"):])
        data = Run.alt_werte(data)
        found.append(_run_short(data))
    return found


def _run_short(data: dict[str, Any]) -> dict[str, Any]:
    """Das Nötigste aus einem Lauf für die Liste: Kopfzeile, kein Messblock."""
    gains = [e.get("urteil", {}).get("gewinn") for e in data.get("ergebnisse", [])
               if e.get("urteil", {}).get("gewinn") is not None]
    status = str(data.get("status", ""))
    # Der Grund eines Port-Streffers kommt aus `status_code`; der Satz daneben ist Anzeige. Läufe vor
    # diesem Stand kannten nur den Satz und seine deutsche Vorgabe.
    reason = status if (data.get("status_code") == Run.GRUND_PORT
                       or status.startswith("Port belegt")) else ""
    return {"lauf_id": data.get("lauf_id"), "name": data.get("name", ""),
            "zeitpunkt": data.get("zeitpunkt", ""), "status": status,
            "status_code": data.get("status_code", ""),
            "modus": data.get("modus", ""), "kandidaten": data.get("kandidaten"),
            "gruppe": data.get("gruppe", []), "ergebnisse": len(data.get("ergebnisse", [])),
            "grund": reason,
            "gewinn": max([g for g in gains if isinstance(g, (int, float))], default=None),
            "bewertung": (data.get("bewertung") or {}).get("kurz", "")}


def path_after_carry(state: dict[str, Any]) -> dict[str, Any]:
    """Der Name eines gespeicherten Laufes ist der Stamm seiner Config-Datei. Läuft ein alter Stand
    ohne das Pfad-Feld ein, wird die Datei darüber nachgetragen; ohne sie kann die Ergebnisseite
    gewonnene Werte nicht übernehmen."""
    if state.get("pfad") or not state.get("name"):
        return state
    found = strata_io.config_fuer_name(str(state["name"]))
    if found:
        state["pfad"] = found
    return state


def run_read(lauf_id: str) -> dict[str, Any]:
    """Den ganzen Inhalt eines gespeicherten Laufes."""
    path = _run_path(lauf_id)
    if not path.is_file():
        return {}
    try:
        return path_after_carry(Run.alt_werte(json.loads(path.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return {}


def run_delete(lauf_id: str) -> bool:
    """Einen gespeicherten Lauf von der Ergebnisseite nehmen."""
    path = _run_path(lauf_id)
    if not path.is_file():
        return False
    path.unlink()
    return True


def last_state() -> dict[str, Any]:
    path = ARBEITS_ORDNER / "letzter-lauf.json"
    if path.is_file():
        try:
            return path_after_carry(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return {}
    return {}
