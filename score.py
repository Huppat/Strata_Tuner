#!/usr/bin/env python3
"""Schlaegt jeden gespeicherten Messlauf den Optionen zu und empfiehlt die besten.

Die Auswertung liest nur: sie rechnet aus, was die Laeufe in `laeufe/` schon
aufgeschrieben haben — kein neuer Messschritt, kein Schreiben an einer Datei.
Zurueckverweisung heisst das Wort, weil jede Aenderung am Kandidaten zeigt,
welche Option den Ausschlag gab:

*   Einzeltest (genau eine Aenderung am Kandidaten) zaehlt direkt fuer die
    eine Option. Das ist der Weg des Auto-Tuns: erst einzeln messen.
*   Kombi-Kandidat (mehrere Aenderungen zusammen) zaehlt fuer keine Option
    als Beweis, nur als Notiz „zusammen mit … gemessen“. Ein Gruppengewinn
    schreibt sonst einer Option Erfolg zu, die nie jemand allein gemessen
    hat. Auch der Qualitaetsstreit einer Gruppe ist niemandem allein
    anzulasten — er steht nur in der Notiz (`kombi_verloren`).

Regeln des Benutzers (25.12.2026):
*   Es zaehlt nur, was dieselbe Startdatei betrifft wie die, fuer die die
    Seite grade offen ist. Andere Configs rechnen nie mit.
*   Eine einzelne gueltige Messung empfiehlt schon, ohne
    Bestaetigungs-Zusatz. Ab zwei gueltigen, guten Laeufen heisst es
    `bestaetigt_schneller` (und rutscht in der Liste hoeher).
*   Eine Qualitaetspruefung, die in der Basis bestand und beim Kandidaten
    falsch wurde, heisst Qualitaetsverlust: Rot — egal wie schnell.
*   Zu langsam gemessen (Median unter der eigenen Schwelle) heisst
    `langsamer`.

Die Wirksamkeitsschwelle des Kandidaten (Rauschen schon eingepflegt, siehe
`measure.threshold_wirksam`) entscheidet je Messung; der Median ueber alle
gueltigen Einzeltests ist das Urteil. Ungueltige Messungen, Laeufe ohne
gueltige Basis und kaputte Dateien fallen still heraus.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

import sweep

#: Der alte deutsche Feldname der Laeufe vor der englischen Stufe: nur lesen.
ALT_Feldname = "antworten"

STATUS_GESICERT = "bestaetigt_schneller"
STATUS_SCHNELL = "schneller"
STATUS_LANGSAM = "langsamer"
STATUS_QUALITAET = "qualitaet_verloren"
STATUS_NEUTRAL = "neutral"

#: Reihenfolge der Anzeige: Gesicherte zuerst, dann Schnelle, dann Warnfaelle.
Reihenfolge = {STATUS_GESICERT: 0, STATUS_SCHNELL: 1, STATUS_QUALITAET: 2,
               STATUS_LANGSAM: 3, STATUS_NEUTRAL: 4}
EMP_MAX = 5


def _lauf_pfad(lauf: dict[str, Any]) -> str:
    """Der Startdatei-Pfad eines Laufes, so wie die Seite ihn offen hat."""
    return str(sweep.path_after_carry(dict(lauf)).get("pfad") or "")


def _antwort_feld(urteil: dict[str, Any]) -> dict[str, Any]:
    felder = urteil.get("felder") or {}
    for feldname in ("answers", ALT_Feldname):
        feld = felder.get(feldname)
        if feld:
            return feld
    return {}


def gueltig_fuer_messung(eintrag: dict[str, Any]) -> bool:
    messung = eintrag.get("messung") or {}
    if messung.get("fehler"):
        return False
    if not (messung.get("gueltig") or {}).get("antworten"):
        return False
    return bool(_antwort_feld(eintrag.get("urteil") or {}))


def _qualitaet_verloren(basis: dict[str, Any], eintrag: dict[str, Any]) -> bool:
    """Ein Test, der in der Basis bestand, wurde beim Kandidaten falsch.

    Pruefungen ohne Aussage (`bestanden` ist None) bleiben, wie sie sind; das
    ist kein Verlust. Eine Kandidaten-Messung ohne Qualitaetstests verhindert
    nichts — sie sagt nur nichts ueber Qualitaet.
    """
    daheim = {str(q.get("name")): bool(q.get("bestanden"))
              for q in (basis.get("qualitaet") or []) if q.get("name")}
    for pruefung in ((eintrag.get("messung") or {}).get("qualitaet") or []):
        name = str(pruefung.get("name"))
        if pruefung.get("bestanden") is False and daheim.get(name) is True:
            return True
    return False


def _aenderungen_des_kandidaten(eintrag: dict[str, Any]) -> list[dict[str, Any]]:
    """Die strukturierten Aenderungen des Kandidaten. Alte Laeufe kannten zwei
    Schluessel: `aenderungen` mit Beschreibungs-Saetzen und `anderungen` mit
    den strukturierten Stuecken; beides wird gelesen."""
    for schluessel in ("anderungen", "aenderungen"):
        stuck = eintrag.get(schluessel)
        if isinstance(stuck, list) and stuck and all(isinstance(x, dict) for x in stuck):
            return [{"name": str(x.get("name") or ""), "wert": x.get("wert"),
                     "klasse": str(x.get("klasse") or ""), "aktion": str(x.get("aktion") or "")}
                    for x in stuck]
    stuck = eintrag.get("aenderungen")
    geschehen = []
    for text in stuck if isinstance(stuck, list) else []:
        zeile = str(text)
        if "=" in zeile:
            name, wert = zeile.split("=", 1)
            geschehen.append({"name": name.strip(), "wert": wert.strip(),
                              "klasse": "", "aktion": ""})
    return geschehen


def laeu_fuer_config(pfad: str, *, ordner: Path | None = None) -> list[dict[str, Any]]:
    """Alle gespeicherten Laeufe, die dieselbe Startdatei betrafen, frisch zuerst.

    Laeufe ohne gueltige Basis werden verworfen: ohne Basis ist kein Gewinn
    moeglich, und die Ergebnisseite zeigt solche Laeufe ohnehin nur halbfertig."""
    grund = Path(sweep.WORK_FOLDER if ordner is None else ordner)
    gesuch = str(Path(pfad).expanduser()) if pfad else ""
    if not gesuch:
        return []
    treffer = []
    for datei in sorted(grund.glob("lauf-*.json"), reverse=True):
        try:
            daten = json.loads(datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(daten, dict):
            continue
        daten = sweep.Run.old_values(daten)
        if _lauf_pfad(daten) != gesuch:
            continue
        basis = daten.get("basis") or {}
        if str(basis.get("fehler") or "") or not (basis.get("gueltig") or {}).get("antworten"):
            continue
        treffer.append(daten)
    return treffer


def _mittel(werte: list[float]) -> float | None:
    return round(statistics.median(werte), 2) if werte else None


def auswertung(pfad: str, *, ordner: Path | None = None) -> dict[str, Any]:
    """Die Empfehlung und ihre Zahlen fuer eine Startdatei — rein lesend."""
    laufe = laeu_fuer_config(pfad, ordner=ordner)
    je: dict[str, dict[str, Any]] = {}
    for lauf in laufe:
        basis = lauf.get("basis") or {}
        zeit = str(lauf.get("zeitpunkt") or lauf.get("lauf_id") or "")
        for eintrag in lauf.get("ergebnisse") or []:
            if not gueltig_fuer_messung(eintrag):
                continue
            feld = _antwort_feld(eintrag.get("urteil") or {})
            gewinn = feld.get("gewinn_prozent")
            best = feld.get("gewinn_best")
            schwelle = float((eintrag.get("urteil") or {}).get("schwelle") or 3.0)
            verlust = _qualitaet_verloren(basis, eintrag)
            aenderungen = _aenderungen_des_kandidaten(eintrag)
            namen = [a["name"] for a in aenderungen if a["name"]]
            if not namen:
                continue
            if len(namen) == 1:
                stuhl = je.setdefault(namen[0], {"einzel": [], "kombis": [], "zeit": [],
                                                 "kombi_verloren": False})
                stuhl["zeit"].append(zeit)
                anteilig = next(a for a in aenderungen if a["name"] == namen[0])
                stuhl["einzel"].append({"wert": anteilig["wert"], "klasse": anteilig["klasse"],
                                        "aktion": anteilig["aktion"], "gewinn": gewinn,
                                        "best": best, "schwelle": schwelle,
                                        "qualitaet_verloren": verlust, "zeitpunkt": zeit})
            else:
                for name in namen:
                    stuhl = je.setdefault(name, {"einzel": [], "kombis": [], "zeit": [],
                                                 "kombi_verloren": False})
                    stuhl["zeit"].append(zeit)
                    if verlust:
                        stuhl["kombi_verloren"] = True
                    stuhl["kombis"].append([n for n in namen if n != name])
    optionen: list[dict[str, Any]] = []
    for name, stuhl in je.items():
        einzug = [e for e in stuhl["einzel"] if e.get("gewinn") is not None]
        verloren = any(e.get("qualitaet_verloren") for e in stuhl["einzel"])
        median = _mittel([float(e["gewinn"]) for e in einzug])
        median_best = _mittel([float(e["best"]) for e in einzug if e.get("best") is not None])
        schwelle = max((float(e["schwelle"]) for e in einzug), default=0.0)
        gut = sum(1 for e in einzug if float(e["gewinn"]) >= float(e["schwelle"]))
        status = STATUS_NEUTRAL
        if verloren:
            status = STATUS_QUALITAET
        elif median is not None and median <= -abs(schwelle):
            status = STATUS_LANGSAM
        elif median is not None and median >= schwelle and einzug and 2 * gut > len(einzug):
            status = STATUS_GESICERT if gut >= 2 else STATUS_SCHNELL
        einwandfrei = [e for e in einzug if not e.get("qualitaet_verloren")]
        bester: dict[str, Any] = {}
        if status in (STATUS_SCHNELL, STATUS_GESICERT) and einwandfrei:
            bester = max(einwandfrei, key=lambda e: float(e["gewinn"]))
        kombis = sorted({n for paar in stuhl["kombis"] for n in paar})
        optionen.append({"name": name, "status": status, "median": median,
                         "median_best": median_best, "schwelle": round(schwelle, 2),
                         "n": len(einzug), "n_gut": gut, "n_kombi": len(stuhl["kombis"]),
                         "kombi_mit": kombis, "kombi_verloren": bool(stuhl["kombi_verloren"]),
                         "qualitaet": ("verloren" if verloren else
                                       ("geprueft" if einzug else "ohne")),
                         "wert": bester.get("wert"), "klasse": bester.get("klasse", ""),
                         "aktion": bester.get("aktion", ""),
                         "zeit": stuhl["zeit"][-1] if stuhl["zeit"] else ""})
    optionen.sort(key=lambda o: (Reihenfolge.get(o["status"], 9),
                                 -(o["median"] if o["median"] is not None else 0.0)))
    empfehlung = [dict(o) for o in optionen
                  if o["status"] in (STATUS_SCHNELL, STATUS_GESICERT)][:EMP_MAX]
    return {"pfad": str(Path(pfad).expanduser()) if pfad else "",
            "laeufe": [{"lauf_id": l.get("lauf_id"), "zeitpunkt": l.get("zeitpunkt"),
                        "name": l.get("name")} for l in laufe],
            "optionen": optionen, "empfehlung": empfehlung}


def empfehlung_fuer_plan(pfad: str, *, ordner: Path | None = None) -> list[dict[str, Any]]:
    """Nur die Empfehlung, damit die Seite sie in den Messplan oder Korb legen kann."""
    return auswertung(pfad, ordner=ordner)["empfehlung"]
