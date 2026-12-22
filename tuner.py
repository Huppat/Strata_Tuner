#!/usr/bin/env python3
"""Der Tuner: eine HTML-Seite im Browser und ein kleiner Helfer dahinter.

    python3 tuner.py [--port 8790]

Der Helfer sitzt auf 127.0.0.1, redet mit dem laufenden Strata-Server (Live-Option, Messung),
liest und schreibt die Laufzeit-Konfiguration und startet die Engine neu, wenn eine Option das
verlangt. Er braucht keine Fremdpakete, nur die Standardbibliothek.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import katalog
import messung
import language
import strata_io
import auto_tune
import optionen_extract
import sweep
from anwendung import Umgebung, pruefe

WURZEL = Path(__file__).resolve().parent
UI = WURZEL / "ui"

ZUSATZ_ORDNER: list[str] = []

# Der Messplan gehört zur Config und bleibt über ein Neuladen der Seite erhalten: ohne das sind
# eingetragene Testwerte und Wertebereiche nach einem Neuladen weg (die erste Rückmeldung dazu kam
# am 20. Dezember 2026: „sind die Daten einfach weg, das ist, als wenn die Seite neu geladen wäre").
MERKE_ORDNER = WURZEL / "daten" / "merke"


def _merk_pfad(pfad: str) -> Path:
    schluessel = hashlib.sha1(str(pfad).encode("utf-8")).hexdigest()[:16]
    return MERKE_ORDNER / f"plan-{schluessel}.json"


def plan_lesen(pfad: str) -> dict:
    datei = _merk_pfad(pfad)
    if not datei.is_file():
        return {"ok": True, "pfad": pfad, "plan": {}}
    try:
        return {"ok": True, "pfad": pfad, "plan": json.loads(datei.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"ok": True, "pfad": pfad, "plan": {}, "fehler": language.t("helper.plan_unreadable")}


def plan_schreiben(pfad: str, plan: dict) -> dict:
    if not pfad:
        return {"fehler": language.t("helper.no_config")}
    MERKE_ORDNER.mkdir(parents=True, exist_ok=True)
    sauber = {"messplan": plan.get("messplan") or {}, "bereiche": plan.get("bereiche") or {},
             "korb": plan.get("korb") or {}}
    datei = _merk_pfad(pfad)
    datei.write_text(json.dumps(sauber, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "pfad": pfad, "datei": str(datei)}


# --------------------------------------------------------------------------- Strata-Update

#: Der Stand der Update-Auskunft; läuft beim Helfer-Start im Hintergrund.
UPDATE: dict[str, Any] = {"bericht": None, "laufend": False, "pruefung_laeuft": False,
                          "protokoll": "", "meldung": "", "status": None, "geprüft_am": 0.0}


def update_einordnen(bericht: dict) -> dict:
    """Die Update-Auskunft um die Startdateien erweitern, denen eine Vorlage fehlt.

    Strata nennt in `shape_engines` jede Modellform mit ihrer Startdatei. Bringt ein Update eine
    neue Startdatei, fehlt dem Tuner die zugehörige Vorlage — die Meldung in der Oberfläche sagt
    das, statt stillschweigend die Qwen-Regeln für ein anderes Modell zu benutzen.
    """
    bericht = dict(bericht)
    bericht["fehlende_vorlagen"] = katalog.vorlagen_fehlen(bericht.get("komponenten", []))
    if (bericht.get("engine") or {}).get("installiert"):
        # Die Engine gilt je Plattform und Backend: „aktuell" ohne die Karte wäre zu wenig,
        # weil der Feed für cuda13 eine neuere Fassung haben kann, die es nur für Metal gibt.
        bericht["engine_zeile"] = strata_io.engine_zeile(bericht["engine"])
    return bericht


def update_pruefen() -> dict:
    """Die Update-Auskunft holen und ablegen; ändert an Strata selbst nichts."""
    UPDATE["pruefung_laeuft"] = True
    try:
        UPDATE["bericht"] = update_einordnen(strata_io.update_pruefung())
        UPDATE["geprüft_am"] = time.time()
    finally:
        UPDATE["pruefung_laeuft"] = False
    return UPDATE["bericht"]


def update_starten(*, modell_stopp: bool, port: int | None = None) -> dict:
    """`strata update` anstoßen; die Ausgabe läuft mit und ist unter /api/update zu lesen.

    `modell_stopp` ist der Haken auf der Seite. Strata hält ein Modell nur an, wenn es der eigenen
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
    threading.Thread(target=_update_ausfuehren, kwargs={"modell_stopp": modell_stopp, "port": port},
                     daemon=True).start()
    return {"ok": True, "laufend": True}


def _update_ausfuehren(*, modell_stopp: bool, port: int | None) -> None:
    zeilen: list[str] = []

    def melden(text: str) -> None:
        zeilen.append(str(text))
        UPDATE["protokoll"] = "\n".join(zeilen)

    pfad = ""
    angehalten = False
    try:
        if modell_stopp and port:
            pfad = strata_io.config_auf_port(port)
            melden(language.t("helper.update_stop_server", values={"port": port}))
            angehalten, grund = strata_io.port_freimachen(
                port, melder=melden, profil=_profil_fuer(pfad) if pfad else None)
            melden(language.t("helper.update_model_stopped") if angehalten else
                   language.t("helper.update_model_not_stopped", values={"grund": grund}))
        melden(language.t("helper.update_running"))
        ergebnis = subprocess.run(strata_io.update_befehl(modell_stopp=not angehalten),
                                  capture_output=True, text=True, timeout=3600)
        stand = strata_io.update_erfolg(ergebnis.stdout)
        UPDATE["status"] = ergebnis.returncode
        UPDATE["meldung"] = stand["meldung"]
        if stand["ok"]:
            melden(language.t("helper.update_through"))
        else:
            melden(language.t("helper.update_answer",
                              values={"meldung": stand["meldung"] or language.t("helper.update_no_reason")}))
            if stand["code"] == 7:
                melden(language.t("helper.update_reason_7"))
        if ergebnis.stderr:
            melden((ergebnis.stderr or "").strip()[-2000:])
        if angehalten and pfad:
            # Ob das Update gelungen ist oder nicht: das Modell war weg und muss wieder dienen.
            melden(language.t("helper.update_starts_again", values={"name": Path(pfad).name}))
            neu = strata_io.neu_starten(_profil_fuer(pfad), config=pfad, port=port, zwingen=True,
                                        melder=melden)
            melden(language.t("helper.model_serves_again") if neu.get("ok") else
                   language.t("helper.restart_failed", values={"neu": neu}))
    except (OSError, subprocess.SubprocessError) as exc:
        UPDATE["status"] = -1
        UPDATE["meldung"] = language.t("helper.update_aborted", values={"exc": exc})
        melden(UPDATE["meldung"])
    UPDATE["laufend"] = False
    update_pruefen()                    # danach neu prüfen: neue Fassungen, neue Startdateien


# --------------------------------------------------------------------------- die Antworten

def update_stand() -> dict:
    """Was der Bildschirm über den Update-Stand braucht: Prüfung, Lauf, Protokoll."""
    return {"bericht": UPDATE["bericht"], "pruefung_laeuft": UPDATE["pruefung_laeuft"],
            "laufend": UPDATE["laufend"], "protokoll": UPDATE["protokoll"],
            "meldung": UPDATE["meldung"], "status": UPDATE["status"],
            "geprüft_am": UPDATE["geprüft_am"]}


def letzter_sweep() -> dict:
    """Der Stand des laufenden Messlaufs, sonst der zuletzt gespeicherte."""
    if sweep.LAEUFE:
        return list(sweep.LAEUFE.values())[-1].stand()
    stand = sweep.letzter_stand()
    if stand.get("status") == "läuft":            # eine abgebrochene Sitzung hinterlässt diesen Stand
        stand["status"] = "beendet (Stand aus der Datei, der Helfer war neu gestartet)"
    return stand


def anfang() -> dict:
    try:
        laufende = strata_io.lauf_info()
    except Exception:                                        # noqa: BLE001 - die Seite soll auch ohne Terminal laden
        laufende = []
    return {"gruppen": katalog.gruppen_text(),
            "runden_vorgabe": sweep.RUNDEN_VORGABE,
            "rauschen_warnung": messung.RAUSCHEN_WARNUNG,
            "antwortklassen": {k: {"titel": t, "text": x} for k, (t, x) in katalog.ANTWORT.items()},
            "klassen": {klasse: language.t(f"ui.class.{klasse}.long")
                        for klasse in katalog.KLASSENWERTE},
            "configs": strata_io.konfigurationen(ZUSATZ_ORDNER),
            "laufende": laufende,
            "terminal": " ".join(strata_io.strata_befehl()),
            "sweep": letzter_sweep(),
            }


def optionen_fuer(pfad: str) -> dict:
    daten = strata_io.lies_config(pfad)
    info = strata_io.engine_info(daten)
    umgebung = Umgebung(familie=info["familie"], modellfamilie=info.get("modellfamilie", ""),
                        backend=info["backend"], karten=_karten(daten),
                        engine_pfad=info["pfad"], engine_version=info["version"],
                        vision_programm=info["vision_programm"],
                        flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                        args=info["args"], env=info["env"], konfig=daten)
    zeilen = []
    for opt in katalog.ALLE_OPTS:
        # Auch pro Anfrage einstellbare Werte werden mit ihrer eigenen Familie und Werteliste
        # angezeigt; nur das direkte Schreiben in die Config bleibt für diese Klasse gesperrt.
        urteil = pruefe(opt, umgebung)
        aktuell = _aktueller_wert(opt, daten, info)
        zeilen.append({"opt": opt.to_dict(), "urteil": urteil.to_dict(), "aktuell": aktuell})
    return {"config": {k: v for k, v in daten.items() if not k.startswith("_")},
            "pfad": pfad, "engine": {k: v for k, v in info.items() if k not in ("args", "env")},
            "karten": umgebung.karten, "optionen": zeilen,
            "laufende": strata_io.lauf_info()}


def _karten(daten: dict) -> int:
    gpus = str(daten.get("gpus") or daten.get("gpu") or "")
    teile = [t for t in gpus.replace(";", ",").split(",") if t.strip()]
    if len(teile) > 1:
        return len(teile)
    args = strata_io.argumente(daten)
    rollen = str(args.get("--gpu-roles") or args.get("--gpus") or "")
    n = len([t for t in rollen.replace(";", ",").split(",") if t.strip()])
    return max(1, n)


_Chat_Vorgaben: dict[str, dict] = {}


def _chat_vorgaben(daten: dict) -> dict:
    """Die Chat-Vorgaben zu dieser Config, einmal gelesen."""
    pfad = str(daten.get("_pfad") or "")
    if pfad not in _Chat_Vorgaben:
        _Chat_Vorgaben[pfad] = strata_io.lies_chat_vorgaben(pfad)
    return _Chat_Vorgaben[pfad]


def _aktueller_wert(opt, daten: dict, info: dict):
    """Der Wert, der in der Spalte „Aktuelle Einstellung" steht. Ein Schalter, den die Config nicht
    nennt, liefert None: was ohne Angabe gilt, steht in der Spalte „Vorgabe". Die Werte sind nur für
    den Bildschirm, zurückgeschrieben wird über sie nichts."""
    name = opt.name
    if name.startswith("--"):
        if opt.typ == "bool":
            # Eine Boolean-Flag steht in der Config als leerer String: vorhanden heißt an.
            return "an" if name in info["args"] else None
        wert = info["args"].get(name)
        if wert is None and name == "--draft":
            # Control baut --draft aus dem Config-Schlüssel drafting; in der Datei steht kein Flag.
            wert = daten.get("drafting")
        return wert
    if not name.startswith("--") and name.isupper():
        return info["env"].get(name)
    if name.startswith("sampling."):
        block = daten.get("sampling")
        wert = block.get(name.split(".", 1)[1]) if isinstance(block, dict) else None
    else:
        wert = daten.get(name)
    if wert is None:
        # Was der laufende Server einstellt, steht nicht in der Config, sondern in den Chat-Vorgaben
        # daneben (POST /settings schreibt sie). Ohne diesen Blick wäre die Spalte für eine
        # „sofort"-Option immer leer (20.12.2026: reasoning_effort stand auf low, gezeigt wurde nichts).
        wert = _chat_vorgaben(daten).get(name)
    if opt.typ == "bool":
        if isinstance(wert, bool):
            return "an" if wert else "aus"
        if isinstance(wert, str) and wert.strip().lower() in ("an", "ein", "ja", "true", "on", "1"):
            return "an"
        if isinstance(wert, str) and wert.strip().lower() in ("aus", "nein", "false", "off", "0"):
            return "aus"
    return wert


# --------------------------------------------------------------------------- sofort einstellen

#: Die Felder, die `POST /settings` annimmt. Alles andere weist der Server ab
#: (serve/server_parts/http_api.py::SHARED_KEYS der installierten Control-Fassung 0.1.87).
SETTINGS_FELDER: tuple[str, ...] = (
    "reasoning_effort", "reasoning_budget_tokens", "temperature", "top_p", "top_k",
    "seed", "max_tokens", "experimental_speed_projection",
)


def settings_werte(pfad: str, daten: dict) -> tuple[dict, list[dict]]:
    """Die Live-Werte so, wie `POST /settings` sie haben will — vorher gegen den Katalog geprüft.

    Der Bildschirm schreibt `sampling.temperature`, der Server will `temperature`. Was `POST
    /settings` gar nicht annimmt (`min_p`, Penalties) und was die Modellfamilie nicht darf
    (ein Reasoning-Wert einer anderen Familie), bleibt mit Grund in `funde` stehen.
    """
    familie = modellfamilie = ""
    if pfad:
        try:
            info = strata_io.engine_info(strata_io.lies_config(pfad))
            familie, modellfamilie = info["familie"], info.get("modellfamilie", "")
        except Exception:                                       # noqa: BLE001 - ohne Pfad nur Typ-Prüfung
            pass
    funde: list[dict] = []
    werte: dict[str, Any] = {}
    for name, wert in daten.items():
        feld = name.split(".", 1)[1] if name.startswith("sampling.") else name
        if feld not in SETTINGS_FELDER:
            funde.append({"name": name,
                          "grund": language.t("helper.live_field", values={"feld": feld})})
            continue
        opt = (katalog.option_fuer(name, "live", familie=familie, modellfamilie=modellfamilie)
               or katalog.option_fuer(feld, "live", familie=familie, modellfamilie=modellfamilie))
        if opt is None:
            funde.append({"name": name, "grund": language.t("apply.option_unknown")})
            continue
        wert, fehler = strata_io.normalisiere_wert(opt, wert)
        if fehler:
            funde.append({"name": name, "grund": fehler})
            continue
        werte[feld] = wert
    return werte, funde


# --------------------------------------------------------------------------- anwenden

def anwenden(pfad: str, änderungen: list[dict], *, neu_starten: bool) -> dict:
    daten = strata_io.lies_config(pfad)
    info = strata_io.engine_info(daten)
    umgebung = Umgebung(familie=info["familie"], modellfamilie=info.get("modellfamilie", ""),
                        backend=info["backend"], karten=_karten(daten),
                        engine_pfad=info["pfad"], engine_version=info["version"],
                        vision_programm=info["vision_programm"],
                        flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                        args=info["args"], env=info["env"], konfig=daten)
    protokol: list[dict] = []
    for aenderung in änderungen:
        name = aenderung["name"]
        klasse = aenderung.get("klasse", "engine")
        opt = katalog.option_fuer(name, klasse, familie=umgebung.familie,
                                  modellfamilie=umgebung.modellfamilie)
        wert = aenderung.get("wert")
        if opt is None:
            protokol.append({"name": name, "erg": language.t("apply.rejected",
                                         values={"grund": language.t("apply.option_unknown")})})
            continue
        if not opt.uebernehmbar:
            protokol.append({"name": name,
                             "erg": language.t("apply.not_in_config", values={"name": name})})
            continue
        urteil = pruefe(opt, umgebung)
        if not urteil.anwendbar:
            protokol.append({"name": name, "erg": language.t("apply.rejected", values={"grund": urteil.text()})})
            continue
        wert, fehler = strata_io.normalisiere_wert(opt, wert)
        if fehler:
            protokol.append({"name": name, "erg": fehler})
            continue
        if opt.klasse == "engine" and name in ("--draft", "drafting") and strata_io.setze_entwurf(daten, wert):
            protokol.append({"name": name, "wert": wert,
                             "erg": language.t("helper.set_drafting"),
                             "warnung": urteil.warnungs_text()})
            continue
        if opt.klasse == "engine" and name.startswith("--"):
            strata_io.setze(daten, name, wert)
        elif opt.klasse == "engine":
            env = dict(info["env"])
            if wert in (None, "", False, "off"):
                env.pop(name, None)
            else:
                env[name] = str(wert)
            daten["env"] = env
        else:
            _setze_schluessel(daten, name, wert)
        protokol.append({"name": name, "wert": wert, "erg": language.t("apply.set"),
                             "warnung": urteil.warnungs_text()})
    geschriebene = strata_io.schreibe_config(daten)
    ergebnis = {"pfad": geschriebene, "protokoll": protokol}
    if neu_starten:
        profil = _profil_fuer(pfad)
        port = int(daten.get("port") or 8080)
        try:
            ergebnis["neustart"] = strata_io.neu_starten(profil, config=pfad, port=port, zwingen=True,
                                                         melder=lambda mitteilung: protokol.append(
                                                             {"name": "neustart", "erg": mitteilung}))
        except Exception as exc:                                   # noqa: BLE001 - der Grund gehört auf den Bildschirm
            # Die Config ist geschrieben: ohne das hier wäre der Fehler ein HTTP-Fehler und der
            # Bildschirm zeigte nichts, obwohl die Datei geändert ist (21.12.2026, 00:36 Uhr).
            ergebnis["neustart"] = {"ok": False, "fehler": f"{type(exc).__name__}: {exc}", "ausgabe": ""}
    return ergebnis


def _schalter(wert):
    """an/aus in echte Schalterwerte, wie Strata sie in der Konfiguration erwartet.
    Der Bildschirm trägt Schalter als Wort ein; Zahlen und Text bleiben, wie sie sind."""
    if isinstance(wert, str):
        w = wert.strip().lower()
        if w in ("an", "ein", "ja", "true", "on", "1"):
            return True
        if w in ("aus", "nein", "false", "off", "0"):
            return False
    return wert


def _pruefe_bereich(opt, wert) -> str | None:
    """Kompatibler Prüfaufruf; die Normalisierung steht zentral in strata_io."""
    _, fehler = strata_io.normalisiere_wert(opt, wert)
    return fehler or None


def _setze_schluessel(daten: dict, name: str, wert) -> None:
    if name.startswith("sampling."):
        block = daten.get("sampling") if isinstance(daten.get("sampling"), dict) else {}
        if wert in (None, "", False):
            block.pop(name.split(".", 1)[1], None)
        else:
            block[name.split(".", 1)[1]] = wert
        daten["sampling"] = block
        return
    if wert in (None, "", False):
        daten.pop(name, None)
    else:
        daten[name] = wert


def _profil_fuer(pfad: str) -> str | None:
    """Zum Config-Pfad die Preset- oder Profilverbindung, damit der Neustart dasselbe Modell trifft."""
    p = Path(pfad)
    if p.parent == strata_io.LAUF_ORDNER:
        return p.stem
    for l in strata_io.lauf_info():
        if str(l.get("config") or "") == str(p):
            return l.get("profile") or l.get("name")
    # Eine Installations-Config hat kein eigenes Startprofil: über die zugehörige Konfiguration gehen.
    for k in strata_io.konfigurationen():
        if k["slug"] == p.stem and "Lauf-Config" in k["dateien"]:
            return k["slug"]
    return None


# --------------------------------------------------------------------------- der Server

class Behandlung(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, form: str, *args) -> None:                  # kein Protokoll-Rauschen im Terminal
        return

    # ------------------------------------------------------------------ einfach
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        pfad, frage = parsed.path, parse_qs(parsed.query)
        if pfad in ("/", "/index.html"):
            self._datei(UI / "index.html", "text/html; charset=utf-8")
        elif pfad in ("/ergebnis", "/ergebnis.html"):
            self._datei(UI / "ergebnis.html", "text/html; charset=utf-8")
        elif pfad in ("/app.js", "/ergebnis.js", "/style.css", "/app.css"):
            self._datei(UI / pfad.lstrip("/"), "text/javascript; charset=utf-8" if pfad.endswith(".js")
                        else "text/css; charset=utf-8")
        elif pfad == "/api/anfang":
            self._json(anfang())
        elif pfad == "/api/config":
            selbst = frage.get("pfad", [""])[0]
            try:
                self._json(optionen_fuer(selbst))
            except FileNotFoundError:
                self._json({"fehler": language.t("helper.no_file", values={"datei": selbst})}, 404)
            except Exception as exc:                                   # noqa: BLE001
                self._json({"fehler": f"{selbst}: {type(exc).__name__}: {exc}"}, 400)
        elif pfad == "/api/lauf":
            self._json({"laufende": strata_io.lauf_info()})
        elif pfad == "/api/laeufe":
            self._json(sweep.laeufe_lesen())
        elif pfad.startswith("/api/lauf/"):
            try:
                inhalt = sweep.lauf_lesen(pfad[len("/api/lauf/"):])
            except ValueError as exc:
                self._json({"fehler": str(exc)}, 400)
                return
            self._json(inhalt or {"fehler": language.t("helper.no_saved_run")}, 200 if inhalt else 404)
        elif pfad == "/api/plan":
            selbst = frage.get("pfad", [""])[0]
            self._json(plan_lesen(selbst) if selbst else {"fehler": language.t("helper.no_config")},
                       200 if selbst else 400)
        elif pfad == "/api/sweep":
            self._json(letzter_sweep())
        elif pfad == "/api/wortschatz":
            # Die Seite holt sich ihre Texte; fehlende Schlüssel bleiben sichtbar.
            self._json({"sprache": language.LANGUAGE,
                        "woerter": language.lexicon(),
                        "fehlend": language.missing_keys(language.LANGUAGE)})
        elif pfad == "/api/update":
            self._json(update_stand())
        elif pfad == "/api/optionen":
            selbst = frage.get("pfad", [""])[0]
            self._json(self._optionen_vorlegen(selbst) if selbst else {"fehler": language.t("helper.no_config")},
                       200 if selbst else 400)
        else:
            self._json({"fehler": language.t("helper.address_unknown")}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        pfad = parsed.path
        koerper = self._koerper()
        try:
            if pfad == "/api/anwenden":
                self._json(anwenden(koerper["pfad"], koerper.get("aenderungen", []),
                                    neu_starten=bool(koerper.get("neu_starten"))))
            elif pfad == "/api/leben":
                self._json(self._leben(koerper))
            elif pfad == "/api/messen":
                self._json(messung.messblock(int(koerper["port"]), konfiguration="Schnellmessung",
                                             runden=int(koerper.get("runden", 2)),
                                             schluessel=koerper.get("schluessel")))
            elif pfad == "/api/sweep":
                self._json(self._sweep_start(koerper))
            elif pfad == "/api/nachmessung":
                self._json(self._nachmessung(koerper))
            elif pfad == "/api/update":
                aktion = koerper.get("aktion")
                if aktion == "pruefen":
                    threading.Thread(target=update_pruefen, daemon=True).start()
                    self._json({"ok": True, "pruefung_laeuft": True})
                elif aktion == "update":
                    port = koerper.get("port")
                    self._json(update_starten(modell_stopp=bool(koerper.get("modell_stopp")),
                                              port=int(port) if port else None))
                else:
                    self._json({"fehler": language.t("helper.update_action", values={"aktion": aktion})}, 400)
            elif pfad == "/api/auto":
                self._json(self._auto_start(koerper))
            elif pfad == "/api/lauf/loeschen":
                try:
                    self._json({"geloescht": sweep.lauf_loeschen(str(koerper.get("id", "")))})
                except ValueError as exc:
                    self._json({"fehler": str(exc)}, 400)
            elif pfad == "/api/sweep/abbruch":
                for lauf in sweep.LAEUFE.values():
                    lauf.abbrechen()
                self._json({"ok": True})
            elif pfad == "/api/engine":
                self._json(self._engine(koerper))
            elif pfad == "/api/auswaehlen":
                self._json(self._auswaehlen(koerper))
            elif pfad == "/api/plan":
                self._json(plan_schreiben(koerper.get("pfad", ""), koerper.get("plan") or {}))
            elif pfad == "/api/ordner":
                ZUSATZ_ORDNER.extend([p for p in koerper.get("pfade", []) if p])
                self._json({"configs": strata_io.konfigurationen(ZUSATZ_ORDNER)})
            else:
                self._json({"fehler": language.t("helper.address_unknown")}, 404)
        except Exception as exc:                                       # noqa: BLE001 - der Grund gehört in den Bildschirm
            self._json({"fehler": f"{type(exc).__name__}: {exc}"}, 400)

    # ------------------------------------------------------------------ Bausteine
    def _leben(self, k: dict) -> dict:
        port = int(k["port"])
        aktion = k.get("aktion")
        if aktion == "settings":
            pfad = k.get("pfad") or strata_io.config_auf_port(port)
            werte, funde = settings_werte(pfad, k.get("daten", {}))
            if funde:
                return {"fehler": language.t("helper.live_fits_not"), "fund": funde}
            if not werte:
                return {"code": 200, "antwort": {"ok": True}, "uebersprungen": True}
            code, antwort = strata_io.frage(port, "/settings", methode="POST",
                                            daten={"defaults": werte}, schluessel=k.get("schluessel"))
            return {"code": code, "antwort": antwort}
        if aktion == "vram":
            code, antwort = strata_io.frage(port, "/v1/vram", methode="POST",
                                            daten={"reserve_mib": k.get("reserve_mib")}, schluessel=k.get("schluessel"))
            return {"code": code, "antwort": antwort}
        if aktion == "status":
            code, antwort = strata_io.frage(port, "/status", schluessel=k.get("schluessel"))
            return {"code": code, "antwort": antwort}
        if aktion == "config":
            code, antwort = strata_io.frage(port, "/config", schluessel=k.get("schluessel"))
            return {"code": code, "antwort": antwort}
        return {"fehler": language.t("helper.live_action", values={"aktion": aktion})}

    def _nachmessung(self, k: dict) -> dict:
        """Die gewählten Kandidaten gemeinsam messen — in dem Lauf, aus dem sie hervorgehen.

        Ein eigener Lauf wäre eine zweite Antwort auf dieselbe Frage; der Nutzer will den gemeinsamen
        Messblock als weiteren Kandidaten des früheren Laufes (22.12.2026)."""
        lauf_id = str(k.get("id") or "")
        try:
            lauf = sweep.lauf_wiederherstellen(lauf_id)
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return {"fehler": language.t("helper.run_not_found", values={"id": lauf_id,
                                                            "fehler": str(exc)})}
        if lauf_id in [l.lauf_id for l in sweep.LAEUFE.values()] and lauf.status == "läuft":
            return {"fehler": language.t("helper.run_still_running", values={"id": lauf_id})}
        knoten: list[sweep.Aenderung] = []
        gesetzes: dict[str, Any] = {}
        for anderung in k.get("aenderungen", []):
            name = str(anderung.get("name") or "")
            wert = anderung.get("wert")
            if name in gesetzes and str(gesetzes[name]) != str(wert):
                return {"fehler": language.t("helper.combination_conflict",
                                             values={"name": name, "ersten": gesetzes[name],
                                                     "zweiten": wert})}
            gesetzes[name] = wert
            knoten.append(sweep.Aenderung(name=name, klasse=str(anderung.get("klasse") or "engine"),
                                          wert=wert, aktion=str(anderung.get("aktion") or "")))
        if not knoten:
            return {"fehler": language.t("helper.no_change")}
        sweep.LAEUFE[lauf.config_pfad] = lauf
        threading.Thread(target=lauf.nachmessen, args=(knoten,), daemon=True).start()
        return {"ok": True, "lauf_id": lauf.lauf_id, "name": lauf.name,
                "gruppe": [a.beschreibung() for a in knoten]}

    def _sweep_start(self, k: dict) -> dict:
        """Die Gruppe fester Änderungen und die Wertebereiche, die darin durchlaufen werden.

        Ein Eintrag mit mehreren Werten ist ein Bereich: er variiert genau diese eine Option, die
        übrigen Änderungen der Gruppe bleiben in jedem Kandidaten gesetzt. Vor dem Start werden
        Familie, Typ und jeder einzelne Wert gegen denselben Katalog geprüft wie beim Anwenden.
        """
        try:
            daten = strata_io.lies_config(k["pfad"])
        except (KeyError, OSError, ValueError) as exc:
            return {"fehler": language.t("helper.config_readable", values={"fehler": str(exc)})}
        info = strata_io.engine_info(daten)
        umgebung = Umgebung(familie=info["familie"], modellfamilie=info.get("modellfamilie", ""),
                            backend=info["backend"], karten=_karten(daten),
                            engine_pfad=info["pfad"], engine_version=info["version"],
                            vision_programm=info["vision_programm"],
                            flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                            args=info["args"], env=info["env"], konfig=daten)
        gruppe: list[sweep.Aenderung] = []
        variiere: list[sweep.Knopf] = []
        gesetze_namen: dict[tuple[str, str], Any] = {}
        for knopf in k.get("knopfe", []):
            name = knopf.get("name", "")
            klasse = knopf.get("klasse", "engine")
            opt = katalog.option_fuer(name, klasse, familie=umgebung.familie,
                                      modellfamilie=umgebung.modellfamilie)
            if opt is None:
                return {"fehler": language.t("helper.family_unknown", values={"name": name})}
            urteil = pruefe(opt, umgebung)
            if not urteil.anwendbar:
                return {"fehler": f"{name}: {urteil.text()}"}
            if "werte" in knopf and knopf.get("werte") is not None:
                werte = sweep.werte_aus_text(knopf.get("werte"), opt.typ)
            else:
                try:
                    von, fehler = strata_io.normalisiere_wert(opt, knopf["von"])
                    if fehler:
                        return {"fehler": f"{name}: {fehler}"}
                    bis, fehler = strata_io.normalisiere_wert(opt, knopf["bis"])
                    if fehler:
                        return {"fehler": f"{name}: {fehler}"}
                    werte = sweep.werte_bereich(float(von), float(bis), int(knopf.get("schritte", 4)),
                                                ganzzahlig=opt.typ == "int")
                except (KeyError, TypeError, ValueError) as exc:
                    return {"fehler": language.t("helper.range_invalid", values={"name": name, "fehler": exc})}
            normalisierte = []
            for wert in werte:
                wert, fehler = strata_io.normalisiere_wert(opt, wert)
                if fehler:
                    return {"fehler": f"{name}: {fehler}"}
                normalisierte.append(wert)
            if not normalisierte:
                return {"fehler": language.t("helper.no_values", values={"name": name})}
            if len(normalisierte) == 1:
                # Zwei Kandidaten zusammen gemessen, aber zwei setzen dieselbe Stelle auf einen
                # anderen Wert: der Lauf darf nicht entscheiden, welcher Wert gewinnt.
                vorher = gesetze_namen.get((name, klasse))
                if vorher is not None and str(vorher) != str(normalisierte[0]):
                    return {"fehler": language.t("helper.combination_conflict",
                                                 values={"name": name, "ersten": vorher,
                                                         "zweiten": normalisierte[0]})}
                gesetze_namen[(name, klasse)] = normalisierte[0]
                gruppe.append(sweep.Aenderung(name=name, klasse=klasse, wert=normalisierte[0],
                                              aktion=knopf.get("aktion", "")))
            else:
                variiere.append(sweep.Knopf(name=name, klasse=klasse, werte=normalisierte,
                                            aktion=knopf.get("aktion", "")))
        if not gruppe and not variiere:
            return {"fehler": language.t("helper.no_change")}
        anzahl = sweep.kandidat_zahl(variiere)
        if anzahl > sweep.KANDIDATENGRENZE:
            return {"fehler": language.t("helper.candidates_to_many",
                                        werte={"anzahl": anzahl, "grenze": sweep.KANDIDATENGRENZE})}
        lauf = sweep.starte(config_pfad=k["pfad"], gruppe=gruppe, variiere=variiere,
                            modus="übernehmen", runden=int(k.get("runden", sweep.RUNDEN_VORGABE)),
                            schwelle=float(k.get("schwelle", 3.0)), schluessel=k.get("schluessel"),
                            profil=k.get("profil") or _profil_fuer(k["pfad"]))
        return {"ok": True, "kandidaten": anzahl, "gruppe": [a.beschreibung() for a in gruppe],
                "variiere": [x.beschreibung() for x in variiere],
                "knopfe": [x.beschreibung() for x in variiere] + [a.beschreibung() for a in gruppe]}

    def _optionen_vorlegen(self, pfad: str) -> dict:
        """Die ankreuzbaren Tempo-Optionen dieser Config, mit dem Grund für jeden, der nicht geht."""
        try:
            daten = strata_io.lies_config(pfad)
        except (OSError, ValueError) as exc:
            return {"fehler": f"{pfad}: {exc}"}
        gewaehlte, ausgelassen = auto_tune.vorschlaege(daten, zusaetze=auto_tune.zusatz_option(daten))
        tabelle = optionen_extract.laden()
        control_fassung = strata_io.engine_info(daten).get("version") or ""
        return {"fassung": tabelle.get("fassung", ""),
                "tabelle_unpassend": bool(tabelle.get("tabelle_unpassend")),
                "control_fassung": control_fassung,
                "familie": auto_tune.familie_der_config(daten),
                "backend": auto_tune.backend_der_config(daten),
                "optionen": [self._options_woerter(v) for v in gewaehlte],
                "ausgelassen": [{"id": kennung, "grund": grund} for kennung, grund in ausgelassen]}

    @staticmethod
    def _options_woerter(vorschlag) -> dict:
        return {"id": vorschlag.options_id, "etikett": vorschlag.etikett, "antwort": vorschlag.antwort,
                "herkunft": vorschlag.herkunft,
                "aenderungen": [{"name": a.name, "wert": a.wert} for a in vorschlag.aenderungen],
                "kandidaten": [", ".join(str(a.wert) for a in variante)
                               for variante in vorschlag.kandidaten()],
                "bedingungen": list(vorschlag.bedingungen), "ungeprueft": list(vorschlag.ungeprueft)}

    def _auto_start(self, k: dict) -> dict:
        """Der automatische Lauf: die angekreuzten Optionen einzeln durchmessen, am Ende die Gewinne
        gemeinsam. Die Zeit ist das Maß, nicht die Kandidatenzahl."""
        pfad = k.get("pfad") or ""
        angekreuzt = [str(x) for x in (k.get("optionen") or [])]
        if not pfad or not angekreuzt:
            return {"fehler": "keine Config oder keine Option angekreuzt"}
        try:
            daten = strata_io.lies_config(pfad)
        except (OSError, ValueError) as exc:
            return {"fehler": f"{pfad}: {exc}"}
        zeit = float(k.get("zeit_min") or 60.0)
        alle, ausgelassen = auto_tune.vorschlaege(
            daten, erlaubt_platzierung=bool(k.get("erlaubt_platzierung", True)),
            erlaubt_nicht_wiederholbar=bool(k.get("erlaubt_nicht_wiederholbar", True)),
            zusaetze=auto_tune.zusatz_option(daten))
        chosen = [v for v in alle if v.options_id in angekreuzt]
        if not chosen:
            return {"fehler": "keiner der angekreuzten Optionen kommt für diese Config in Frage"}
        lauf = auto_tune.AutoLauf(
            optionen=chosen, config_pfad=pfad, gruppe=[], variiere=[],
            modus="übernehmen", runden=int(k.get("runden", sweep.RUNDEN_VORGABE)),
            schwelle=float(k.get("schwelle", 3.0)), schluessel=k.get("schluessel"),
            zeit_budget_s=zeit, profil=k.get("profil") or _profil_fuer(pfad))
        sweep.LAEUFE[lauf.config_pfad] = lauf
        faden = threading.Thread(target=lauf.durchlauf, daemon=True)
        faden.start()
        return {"ok": True, "optionen": [v.options_id for v in chosen], "zeit_min": zeit,
                "kandidaten": lauf.kandidaten_gesamt,
                "uebrig": [v.options_id for v in alle if v.options_id not in angekreuzt]}

    def _engine(self, k: dict) -> dict:
        aktion = k.get("aktion")
        profil = k.get("profil")
        if aktion == "stop":
            return strata_io.stop(profil)
        if aktion in ("start", "neu_starten"):
            # Auch von hier aus gilt: der laufende Arbeiter muss vorher weg sein, sonst endet der
            # Start bei „Port already in use" (20.12.2026, 23:30 Uhr). Ist die Config-Datei bekannt,
            # startet sie selbst — das Preset kennt die abgestimmten Flags nicht und schreibt die
            # Datei neu (21.12.2026).
            pfad = str(k.get("pfad") or "")
            port = k.get("port")
            if pfad and not port:
                try:
                    port = int(strata_io.lies_config(pfad).get("port") or 8080)
                except (OSError, ValueError):
                    port = None
            anfang = profil or (_profil_fuer(pfad) if pfad else None)
            try:
                return strata_io.neu_starten(anfang, config=pfad or None, port=port, zwingen=True,
                                             melder=lambda s: print(s, flush=True))
            except Exception as exc:                               # noqa: BLE001 - der Grund gehört auf den Bildschirm
                return {"ok": False, "fehler": f"{type(exc).__name__}: {exc}", "ausgabe": ""}
        return {"fehler": f"unbekannte Engine-Aktion {aktion}"}

    def _auswaehlen(self, k: dict) -> dict:
        """Ein echtes Dateiauswahlfenster (zenity, kdialog oder qarma), damit auch Configs außerhalb
        der bekannten Ordner geladen werden können."""
        anfang = k.get("anfang") or str(Path.home() / ".local/share/strata/install")
        for programm in (["zenity", "--file-selection", f"--filename={anfang}/", "--title=Config wählen"],
                         ["kdialog", "--getopenfilename", anfang, "*.json"],
                         ["qarma", "--title=Config wählen"]):
            try:
                proc = subprocess.run(programm, capture_output=True, text=True, timeout=600)
            except (OSError, subprocess.SubprocessError):
                continue
            pfad = (proc.stdout or "").strip()
            if proc.returncode == 0 and pfad and Path(pfad).is_file():
                return {"pfad": pfad}
            if proc.returncode != 0 and programm[0] in {"zenity", "kdialog", "qarma"} and not pfad:
                continue
        return {"fehler": "kein Dateiauswahlfenster gefunden; den Pfad von Hand eingeben"}

    # ------------------------------------------------------------------kleinzeug
    def _koerper(self) -> dict:
        laenge = int(self.headers.get("content-length") or 0)
        if not laenge:
            return {}
        try:
            return json.loads(self.rfile.read(laenge).decode("utf-8"))
        except ValueError:
            return {}

    def _json(self, daten, code: int = 200) -> None:
        text = json.dumps(daten, ensure_ascii=False, indent=1).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def _datei(self, pfad: Path, typ: str) -> None:
        if not pfad.is_file():
            self._json({"fehler": f"{pfad.name} fehlt"}, 404)
            return
        text = pfad.read_bytes()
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
    parser = argparse.ArgumentParser(description="Das Strata-Tuning-Werkzeug im Browser")
    parser.add_argument("--port", type=int, default=8790, help="der Port des Tuners (nur 127.0.0.1)")
    parser.add_argument("--config", default="", help="eine Laufzeit-Konfiguration, die gleich geöffnet wird")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Behandlung)
    print(f"Strata-Tuner: http://127.0.0.1:{args.port}")
    # Beim Start nach einem Strata-Update fragen: die Auskunft nennt auch die Startdatei je
    # Modellform, und neue Startdateien ohne Vorlage fallen erst hier auf. Der Start wartet
    # nicht darauf — die Seite zeigt den Stand, sobald die Prüfung da ist.
    threading.Thread(target=update_pruefen, daemon=True).start()
    if args.config:
        print(f"geöffnete Config: {args.config}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbeendet")
    return 0


if __name__ == "__main__":
    sys.exit(hauptlauf())
