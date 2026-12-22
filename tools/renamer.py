#!/usr/bin/env python3
"""Der Umbenenner: setzt deutsche Namen nach der Wortliste in englische um.

Grundlage ist ausschließlich `wordmap.py`: Was dort nicht steht, wird nicht umbenannt.
Der Umbenenner arbeitet in Gebieten, die einzeln laufen:

    python3 tools/renamer.py schluessel     Sprachschlüssel in Datei und Quelltext
    python3 tools/renamer.py bezeichner     Python- und JS-Bezeichner (Stufe 3)
    python3 tools/renamer.py felder         API-Felder (Stufe 4)

Bei den Sprachschlüsseln bleiben die Datenwerte stehen, weil sie keine Tuner-Wörter sind:
der Strata-Flag bei `option.…`, der Gruppenname bei `gruppe.…`, der Antwortzustand bei
`antwort.…`, die Bedingung bei `anwendung.bedingung.…` und der Klassenwert bei
`oberflaeche.klasse.…`. Sie folgen mit den API-Feldern.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wordmap  # noqa: E402

PROJEKT = Path(__file__).resolve().parent.parent
SPRACHDATEI = PROJEKT / "locales" / "en-US.json"

#: Die Präfixe der Sprachschlüssel, mit festem englischen Namen.
SCHLUESSEL_PRAEFIXE = {
    "oberflaeche": "ui",
    "gruppe": "group",
    "helfer": "helper",
    "anwendung": "apply",
    "antwort": "answer",
}

#: Die Stelle im Schlüssel, deren Segment ein Datenwert ist (bleibt, wie er heißt).
#: Strata-Flag bei `option.…`, Gruppenname bei `gruppe.…`, Antwortzustand bei
#: `antwort.…`, Bedingung bei `anwendung.bedingung.…`, Klassenwert bei `oberflaeche.klasse.…`.
DATENWERT_ZWISCHEN = {
    "anwendung": ("bedingung", "warnung"),
    "oberflaeche": ("klasse",),
    "apply": ("condition", "warning"),
    "ui": ("class",),
}


def datenwert_stelle(teile: list[str]) -> int | None:
    """Die Stelle des Datenwert-Segements, oder None, wenn keiner da ist."""
    if teile[0] == "option":
        return 1 if len(teile) > 1 else None
    if teile[0] in ("gruppe", "antwort", "group", "answer"):
        return 1 if len(teile) > 1 else None
    if len(teile) > 2 and teile[1] in DATENWERT_ZWISCHEN.get(teile[0], ()):
        if teile[2] in ("kurz", "short"):
            return 3 if len(teile) > 3 else None
        return 2
    return None

QUELLTEXTE = (
    "anwendung.py", "auto_tune.py", "katalog.py", "language.py", "messung.py",
    "optionen_extract.py", "strata_io.py", "sweep.py", "text_extract.py", "tuner.py",
    "ui/app.js", "ui/ergebnis.js", "ui/index.html", "ui/ergebnis.html",
)


def _wort_stueck(stueck: str) -> str:
    """Das englische Wort für ein Schlüsselstück, sonst das Stück selbst."""
    grund = wordmap._wortteile(stueck)
    if not grund:
        return stueck
    return "_".join(wordmap.WÖRTER[w] for w in grund)


def segment_englisch(segment: str) -> str:
    """Ein Schlüsselsegment; unbekannte Stücke bleiben stehen."""
    return "_".join(_wort_stueck(st) for st in segment.split("_") if st)


def schluessel_englisch(alt: str) -> str:
    """Der englische Schlüssel; Datenwert-Segmente bleiben, wie sie heißen."""
    teile = alt.split(".")
    daten = datenwert_stelle(teile)
    neu = []
    for stelle, segment in enumerate(teile):
        if stelle == 0:
            neu.append(SCHLUESSEL_PRAEFIXE.get(segment, segment_englisch(segment)))
        elif stelle == daten:
            neu.append(segment)
        else:
            neu.append(segment_englisch(segment))
    return ".".join(neu)


def sprachschluessel(directory: Path = SPRACHDATEI) -> list[str]:
    """Alle Schlüssel der Sprachdatei."""
    return list(json.loads(directory.read_text(encoding="utf-8")))


def schluessel(verzeichnis: Path = SPRACHDATEI) -> tuple[int, int, list[str]]:
    """Benennt die Sprachschlüssel um und zieht jeden Quelltext mit.

    Gibt die Zahl der umbenannten Schlüssel, die Zahl der Ersetzungen im Quelltext
    und die Konfliktliste zurück.
    """
    inhalt = json.loads(verzeichnis.read_text(encoding="utf-8"))
    ordner: dict[str, str] = {}
    konflikte: list[str] = []
    for schluessel_alt, text in inhalt.items():
        englisch = schluessel_englisch(schluessel_alt)
        if englisch == schluessel_alt:
            ordner[schluessel_alt] = text
            continue
        if englisch in inhalt or englisch in ordner:
            konflikte.append(f"{schluessel_alt} -> {englisch}")
        ordner[englisch] = text
    if konflikte:
        return 0, 0, konflikte
    geordnet = {k: ordner[k] for k in sorted(ordner)}
    verzeichnis.write_text(json.dumps(geordnet, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    paare = {alt: schluessel_englisch(alt) for alt in inhalt if schluessel_englisch(alt) != alt}
    gefundene = 0
    for name in QUELLTEXTE:
        pfad = PROJEKT / name
        if not pfad.is_file():
            continue
        text = pfad.read_text(encoding="utf-8")
        neu = text
        for alt, englisch in sorted(paare.items(), key=lambda paar: -len(paar[0])):
            neu, zahl = re.subn(rf"\b{re.escape(alt)}\b", englisch, neu)
            gefundene += zahl
        if neu != text:
            pfad.write_text(neu, encoding="utf-8")
    return len(paare), gefundene, []


def main() -> int:
    gebiet = sys.argv[1] if len(sys.argv) > 1 else "schluessel"
    if gebiet == "schluessel":
        anzahl, gefundene, konflikte = schluessel()
        print(f"Schlüssel umbenannt: {anzahl}, Ersetzungen im Quelltext: {gefundene}")
        for konflikt in konflikte:
            print("  Konflikt:", konflikt)
        return 1 if konflikte else 0
    print(f"gebiet unbekannt: {gebiet}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
