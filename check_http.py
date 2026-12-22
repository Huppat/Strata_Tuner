#!/usr/bin/env python3
"""check_http.py — der Verkehr zwischen Bildschirm, Helfer und Sprachdatei.

Der Schirm (ui/app.js, ui/ergebnis.js) nennt Schluessel anders als der Helfer
(tuner.py) sie liest, oder die Werte eines t()-Aufrufs passen nicht zu den
Platzhaltern der Sprachdatei: dann steht ein Satz wortwoertlich auf dem Bildschirm
oder eine Meldung faellt ganz aus. Am 22.12.2026 fand der englische Umbau genau das:
Der Bildschirm schickte `path`, der Helfer las `pfad`, und `{grund}` blieb stehen.

Dieses Pruefstueck prueft drei Paare, ohne etwas zu starten:
1. send()-Koerper und frage()-Fragezeichen gegen die Lesung des Helfers,
2. die Werte jedes t()-Aufrufs gegen die Platzhalter der Sprachdatei,
3. alle Sprachschluessel (t(), data-key) gegen den Wortschatz der Sprachdatei —
   auch die der Helferseite (language.t in den *.py-Dateien).
"""
import json
import re
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent
LANGUAGE = json.load(open(PROJEKT / "locales/en-US.json", encoding="utf-8"))

hit_place: list[str] = []


def klammer(text: str, zeiger: int) -> tuple[int, int]:
    """Anfang und Ende des Klammerpaaes, das bei `zeiger` (auf `{`) beginnt."""
    tiefe = 0
    for j in range(zeiger, len(text)):
        if text[j] == "{":
            tiefe += 1
        elif text[j] == "}":
            tiefe -= 1
            if tiefe == 0:
                return zeiger, j
    raise ValueError("keine schliessende Klammer")


def top_level_keys(literal: str) -> set[str]:
    """Die Schluessel der ersten Ebene eines JS-Objekt- oder Python-Wert-Literals."""
    keys: set[str] = set()
    tiefe = 0
    i = 1
    while i < len(literal) - 1:
        c = literal[i]
        if c in "{[(":
            tiefe += 1
        elif c in "}])":
            tiefe -= 1
        elif tiefe == 0 and (i == 1 or literal[i - 1] in "{,"):
            m = re.match(r"""\s*["']?([a-zA-Z_]\w*)["']?\s*([:},\n])""", literal[i:])
            if m:
                keys.add(m.group(1))
                i += m.end() - 1
        i += 1
    return keys


def lese_quelltexte() -> dict[str, str]:
    files = {"app.js": PROJEKT / "ui/app.js", "ergebnis.js": PROJEKT / "ui/ergebnis.js"}
    return {name: path.read_text(encoding="utf-8") for name, path in files.items()}


def read_streams(tuner: str) -> dict[str, set[str]]:
    """Route -> die Schluessel, die der Helfer dort liest (Koerper und Hilfsmethode)."""
    stroeme: dict[str, set[str]] = {}

    def funkoerper(name: str) -> str:
        beginning = tuner.index(f"def {name}")
        next_match = re.search(r"\n    def ", tuner[beginning + 10:])
        return tuner[beginning:beginning + 10 + (next_match.start() if next_match else len(tuner))]

    for m in re.finditer(r'path == "(/api/[\w/]+)":\n((?:[^\n]*\n)*?)(?=\s{4,}(?:elif path|else:))', tuner):
        route, branch = m.group(1), m.group(2)
        read = {a or b for a, b in re.findall(r'body\.get\("(\w+)"|body\["(\w+)"\]', branch)}
        read |= set(re.findall(r'frage\.get\("(\w+)"', branch))
        for helper in re.findall(r'self\.(_\w+)\(body\)', branch):
            branch2 = funkoerper(helper)
            read |= {a or b for a, b in re.findall(r'k\.get\("(\w+)"|k\["(\w+)"\]', branch2)}
        stroeme[route] = read
    return stroeme


def check_traffic(files: dict[str, str], stroeme: dict[str, set[str]]) -> None:
    by_route = {}
    for name, text in files.items():
        for m in re.finditer(r'send\("(/api/[\w/]+)",\s*\{', text):
            a, e = klammer(text, m.end() - 1)
            by_route.setdefault(m.group(1), set()).update(top_level_keys(text[a:e + 1]))
        for m in re.finditer(r'frage\("(/api/[\w/]+)\?([^"]*)', text):
            names = re.findall(r"[?&](\w+)=", m.group(2))
            if names:
                by_route.setdefault(m.group(1), set()).update(names)
    for route, gesendet in sorted(by_route.items()):
        read = stroeme.get(route)
        if read is None:
            hit_place.append(f"{route}: keine Lese-Stelle im Helfer gefunden")
            continue
        unknown = sorted(gesendet - read)
        if unknown:
            hit_place.append(f"{route}: Bildschirm sendet {unknown}, "
                               f"der Helfer liest nur {sorted(read)}")


def check_language(files: dict[str, str]) -> None:
    """t()-Werte gegen Platzhalter; alle gerufenen Schluessel im Wortschatz."""
    for name, text in files.items():
        for m in re.finditer(r'(?<![a-zA-Z_$])t\("([\w.]+)"', text):
            line = text[:m.start()].rsplit("\n", 1)[-1]
            if "//" in line:
                continue                                    # Kommentarzeile
            keys = m.group(1)
            if keys.endswith("."):                    # zusammengebaut: Praeffeld
                if not any(k.startswith(keys) for k in LANGUAGE):
                    hit_place.append(f"{name}: kein Sprachschluessel beginnt mit {keys!r}")
                continue
            template = LANGUAGE.get(keys)
            if template is None:
                hit_place.append(f"{name}: Sprachschluessel {keys} fehlt in der Datei")
                continue
            should = set(re.findall(r"\{(\w+)", template))
            aufruf: set[str] = set()
            k = re.match(r",\s*\{", text[m.end():])
            if k:
                a, e = klammer(text, m.end() + k.end() - 1)
                aufruf = top_level_keys(text[a:e + 1])
            if aufruf != should:
                hit_place.append(f"{name}: {keys}: Aufruf {sorted(aufruf) or '—'} "
                                   f"vs. Platzhalter {sorted(should) or '—'}")
    for name, text in files.items():
        for m in re.finditer(r'data-(?:title|placeholder)-key="([\w.]+)"|data-key="([\w.]+)"', text):
            keys = m.group(1) or m.group(2)
            if keys not in LANGUAGE:
                hit_place.append(f"{name}: data-key {keys} fehlt in der Datei")


def check_helper_page() -> None:
    """language.t() in den Python-Dateien: values-Dict gegen die Platzhalter."""
    for path in sorted(list(PROJEKT.glob("*.py")) + list((PROJEKT / "tools").glob("*.py"))):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r'(?:language\.t|sprache\.t|\bt)\("([\w.]+)"', text):
            aufruf: set[str] = set()
            k = re.match(r",\s*(?:values=)?\{", text[m.end():])
            if k:
                a, e = klammer(text, m.end() + k.end() - 1)
                aufruf = top_level_keys(text[a:e + 1])
            template = LANGUAGE.get(m.group(1))
            if template is None:
                continue                                    # eigene Bausteine: nicht Sprachdatei
            should = set(re.findall(r"\{(\w+)", template))
            if aufruf != should:
                hit_place.append(f"{path.name}: {m.group(1)}: values {sorted(aufruf) or '—'} "
                                   f"vs. Platzhalter {sorted(should) or '—'}")


def main() -> int:
    files = lese_quelltexte()
    for html in ("ui/index.html", "ui/ergebnis.html"):
        files[html] = (PROJEKT / html).read_text(encoding="utf-8")
    tuner = (PROJEKT / "tuner.py").read_text(encoding="utf-8")
    check_traffic({k: v for k, v in files.items() if k.endswith(".js")},
                   read_streams(tuner))
    check_language({k: v for k, v in files.items() if k.endswith((".js", ".html"))})
    check_helper_page()
    for hit in hit_place:
        print("  Fund:", hit)
    print(f"Fundstellen: {len(hit_place)}")
    return 1 if hit_place else 0


if __name__ == "__main__":
    sys.exit(main())
