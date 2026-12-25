#!/usr/bin/env python3
"""Holt die deutschen Texte aus dem Quelltext in die Sprachdateien.

Das Vorgehen ist wie bei `extract_flags.py`: liesend mit `ast`, und geschrieben wird erst,
nachdem der Vorrat gezeigt wurde.

1. `funde(quelltext, datei)` sammelt jede Textstelle samt Zeile und Schlüssel.
2. `vorrat_write()` schreibt `daten/textvorrat.json` — der Beleg, was gefunden wurde.
3. `sprachdateien_write()` füllt `locales/en-US.json`.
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
LANGUAGES = PROJEKT / "locales"
STORE = PROJEKT / "daten" / "textvorrat.json"

#: Die Textfelder einer Option und der Schlüssel, den sie in der Sprachdatei bekommt.
FIELDS = {
    "deutsch": "text",
    "ergebnis": "result",
    "ergebnis_lang": "result_long",
    "standard": "default",
    "ausserhalb": "outside",
    "herkunft": "origin",
    "grundwert": "base_value",
    "regel": "rule",
}

#: Die Familienkonstanten des Katalogs, wie sie im Schlüssel stehen.
FAMILIES = {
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
STD_FAMILY = "qwen"

#: Felder, deren Inhalt auch ein reiner Wert sein kann (dann bleibt er im Quelltext).
VALUE_FIELDS = frozenset({"default", "rule"})   # die Schlüsselenden der Wertfelder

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


def _mark(statement: str) -> str:
    """Aus `--expert-cache` wird `expert_cache`, aus `sampling.top_p` wird `sampling_top_p`."""
    formed = re.sub(r"[^a-z0-9]+", "_", (statement or "").strip().lower())
    return formed.strip("_")


def _deutsch(text: str) -> bool:
    """Ist der Text Sprache? Umlaute sind sicher, reine ASCII-Werte nur mit deutschem Wort."""
    if re.search(r"[äöüßÄÖÜ]", text):
        return True
    words = set(re.findall(r"[a-zäöüß]+", text.lower()))
    return bool(words & DEUTSCH)


def _translatable(field: str, text: str) -> bool:
    """In die Sprachdatei kommt nur, was Sprache ist — kein leerer Text, kein Wert, kein Eigenname."""
    if not text.strip():
        return False
    if field in VALUE_FIELDS:
        return _deutsch(text)
    return True


def _family(nodes: ast.AST | None) -> str:
    """Die Familie eines `familien=`-Werts; nicht auflösbare Angaben heißen `allgemein`."""
    if nodes is None:
        return STD_FAMILY
    if isinstance(nodes, ast.Constant) and isinstance(nodes.value, str):
        return _mark(nodes.value)
    if isinstance(nodes, (ast.Tuple, ast.List)):
        statements = {_family(entry) for entry in nodes.elts}
        return "alle" if len(statements) > 1 else (statements.pop() if statements else STD_FAMILY)
    return FAMILIES.get(getattr(nodes, "id", ""), "allgemein")


def _word(nodes: ast.AST | None) -> str:
    """Das Wort eines Textwerts, sonst `allgemein` (eine Variable, kein Wort)."""
    if isinstance(nodes, ast.Constant) and isinstance(nodes.value, str):
        return _mark(nodes.value)
    return "allgemein"


def _hit_index(
    finden: list[dict], nodes: ast.AST, field: str, file: str,
    *, name: str = "", class_name: str = "", family: str = "", art: str = "option",
) -> None:
    """Nimmt ein wörtliches Textfeld auf, wenn es übersetzbar ist."""
    if not isinstance(nodes, ast.Constant) or not isinstance(nodes.value, str):
        return
    if not _translatable(field, nodes.value):
        return
    finden.append({
        "art": art,
        "feld": field,
        "name": name,
        "klasse": class_name,
        "familie": family,
        "text": nodes.value,
        "datei": file,
        "zeile": nodes.lineno,
        "spalte": nodes.col_offset,
        "endzeile": nodes.end_lineno,
        "endspalte": nodes.end_col_offset,
    })


def _option(nodes: ast.Call, file: str, finden: list[dict]) -> None:
    """Die Textfelder eines `Opt(...)`-Aufrufs: `deutsch` steht an dritter Stelle."""
    name = nodes.args[0].value if nodes.args and isinstance(nodes.args[0], ast.Constant) else ""
    formed = _mark(str(name))
    if not formed:
        return
    class_name = _word(nodes.args[4]) if len(nodes.args) > 4 else "allgemein"
    family = _family(next((kw.value for kw in nodes.keywords if kw.arg == "familien"), None))
    if len(nodes.args) > 2:
        _hit_index(finden, nodes.args[2], "text", file,
                    name=formed, class_name=class_name, family=family)
    for kw in nodes.keywords:
        field = FIELDS.get(kw.arg or "")
        if field:
            _hit_index(finden, kw.value, field, file,
                        name=formed, class_name=class_name, family=family)


def _elemente(nodes: ast.AST) -> list[ast.AST]:
    if isinstance(nodes, (ast.Tuple, ast.List)):
        return list(nodes.elts)
    return []


def _groups(nodes: ast.AST, file: str, finden: list[dict]) -> None:
    """Die Tabellenzeilen der Bildschirmgruppen: Kennung, Titel, Erklärung."""
    for entry in _elemente(nodes):
        if not isinstance(entry, (ast.Tuple, ast.List)) or len(entry.elts) < 3:
            continue
        identifier = entry.elts[0]
        if not (isinstance(identifier, ast.Constant) and isinstance(identifier.value, str)):
            continue
        _hit_index(finden, entry.elts[1], "titel", file,
                    name=identifier.value, art="gruppe")
        _hit_index(finden, entry.elts[2], "text", file,
                    name=identifier.value, art="gruppe")


def _answer_classes(nodes: ast.AST, file: str, finden: list[dict]) -> None:
    """Die Antwortklassen: Kurztext und Langtext zu einer Klasse."""
    if not isinstance(nodes, ast.Dict):
        return
    for keys, value in zip(nodes.keys, nodes.values):
        if not (isinstance(keys, ast.Constant) and isinstance(keys.value, str)):
            continue
        parts = _elemente(value)
        if len(parts) < 2:
            continue
        _hit_index(finden, parts[0], "kurz", file, name=keys.value, art="antwort")
        _hit_index(finden, parts[1], "lang", file, name=keys.value, art="antwort")


def _assignment(nodes: ast.AST) -> tuple[str, ast.AST] | None:
    """Name und Wert einer Zuweisung, auch mit Typangabe (`GRUPPEN: tuple[...] = (...)`)."""
    if isinstance(nodes, ast.Assign) and nodes.targets:
        target = nodes.targets[0]
    elif isinstance(nodes, ast.AnnAssign):
        target = nodes.target
    else:
        return None
    if isinstance(target, ast.Name):
        return target.id, nodes.value
    return None


def _keys_given(finden: list[dict]) -> None:
    """Trägt die Schlüssel ein: Grundname, und bei mehreren Texten Klasse, Familie, Altlast."""
    for hit in finden:
        if hit["art"] != "option":
            hit["schluessel"] = f"{hit['art']}.{_mark(hit['name'])}.{hit['feld']}"
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for hit in finden:
        if hit["art"] == "option":
            groups[(hit["name"], hit["feld"])].append(hit)
    for (name, field), entries in groups.items():
        reason = f"option.{name}"
        if len({entry["text"] for entry in entries}) == 1:
            for entry in entries:
                entry["schluessel"] = f"{reason}.{field}"
            continue
        for stage in (
            lambda entry: entry["klasse"],
            lambda entry: f"{entry['klasse']}.{entry['familie']}",
            lambda entry: f"{entry['klasse']}.{entry['familie']}.alt",
        ):
            contexts = {stage(entry) for entry in entries}
            if len(contexts) == len(entries):
                break
        for entry in entries:
            entry["schluessel"] = f"{reason}.{stage(entry)}.{field}"


def findings(quelltext: str, file: str) -> list[dict]:
    """Alle übersetzbaren Textstellen einer Datei, mit Zeile und erzeugtem Schlüssel."""
    baum = ast.parse(quelltext)
    finden: list[dict] = []
    for nodes in ast.walk(baum):
        if isinstance(nodes, ast.Call) and getattr(nodes.func, "id", "") == "Opt":
            _option(nodes, file, finden)
    for nodes in ast.walk(baum):
        assignment = _assignment(nodes)
        if not assignment:
            continue
        name, value = assignment
        if name == "GRUPPEN":
            _groups(value, file, finden)
        elif name == "ANTWORT":
            _answer_classes(value, file, finden)
    _keys_given(finden)
    return finden


def _read(file: Path) -> dict[str, str]:
    """Der Inhalt einer Sprachdatei, leer bei fehlender oder kaputter Datei."""
    try:
        contents = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(contents, dict):
        return {}
    return {str(keys): str(value) for keys, value in contents.items()}


def language_files_write(discovered: list[dict], *, directory: Path | str = LANGUAGES) -> dict[str, int]:
    """Schreibt die Sprachdatei mit den gefundenen Texten.

    Vorhandene Texte bleiben stehen: ein zweiter Lauf ergänzt nur Neues.
    """
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    reason = {hit["schluessel"]: hit["text"] for hit in discovered if hit.get("schluessel")}
    numbers: dict[str, int] = {}
    for language_name, wanted in (("en-US", reason),):
        file = folder / f"{language_name}.json"
        mixed = _read(file)
        for keys, text in wanted.items():
            mixed.setdefault(keys, text)
        ordered = {keys: mixed[keys] for keys in sorted(mixed)}
        file.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        numbers[language_name] = len(ordered)
    return numbers


def store_write(discovered: list[dict], *, path: Path | str = STORE) -> None:
    """Legt jede Fundstelle als Beleg ab: Schlüssel, Text, Datei und Zeile."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    entries = [
        {
            "schluessel": hit["schluessel"],
            "text": hit["text"],
            "datei": hit["datei"],
            "zeile": hit["zeile"],
        }
        for hit in discovered
        if hit.get("schluessel")
    ]
    target.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_in(quelltext: str, discovered: list[dict]) -> str:
    """Setzt die gefundenen Texte im Quelltext durch ihre Schlüssel ersetzt.

    Erarbeitet wird von hinten nach vorne, damit die angegebenen Zeilen und Spalten
    während des Schreibens gültig bleiben.
    """
    if not discovered:
        return quelltext
    lines = quelltext.splitlines(keepends=True)
    order = sorted(discovered, key=lambda hit: (hit["zeile"], hit["spalte"]), reverse=True)
    for hit in order:
        beginning = hit["zeile"] - 1
        end = hit["endzeile"] - 1
        # ast zählt Spalten in Bytes — geschnitten wird deshalb in Bytes, nicht in Zeichen.
        beginning_line = lines[beginning].encode("utf-8")
        end_line = lines[end].encode("utf-8")
        together = (
            beginning_line[:hit["spalte"]]
            + f'"{hit["schluessel"]}"'.encode("utf-8")
            + end_line[hit["endspalte"]:]
        )
        lines[beginning] = together.decode("utf-8")
        del lines[beginning + 1:end + 1]
    return "".join(lines)


def hauptlauf(files: tuple[str, ...], *, write: bool = False) -> int:
    """Sammelt die Texte aller genannten Dateien, legt den Vorrat ab und baut sie ein, wenn gewollt."""
    whole: list[dict] = []
    for file in files:
        quelltext = Path(file).read_text(encoding="utf-8")
        finden = findings(quelltext, file)
        whole.extend(finden)
        print(f"{file}: {len(finden)} Fundstellen")
        if write:
            Path(file).write_text(build_in(quelltext, finden), encoding="utf-8")
    store_write(whole)
    reason = language_files_write(whole)
    print(f"Schlüssel gesamt: {len({hit['schluessel'] for hit in whole})}")
    print("Sprachdateien:", reason)
    return 0


if __name__ == "__main__":
    import argparse

    command = argparse.ArgumentParser(description="Textvorrat anlegen und Schlüssel einbauen.")
    command.add_argument("dateien", nargs="*", help="Queltdateien (Standard: catalog.py)")
    command.add_argument("--schreiben", action="store_true",
                        help="die Schlüssel in den Quelltext setzen")
    advice = command.parse_args()
    raise SystemExit(hauptlauf(
        tuple(advice.dateien) or ("catalog.py",), write=advice.schreiben))
