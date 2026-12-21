#!/usr/bin/env python3
"""Holt die deutschen Texte aus dem Quelltext in die Sprachdateien.

Das Vorgehen ist wie bei `extract_flags.py`: liesend mit `ast`, und geschrieben wird erst,
nachdem der Vorrat gezeigt wurde.

1. `funde(quelltext, datei)` sammelt jede Textstelle samt Zeile und Schlüssel.
2. `vorrat_write()` schreibt `daten/textvorrat.json` — der Beleg, was gefunden wurde.
3. `sprachdateien_write()` füllt `sprachen/de-DE.json` und legt `sprachen/en-US.json` leer vor.
4. `einbauen()` ersetzt die Texte im Quelltext durch die Schlüssel.

Reine Werte (`standard="auto"`, `regel="num>=0"`, die Schalternamen der App) bleiben im
Quelltext stehen: sie sind keine Sprache, sondern Angaben, die Strata so übernimmt.

Der Schlüssel einer Option heißt `option.<name>.<feld>`. Mehrere Optionen heißen gleich
(`--seed` für die Config und für die Anfrage, `--kv` für Qwen und NemoChonk): dann kommt
zur Unterscheidung die Klasse dazu, danach die Familie, zuletzt die Altlast-Kennung.
"""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent
SPRACHEN = PROJEKT / "sprachen"
VORRAT = PROJEKT / "daten" / "textvorrat.json"

#: Die Textfelder einer Option und der Schlüssel, den sie in der Sprachdatei bekommt.
FELDER = {
    "deutsch": "text",
    "ergebnis": "ergebnis",
    "ergebnis_lang": "ergebnis_lang",
    "standard": "standard",
    "ausserhalb": "ausserhalb",
    "herkunft": "herkunft",
    "grundwert": "grundwert",
    "regel": "regel",
}

#: Die Familienkonstanten des Katalogs, wie sie im Schlüssel stehen.
FAMILIEN = {
    "QWEN": "qwen",
    "QWEN3": "qwen3",
    "QWEN4": "qwen4",
    "NEMO": "nemochonk",
    "INKLING2": "inkling2",
    "ALLE": "qwen_dsv41",
    "ALLE_FAMILIEN": "alle",
    "DETAIL_FAMILIEN": "detail",
}

#: Ohne Familienangabe gilt die Qwen-Familie — derselbe Standard wie in `Opt.familien`.
STD_FAMILIE = "qwen"

#: Felder, deren Inhalt auch ein reiner Wert sein kann (dann bleibt er im Quelltext).
WERT_FELDER = frozenset({"standard", "regel"})

#: Deutsche Funktionswörter; jedes davon weist einen Text als Sprache aus, nicht als Wert.
DEUTSCH = frozenset({
    "die", "der", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer",
    "und", "oder", "aber", "wenn", "dann", "weil", "dass", "wie", "was", "wer", "welche",
    "dieser", "diese", "dieses", "kein", "keine", "keinem", "keinen", "nicht", "nichts",
    "aus", "bei", "beim", "mit", "nach", "ohne", "ueber", "unter", "zwischen", "von", "vom",
    "zu", "zur", "zum", "vor", "im", "in", "an", "auf", "am", "als",
    "ist", "sind", "war", "waren", "hat", "hatte", "wird", "werden", "man", "es", "selbst",
    "alles", "alle", "viel", "viele", "mehr", "weniger", "nie", "immer", "oft", "meist",
    "automatisch", "zurueck", "aktuelle", "entscheidet", "nimmt", "kostet", "moeglich",
    "laenger", "kuerzer", "schneller", "langsamer", "gleiche", "anderer", "andere",
    "pro", "standvorgabe", "vorgabe", "uebernimmt", "steht", "antwort", "antworten",
})


def _marke(angabe: str) -> str:
    """Aus `--expert-cache` wird `expert_cache`, aus `sampling.top_p` wird `sampling_top_p`."""
    geformt = re.sub(r"[^a-z0-9]+", "_", (angabe or "").strip().lower())
    return geformt.strip("_")


def _deutsch(text: str) -> bool:
    """Ist der Text Sprache? Umlaute sind sicher, reine ASCII-Werte nur mit deutschem Wort."""
    if re.search(r"[äöüßÄÖÜ]", text):
        return True
    woerter = set(re.findall(r"[a-zäöüß]+", text.lower()))
    return bool(woerter & DEUTSCH)


def _uebersetzbar(feld: str, text: str) -> bool:
    """In die Sprachdatei kommt nur, was Sprache ist — kein leerer Text, kein Wert, kein Eigenname."""
    if not text.strip():
        return False
    if feld in WERT_FELDER:
        return _deutsch(text)
    return True


def _familie(knoten: ast.AST | None) -> str:
    """Die Familie eines `familien=`-Werts; nicht auflösbare Angaben heißen `allgemein`."""
    if knoten is None:
        return STD_FAMILIE
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
        return _marke(knoten.value)
    if isinstance(knoten, (ast.Tuple, ast.List)):
        angaben = {_familie(eintrag) for eintrag in knoten.elts}
        return "alle" if len(angaben) > 1 else (angaben.pop() if angaben else STD_FAMILIE)
    return FAMILIEN.get(getattr(knoten, "id", ""), "allgemein")


def _wort(knoten: ast.AST | None) -> str:
    """Das Wort eines Textwerts, sonst `allgemein` (eine Variable, kein Wort)."""
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
        return _marke(knoten.value)
    return "allgemein"


def _fundstelle(
    finden: list[dict], knoten: ast.AST, feld: str, datei: str,
    *, name: str = "", klasse: str = "", familie: str = "", art: str = "option",
) -> None:
    """Nimmt ein wörtliches Textfeld auf, wenn es übersetzbar ist."""
    if not isinstance(knoten, ast.Constant) or not isinstance(knoten.value, str):
        return
    if not _uebersetzbar(feld, knoten.value):
        return
    finden.append({
        "art": art,
        "feld": feld,
        "name": name,
        "klasse": klasse,
        "familie": familie,
        "text": knoten.value,
        "datei": datei,
        "zeile": knoten.lineno,
        "spalte": knoten.col_offset,
        "endzeile": knoten.end_lineno,
        "endspalte": knoten.end_col_offset,
    })


def _option(knoten: ast.Call, datei: str, finden: list[dict]) -> None:
    """Die Textfelder eines `Opt(...)`-Aufrufs: `deutsch` steht an dritter Stelle."""
    name = knoten.args[0].value if knoten.args and isinstance(knoten.args[0], ast.Constant) else ""
    geformt = _marke(str(name))
    if not geformt:
        return
    klasse = _wort(knoten.args[4]) if len(knoten.args) > 4 else "allgemein"
    familie = _familie(next((kw.value for kw in knoten.keywords if kw.arg == "familien"), None))
    if len(knoten.args) > 2:
        _fundstelle(finden, knoten.args[2], "text", datei,
                    name=geformt, klasse=klasse, familie=familie)
    for kw in knoten.keywords:
        feld = FELDER.get(kw.arg or "")
        if feld:
            _fundstelle(finden, kw.value, feld, datei,
                        name=geformt, klasse=klasse, familie=familie)


def _elemente(knoten: ast.AST) -> list[ast.AST]:
    if isinstance(knoten, (ast.Tuple, ast.List)):
        return list(knoten.elts)
    return []


def _gruppen(knoten: ast.AST, datei: str, finden: list[dict]) -> None:
    """Die Tabellenzeilen der Bildschirmgruppen: Kennung, Titel, Erklärung."""
    for eintrag in _elemente(knoten):
        if not isinstance(eintrag, (ast.Tuple, ast.List)) or len(eintrag.elts) < 3:
            continue
        kennung = eintrag.elts[0]
        if not (isinstance(kennung, ast.Constant) and isinstance(kennung.value, str)):
            continue
        _fundstelle(finden, eintrag.elts[1], "titel", datei,
                    name=kennung.value, art="gruppe")
        _fundstelle(finden, eintrag.elts[2], "text", datei,
                    name=kennung.value, art="gruppe")


def _antwortklassen(knoten: ast.AST, datei: str, finden: list[dict]) -> None:
    """Die Antwortklassen: Kurztext und Langtext zu einer Klasse."""
    if not isinstance(knoten, ast.Dict):
        return
    for schluessel, wert in zip(knoten.keys, knoten.values):
        if not (isinstance(schluessel, ast.Constant) and isinstance(schluessel.value, str)):
            continue
        teile = _elemente(wert)
        if len(teile) < 2:
            continue
        _fundstelle(finden, teile[0], "kurz", datei, name=schluessel.value, art="antwort")
        _fundstelle(finden, teile[1], "lang", datei, name=schluessel.value, art="antwort")


def _zuweisung(knoten: ast.AST) -> tuple[str, ast.AST] | None:
    """Name und Wert einer Zuweisung, auch mit Typangabe (`GRUPPEN: tuple[...] = (...)`)."""
    if isinstance(knoten, ast.Assign) and knoten.targets:
        ziel = knoten.targets[0]
    elif isinstance(knoten, ast.AnnAssign):
        ziel = knoten.target
    else:
        return None
    if isinstance(ziel, ast.Name):
        return ziel.id, knoten.value
    return None


def _schluessel_vergeben(finden: list[dict]) -> None:
    """Trägt die Schlüssel ein: Grundname, und bei mehreren Texten Klasse, Familie, Altlast."""
    for fund in finden:
        if fund["art"] != "option":
            fund["schluessel"] = f"{fund['art']}.{_marke(fund['name'])}.{fund['feld']}"
    gruppen: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for fund in finden:
        if fund["art"] == "option":
            gruppen[(fund["name"], fund["feld"])].append(fund)
    for (name, feld), eintraege in gruppen.items():
        grund = f"option.{name}"
        if len({eintrag["text"] for eintrag in eintraege}) == 1:
            for eintrag in eintraege:
                eintrag["schluessel"] = f"{grund}.{feld}"
            continue
        for stufe in (
            lambda eintrag: eintrag["klasse"],
            lambda eintrag: f"{eintrag['klasse']}.{eintrag['familie']}",
            lambda eintrag: f"{eintrag['klasse']}.{eintrag['familie']}.alt",
        ):
            kontexte = {stufe(eintrag) for eintrag in eintraege}
            if len(kontexte) == len(eintraege):
                break
        for eintrag in eintraege:
            eintrag["schluessel"] = f"{grund}.{stufe(eintrag)}.{feld}"


def funde(quelltext: str, datei: str) -> list[dict]:
    """Alle übersetzbaren Textstellen einer Datei, mit Zeile und erzeugtem Schlüssel."""
    baum = ast.parse(quelltext)
    finden: list[dict] = []
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Call) and getattr(knoten.func, "id", "") == "Opt":
            _option(knoten, datei, finden)
    for knoten in ast.walk(baum):
        zuweisung = _zuweisung(knoten)
        if not zuweisung:
            continue
        name, wert = zuweisung
        if name == "GRUPPEN":
            _gruppen(wert, datei, finden)
        elif name == "ANTWORT":
            _antwortklassen(wert, datei, finden)
    _schluessel_vergeben(finden)
    return finden


def _gelesen(datei: Path) -> dict[str, str]:
    """Der Inhalt einer Sprachdatei, leer bei fehlender oder kaputter Datei."""
    try:
        inhalts = json.loads(Path(datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(inhalts, dict):
        return {}
    return {str(schluessel): str(wert) for schluessel, wert in inhalts.items()}


def sprachdateien_write(funden: list[dict], *, verzeichnis: Path | str = SPRACHEN) -> dict[str, int]:
    """Schreibt die deutsche Datei gefüllt und die englische mit leeren Werten vor.

    Vorhandene Texte beider Dateien bleiben stehen: ein zweiter Lauf ergänzt nur Neues.
    """
    ordner = Path(verzeichnis)
    ordner.mkdir(parents=True, exist_ok=True)
    grund = {fund["schluessel"]: fund["text"] for fund in funden if fund.get("schluessel")}
    zahlen: dict[str, int] = {}
    for sprache_name, gewollt in (
        ("de-DE", grund),
        ("en-US", {schluessel: "" for schluessel in grund}),
    ):
        datei = ordner / f"{sprache_name}.json"
        gemischt = _gelesen(datei)
        for schluessel, text in gewollt.items():
            gemischt.setdefault(schluessel, text)
        geordnet = {schluessel: gemischt[schluessel] for schluessel in sorted(gemischt)}
        datei.write_text(json.dumps(geordnet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        zahlen[sprache_name] = len(geordnet)
    return zahlen


def vorrat_write(funden: list[dict], *, pfad: Path | str = VORRAT) -> None:
    """Legt jede Fundstelle als Beleg ab: Schlüssel, Text, Datei und Zeile."""
    ziel = Path(pfad)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    eintraege = [
        {
            "schluessel": fund["schluessel"],
            "text": fund["text"],
            "datei": fund["datei"],
            "zeile": fund["zeile"],
        }
        for fund in funden
        if fund.get("schluessel")
    ]
    ziel.write_text(json.dumps(eintraege, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def einbauen(quelltext: str, funden: list[dict]) -> str:
    """Setzt die gefundenen Texte im Quelltext durch ihre Schlüssel ersetzt.

    Erarbeitet wird von hinten nach vorne, damit die angegebenen Zeilen und Spalten
    während des Schreibens gültig bleiben.
    """
    if not funden:
        return quelltext
    zeilen = quelltext.splitlines(keepends=True)
    reihenfolge = sorted(funden, key=lambda fund: (fund["zeile"], fund["spalte"]), reverse=True)
    for fund in reihenfolge:
        anfang = fund["zeile"] - 1
        ende = fund["endzeile"] - 1
        # ast zählt Spalten in Bytes — geschnitten wird deshalb in Bytes, nicht in Zeichen.
        anfangs_zeile = zeilen[anfang].encode("utf-8")
        end_zeile = zeilen[ende].encode("utf-8")
        zusammen = (
            anfangs_zeile[:fund["spalte"]]
            + f'"{fund["schluessel"]}"'.encode("utf-8")
            + end_zeile[fund["endspalte"]:]
        )
        zeilen[anfang] = zusammen.decode("utf-8")
        del zeilen[anfang + 1:ende + 1]
    return "".join(zeilen)


def hauptlauf(dateien: tuple[str, ...], *, schreiben: bool = False) -> int:
    """Sammelt die Texte aller genannten Dateien, legt den Vorrat ab und baut sie ein, wenn gewollt."""
    gesamt: list[dict] = []
    for datei in dateien:
        quelltext = Path(datei).read_text(encoding="utf-8")
        finden = funde(quelltext, datei)
        gesamt.extend(finden)
        print(f"{datei}: {len(finden)} Fundstellen")
        if schreiben:
            Path(datei).write_text(einbauen(quelltext, finden), encoding="utf-8")
    vorrat_write(gesamt)
    grund = sprachdateien_write(gesamt)
    print(f"Schlüssel gesamt: {len({fund['schluessel'] for fund in gesamt})}")
    print("Sprachdateien:", grund)
    return 0


if __name__ == "__main__":
    import argparse

    befehl = argparse.ArgumentParser(description="Textvorrat anlegen und Schlüssel einbauen.")
    befehl.add_argument("dateien", nargs="*", help="Queltdateien (Standard: katalog.py)")
    befehl.add_argument("--schreiben", action="store_true",
                        help="die Schlüssel in den Quelltext setzen")
    empfehlung = befehl.parse_args()
    raise SystemExit(hauptlauf(
        tuple(empfehlung.dateien) or ("katalog.py",), schreiben=empfehlung.schreiben))
