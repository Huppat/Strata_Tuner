#!/usr/bin/env python3
"""Der Prüfer: meldet, was im Quelltext noch deutsch ist.

Die vier Gebiete sind getrennt gezählt, damit die Meldung zeigt, wo die Arbeit steckt:

* Python-Bezeichner — Funktionen, Klassen, Variablen, Parameter (mit `ast` gelesen)
* Sprachschluessel — die Schlüssel in den Sprachdateien
* API-Felder — die Pfade `/api/…` und die Feldnamen, die der Helfer an die Oberfläche schickt
* Kommentare — Kommentarzeilen, Docstrings, README

Grundlage ist der Wortvorrat in `tools/wordmap.py`. Gemeldet wird nur, was dort steht:
Ein Wort, das nicht im Vorrat steht, ist keine Meldung — sonst läuft die Liste davon davon.

Rückgabe: 0, wenn nichts Deutsches mehr gefunden wird, sonst 1 mit den Zahlen je Gebiet.
"""
import ast
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wordmap

PROJEKT = pathlib.Path(__file__).resolve().parent.parent
PROJEKTEIGene = {"wordmap", "english_names", "renamer"}


def python_bezeichner():
    """Alle Bezeichner der Python-Dateien im Projektstamm."""
    namen = set()
    for weg in sorted(PROJEKT.glob("*.py")) + sorted((PROJEKT / "tools").glob("*.py")):
        if weg.name in {"english_names.py", "wordmap.py", "renamer.py"}:
            continue
        astast = ast.parse(weg.read_text(encoding="utf-8"))
        for knot in ast.walk(astast):
            if isinstance(knot, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                                  ast.Name, ast.arg, ast.Attribute)):
                for name in (getattr(knot, "name", None), getattr(knot, "id", None),
                             getattr(knot, "arg", None), getattr(knot, "attr", None)):
                    if isinstance(name, str):
                        # Der Wortvorrat selbst führt seine deutschen Namen als API:
                        # wordmap.WÖRTER, wordmap.FOLGE und wordmap._wortteile bleiben so.
                        if name in {"WÖRTER", "FOLGE", "_wortteile"}:
                            continue
                        namen.add(name)
            elif isinstance(knot, ast.keyword) and isinstance(knot.arg, str):
                namen.add(knot.arg)
    return sorted(namen)


def schirm_namen():
    """Die Namen der Schirmdateien: Klassen und IDs, data-Attribute, dataset-Zugriffe,
    CSS-Regeln und CSS-Variable. Die Felder in den JSON-Vorlagen zählen nicht mit —
    die bleiben deutsch, weil der Helfer sie so schickt."""
    namen = set()
    muster = (r'(?:class|id)="([^"]*)"', r'(?<![\w-])data-([a-z][a-z0-9-]*)',
              r"dataset\.([A-Za-z][\w]*)", r"(?m)^\s*([.#][A-Za-z][\w-]*(?:[.#][\w-]*)*)[^{}]*\{")
    for weg in sorted(p for p in (PROJEKT / "ui").iterdir() if p.suffix in {".html", ".css", ".js"}):
        text = weg.read_text(encoding="utf-8")
        for mustergruppe in muster:
            for match in re.finditer(mustergruppe, text):
                wert = next((g for g in match.groups() if g), "")
                for stueck in wert.split():
                    namen.add(stueck)
        for match in re.finditer(r"--([a-z][a-z0-9-]*)", text):
            namen.add(match.group(1))
    return sorted(namen)


def sprachschluessel():
    """Die Schlüssel aus den Sprachdateien."""
    schluessel = set()
    for weg in sorted((PROJEKT / "sprachen").glob("*.json")) + sorted((PROJEKT / "locales").glob("*.json")):
        schluessel.update(json.loads(weg.read_text(encoding="utf-8")))
    return sorted(schluessel)


def api_felder():
    """Die API-Pfade der Oberfläche und des Helfers."""
    wege = sorted(PROJEKT.glob("*.py")) + sorted((PROJEKT / "ui").glob("*.js"))
    pfade = set()
    for weg in wege:
        pfade.update(re.findall(r'"/api/([a-z0-9_/]+)"', weg.read_text(encoding="utf-8")))
    return sorted(pfade)


def kommentare():
    """Kommentarzeilen, Docstrings und README-Text."""
    texte = []
    for weg in sorted(PROJEKT.glob("*.py")) + sorted((PROJEKT / "ui").glob("*.js")):
        if weg.name in {"english_names.py", "wordmap.py", "renamer.py"}:
            continue
        text = weg.read_text(encoding="utf-8")
        texte.append(re.sub(r'"""[\s\S]*?"""|"[^"\n]*"', " ", text))
        astast = None
        if weg.suffix == ".py":
            astast = ast.parse(text)
            texte.extend(ast.get_docstring(astast) or "")
            for knot in ast.walk(astast):
                if isinstance(knot, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    texte.append(ast.get_docstring(knot) or "")
    for weg in PROJEKT.glob("*.md"):
        texte.append(weg.read_text(encoding="utf-8"))
    return " ".join(str(t) for t in texte)


def woerter(textwort):
    """Die deutschen Grundwörter, die in einem Namen oder Textsteck stehen."""
    return [w for w in (wordmap._wortteile(textwort) or []) if w in wordmap.WÖRTER]


def fugwoerter(name):
    """Die Grundwörter eines Namens: Unterstrich, Bindestrich, Punkt und ein
    Großbuchstabe sind Fugen — `config_pfad`, `ConfigPfad` und `config-pfad` zählen
    alle mit `pfad`. Ein Wort, das schon sein eigenes Ziel trägt (`start`, `text`,
    `name`), ist kein deutsches Wort und zählt nicht mit."""
    teile = []
    for stuck in re.split(r"[_\-/.\s]", name):
        for fug in re.findall(r"[A-ZÄÖÜ]?[a-zäöüß]+|[A-ZÄÖÜ]+(?![a-zäöüß])", stuck):
            teile.extend(wordmap._wortteile(fug.lower()) or [])
    return [w for w in teile if w in wordmap.WÖRTER and wordmap.WÖRTER[w] != w]


def sprach_funde():
    """Die Sprachschlüssel mit ihren deutschen Wörtern — ohne das Datenwert-Segment
    (der Flagname bei `option.…`, der Gruppenname bei `gruppe.…`, der Klassenwert bei
    `ui.class.…` und die Bedingung bei `apply.…`). Die stehen so in der Datei, weil der
    Helfer sie als Datenwerte schickt."""
    import renamer
    funde = []
    for schluessel in sprachschluessel():
        segmente = schluessel.split(".")
        stellen = renamer.datenwert_stelle(segmente)
        deutsche = []
        for nr, segment in enumerate(segmente):
            if nr == stellen:
                continue
            deutsche.extend(fugwoerter(segment))
        if deutsche:
            funde.append((schluessel, deutsche))
    return funde


def main():
    gebiete = {
        "Python-Bezeichner": [(n, fugwoerter(n)) for n in python_bezeichner()],
        "Sprachschluessel": sprach_funde(),
        "API-Felder": [(n, fugwoerter(n)) for n in api_felder()],
        "Schirm-Namen": [(n, fugwoerter(n)) for n in schirm_namen()],
    }
    kommentar_woerter = set()
    for stueck in re.findall(r"[A-Za-zäöüßÄÖÜ_]+", kommentare()):
        kommentar_woerter.update(woerter(stueck.lower()))
    gebiete["Kommentare"] = [("textwortsammlung", sorted(kommentar_woerter))]

    gesamt = 0
    for name, funde in gebiete.items():
        # Ein Name, der schon sein eigenes englisches Ziel trägt (families, FAMILIES),
        # ist keine Meldung — verglichen wird gegen das Ziel, nicht gegen das Grundwort.
        stellen = [f for f in funde if f[1] and f[0].lower().replace(".", "_").replace("/", "_") !=
                   "_".join(wordmap.WÖRTER.get(wort, wort) for wort in f[1])]
        gesamt += len(stellen)
        print(f"{name}: {len(stellen)} Stellen mit deutschen Wörtern")
        for stellenname, woerterliste in stellen[:12]:
            print(f"    {stellenname} => {' '.join(woerterliste)}")
        if len(stellen) > 12:
            print(f"    … und {len(stellen) - 12} weitere")
    print(f"gesamt: {gesamt} Stellen")
    return 0 if gesamt == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
