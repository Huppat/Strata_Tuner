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


def laden(familie: str) -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON; leer, wenn es die Familie nicht gibt."""
    pfad = familien_datei(familie)
    if pfad is None:
        return {}
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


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
