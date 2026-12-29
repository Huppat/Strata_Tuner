#!/usr/bin/env python3
"""Vergleicht die Datei-Tabelle (katalog/) mit der Platte: welche Dateien eines Baus
fehlen, welche optionalen (MTP, Draft, mmproj) fehlen und als Download angeboten
werden, und wo die Prüfumme des .done-Markers von der Tabelle abweicht. Die Tabelle
entscheidet den Soll-Zustand; die Prüfumme kommt aus dem Marker neben der Datei —
ohne die Datei selbst zu lesen (40-GB-Scherben bleiben unangefasst).

Aufruf: python3 check_tabelle.py   (Prüfung gegen einen Kunstordner)
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

#: Ordner der Tabelle im Tuner-Repo
GRUND = Path(__file__).resolve().parent / "katalog"

#: Arten, ohne die das Modell nicht startet: übrige sind optional
PLICHT = ("haupt", "scherb")

#: Arten, die dem Modell Tempo bringen — fehlende werden prominent angeboten
TEMPO = ("mtp", "draft")


def familien_datei(familie: str) -> Path | None:
    """Der Pfad der Familien-JSON in der Tabelle; keiner, wenn die Familie fehlt.
    Der Dateiname folgt dem Ordner-Namensschema (Punkte werden zu Bindestrichen)."""
    treffer = sorted(GRUND.glob(f"*/{familie}.json"))
    if not treffer:
        # the file name follows the folder naming: dots and runs of symbols become dashes
        sauber = re.sub(r"[^a-z0-9]+", "-", str(familie).lower()).strip("-")
        treffer = sorted(GRUND.glob(f"*/{sauber}.json"))
    return treffer[0] if treffer else None


def laden_frei(pfad: Path) -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON direkt am Pfad; leer bei jedem Fehler."""
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def laden(familie: str) -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON; leer, wenn es die Familie nicht gibt."""
    pfad = familien_datei(familie)
    return laden_frei(pfad) if pfad is not None else {}


#: index of the whole table: lower file name -> its table entries (built once per run)
_ZEIGER: dict[str, list[dict[str, str]]] | None = None


def zeiger() -> dict[str, list[dict[str, str]]]:
    """Jeder Dateiname der Tabelle, klein, mit seinen Einträgen (Familie, Bau, Hersteller,
    Art). Der Index wird einmal gebaut und für den Lauf gemerkt."""
    global _ZEIGER
    if _ZEIGER is not None:
        return _ZEIGER
    index: dict[str, list[dict[str, str]]] = {}
    for pfad in sorted(GRUND.glob("*/*.json")):
        daten = laden_frei(pfad)
        familie = str(daten.get("familie") or pfad.stem)
        for hersteller, baue in (daten.get("hersteller") or {}).items():
            for bau, info in (baue or {}).items():
                for satz in info.get("dateien") or []:
                    name = str(satz.get("name") or "").rsplit("/", 1)[-1].lower()
                    if not name:
                        continue
                    index.setdefault(name, []).append({
                        "familie": familie, "modell": str(bau), "geber": str(hersteller),
                        "art": str(satz.get("art") or "")
                    })
    _ZEIGER = index
    return index


def familien() -> list[str]:
    """Jeder Familienname, den die Tabelle führt (längster zuerst — die Suche im Modellnamen
    soll die feinste passende Familie zuerst treffen)."""
    out: list[str] = []
    for pfad in sorted(GRUND.glob("*/*.json")):
        daten = laden_frei(pfad)
        name = str(daten.get("familie") or pfad.stem)
        if name and name not in out:
            out.append(name)
    return sorted(out, key=lambda n: (-len(n), n))


def soll_pruefummen(familie: str, dateiname: str) -> set[str]:
    """Die sha256, die die Tabelle für genau diesen Dateinamen in dieser Familie verspricht —
    aus der gemeinsamen Tabelle und aus allen Bauten. Leeres Bild, wenn die Tabelle den
    Namen dort nicht mit Prüfumme führt."""
    daten = laden(familie)
    such = str(dateiname).rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    out: set[str] = set()
    reihen = [daten.get("gemeinsam") or []]
    for baue in (daten.get("hersteller") or {}).values():
        for info in (baue or {}).values():
            reihen.append(info.get("dateien") or [])
    for reihe in reihen:
        for satz in reihe:
            name = str(satz.get("name") or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
            summe = str(satz.get("sha256") or "").lower()
            if name == such and re.fullmatch(r"[0-9a-f]{64}", summe or ""):
                out.add(summe)
    return out


def zuordnung(dateinamen: list[str]) -> dict[str, str]:
    """Was die Tabelle über die Dateinamen einer Modellgruppe weiß: familie, modell und
    geber — leer, wenn die Tabelle die Namen nicht kennt oder sie nicht eindeutig zu einer
    Familie gehören. Beiwerk-Arten (mmproj, draft, beiwerk) nennen nur die Familie, nie den
    Bau, und `seiten` sagt, dass nur Beiwerk die Familie nannte (28.12.2026: die Layout-Karte
    soll Familien nicht mehr aus Namen raten)."""
    haupt: list[dict[str, str]] = []
    seiten: list[dict[str, str]] = []
    for name in dateinamen:
        for satz in zeiger().get(str(name).lower(), ()):
            (haupt if satz["art"] in PLICHT else seiten).append(satz)
    treffer = haupt or seiten
    if not treffer:
        return {}
    familien = {str(s["familie"]) for s in treffer}
    if len(familien) > 1:
        return {}                                    # two families: nothing is decided
    modelle = {str(s["modell"]) for s in haupt}
    geber = {str(s["geber"]) for s in treffer if s["geber"] != "unbekannt"}
    return {"familie": next(iter(familien)),
            "modell": next(iter(modelle)) if len(modelle) == 1 else "",
            "geber": next(iter(geber)) if len(geber) == 1 else "",
            "seiten": "" if haupt else "seiten"}


def bau_dateien(daten: dict[str, Any], modell: str) -> list[dict[str, Any]]:
    """Die Soll-Liste eines Baus: die Dateien aller Hersteller mit dieser Größe."""
    out: list[dict[str, Any]] = []
    for baue in (daten.get("hersteller") or {}).values():
        info = baue.get(str(modell)) or {}
        out += list(info.get("dateien") or [])
    return out


def marker_pruefumme(pfad: Path) -> str:
    """Die sha256 aus dem .done-Marker neben der Datei; leer ohne Marker oder Fund."""
    marke = Path(str(pfad) + ".done")
    if not marke.is_file():
        return ""
    try:
        text = marke.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    fund = re.search(r"sha256[: ]+([0-9a-f]{64})", text)
    return fund.group(1) if fund else ""


def ordner_pruefen(daten: dict[str, Any], modell: str, ordner: str) -> dict[str, Any]:
    """Der Vorcheck für setup aus eigenem Ordner: wie die Dateien des Ordners zur
    Soll-Liste des Baus stehen — da, fehlend, abweichend (Größe und Prüfumme aus dem
    Marker, ohne die Datei zu lesen). Leeres Bild, wenn die Tabelle den Bau nicht kennt."""
    soll = bau_dateien(daten, modell)
    if not soll:
        return {}
    vorhanden: dict[str, Path] = {}
    try:
        for pfad in Path(ordner).rglob("*"):
            if pfad.is_file() and not pfad.name.startswith("."):
                vorhanden.setdefault(pfad.name.lower(), pfad)
    except OSError:
        return {}
    da, fehlt, abweichungen = 0, [], []
    for satz in soll:
        name = str(satz.get("name") or "").rsplit("/", 1)[-1]
        ort = vorhanden.get(name.lower())
        if ort is None:
            fehlt.append({"name": name, "art": str(satz.get("art") or ""),
                          "hf": str(satz.get("hf") or "")})
            continue
        da += 1
        groesse = int(satz.get("bytes") or 0)
        if groesse:
            try:
                if ort.stat().st_size != groesse:
                    abweichungen.append({"name": name, "grund": "groesse"})
                    continue
            except OSError:
                continue
        soll_summe = str(satz.get("sha256") or "")
        ist_summe = marker_pruefumme(ort)
        if soll_summe and ist_summe and soll_summe != ist_summe:
            abweichungen.append({"name": name, "grund": "pruefumme"})
    return {"da": da, "ganz": len(soll), "fehlt": fehlt, "abweichungen": abweichungen}


def abgleich(daten: dict[str, Any], modell: str, ordner: list[str]) -> dict[str, Any]:
    """Soll (Tabelle) gegen Ist (Ordnerinhalt): fehlt Pflicht, fehlt optional, weicht
    die Prüfumme ab. Die Suche findet Dateien beim Namen (Scherbenordner im HF-Pfad
    sind egal); leeres Ergebnis, wenn die Tabelle zu dem Bau nichts weiß."""
    soll = bau_dateien(daten, modell)
    if not soll:
        return {}
    vorhanden: dict[str, Path] = {}
    for grund in ordner:
        try:
            for pfad in Path(grund).rglob("*"):
                if pfad.is_file() and not pfad.name.startswith("."):
                    vorhanden.setdefault(pfad.name.lower(), pfad)
        except OSError:
            continue
    # Stratae eigene geschnittene Ansicht (`trunk40-<Bau>.gguf`, control models
    # `_is_prepared_view`): sie steht anstelle der Scherben — das Modell startet aus ihr,
    # und wer die Ansicht schneidet, darf die Scherben wegräumen (29.12.2026, Benutzer:
    # das UkisAI-Modell läuft auf trunk40, die Scherben sind von der Platte weg, und die
    # Tabelle verlangte trotzdem 57 GB zurück).
    ansicht = ("trunk40.gguf" in vorhanden
               or f"trunk40-{str(modell).lower()}.gguf" in vorhanden)
    fehlt: list[dict[str, Any]] = []
    angebote: list[dict[str, Any]] = []
    pruefsummen: list[dict[str, Any]] = []
    for satz in soll:
        name = str(satz.get("name") or "").rsplit("/", 1)[-1]
        if not name:
            continue
        art = str(satz.get("art") or "")
        ort = vorhanden.get(name.lower())
        if ort is None:
            if ansicht and art in PLICHT:
                continue
            satz_str = {"name": name, "art": art, "bytes": int(satz.get("bytes") or 0),
                        "hf": str(satz.get("hf") or ""), "tempo": art in TEMPO}
            (fehlt if art in PLICHT else angebote).append(satz_str)
            continue
        soll_summe = str(satz.get("sha256") or "")
        ist_summe = marker_pruefumme(ort)
        if soll_summe and ist_summe and soll_summe != ist_summe:
            pruefsummen.append({"name": name, "art": art, "soll": soll_summe, "ist": ist_summe})
    return {"fehlt": fehlt, "angebote": angebote, "pruefsummen": pruefsummen,
            "soll": len(soll)}
