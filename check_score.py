#!/usr/bin/env python3
"""Regeln der Auswertung: Zurueckverweisung, Einstufung, Empfehlung, Grenzen.

Der Pruefer legt kuenstliche Laeufe in einen Tempordner und rechnet mit `score`:

  - Einzeltest: ein Lauf heisst `schneller`, zwei gute Laeufe `bestaetigt_schneller`;
  - Empfehlung ohne Bestaetigungszusatz, auch bei nur einem Lauf;
  - Qualitaetsverlust (bestandene Basispruefung wird beim Kandidaten falsch) wird
  Rot und erscheint nie in der Empfehlung, egal wie schnell;
  - Kombi-Kandidaten zaehlen nur als Notiz, nie als Beweis einer Option;
  - fremde Configs, ungueltige Messungen und Laeufe ohne gueltige Basis fallen raus;
  - alte Laeufe (Satz-Aenderungen und deutsches Antwortfeld) werden gelesen;
  - die Empfehlung ist korbfaehig (name, wert, klasse, aktion) und hat die Obergrenze.

Aufruf: python3 check_score.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import score

BASIS_Q = [{"name": "counting test", "bestanden": True}]
GESICERT = "bestaetigt_schneller"
SCHNELL = "schneller"
LANGSAM = "langsamer"
QUALITAET = "qualitaet_verloren"
NEUTRAL = "neutral"
Obergrenze = 5


def _eintrag(aenderungen, gewinn: float, *, schwelle: float = 3.0,
             qualitaet: bool = True, gueltig: bool = True,
             alt_deutsch: bool = False) -> dict[str, Any]:
    feld = "Antworten" if alt_deutsch else "answers"
    alt_form = all(isinstance(x, str) for x in aenderungen)
    schluessel = "aenderungen" if alt_form else "anderungen"
    return {schluessel: aenderungen,
            "messung": {"gueltig": {"antworten": gueltig}, "fehler": "",
                        "qualitaet": [{"name": "counting test", "bestanden": qualitaet}]},
            "urteil": {"felder": {feld: {"gewinn_prozent": gewinn, "gewinn_best": gewinn}},
                       "schwelle": schwelle}}


def _lauf(ordner: Path, lauf_id: str, pfad: str, ergebnisse: list, *,
          basis_ok: bool = True) -> None:
    daten = {"lauf_id": lauf_id, "zeitpunkt": "2026-12-25 10:00", "name": lauf_id, "pfad": pfad,
             "status": "done", "modus": "apply_changes",
             "basis": {"gueltig": {"antworten": basis_ok},
                       "fehler": "" if basis_ok else "Keine Antwort",
                       "qualitaet": BASIS_Q},
             "ergebnisse": ergebnisse}
    (ordner / f"lauf-{lauf_id}.json").write_text(json.dumps(daten, ensure_ascii=False),
                                                  encoding="utf-8")


def main() -> int:
    funde: list[str] = []

    def erwarte(joint: str, bedingung: bool) -> None:
        if not bedingung:
            funde.append(joint)

    with tempfile.TemporaryDirectory() as t:
        ordner = Path(t)
        P = "/pfad/config-x.json"
        A = [{"name": "--ctx", "wert": 8192, "klasse": "engine", "aktion": ""}]
        _lauf(ordner, "1", P, [_eintrag(A, 11.0)])
        _lauf(ordner, "2", P, [
            _eintrag(A, 14.0),
            _eintrag([{"name": "--kv", "wert": "q8_0", "klasse": "engine", "aktion": ""}], -20.0),
            _eintrag([{"name": "drafting", "wert": "off", "klasse": "server", "aktion": ""},
                      A[0]], 99.0),
            _eintrag([{"name": "drafting", "wert": "mtp", "klasse": "server", "aktion": ""}],
                     40.0, qualitaet=False),
            _eintrag([{"name": "--kaputt", "wert": 1, "klasse": "engine", "aktion": ""}],
                     50.0, gueltig=False),
        ])
        _lauf(ordner, "3", "/pfad/fremd.json", [_eintrag(A, 88.0)])
        _lauf(ordner, "4", P, [_eintrag(["altflag = 5"], 9.0, alt_deutsch=True)])
        _lauf(ordner, "5", P, [], basis_ok=False)

        er = score.auswertung(P, ordner=ordner)
        st = {o["name"]: o for o in er["optionen"]}

        erwarte("ein Einzellauf heisst schneller", st["altflag"]["status"] == SCHNELL)
        erwarte("zwei gute Laeufe heissen bestaetigt_schneller",
                st["--ctx"]["status"] == GESICERT)
        erwarte("Median und Anzahl stimmen", st["--ctx"]["median"] == 12.5 and
                st["--ctx"]["n"] == 2 and st["--ctx"]["n_gut"] == 2)
        erwarte("Langsam unter der Schwelle", st["--kv"]["status"] == LANGSAM)
        erwarte("Qualitaetsverlust wird Rot", st["drafting"]["status"] == QUALITAET)
        erwarte("Ungueltige Messung zaehlt nicht", "--kaputt" not in st)
        erwarte("Fremde Config zaehlt nicht mit",
                all(l["lauf_id"] != "3" for l in er["laeufe"]))
        erwarte("Laufe ohne gueltige Basis fallen raus",
                [l["lauf_id"] for l in er["laeufe"]] == ["4", "2", "1"])
        erwarte("Kombi zaehlt nur als Notiz",
                st["--ctx"]["kombi_mit"] == ["drafting"] and st["--ctx"]["n_kombi"] == 1)
        erwarte("Empfehlung ist korbfaehig",
                all(all(k in o for k in ("name", "wert", "klasse", "aktion"))
                    for o in er["empfehlung"]))
        erwarte("Empfehlung enthaelt die gruenen Optionen",
                [o["name"] for o in er["empfehlung"]] == ["--ctx", "altflag"])
        erwarte("Empfehlung holt den Wert aus der gruenen Messung",
                er["empfehlung"][0]["wert"] == 8192)

        # Obergrenze: sieben gruene Optionen, empfohlen werden hoechstens fuenf.
        breit = [_eintrag([{"name": f"--f{i}", "wert": i, "klasse": "engine", "aktion": ""}],
                          10.0 + i) for i in range(7)]
        _lauf(ordner, "6", "/pfad/viel.json", breit)
        weit = score.auswertung("/pfad/viel.json", ordner=ordner)
        erwarte("Obergrenze der Empfehlung", 0 < len(weit["empfehlung"]) <= Obergrenze)

        # Kombi allein genuegt nie: nur in Kombi getestet bleibt neutral.
        _lauf(ordner, "7", "/pfad/nur-kombi.json", [
            _eintrag([{"name": "nur", "wert": "x", "klasse": "server", "aktion": ""},
                      {"name": "and", "wert": "y", "klasse": "server", "aktion": ""}], 60.0)])
        knapp = score.auswertung("/pfad/nur-kombi.json", ordner=ordner)
        kn = next(o for o in knapp["optionen"] if o["name"] == "nur")
        erwarte("Kombi allein liefert keine Empfehlung",
                kn["status"] == NEUTRAL and not knapp["empfehlung"])
        erwarte("Kombi allein bleibt ohne Absturz und ohne Wert",
                kn["wert"] is None and kn["n"] == 0)

        # Ein alter Lauf mit einer sehr hohen Schwelle darf keinen positiven Gewinn sperren.
        klein = [{"name": "--klein", "wert": 1, "klasse": "engine", "aktion": ""}]
        _lauf(ordner, "8", "/pfad/klein.json", [_eintrag(klein, 0.5, schwelle=1000.0)])
        klein_er = score.auswertung("/pfad/klein.json", ordner=ordner)
        klein_opt = klein_er["optionen"][0]
        erwarte("alte Schwelle sperrt kleinen Gewinn nicht",
                klein_opt["status"] == SCHNELL and klein_opt["median"] == 0.5)
        erwarte("großer capitalisierter Altfeldname bleibt lesbar",
                any(o["name"] == "altflag" for o in er["optionen"]))
        erwarte("kleiner Gewinn ist empfehlbar", len(klein_er["empfehlung"]) == 1)

        # Kaputte Altdateien und ungültige Zahlen werden übersprungen, nicht zum Absturz.
        (ordner / "lauf-kaputt.json").write_text("{kaputt", encoding="utf-8")
        _lauf(ordner, "9", "/pfad/klein.json", [_eintrag(klein, "keine Zahl")])
        robust = score.auswertung("/pfad/klein.json", ordner=ordner)
        erwarte("kaputte Altdatei blockiert Auswertung nicht",
                any(o["name"] == "--klein" for o in robust["optionen"]))

        # Eine fehlende Antwort nach bestandener Basis ist kein Qualitaetsgewinn.
        _lauf(ordner, "10", "/pfad/ohne-antwort.json", [_eintrag(A, 20.0, qualitaet=None)])
        ohne_antwort = score.auswertung("/pfad/ohne-antwort.json", ordner=ordner)
        erwarte("fehlende Kandidatenantwort wird als Qualitaetsverlust gelesen",
                ohne_antwort["optionen"][0]["status"] == QUALITAET and
                not ohne_antwort["empfehlung"])

        # Eine Einzelmessung ohne endliche Gewinnzahl wird nicht als Option erfunden.
        _lauf(ordner, "11", "/pfad/ungueltig.json", [
            _eintrag([{"name": "--ungueltig", "wert": 1, "klasse": "engine", "aktion": ""}],
                     "keine Zahl")])
        ungueltig = score.auswertung("/pfad/ungueltig.json", ordner=ordner)
        erwarte("Einzelmessung ohne Gewinnzahl wird uebersprungen",
                not ungueltig["optionen"] and not ungueltig["empfehlung"])
        erwarte("Median bleibt auch bei sehr großen endlichen Werten endlich",
                score._mittel([1e308, 1e308]) == 1e308)
        _lauf(ordner, "12", "/pfad/ungueltig-kombi.json", [
            _eintrag([A[0], {"name": "--kombi", "wert": 2, "klasse": "engine", "aktion": ""}],
                     "keine Zahl")])
        ungueltig_kombi = score.auswertung("/pfad/ungueltig-kombi.json", ordner=ordner)
        erwarte("Kombination ohne Gewinnzahl wird nicht als Messnotiz erfunden",
                not ungueltig_kombi["optionen"] and not ungueltig_kombi["empfehlung"])

        # Ein negativer Antwortwert ist eine Warnung; ein anderer positiver
        # Feldgewinn kann weiterhin empfohlen werden. Nur Qualitaet sperrt das.
        gemischt = _eintrag(A, -5.0)
        gemischt["urteil"]["gewinn"] = 10.0
        gemischt["urteil"]["gewinn_best"] = 10.0
        _lauf(ordner, "13", "/pfad/gemischt.json", [gemischt])
        gemischt_er = score.auswertung("/pfad/gemischt.json", ordner=ordner)
        erwarte("positiver Feldgewinn bleibt trotz negativer Antwort empfehlbar",
                gemischt_er["optionen"][0]["status"] == SCHNELL and
                gemischt_er["optionen"][0]["median"] == 10.0 and
                len(gemischt_er["empfehlung"]) == 1)

    if funde:
        for grund in funde:
            print(f"  Fund: {grund}")
        return 1
    print("  Auswertung: Einstufung, Qualitaet, Kombi-Grenze, Altformat, Korbform, Obergrenze")
    return 0


if __name__ == "__main__":
    sys.exit(main())
