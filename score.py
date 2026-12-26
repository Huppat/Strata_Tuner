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
*   Ein negativer Median heisst `langsamer`; ein positiver Median ist eine
    Empfehlung, keine automatische Uebernahme. Der Nutzer entscheidet selbst.

Es gibt keine Mindestschwelle und kein Rauschen als Sperre. Der Median ueber alle
gueltigen Einzeltests ist das Urteil. Ungueltige Messungen, Laeufe ohne
gueltige Basis und kaputte Dateien fallen still heraus.
"""
from __future__ import annotations

import json
import math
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
    if not isinstance(urteil, dict):
        return {}
    felder = urteil.get("felder") if isinstance(urteil.get("felder"), dict) else {}
    for feldname in ("answers", ALT_Feldname, "Antworten"):
        feld = felder.get(feldname)
        if isinstance(feld, dict) and feld:
            return feld
    return {}


def gueltig_fuer_messung(eintrag: dict[str, Any]) -> bool:
    if not isinstance(eintrag, dict):
        return False
    messung = eintrag.get("messung") if isinstance(eintrag.get("messung"), dict) else {}
    if messung.get("fehler"):
        return False
    flags = messung.get("gueltig") if isinstance(messung.get("gueltig"), dict) else {}
    if "antworten" in flags and (not isinstance(flags["antworten"], bool) or not flags["antworten"]):
        return False
    urteil = eintrag.get("urteil") if isinstance(eintrag.get("urteil"), dict) else {}
    # Neue Laeufe tragen den groessten gueltigen Feldgewinn oben. Alte Laeufe
    # ohne dieses Feld werden ueber den Antwortblock weiter gelesen.
    if _number(urteil.get("gewinn")) is not None:
        return True
    return bool(flags.get("antworten")) and bool(_antwort_feld(urteil))


def _qualitaet_verloren(basis: dict[str, Any], eintrag: dict[str, Any]) -> bool:
    """Ein Test, der in der Basis bestand, wurde beim Kandidaten falsch.

    Pruefungen ohne Aussage (`bestanden` ist None) bleiben, wie sie sind, wenn
    auch die Basis keine Antwort hatte. Hat die Basis dagegen bestanden und der
    Kandidat keine Antwort, ist das ein Qualitaetsverlust. Eine Kandidaten-
    Messung ohne Qualitaetstests verhindert nichts — sie sagt nur nichts ueber
    Qualitaet. Unvollstaendige Listen werden beim Lesen uebersprungen.
    """
    basis = basis if isinstance(basis, dict) else {}
    eintrag = eintrag if isinstance(eintrag, dict) else {}
    basis_liste = basis.get("qualitaet") if isinstance(basis.get("qualitaet"), list) else []
    daheim = {str(q.get("name")): q.get("bestanden") is True
              for q in basis_liste if isinstance(q, dict) and q.get("name")}
    messung = eintrag.get("messung") if isinstance(eintrag.get("messung"), dict) else {}
    pruefungen = messung.get("qualitaet") if isinstance(messung.get("qualitaet"), list) else []
    for pruefung in pruefungen:
        if not isinstance(pruefung, dict):
            continue
        name = str(pruefung.get("name") or "")
        if pruefung.get("bestanden") in (False, None) and daheim.get(name) is True:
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

    Laeufe ohne gueltige Basis werden verworfen. Kaputte oder unvollstaendige
    Altdateien werden uebersprungen: die Auswertung soll lesbar bleiben, ohne
    eine defekte Datei still in eine Config zu schreiben."""
    grund = Path(sweep.WORK_FOLDER if ordner is None else ordner)
    gesuch = str(Path(pfad).expanduser()) if pfad else ""
    if not gesuch:
        return []
    treffer = []
    try:
        dateien = sorted(grund.glob("lauf-*.json"), reverse=True)
    except OSError:
        return []
    for datei in dateien:
        try:
            daten = json.loads(datei.read_text(encoding="utf-8"))
            if not isinstance(daten, dict):
                continue
            daten = sweep.Run.current_values(daten)
            if _lauf_pfad(daten) != gesuch:
                continue
            basis = daten.get("basis") if isinstance(daten.get("basis"), dict) else {}
            flags = basis.get("gueltig") if isinstance(basis.get("gueltig"), dict) else {}
            if str(basis.get("fehler") or "") or not flags.get("antworten"):
                continue
            treffer.append(daten)
        except (OSError, ValueError, TypeError, AttributeError):
            # Eine einzelne alte Datei darf nicht die Auswertung aller anderen blockieren.
            continue
    return treffer


def _mittel(werte: list[float]) -> float | None:
    """Median ohne den Ueberlauf von ``(a + b) / 2`` bei zwei großen Zahlen."""
    if not werte:
        return None
    ordered = sorted(werte)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        value = ordered[middle]
    else:
        # Halbieren vor dem Addieren bleibt auch bei endlichen Werten nahe 1e308 endlich.
        value = ordered[middle - 1] / 2.0 + ordered[middle] / 2.0
    return round(value, 2) if math.isfinite(value) else None


def _number(value: Any) -> float | None:
    """Eine endliche Zahl aus einem alten oder neuen Laufstand."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def auswertung(pfad: str, *, ordner: Path | None = None) -> dict[str, Any]:
    """Die Empfehlung und ihre Zahlen fuer eine Startdatei — rein lesend.

    Alte Schwellenfelder werden ignoriert. Ungueltige Zahlen und kaputte
    Einträge werden übersprungen; ein reiner Kombinationslauf bleibt als
    neutrale Notiz sichtbar, ohne eine nicht vorhandene Einzelmessung zu erfinden.
    """
    laufe = laeu_fuer_config(pfad, ordner=ordner)
    je: dict[str, dict[str, Any]] = {}
    for lauf in laufe:
        if not isinstance(lauf, dict):
            continue
        basis = lauf.get("basis") if isinstance(lauf.get("basis"), dict) else {}
        zeit = str(lauf.get("zeitpunkt") or lauf.get("lauf_id") or "")
        ergebnisse = lauf.get("ergebnisse") if isinstance(lauf.get("ergebnisse"), list) else []
        for eintrag in ergebnisse:
            if not gueltig_fuer_messung(eintrag):
                continue
            urteil = eintrag.get("urteil") if isinstance(eintrag.get("urteil"), dict) else {}
            feld = _antwort_feld(urteil)
            gewinn = _number(urteil.get("gewinn"))
            if gewinn is None:
                gewinn = _number(feld.get("gewinn_prozent"))
            best = _number(urteil.get("gewinn_best"))
            if best is None:
                best = _number(feld.get("gewinn_best"))
            verlust = _qualitaet_verloren(basis, eintrag)
            aenderungen = _aenderungen_des_kandidaten(eintrag)
            namen = [a["name"] for a in aenderungen if a["name"]]
            if not namen or gewinn is None:
                continue
            if len(namen) == 1:
                stuhl = je.setdefault(namen[0], {"einzel": [], "kombis": [], "zeit": [],
                                                 "kombi_verloren": False})
                stuhl["zeit"].append(zeit)
                anteilig = next(a for a in aenderungen if a["name"] == namen[0])
                stuhl["einzel"].append({"wert": anteilig["wert"], "klasse": anteilig["klasse"],
                                        "aktion": anteilig["aktion"], "gewinn": gewinn,
                                        "best": best,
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
        einzug = [e for e in stuhl["einzel"] if _number(e.get("gewinn")) is not None]
        verloren = any(e.get("qualitaet_verloren") for e in stuhl["einzel"])
        median = _mittel([float(e["gewinn"]) for e in einzug])
        median_best = _mittel([float(e["best"]) for e in einzug if _number(e.get("best")) is not None])
        gut = sum(1 for e in einzug if float(e["gewinn"]) > 0)
        status = STATUS_NEUTRAL
        if verloren:
            status = STATUS_QUALITAET
        elif median is not None and median < 0:
            status = STATUS_LANGSAM
        elif median is not None and median > 0:
            status = STATUS_GESICERT if gut >= 2 and 2 * gut > len(einzug) else STATUS_SCHNELL
        # Jeder gueltige Einzelwert bleibt manuell auswaehlbar, auch mit Warnung.
        # Nur die Empfehlung bleibt auf positive, qualitaetlich unbedenkliche
        # Messungen beschraenkt; der Nutzer kann selbst etwas anderes uebernehmen.
        bester: dict[str, Any] = {}
        if einzug:
            bester = max(einzug, key=lambda e: float(e["gewinn"]))
        kombis = sorted({n for paar in stuhl["kombis"] for n in paar})
        optionen.append({"name": name, "status": status, "median": median,
                         "median_best": median_best,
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
