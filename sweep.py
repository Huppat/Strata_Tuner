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

import messung
import strata_io
import katalog
import language

ARBEITS_ORDNER = Path(__file__).resolve().parent / "laeufe"
KANDIDATENGRENZE = 24


# --------------------------------------------------------------------------- der Plan

@dataclass
class Aenderung:
    """Eine feste Änderung der Gruppe: ein Name, ein Wert, eine Wirkungsklasse."""
    name: str
    klasse: str                     # live | anfrage | engine
    wert: Any = None
    aktion: str = ""                # anfrage | settings | vram (nur bei live/anfrage)

    def beschreibung(self) -> str:
        return f"{self.name} = {self.wert}"


@dataclass
class Knopf:
    """Ein Wertebereich, der innerhalb der Gruppe durchprobiert wird."""
    name: str
    klasse: str                     # live | anfrage | engine
    werte: list[Any] = field(default_factory=list)
    aktion: str = ""                # anfrage | settings | vram (nur bei live/anfrage)

    def beschreibung(self) -> str:
        return f"{self.name} = {', '.join(str(v) for v in self.werte)}"


def kandidat_zahl(variiere: list[Knopf]) -> int:
    """Wie viele Kandidaten die Wertebereiche ergeben: das Produkt, mindestens einer."""
    if not variiere:
        return 1
    anzahl = 1
    for knopf in variiere:
        anzahl *= max(1, len(knopf.werte))
    return anzahl


def werte_bereich(min_wert: float, max_wert: float, schritte: int, *, ganzzahlig: bool = False) -> list[Any]:
    """Die Werte zwischen von und bis, gleichmäßig verteilt, ohne Duplikate."""
    schritte = max(1, int(schritte))
    out: list[Any] = []
    for i in range(schritte):
        wert = min_wert + (max_wert - min_wert) * (i / (schritte - 1) if schritte > 1 else 0)
        out.append(int(round(wert)) if ganzzahlig else round(wert, 6))
    eindeutig: list[Any] = []
    for w in out:
        if w not in eindeutig:
            eindeutig.append(w)
    return eindeutig


def werte_aus_text(wert: Any, typ: str) -> list[Any]:
    """Textlisten ohne Verlust von Dezimalkommas in eine Wertemenge umwandeln.

    Zahlenlisten werden mit dem Zahlenmuster gelesen: ``0,7; 1,0`` und ``0,7, 1,0`` ergeben zwei
    Werte. Benannte Reasoning-Werte und Enums trennen sich dagegen an Semikolon, neuer Zeile oder
    Komma. Kartenlisten (`pfadliste`) akzeptieren zusätzlich Komma als Trenner.
    """
    if isinstance(wert, (list, tuple)):
        return list(wert)
    text = str(wert or "")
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
    teile = [t.strip() for t in re.split(r"[;\n]+", text) if t.strip()]
    if len(teile) == 1 and "," in text:
        teile = [t.strip() for t in text.split(",") if t.strip()]
    return teile


# --------------------------------------------------------------------------- der Lauf

# Die Runden je Kandidat stehen an einer Stelle: die Seite holt die Vorgabe vom Helfer, der Lauf
# nimmt sie als Standard, und ein dritter Ort in der Oberfläche ist überflüssig. Zwei Runden mehr
# als früher (Vorgabe war 3): das Rauschen der Basis ist die Vergleichsschwelle des Laufes, also
# hilft mitzählen mehr als alles andere (21.12.2026, Läufe mit 27,6 % und 36,5 % Rauschen).
RUNDEN_VORGABE = 5


class Lauf:
    """Ein Sweep. Liefert Fortschritt als Wörterbuch, damit die Oberfläche ihn abfragen kann."""

    # Die Stände eines Laufes sind Daten, keine Texte: sie stehen in `laeufe/lauf-*.json` und werden
    # auf der Bildschirmseite verglichen (`ui/ergebnis.js`, `LAUF_STATUS`). Verglichen wird hier nur
    # über diese Namen, damit kein Prüfstück und keine Seite einen Satz festschreibt. Ein Grund für
    # eine Störung kommt zusätzlich als `status_code` in die Datei — der Text daneben ist Anzeige.
    STATUS_WARTET = "wartet"
    STATUS_LAEUFT = "läuft"
    STATUS_ABBRUCH = "abgebrochen"
    STATUS_FERTIG = "fertig"
    # Der Grund, warum ein Lauf nicht gemessen hat — stable Wörter, damit die Ergebnisseite nicht
    # in einem Satz liest. (22.12.2026: die Seite prüfte `startswith("Port belegt")`, seit der
    # englischen Sprachdatei lautete der Satz „port occupied …“ und der Grund blieb leer.)
    GRUND_PORT = "port_belegt"
    GRUND_NO_SERVER = "kein_server"
    GRUND_BASIS = "basis_feht"
    GRUND_START = "engine_start"
    GRUND_FEHLER = "fehler"

    def __init__(self, *, config_pfad: str, gruppe: list[Aenderung], variiere: list[Knopf] | None = None,
                 modus: str = "übernehmen",
                 runden: int = RUNDEN_VORGABE, schwelle: float = 3.0, schluessel: str | None = None,
                 zeit_budget_s: float | None = None,
                 profil: str | None = None, pausen_s: float = 1.5) -> None:
        self.config_pfad = str(config_pfad)
        self.gruppe = gruppe                      # die geänderten Werte, immer gemeinsam gesetzt
        self.variiere = variiere or []            # Wertebereiche, die innerhalb der Gruppe durchlaufen
        self.modus = modus
        self.runden = int(runden)
        self.schwelle = float(schwelle)
        self.schluessel = schluessel
        self.profil = profil
        self.pausen_s = float(pausen_s)
        self.status = self.STATUS_WARTET
        self.status_code = ""
        self.schritt = ""
        self.fortschritt = 0.0
        self.ergebnisse: list[dict[str, Any]] = []
        self.basis: dict[str, Any] = {}
        self.rauschen_prozent = 0.0
        self.ereignisse: list[str] = []
        self.zeit_budget_s = None            # Sekunden; None = so viele Kandidaten wie passen
        self.kandidaten_gesamt = kandidat_zahl(self.variiere)
        self.zeit_budget_s = (float(zeit_budget_s) * 60.0 if zeit_budget_s else None)
        self.kandidaten_dauer_s: list[float] = []
        self.ausschlag = float(schwelle)
        self._abbruch = threading.Event()
        self._arbeiter: strata_io.Arbeiter | None = None
        # Ob der Lauf die echte Config-Datei verändert hat und ob er das laufende Modell angehalten
        # hat: beides entscheidet am Ende über Zurücksetzen und Wiederhochfahren (und nicht die
        # Betriebsart, die ein Automatiklauf nie bekommt — Lauf vom 20.12.2026, 19:17).
        self._config_geschrieben = False
        self._uebernommen_gewaehlt = False
        self._port_uebernommen = 0
        self.konfiguration_basis = strata_io.lies_config(self.config_pfad)
        self.startzeit = time.time()
        # Jeder Lauf bleibt für die Ergebnisseite erhalten: ein Lauf wird dazugeschrieben, nicht
        # überschrieben, und lässt sich dort einzeln wieder löschen.
        self.lauf_id = time.strftime("%Y%m%d-%H%M%S")
        self.name = Path(self.config_pfad).stem

    # ------------------------------------------------------------------ Fortschritt

    def stand(self) -> dict[str, Any]:
        return {"lauf_id": self.lauf_id, "name": self.name, "pfad": self.config_pfad,
                "zeitpunkt": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.startzeit)),
                "status": self.status, "status_code": self.status_code,
                "schritt": self.schritt, "fortschritt": round(self.fortschritt, 3),
                "laufzeit_s": round(time.time() - self.startzeit, 1), "basis": self.basis,
                "rauschen_warnt": messung.rauschen_warnt(self.rauschen_prozent),
                "rauschen_prozent": round(self.rauschen_prozent, 2),
                "schwelle_wirksam": round(messung.schwelle_wirksam(self.ausschlag,
                                                                   self.rauschen_prozent), 2),
                "ausschlag": round(self.ausschlag, 2),
                "ergebnisse": self.ergebnisse,
                "ereignisse": self.ereignisse[-40:], "modus": self.modus,
                "kandidaten": self.kandidaten_gesamt,
                "bewertung": messung.gesamturteil(self.basis, self.ergebnisse,
                                                  schwelle=self.ausschlag,
                                                  rauschen_prozent=self.rauschen_prozent),
                "gruppe": [a.beschreibung() for a in self.gruppe],
                "variiere": [k.beschreibung() for k in self.variiere],
                "knopfe": [a.beschreibung() for a in self.gruppe] + [k.beschreibung() for k in self.variiere]}

    def abbrechen(self) -> None:
        self._abbruch.set()

    def _sage(self, text: str) -> None:
        self.ereignisse.append(f"{time.strftime('%H:%M:%S')} {text}")

    # ------------------------------------------------------------------ der Kern

    def durchlauf(self) -> None:
        self.status = self.STATUS_LAEUFT
        try:
            self._ausfuehren()
            if self._abbruch.is_set():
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
            self._aufraeumen()
            self._schreibe_stand()

    def _ausfuehren(self) -> None:
        port = self._start_basis()
        if port is None:
            return
        self._sage(language.t("sweep.log.baseline_start"))
        self.basis = self._messen(port, "Basis", None)
        if self.basis.get("fehler"):
            self.status_code = self.GRUND_BASIS
            self.status = language.t("sweep.log.baseline_failed", values={"grund": self.basis["fehler"]})
            return
        streuung = float(self.basis.get("decode_streuung") or 0.0)
        decode = float(self.basis.get("decode_tok_s") or 0.0)
        self.rauschen_prozent = (streuung / decode * 100.0) if decode else 0.0
        # Verglichen wird gegen den größeren Wert aus eingetragenem Ausschlag und dem Rauschen der
        # Basis (`messung.schwelle_wirksam`): was unter der Schwankung derselben Konfiguration
        # bleibt, ist kein Gewinn. Der Ausschlag bleibt darunter die Untergrenze.
        schwelle = self.schwelle
        self.ausschlag = schwelle
        self._sage(language.t("sweep.log.baseline_summary", values={
            "decode": f"{decode:.1f}", "rauschen": f"{self.rauschen_prozent:.1f}",
            "ausschlag": f"{schwelle:.1f}"}))
        if messung.rauschen_warnt(self.rauschen_prozent):
            self._sage(language.t("sweep.log.noise_warning", values={
                "rauschen": f"{self.rauschen_prozent:.1f}",
                "schwelle": f"{messung.schwelle_wirksam(schwelle, self.rauschen_prozent):.1f}"}))

        # Die Kandidaten werden der Reihe nach geholt, nicht vorab gesammelt: ein Automatiklauf
        # fuegt seinen Kandidaten (die gewonnene Gruppe) erst hinzu, wenn die Einzelmessungen da sind.
        varianten_alle = self._kandidaten()
        gesamt = self.kandidaten_gesamt
        uebrige = None
        for kandidat_nr, varianten in enumerate(varianten_alle, 1):
            if self.zeit_budget_s and not self._passt_ins_budget(kandidat_nr, gesamt):
                self._sage(language.t("sweep.log.budget_drop",
                                     values={"minuten": f"{self.zeit_budget_s / 60.0:.0f}"}))
                break
            if self._abbruch.is_set():
                break
            self.fortschritt = kandidat_nr / max(1, gesamt)
            self.schritt = ", ".join(a.beschreibung() for a in varianten) or language.t("sweep.log.unchanged")
            anfang = time.time()
            mess, neu_port = self._kandidat_messen(varianten, port)
            self.kandidaten_dauer_s.append(time.time() - anfang)
            port = neu_port or port
            beschreibung = ", ".join(a.beschreibung() for a in varianten) or language.t("sweep.log.unchanged")
            ergebnis = {"knopf": beschreibung, "wert": beschreibung, "klasse": self._klassen(varianten),
                        "aenderungen": [a.beschreibung() for a in varianten],
                        "anderungen": [{"name": a.name, "wert": a.wert, "klasse": a.klasse, "aktion": a.aktion}
                                      for a in varianten],
                        "messung": mess}
            if mess.get("fehler"):
                ergebnis["urteil"] = {"gewinn": None, "nimmt": False, "gruende": [mess.get("fehler", "")],
                                      "felder": {}}
            else:
                # Die Schwelle ist das größer der beiden: eingetragen oder das Rauschen, das die
                # Basis in diesem Lauf selbst zeigt (`messung.schwelle_wirksam`).
                ergebnis["urteil"] = messung.vergleiche(self.basis, mess, schwelle=schwelle,
                                                        rauschen_prozent=self.rauschen_prozent)
            # Die Speicher- und Expertenzahlen dieses Kandidaten: die Engine schreibt sie in ihre
            # eigene Ausgabe, der Rechnerstand kommt von dort, wo der Kandidat gerade misst.
            ergebnis["speicher"] = dict(strata_io.speicherstand())
            if self._arbeiter:
                ergebnis["speicher"].update(strata_io.speicher_aus_protokoll(self._arbeiter.protokoll))
            self.ergebnisse.append(ergebnis)
            self._kandidat_bewertet(varianten, ergebnis["urteil"])
            if (ergebnis["urteil"].get("nimmt") and self.basis
                    and not self._abbruch.is_set() and ergebnis["urteil"].get("gewinn", 0) is not None):
                self._aendern_am_gewinn(varianten)
            if mess.get("fehler"):
                self._sage(language.t("sweep.log.candidate_failed",
                                 values={"beschreibung": beschreibung, "fehler": mess["fehler"]}))
            else:
                self._sage(language.t("sweep.log.candidate_result", values={
                    "beschreibung": beschreibung, "antworten": mess.get("decode_tok_s"),
                    "lesen": mess.get("prompt_tok_s"), "reaktion": mess.get("ttft_ms"),
                    "gewinn": ergebnis["urteil"].get("gewinn")}))
            self._schreibe_stand()

    def _passt_ins_budget(self, kandidat_nr: int, gesamt: int) -> bool:
        """Ob die verbleibende Zeit für einen weiteren Kandidaten reicht. Gerechnet wird mit der
        mittleren Dauer der bisherigen Kandidaten, sonst mit 95 Sekunden (Engine-Neustart 22 s plus
        Messblock 70 s, gemessen an den Läufen am 20.12.2026 auf diesem Rechner)."""
        uebrig = self.zeit_budget_s - (time.time() - self.startzeit)
        durchschnitt = (sum(self.kandidaten_dauer_s) / len(self.kandidaten_dauer_s)
                        if self.kandidaten_dauer_s else 95.0)
        return uebrig >= durchschnitt * 1.3

    def _kandidat_bewertet(self, varianten: list[Aenderung], urteil: dict[str, Any]) -> None:
        """Nach jedem Kandidaten, unabhängig vom „nehmen"-Urteil: hier entscheidet, was mit dem
        gemessenen Gewinn weiter geschieht. Im normalen Messlauf geschieht nichts — die Gruppe steht
        schon fest und wird nur durchlaufen."""

    def _aendern_am_gewinn(self, varianten: list[Aenderung]) -> None:
        """Ein angenommener Kandidat verstärkt die Gruppe. Im normalen Messlauf tut das nichts: dort
        steht die Gruppe schon fest und wird nur durchlaufen."""

    def _eigene_neustarts(self) -> bool:
        """Ob die Kandidaten des Laufes die Engine neu starten, obwohl Gruppe und Wertebereiche leer
        sind. Ein normaler Messlauf verneint das; ein Automatiklauf weiß es aus seinen Optionen."""
        return False

    def _klassen(self, varianten: list[Aenderung]) -> str:
        """Die höchste Wirkung aller Änderungen des Kandidaten: engine vor anfrage vor live."""
        for suche in ("engine", "server", "anfrage", "live"):
            if any(a.klasse == suche for a in varianten):
                return suche
        return "live"

    # ------------------------------------------------------------------ ein Kandidat

    def _kandidaten(self):
        """Jede Kombination der Wertebereiche, immer mit der ganzen Gruppe darunter."""
        if not self.variiere:
            if self.gruppe:
                yield list(self.gruppe)
            return
        bereiche = [(k.werte or [None]) for k in self.variiere]
        for kombination in itertools.product(*bereiche):
            varianten = list(self.gruppe)
            for knopf, wert in zip(self.variiere, kombination):
                varianten.append(Aenderung(name=knopf.name, klasse=knopf.klasse, wert=wert, aktion=knopf.aktion))
            yield varianten

    def _chat_vorgaben(self) -> dict[str, Any]:
        """Die Wort-Auswahl und den Reasoning-Grund, die der laufende Server hat (Datei neben der
        Config). Der Messblock schreibt sie in jede Anfrage, damit die Messung das einstellt, was
        der Nutzer sonst über POST /settings einstellt."""
        return strata_io.anfrage_vorgaben(self.konfiguration_basis)

    def _messen(self, port: int, konfiguration: str, zusatz: dict[str, Any] | None,
                qualitaet: bool = True) -> dict[str, Any]:
        """Der Messblock in drei Stufen und danach die drei Testanfragen. Die Kontrollmessung der
        Basis lässt die Testanfragen weg: sie fragt nur das Tempo ab, nicht die Antwort erneut ab."""
        block = messung.messblock(port, konfiguration=konfiguration, runden=self.runden,
                                  schluessel=self.schluessel, pausen_s=self.pausen_s, zusatz=zusatz,
                                  vorgaben=self._chat_vorgaben())
        if qualitaet:
            block["qualitaet"] = messung.qualitaet_messen(port, konfiguration=konfiguration,
                                                          schluessel=self.schluessel, pausen_s=self.pausen_s,
                                                          zusatz=zusatz, vorgaben=self._chat_vorgaben())
        return block

    def _kandidat_messen(self, varianten: list[Aenderung], port: int) -> tuple[dict[str, Any], int | None]:
        """Die ganze Gruppe einstellen und messen. Gibt die Messung und den (neuen) Port zurück."""
        beschreibung = ", ".join(a.beschreibung() for a in varianten) or language.t("sweep.log.unchanged")
        fehlgeschlagen = {"fehler": "", "konfiguration": beschreibung}

        engine = [a for a in varianten if a.klasse in ("engine", "server")]
        if engine:
            neuer_port, grund = self._engine_starten(engine)
            if neuer_port is None:
                fehlgeschlagen["fehler"] = f"Engine startete nicht: {grund[:400]}"
                return fehlgeschlagen, port
            port = neuer_port

        vram = [a for a in varianten if a.aktion == "vram"]
        for aenderung in vram:
            code, antwort = strata_io.frage(port, "/v1/vram", methode="POST",
                                            daten={"reserve_mib": int(aenderung.wert)}, schluessel=self.schluessel)
            if code not in (200, 201):
                fehlgeschlagen["fehler"] = language.t("sweep.log.vram_return_failed",
                                                      values={"wert": aenderung.wert,
                                                              "antwort": json.dumps(antwort)[:300]})
                return fehlgeschlagen, port

        zusatz = anfrage_zusatz(varianten, self.konfiguration_basis) or None
        mess = self._messen(port, beschreibung, zusatz)
        for aenderung in vram:
            strata_io.frage(port, "/v1/vram", methode="POST", daten={"reserve_mib": None}, schluessel=self.schluessel)
        return mess, port

    def _engine_starten(self, engine: list[Aenderung]) -> tuple[int | None, str]:
        """Die Engine mit allen Engine-Änderungen der Gruppe starten. Gibt Port und Grund zurück."""
        beschreibung = ", ".join(a.beschreibung() for a in engine)
        if self._arbeiter:
            self._arbeiter.beenden()
            self._arbeiter = None
        port = int(self.konfiguration_basis.get("port") or 8080)
        self._port_uebernommen = port
        daten = copy.deepcopy(self.konfiguration_basis)
        self._aenderungen_an(daten, engine)
        strata_io.schreibe_config(daten, sicherung=False)     # die echte Datei; am Ende wird zurückgesetzt
        self._config_geschrieben = True
        self._uebernommen_gewaehlt = True
        arbeiter = strata_io.Arbeiter(self.config_pfad, port)
        arbeiter.profil = self.profil
        self._arbeiter = arbeiter
        self._sage(language.t("sweep.log.engine_start", values={"port": port, "beschreibung": beschreibung}))
        bereit, grund = arbeiter.starten(melder=self._sage)
        if not bereit:
            arbeiter.beenden()
            self._arbeiter = None
            return None, grund
        return port, ""

    # ------------------------------------------------------------------ Helfer

    def _basis_neustart_grund(self, port: int) -> str:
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
            datei = Path(self.config_pfad).stat().st_mtime
        except OSError:
            return language.t("helper.config_not_readable", values={"pfad": self.config_pfad})
        if datei > start:
            return language.t("helper.config_late", values={"pid": pid})
        return ""

    def _start_basis(self) -> int | None:
        """Den Port bestimmen, gegen den gemessen wird.

        Änderungen, die keinen Engine-Neustart brauchen, werden immer gegen den laufenden Server
        gemessen: eine zweite Instanz wäre verschwendeter Speicher und eine andere Messgrundlage als
        die Kandidaten sie später vorfinden."""
        alle = list(self.gruppe) + [Aenderung(k.name, k.klasse, None, k.aktion) for k in self.variiere]
        if not any(a.klasse in ("engine", "server") for a in alle) and not self._eigene_neustarts():
            self.modus = "laufender Server"
            laufende = strata_io.lauf_info()
            port = int(laufende[0]["port"]) if laufende else int(self.konfiguration_basis.get("port") or 8080)
            if not strata_io.warte_auf_bereit(port, 30.0):
                self.status_code = self.GRUND_NO_SERVER
                self.status = language.t("sweep.log.no_server", values={"port": port})
                return None
            self.schluessel = self.schluessel or _schluessel_aus_config(self.konfiguration_basis)
            self._sage(language.t("sweep.log.server_measure", values={"port": port}))
            return port
        port = int(self.konfiguration_basis.get("port") or 8080)
        laufende = strata_io.lauf_info()
        if laufende:
            port = int(laufende[0]["port"])
        grund = self._basis_neustart_grund(port)
        if not grund:
            self._port_uebernommen = port
            self.schluessel = self.schluessel or _schluessel_aus_config(self.konfiguration_basis)
            self._sage(language.t("sweep.log.baseline_against_server", values={"port": port}))
            return port
        self._sage(language.t("sweep.log.baseline_mismatch", values={"grund": grund}))
        self._port_uebernommen = port
        self._uebernommen_gewaehlt = True          # auch ein fehlender Start wird zurückgeholt
        self.schluessel = self.schluessel or _schluessel_aus_config(self.konfiguration_basis)
        self._sage(language.t("sweep.log.stop_and_start", values={"port": port}))
        self._sage(language.t("sweep.log.stop_frees_vram"))
        arbeiter = strata_io.Arbeiter(self.config_pfad, port)
        arbeiter.profil = self.profil
        self._arbeiter = arbeiter
        bereit, grund = arbeiter.starten(melder=self._sage)
        if not bereit:
            self.status_code = self.GRUND_START
            self.status = language.t("sweep.log.engine_start_failed", values={"grund": grund[:400]})
            return None
        return port

    def _aenderungen_an(self, daten: dict[str, Any], aenderungen: list[Aenderung]) -> None:
        """Eine Gruppe in die Config- Abschrift schreiben: Flags in user_args, alles andere oben.

        Die Klasse „server“ steht in serve/runconfig.py und wird beim Start des Arbeiters gelesen;
        sie fehlt sonst in der Gruppe und die Ergebnismeldung behauptet eine Änderung, die nie kam."""
        for aenderung in aenderungen:
            aenderung = normalisiere_aenderung(daten, aenderung)
            if aenderung.klasse == "server":
                strata_io.setze_config(daten, aenderung.name, aenderung.wert)
            elif aenderung.aktion == "environment":
                strata_io.setze_env(daten, aenderung.name, aenderung.wert)
            elif aenderung.name in ("--draft", "drafting") and strata_io.setze_entwurf(daten, aenderung.wert):
                self._sage(language.t("sweep.log.draft_not_flag", values={"name": aenderung.name}))
            else:
                strata_io.setze(daten, aenderung.name, aenderung.wert)

    def _aufraeumen(self) -> None:
        """Dem Modell Port und Config zurückgeben: die Datei auf die Basis setzen und das Modell
        wieder hochfahren.

        Nicht die Betriebsart entscheidet mit, sondern was der Lauf tatsächlich getan hat: ein
        Automatiklauf läuft in der Betriebsart „laufender Server“, hat aber die Engine neu gestartet
        und die Config-Datei verändert. Ohne das hier bliebe das Modell mit den Kandidatenwerten
        stehen und gar nicht mehr laufen ( Lauf vom 20.12.2026, 19:17 Uhr)."""
        if self._arbeiter:
            self._arbeiter.beenden()
            self._arbeiter = None
        if not (self._config_geschrieben or self._uebernommen_gewaehlt):
            return
        if self._config_geschrieben:
            strata_io.schreibe_config(copy.deepcopy(self.konfiguration_basis), sicherung=False)
            self._sage(language.t("sweep.log.config_reset"))
        else:
            self._sage(language.t("sweep.log.config_untouched"))
        port = int(self._port_uebernommen or self.konfiguration_basis.get("port") or 8080)
        self._sage(language.t("sweep.log.model_restart"))
        arbeiter = strata_io.Arbeiter(self.config_pfad, port)
        arbeiter.profil = self.profil
        try:
            bereit, grund = arbeiter.starten(timeout=900.0, melder=self._sage)
        except strata_io.PortBelegtError as exc:
            self._sage(language.t("sweep.log.model_failed", values={"grund": exc}))
            return
        if not bereit:
            self._sage(language.t("sweep.log.model_failed", values={"grund": grund[:400]}))


    def nachmessen(self, varianten: list[Aenderung]) -> dict[str, Any]:
        """Einen Kandidaten nach dem laufenden Messblock anfügen: derselbe Lauf, dieselbe Basis.

        Eine frei gewählte Zusammenmessung entsteht aus Kandidaten eines abgeschlossenen Laufes — sie wird
        deshalb in dessen Tabelle gehängt und nicht als eigener Lauf abgelegt (Nutzer am 22.12.2026:
        „der muss aber unten zu den anderen vorher ausgeführten hinzugefügt werden")."""
        self.status = self.STATUS_LAEUFT
        beschreibung = ", ".join(a.beschreibung() for a in varianten)
        self.schritt = language.t("sweep.log.remeasure_step", values={"beschreibung": beschreibung})
        self._sage(language.t("sweep.log.remeasure", values={"beschreibung": beschreibung}))
        port = int(self.konfiguration_basis.get("port") or 8080)
        mess, neuer_port = self._kandidat_messen(varianten, port)
        ergebnis = {"knopf": beschreibung, "wert": beschreibung, "klasse": self._klassen(varianten),
                    "aenderungen": [a.beschreibung() for a in varianten],
                    "anderungen": [{"name": a.name, "wert": a.wert, "klasse": a.klasse, "aktion": a.aktion}
                                   for a in varianten],
                    "messung": mess, "nachtrag": True}
        if mess.get("fehler"):
            ergebnis["urteil"] = {"gewinn": None, "nimmt": False, "gruende": [mess.get("fehler", "")],
                                  "felder": {}}
        else:
            ergebnis["urteil"] = messung.vergleiche(self.basis, mess, schwelle=self.schwelle,
                                                    rauschen_prozent=self.rauschen_prozent)
            ergebnis["speicher"] = dict(strata_io.speicherstand())
            if self._arbeiter:
                ergebnis["speicher"].update(strata_io.speicher_aus_protokoll(self._arbeiter.protokoll))
        self.ergebnisse.append(ergebnis)
        self.kandidaten_gesamt = len(self.ergebnisse)
        self.status = self.STATUS_FERTIG
        self._aufraeumen()
        self._schreibe_stand()
        return ergebnis

    def _schreibe_stand(self) -> None:
        """Den laufenden Stand zweimal ablegen: einmal für die Steuerseite (überschrieben) und einmal
        unter seiner eigenen Kennung (für die Ergebnisseite, die alle Läufe nebeneinander zeigt)."""
        ARBEITS_ORDNER.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.stand(), indent=1, ensure_ascii=False)
        (ARBEITS_ORDNER / "letzter-lauf.json").write_text(text, encoding="utf-8")
        (ARBEITS_ORDNER / f"lauf-{self.lauf_id}.json").write_text(text, encoding="utf-8")


def zahl_wert(wert: Any) -> Any:
    """Zahlen aus dem Bildschirm als Zahlen: liegt bei strata_io, damit Config und Anfrage dasselbe tun."""
    return strata_io.zahl_wert(wert)


def anfrage_zusatz(varianten: list["Aenderung"], daten: dict[str, Any] | None = None) -> dict[str, Any]:
    """Die Prüfwerte, die in die Messanfrage gehören.

    Die Anfragen einer Messung nennen ihre Wort-Auswahl und den Reasoning-Grund selbst (sonst
    wechselte die Grundlage zwischen den Runden, und eine „sofort"-Option wäre nie dieselbe, die
    der Nutzer einstellt). Was die Klasse nach „pro Anfrage" dorthin stellt, ebenso wie die
    „sofort"-Optionen: die über POST /settings zu stellen wäre zweierlei — die Anfrage hätte es
    doch nicht, und der Server behielte den letzten Prüfwert als Vorgabe (20.12.2026)."""
    zusatz: dict[str, Any] = {}
    for aenderung in varianten:
        if aenderung.aktion in ("anfrage", "settings"):
            if daten is not None:
                aenderung = normalisiere_aenderung(daten, aenderung)
            zusatz[_anfrage_zusatz(aenderung.name)] = zahl_wert(aenderung.wert)
    return zusatz


def normalisiere_aenderung(daten: dict[str, Any], aenderung: Aenderung) -> Aenderung:
    """Bekannte Werte vor einem Config- oder Anfrage-Schreiben prüfen.

    Die Automatik kann zusätzlich Flags aus ihrer eigenen Tabelle liefern. Solche unbekannten
    Namen bleiben unverändert; bei Reasoning ist eine fehlende passende Option jedoch ein Fehler,
    weil dort ein fremder Dialekt nicht still geschrieben werden darf.
    """
    info = strata_io.engine_info(daten)
    opt = katalog.option_fuer(aenderung.name, aenderung.klasse, familie=info["familie"],
                              modellfamilie=info.get("modellfamilie", ""))
    if opt is None:
        if aenderung.name == "reasoning_effort":
            raise ValueError(language.t("helper.reasoning_option_missing", values={"name": aenderung.name}))
        return aenderung
    wert, fehler = strata_io.normalisiere_wert(opt, aenderung.wert)
    if fehler:
        raise ValueError(fehler)
    return Aenderung(name=aenderung.name, klasse=aenderung.klasse, wert=wert, aktion=aenderung.aktion)


def _anfrage_zusatz(name: str) -> str:
    """Der Schlüssel, den die Anfrage selbst bekommt: ohne das sampling.-Voran gestellt."""
    return name.split(".", 1)[1] if name.startswith("sampling.") else name


def _schluessel_aus_config(daten: dict[str, Any]) -> str | None:
    schluessel = daten.get("api_key") or (daten.get("auth") or {}).get("api_key") if isinstance(daten.get("auth"), dict) \
        else daten.get("api_key")
    return str(schluessel) if schluessel else None


# --------------------------------------------------------------------------- der Betrieb

LAEUFE: dict[str, Lauf] = {}



def lauf_wiederherstellen(lauf_id: str, *, lauf_klasse: type = Lauf) -> Lauf:
    """Ein gespeicherter Lauf als Object, um ihn fortzusetzen: Kennung, Basis und die bisherigen
    Kandidaten kommen aus der Ablage-Datei zurück."""
    gespeicherter = lauf_lesen(lauf_id)
    if not gespeicherter:
        raise ValueError(f"kein Lauf mit der Kennung {lauf_id}")
    lauf = lauf_klasse(config_pfad=str(gespeicherter.get("pfad") or ""), gruppe=[], variiere=[],
                       modus="Nachmessung",
                       runden=int((gespeicherter.get("basis") or {}).get("runden") or RUNDEN_VORGABE),
                       schwelle=float(gespeicherter.get("ausschlag") or 3.0))
    lauf.lauf_id = str(gespeicherter.get("lauf_id") or lauf_id)
    lauf.basis = gespeicherter.get("basis") or {}
    lauf.ergebnisse = list(gespeicherter.get("ergebnisse") or [])
    lauf.rauschen_prozent = float(gespeicherter.get("rauschen_prozent") or 0.0)
    lauf.ausschlag = float(gespeicherter.get("ausschlag") or lauf.schwelle)
    lauf.kandidaten_gesamt = len(lauf.ergebnisse)
    return lauf


def anhaengen(lauf_id: str, *, knopfe: list[Aenderung], lauf_klasse: type = Lauf) -> Lauf:
    """Kandidaten gemeinsam in den bereits gespeicherten Lauf messen (Wunsch des Nutzers).

    Der gespeicherte Lauf bleibt erhalten: Kennung, Basis und die bisherigen Kandidaten werden
    übernommen, die Nachmessung kommt als weiterer Kandidat daneben."""
    lauf = lauf_wiederherstellen(lauf_id, lauf_klasse=lauf_klasse)
    LAEUFE[lauf.config_pfad] = lauf
    lauf.nachmessen(list(knopfe))
    return lauf


def starte(**kwargs: Any) -> Lauf:
    lauf = Lauf(**kwargs)
    LAEUFE[lauf.config_pfad] = lauf
    faden = threading.Thread(target=lauf.durchlauf, daemon=True)
    faden.start()
    return lauf


def _lauf_pfad(lauf_id: str) -> Path:
    """Der Ablagepfad eines Laufes; die Kennung ist auf Ziffern, Buchstaben, Punkt und Bindestrich
    beschränkt, damit ein Bildschirmwert niemals einen Pfad ergibt."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", str(lauf_id)):
        raise ValueError(language.t("helper.run_id", values={"kennung": repr(lauf_id)}))
    return ARBEITS_ORDNER / f"lauf-{lauf_id}.json"


def laeufe_lesen() -> list[dict[str, Any]]:
    """Alle gespeicherten Messläufe, der neueste zuerst — die Ergebnisseite zeigt sie untereinander."""
    found = []
    for pfad in sorted(ARBEITS_ORDNER.glob("lauf-*.json"), reverse=True):
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        daten.setdefault("lauf_id", pfad.stem[len("lauf-"):])
        found.append(_lauf_kurz(daten))
    return found


def _lauf_kurz(daten: dict[str, Any]) -> dict[str, Any]:
    """Das Nötigste aus einem Lauf für die Liste: Kopfzeile, kein Messblock."""
    gewinne = [e.get("urteil", {}).get("gewinn") for e in daten.get("ergebnisse", [])
               if e.get("urteil", {}).get("gewinn") is not None]
    status = str(daten.get("status", ""))
    # Der Grund eines Port-Streffers kommt aus `status_code`; der Satz daneben ist Anzeige. Läufe vor
    # diesem Stand kannten nur den Satz und seine deutsche Vorgabe.
    grund = status if (daten.get("status_code") == Lauf.GRUND_PORT
                       or status.startswith("Port belegt")) else ""
    return {"lauf_id": daten.get("lauf_id"), "name": daten.get("name", ""),
            "zeitpunkt": daten.get("zeitpunkt", ""), "status": status,
            "status_code": daten.get("status_code", ""),
            "modus": daten.get("modus", ""), "kandidaten": daten.get("kandidaten"),
            "gruppe": daten.get("gruppe", []), "ergebnisse": len(daten.get("ergebnisse", [])),
            "grund": grund,
            "gewinn": max([g for g in gewinne if isinstance(g, (int, float))], default=None),
            "bewertung": (daten.get("bewertung") or {}).get("kurz", "")}


def pfad_nachtragen(stand: dict[str, Any]) -> dict[str, Any]:
    """Der Name eines gespeicherten Laufes ist der Stamm seiner Config-Datei. Läuft ein alter Stand
    ohne das Pfad-Feld ein, wird die Datei darüber nachgetragen; ohne sie kann die Ergebnisseite
    gewonnene Werte nicht übernehmen."""
    if stand.get("pfad") or not stand.get("name"):
        return stand
    gefunden = strata_io.config_fuer_name(str(stand["name"]))
    if gefunden:
        stand["pfad"] = gefunden
    return stand


def lauf_lesen(lauf_id: str) -> dict[str, Any]:
    """Den ganzen Inhalt eines gespeicherten Laufes."""
    pfad = _lauf_pfad(lauf_id)
    if not pfad.is_file():
        return {}
    try:
        return pfad_nachtragen(json.loads(pfad.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def lauf_loeschen(lauf_id: str) -> bool:
    """Einen gespeicherten Lauf von der Ergebnisseite nehmen."""
    pfad = _lauf_pfad(lauf_id)
    if not pfad.is_file():
        return False
    pfad.unlink()
    return True


def letzter_stand() -> dict[str, Any]:
    pfad = ARBEITS_ORDNER / "letzter-lauf.json"
    if pfad.is_file():
        try:
            return pfad_nachtragen(json.loads(pfad.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return {}
    return {}
