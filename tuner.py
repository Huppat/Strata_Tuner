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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import katalog
import messung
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
        return {"ok": True, "pfad": pfad, "plan": {}, "fehler": "die gespeicherte Datei war unlesbar"}


def plan_schreiben(pfad: str, plan: dict) -> dict:
    if not pfad:
        return {"fehler": "keine Config genannt"}
    MERKE_ORDNER.mkdir(parents=True, exist_ok=True)
    sauber = {"messplan": plan.get("messplan") or {}, "bereiche": plan.get("bereiche") or {},
             "korb": plan.get("korb") or {}}
    datei = _merk_pfad(pfad)
    datei.write_text(json.dumps(sauber, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "pfad": pfad, "datei": str(datei)}


# --------------------------------------------------------------------------- die Antworten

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
            "klassen": {
                "live": "wirkt sofort auf den laufenden Server",
                "anfrage": "pro Anfrage einstellbar",
                "server": "braucht einen Neustart des Arbeiters",
                "engine": "braucht einen Neustart der Engine",
            },
            "configs": strata_io.konfigurationen(ZUSATZ_ORDNER),
            "laufende": laufende,
            "terminal": " ".join(strata_io.strata_befehl()),
            "sweep": letzter_sweep(),
            }


def optionen_fuer(pfad: str) -> dict:
    daten = strata_io.lies_config(pfad)
    info = strata_io.engine_info(daten)
    umgebung = Umgebung(familie=info["familie"], backend=info["backend"], karten=_karten(daten),
                        engine_pfad=info["pfad"], engine_version=info["version"],
                        vision_programm=info["vision_programm"],
                        flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                        args=info["args"], env=info["env"], konfig=daten)
    zeilen = []
    for opt in katalog.ALLE_OPTS:
        if opt.klasse == "anfrage":
            continue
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


# --------------------------------------------------------------------------- anwenden

def anwenden(pfad: str, änderungen: list[dict], *, neu_starten: bool) -> dict:
    daten = strata_io.lies_config(pfad)
    info = strata_io.engine_info(daten)
    umgebung = Umgebung(familie=info["familie"], backend=info["backend"], karten=_karten(daten),
                        engine_pfad=info["pfad"], engine_version=info["version"],
                        vision_programm=info["vision_programm"],
                        flags_der_engine=strata_io.flags_der_engine(info["pfad"]),
                        args=info["args"], env=info["env"], konfig=daten)
    protokol: list[dict] = []
    for aenderung in änderungen:
        opt = katalog.BY_NAME.get((aenderung["name"], aenderung.get("klasse", "engine")))
        name = aenderung["name"]
        wert = aenderung.get("wert")
        if opt is None:
            protokol.append({"name": name, "erg": "abgelehnt: diese Option kennt der Tuner nicht"})
            continue
        if not opt.uebernehmbar:
            protokol.append({"name": name, "erg": f"abgelehnt: {name} steht nicht in der Config: "
                                                 f"diese Option gibt es nur in der einzelnen Anfrage. "
                                                 f"Geprüft wird sie an der Messanfrage; Vorgabe wird sie "
                                                 f"über POST /settings."})
            continue
        urteil = pruefe(opt, umgebung)
        if not urteil.anwendbar:
            protokol.append({"name": name, "erg": f"abgelehnt: {urteil.grund}"})
            continue
        if opt.typ == "bool":
            wert = _schalter(wert)
        bereich = _pruefe_bereich(opt, wert)
        if bereich:
            protokol.append({"name": name, "erg": bereich})
            continue
        if opt.typ in ("int", "zahl"):
            # Der Bildschirm meldet jede Eingabe als Text; Strata prüft Zahlen (serve/runconfig.py _number).
            wert = strata_io.zahl_wert(wert)
        if opt.klasse == "engine" and name.startswith("--"):
            if name == "--draft" and strata_io.setze_entwurf(daten, wert):
                protokol.append({"name": name, "wert": wert, "erg": "gesetzt im Config-Schlüssel drafting",
                                 "warnung": urteil.warnung})
                continue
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
        protokol.append({"name": name, "wert": wert, "erg": "gesetzt", "warnung": urteil.warnung})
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
    if wert in (None, "", "off") or opt.typ == "bool":
        return None
    if opt.werte:
        # Eine feste Werteliste: der Wert muss aus der Liste kommen, eine Zahl ist er nie.
        if str(wert) in [str(v) for v in opt.werte]:
            return None
        return f"abgelehnt: {opt.name} nimmt nur {', '.join(map(str, opt.werte))}"
    try:
        zahl = float(wert)
    except (TypeError, ValueError):
        return f"abgelehnt: {opt.name} braucht eine Zahl oder einen der Werte {list(opt.werte)}"
    if opt.typ == "int" and zahl != int(zahl):
        return f"abgelehnt: {opt.name} nimmt nur ganze Zahlen, nicht {wert}"
    if opt.min is not None and zahl < opt.min:
        return f"abgelehnt: {opt.name} unter der unteren Grenze {opt.min:g}"
    if opt.max is not None and zahl > opt.max:
        return f"abgelehnt: {opt.name} über der oberen Grenze {opt.max:g}"
    return None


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
                self._json({"fehler": f"keine Datei: {selbst}"}, 404)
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
            self._json(inhalt or {"fehler": "kein gespeicherter Lauf"}, 200 if inhalt else 404)
        elif pfad == "/api/plan":
            selbst = frage.get("pfad", [""])[0]
            self._json(plan_lesen(selbst) if selbst else {"fehler": "keine Config genannt"},
                       200 if selbst else 400)
        elif pfad == "/api/sweep":
            self._json(letzter_sweep())
        elif pfad == "/api/optionen":
            selbst = frage.get("pfad", [""])[0]
            self._json(self._optionen_vorlegen(selbst) if selbst else {"fehler": "keine Config genannt"},
                       200 if selbst else 400)
        else:
            self._json({"fehler": "unbekannte Adresse"}, 404)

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
                self._json({"fehler": "unbekannte Adresse"}, 404)
        except Exception as exc:                                       # noqa: BLE001 - der Grund gehört in den Bildschirm
            self._json({"fehler": f"{type(exc).__name__}: {exc}"}, 400)

    # ------------------------------------------------------------------ Bausteine
    def _leben(self, k: dict) -> dict:
        port = int(k["port"])
        aktion = k.get("aktion")
        if aktion == "settings":
            code, antwort = strata_io.frage(port, "/settings", methode="POST",
                                            daten={"defaults": k.get("daten", {})}, schluessel=k.get("schluessel"))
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
        return {"fehler": f"unbekannte Live-Aktion {aktion}"}

    def _sweep_start(self, k: dict) -> dict:
        """Die Gruppe fester Änderungen und die Wertebereiche, die darin durchlaufen werden.

        Ein Eintrag mit mehreren Werten ist ein Bereich: er variiert genau diese eine Option, die
        übrigen Änderungen der Gruppe bleiben in jedem Kandidaten gesetzt."""
        gruppe: list[sweep.Aenderung] = []
        variiere: list[sweep.Knopf] = []
        for knopf in k.get("knopfe", []):
            werte = knopf.get("werte") or sweep.werte_bereich(
                float(knopf["von"]), float(knopf["bis"]), int(knopf.get("schritte", 4)),
                ganzzahlig=knopf.get("typ") == "int")
            if knopf.get("typ") == "bool":
                werte = [_schalter(w) for w in werte]
            if len(werte) == 1:
                gruppe.append(sweep.Aenderung(name=knopf["name"], klasse=knopf.get("klasse", "engine"),
                                              wert=werte[0], aktion=knopf.get("aktion", "")))
            else:
                variiere.append(sweep.Knopf(name=knopf["name"], klasse=knopf.get("klasse", "engine"),
                                            werte=werte, aktion=knopf.get("aktion", "")))
        if not gruppe and not variiere:
            return {"fehler": "keine Änderung gewählt"}
        anzahl = sweep.kandidat_zahl(variiere)
        if anzahl > sweep.KANDIDATENGRENZE:
            return {"fehler": f"das werden {anzahl} Kandidaten (über der Grenze {sweep.KANDIDATENGRENZE}); "
                              "einen Wertebereich enger setzen"}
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
        # (20.12.2026, 23:40 Uhr: „nur zum Messen" statt „direkt übernehmen").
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
    if args.config:
        print(f"geöffnete Config: {args.config}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbeendet")
    return 0


if __name__ == "__main__":
    sys.exit(hauptlauf())
