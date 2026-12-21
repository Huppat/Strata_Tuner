#!/usr/bin/env python3
"""Sprache und Texte des Tuners.

Die Texte stehen in den Dateien unter `sprachen/` und nicht mehr im Quelltext.
Das Format folgt den üblichen i18n-Vorgaben:

- Schlüssel sind gepunktete Namen (`option.temperatur.text`),
- Platzhalter heißen `{name}`,
- Plural heißt `{anzahl, plural, one {ein Schlüssel} other {{anzahl} Schlüssel}}` nach ICU-Art,
- Sprachnamen sind BCP 47 (`de-DE`, `en-US`) — dasselbe Format, das der Browser sendet.

Die deutsche Datei ist die Grundfassung: unbekannte Sprachen fallen auf sie zurück.
Fehlt ein Schlüssel in einer gewählten Sprache, steht dort der Schlüssel, damit sichtbar
bleibt, was fehlt, statt dass eine halbe Seite deutsch bleibt.
"""

from __future__ import annotations

import json
from pathlib import Path

GRUNDSPRACHE = "de-DE"
VERZEICHNIS = Path(__file__).resolve().parent / "sprachen"

#: Die Sprache, in der der Helfer gerade antwortet; gesetzt pro Anfrage in `sprache_der_anfrage`.
#: Der Tuner ist ein Einzelplatzwerkzeug — ein zweiter Browser mit anderer Sprache ist ein Randfall.
AKTUELL = GRUNDSPRACHE


def aktuelle_sprache() -> str:
    """Die Sprache, die dem Helfer gerade gegeben ist."""
    return AKTUELL


def sprache_der_anfrage(*, gewaehlt: str | None = None, akzeptiert: str | None = None,
                        verzeichnis: Path | str | None = None) -> str:
    """Setzt die Sprache des Helfers auf die dieser Anfrage und gibt sie zurück."""
    global AKTUELL
    AKTUELL = sprache_bestimmen(gewaehlt=gewaehlt, akzeptiert=akzeptiert, verzeichnis=verzeichnis)
    return AKTUELL


def datei_fuer(sprache_name: str, verzeichnis: Path | str | None = None) -> Path:
    """Der Pfad zur Sprachdatei einer Sprache."""
    return Path(verzeichnis or VERZEICHNIS) / f"{sprache_name}.json"


def verfuegbare_sprachen(verzeichnis: Path | str | None = None) -> tuple[str, ...]:
    """Alle Sprachpaare, für die eine Datei im Verzeichnis liegt."""
    ordner = Path(verzeichnis or VERZEICHNIS)
    if not ordner.is_dir():
        return ()
    return tuple(sorted(pfad.stem for pfad in ordner.glob("*.json")))


def volles_sprachpaar(marke: str | None, verzeichnis: Path | str | None = None) -> str | None:
    """Bringt eine Sprachmarke auf ein vorhandenes Sprachpaar, auch über die Kurzform wie `en`."""
    marke_klein = (marke or "").strip().lower()
    if not marke_klein:
        return None
    for paar in verfuegbare_sprachen(verzeichnis):
        if paar.lower() == marke_klein or paar.split("-")[0].lower() == marke_klein:
            return paar
    return None


def akzeptierte_sprachen(header: str | None) -> list[str]:
    """Die Sprachen aus einem Accept-Language-Kopf, schwerste zuerst."""
    eintraege: list[tuple[float, str]] = []
    for abschnitt in (header or "").split(","):
        name, _, qualitaet = abschnitt.strip().partition(";")
        gewicht = 1.0
        if qualitaet:
            try:
                gewicht = float(qualitaet.partition("=")[2])
            except ValueError:
                gewicht = 0.0
        if name:
            eintraege.append((gewicht, name))
    eintraege.sort(key=lambda eintrag: -eintrag[0])
    return [name for _, name in eintraege]


def sprache_bestimmen(
    *,
    gewaehlt: str | None = None,
    akzeptiert: str | None = None,
    verzeichnis: Path | str | None = None,
) -> str:
    """Die Sprache der Seite: zuerst die gespeicherte Wahl, dann der Browser, dann Deutsch."""
    for marke in (gewaehlt, *akzeptierte_sprachen(akzeptiert)):
        paar = volles_sprachpaar(marke, verzeichnis)
        if paar:
            return paar
    return GRUNDSPRACHE


def _woerter(sprache_name: str, verzeichnis: Path | str | None = None) -> dict[str, str]:
    """Der Inhalt einer Sprachdatei als Wörterbuch, leer bei fehlender oder kaputter Datei."""
    try:
        gelesene = json.loads(datei_fuer(sprache_name, verzeichnis).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(gelesene, dict):
        return {}
    return {str(schluessel): str(wert) for schluessel, wert in gelesene.items()}


def _klammer_ende(text: str, anfang: int) -> int:
    """Die Stelle der zu `{anfang` gehörenden schließenden Klammer, sonst das Textende."""
    tiefe = 0
    for stelle in range(anfang, len(text)):
        if text[stelle] == "{":
            tiefe += 1
        elif text[stelle] == "}":
            tiefe -= 1
            if tiefe == 0:
                return stelle
    return len(text)


def _plural_formen(text: str) -> dict[str, str]:
    """Liest `one {…} other {…}` zu einem Wörterbuch der Formen."""
    formen: dict[str, str] = {}
    stelle = 0
    name = ""
    while stelle < len(text):
        if text[stelle] == "{":
            ende = _klammer_ende(text, stelle)
            formen[name.strip()] = text[stelle + 1:ende]
            stelle = ende + 1
            name = ""
        else:
            name += text[stelle]
            stelle += 1
    return formen


def _einzahlig(wert: object) -> bool:
    try:
        return float(wert) == 1  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(wert) == "1"


def _ausdruck(inhalt: str, werte: dict[str, object]) -> str:
    """Setzt einen einzelnen Ausdruck ein: `{name}` oder `{name, plural, …}`."""
    name, _, rest = inhalt.partition(",")
    name = name.strip()
    if not rest:
        wert = werte.get(name)
        return "{" + inhalt + "}" if wert is None else str(wert)
    art, _, zweige = rest.partition(",")
    if art.strip() != "plural":
        return "{" + inhalt + "}"
    formen = _plural_formen(zweige)
    form = "one" if _einzahlig(werte.get(name)) else "other"
    zweig = formen.get(form, formen.get("other", ""))
    return _einsetzen(zweig, werte)


def _folge(text: str, stelle: int, werte: dict[str, object]) -> tuple[str, int]:
    """Arbeitet Text bis zur schließenden Klammer oder zum Ende durch."""
    teile: list[str] = []
    while stelle < len(text) and text[stelle] != "}":
        if text[stelle] == "{":
            ende = _klammer_ende(text, stelle)
            teile.append(_ausdruck(text[stelle + 1:ende], werte))
            stelle = ende + 1
        else:
            teile.append(text[stelle])
            stelle += 1
    return "".join(teile), stelle


def _einsetzen(text: str, werte: dict[str, object]) -> str:
    """Ersetzt die Platzhalter eines Textes durch die gegebenen Werte."""
    if "{" not in text:
        return text
    return _folge(text, 0, werte)[0]


def t(schluessel: str, *, sprache_name: str | None = None, verzeichnis: Path | str | None = None,
      werte: dict[str, object] | None = None, **platzhalter: object) -> str:
    """Der Text eines Schlüssels in der gewählten Sprache, mit eingesetzten Platzhaltern."""
    paar = volles_sprachpaar(sprache_name or AKTUELL, verzeichnis) or GRUNDSPRACHE
    text = _woerter(paar, verzeichnis).get(schluessel)
    if not (text or "").strip():
        return schluessel
    return _einsetzen(text, {**(werte or {}), **platzhalter})


def wortschatz(sprache_name: str | None = None, *, verzeichnis: Path | str | None = None) -> dict[str, str]:
    """Alle Texte einer Sprache als flaches Wörterbuch, leere Texte ausgelassen."""
    paar = volles_sprachpaar(sprache_name or AKTUELL, verzeichnis) or GRUNDSPRACHE
    return {
        schluessel: text
        for schluessel, text in sorted(_woerter(paar, verzeichnis).items())
        if (text or "").strip()
    }


def fehlende_schluessel(sprache_name: str, *, verzeichnis: Path | str | None = None) -> list[str]:
    """Die Schlüssel der Grundfassung, die einer Sprache fehlen oder bei ihr leer sind."""
    paar = volles_sprachpaar(sprache_name, verzeichnis)
    if paar is None or paar == GRUNDSPRACHE:
        return []
    eigene = _woerter(paar, verzeichnis)
    return sorted(
        schluessel
        for schluessel in _woerter(GRUNDSPRACHE, verzeichnis)
        if not (eigene.get(schluessel) or "").strip()
    )


def pruefen(*, verzeichnis: Path | str | None = None) -> dict[str, list[str]]:
    """Pro Sprache die fehlenden Schlüssel, die Grundfassung selbst ausgenommen."""
    return {
        paar: fehlende_schluessel(paar, verzeichnis=verzeichnis)
        for paar in verfuegbare_sprachen(verzeichnis)
        if paar != GRUNDSPRACHE
    }
