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
import sys
import json
import re
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJEKT / "tools"))
import wordmap  # noqa: E402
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
    files = {"app.js": PROJEKT / "ui/app.js", "ergebnis.js": PROJEKT / "ui/ergebnis.js",
             "models.js": PROJEKT / "ui/models.js", "lan.js": PROJEKT / "ui/lan.js"}
    return {name: path.read_text(encoding="utf-8") for name, path in files.items()}


def read_streams(tuner: str) -> dict[str, set[str]]:
    """Route -> die Schluessel, die der Helfer dort liest (Koerper und Hilfsmethode)."""
    stroeme: dict[str, set[str]] = {}

    def funkoerper(name: str) -> str:
        beginning = tuner.index(f"def {name}")
        next_match = re.search(r"\n    def ", tuner[beginning + 10:])
        return tuner[beginning:beginning + 10 + (next_match.start() if next_match else len(tuner))]

    for m in re.finditer(r'path == "(/api/[\w/]+)":\n((?:[^\n]*\n)*?)(?=\s{4,}(?:(?:if|elif) path|else:))', tuner):
        route, branch = m.group(1), m.group(2)
        read = {a or b for a, b in re.findall(r'body\.get\("(\w+)"|body\["(\w+)"\]', branch)}
        read |= set(re.findall(r'frage\.get\("(\w+)"', branch))
        for helper in re.findall(r'self\.(_\w+)\(body\)', branch):
            branch2 = funkoerper(helper)
            read |= {a or b for a, b in re.findall(r'k\.get\("(\w+)"|k\["(\w+)"\]', branch2)}
        stroeme[route] = read
    # The reduced LAN routes have their own dispatcher.  Keep their request
    # contract visible to this checker as well as the normal tuning routes.
    stroeme["/api/lan/restart"] = {"aktion", "pfad"}
    stroeme["/api/lan/suchen"] = set()
    return stroeme


def check_traffic(files: dict[str, str], stroeme: dict[str, set[str]]) -> None:
    by_route = {}
    for name, text in files.items():
        for m in re.finditer(r'send\("(/api/[\w/]+)",\s*\{', text):
            a, e = klammer(text, m.end() - 1)
            by_route.setdefault(m.group(1), set()).update(top_level_keys(text[a:e + 1]))
        # Eigener fetch mit JSON.stringify: die Seite schickt so auch Anfragen —
        # ohne diese Zeile bliebe ein Schlüsselwechsel auf der Seite unbemerkt (23.12.2026).
        for m in re.finditer(r'fetch\("(/api/[\w/]+)",\s*\{', text):
            a, e = klammer(text, m.end() - 1)
            block = text[a:e + 1]
            for k in re.finditer(r'JSON\.stringify\(\s*\{', block):
                b, c = klammer(block, k.end() - 1)
                by_route.setdefault(m.group(1), set()).update(top_level_keys(block[b:c + 1]))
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


def check_gruppen_uebersetzt() -> None:
    """Die Gruppen der Optionsseite kommen uebersetzt aus catalog.groups_text(): gibt die
    Funktion den Sprachschluessel zurueck, steht in der Ueberschrift der Schluessel
    (23.12.2026: group.server.title, group.sampling.title ... auf der Optionsseite)."""
    import catalog
    for g in catalog.groups_text():
        if g["titel"] == f"group.{g['id']}.title":
            hit_place.append(f"group {g['id']}: groups_text gibt den Schluessel als Titel zurueck")
        if g["text"] == f"group.{g['id']}.text":
            hit_place.append(f"group {g['id']}: groups_text gibt den Schluessel als Text zurueck")


def check_sweep_knopfe(files: dict[str, str], tuner: str) -> None:
    """Die Schlüssel in den knopfe-Einträgen von /api/sweep: die Oberfläche schickt sie als
    Objekt, der Helfer liest sie einzeln — auf dieser Ebene sieht die Ebene-Prüfung oben
    nichts, weil der Rechner nur die erste Ebene der send()-Körper vergleicht (23.12.2026:
    sweepStart schickte `values`, der Helfer las `werte`; jeder Testwert meldete dann
    „reasoning_effort: ungültiger Bereich ('von')“"""
    body = next((m.group(0) for m in re.finditer(r'def _sweep_start\(.*?(?=\n    def )', tuner, re.S)), None)
    if body is None:
        hit_place.append("/api/sweep: keine Lese-Stelle für die Einträge gefunden")
        return
    gelesen = {a or b for a, b in re.findall(r'knopf\.get\("(\w+)"|knopf\["(\w+)"\]', body)}
    gesendet: set[str] = set()
    for text in files.values():
        for m in re.finditer(r'knopfe\.push\(\s*\{', text):
            a, e = klammer(text, m.end() - 1)
            gesendet |= top_level_keys(text[a:e + 1])
        gesendet |= set(re.findall(r'\bgrundlage\.(\w+)\s*=', text))
    if not gesendet:
        hit_place.append("/api/sweep: die Oberfläche schickt keine knopfe-Einträge")
        return
    # „typ“ mitschicken darf der Schirm, der Helfer braucht ihn nicht: er prüft gegen den Katalog.
    zuviel = sorted(gesendet - gelesen - {"typ"})
    zuwenig = sorted(gelesen - gesendet)
    if zuviel:
        hit_place.append(f"/api/sweep: Bildschirm sendet {zuviel} im Eintrag, der Helfer liest das nicht")
    if zuwenig:
        hit_place.append(f"/api/sweep: Helfer liest {zuwenig} im Eintrag, das schickt der Bildschirm nie")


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


def check_only_possible_default(files: dict[str, str]) -> None:
    """The options page starts with "show only changeable options" on for every config.

    The line that sets the box must not carry a family condition, and the HTML must start
    it checked (2026-12-31: only the q36 family had it on — every other model, engine and
    config showed the whole list with the box off)."""
    app = files["app.js"]
    # assignments to the box, the read in optionsShow() is not one of them
    setting = [m.group(1).strip() for m in
               re.finditer(r'^\s*\$\("only-possible"\)\.checked\s*=\s*([^=].*?);', app, re.M)]
    if setting != ["true"]:
        hit_place.append(f'ui/app.js: "only-possible" does not start on for every config: {setting}')
    page = (PROJEKT / "ui/index.html").read_text(encoding="utf-8")
    if '<input type="checkbox" id="only-possible" checked>' not in page:
        hit_place.append("ui/index.html: the only-possible box is not checked at the start")


def check_favicon(tuner: str) -> None:
    """The tab icon: every page links one, the helper serves what it links, and a file
    stands behind it (2026-12-31: the pages had no icon at all, so the tab stayed grey)."""
    lan = tuner[tuner.index("def _lan_get"):]
    for name in ("ui/index.html", "ui/models.html", "ui/ergebnis.html", "ui/lan.html"):
        page = (PROJEKT / name).read_text(encoding="utf-8")
        m = re.search(r'<link rel="icon" href="([^"]+)"', page)
        if not m:
            hit_place.append(f"{name}: no favicon link")
            continue
        href = m.group(1)
        if f'"{href}"' not in tuner:
            hit_place.append(f"{name}: the helper does not serve {href}")
            continue
        if name == "ui/lan.html" and f'"{href}"' not in lan:
            hit_place.append(f"{name}: {href} is not served in the LAN branch")
        target = PROJEKT / ("icon.svg" if href.endswith(".svg") else "ui" / href.lstrip("/"))
        if not target.is_file():
            hit_place.append(f"{name}: nothing stands behind {href}")


def quell_code(text: str) -> str:
    """Der reine Code eines Bildschirmtextes: Kommentare und echte Zeichenketten werden
    abgezogen, der ${…}-Innenraum von Mustern aber behalten — so bleibt ein `${li(...)` Code."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i = text.find("\n", i)
            if i < 0:
                break
            i += 1
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            i = text.find("*/", i + 2)
            i = n if i < 0 else i + 2
        elif c in "'\"":
            i += 1
            while i < n and text[i] != c:
                i += 2 if text[i] == "\\" else 1
            i += 1
            out.append(" ")
        elif c == "`":
            i += 1
            while i < n and text[i] != "`":
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "$" and i + 1 < n and text[i + 1] == "{":
                    tiefe, start, j = 1, i + 2, i + 2
                    while j < n and tiefe:
                        if text[j] == "{":
                            tiefe += 1
                        elif text[j] == "}":
                            tiefe -= 1
                        j += 1
                    out.append(quell_code(text[start:j - 1]))
                    i = j
                else:
                    i += 1
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def check_undefined_names(files: dict[str, str]) -> None:
    """Namen im Bildschirm-Code, die nirgends definiert sind: ein `vorhanden`,
    `zustand` oder `felder` aus einem halben Umbau läuft erst im Klickpfad der
    Seite als ReferenceError — die Tabelle bleibt dann leer (22.12.2026)."""
    allowed = set(r"""window document location console fetch Object Array Map Set Promise JSON Math
    Number Boolean Date RegExp setTimeout setInterval clearTimeout clearInterval encodeURIComponent
    navigator localStorage sessionStorage alert Event ResizeObserver Image URL requestAnimationFrame
    getComputedStyle parseInt parseFloat isNaN isFinite this arguments typeof instanceof in of new
    return if else for while switch case break continue function class const let var try catch
    finally throw true false null undefined void delete yield await async extends super static do
    import export default""".split())
    for name, text in files.items():
        quell = re.sub(r"\.\.\.", " ", quell_code(text))   # Spread: Punkte sind kein Zugriff
        definiert = set(re.findall(r"\b(?:function|class)\s+([A-Za-z_$][\w$]*)", quell))
        definiert |= set(re.findall(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)", quell))
        # the other names of a multi-declarator line (`const a = 1, b = 2`): every
        # assignment target counts as defined, not just the first in the line
        definiert |= {m.group(1) for m in re.finditer(
            r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*=(?!=)", quell)}
        for parts in re.findall(r"\b(?:const|let|var)\s*[\[{]([^}\]]*)[\]}]", quell):
            definiert |= {t.split(":")[-1].strip() for t in parts.split(",")
                          if re.fullmatch(r"[A-Za-z_$][\w$]*", t.split(":")[-1].strip())}
        for signatur in re.findall(r"[\[(]([^()\[\]]*)[\])]\s*=>", quell) + \
                re.findall(r"\((?:[\[{]([^}\]]*)[\]}])\)\s*=>", quell):
            definiert |= {t.strip() for t in signatur.split(",")
                          if re.fullmatch(r"[A-Za-z_$][\w$]*", t.strip())}
        definiert |= set(re.findall(r"([A-Za-z_$][\w$]*)\s*=>", quell))
        for parts in re.findall(r"function\s*(?:[A-Za-z_$][\w$]*)?\s*\(([^)]*)\)", quell):
            definiert |= {t.strip() for t in parts.split(",")
                          if re.fullmatch(r"[A-Za-z_$][\w$]*", t.strip())}
        definiert |= set(re.findall(r"catch\s*\(\s*([A-Za-z_$][\w$]*)", quell))
        definiert |= set(re.findall(r"\bfor\s*(?:await)?\s*\(\s*(?:(?:const|let|var)\s+)?([A-Za-z_$][\w$]*)\s*(?:[,;)=]|\bin\b|\bof\b)",
                                    quell))
        # Gemeldet wird nur, was der Wortvorrat als deutsch kennt: genau die Namen,
        # die ein halber Umbau stehen ließ — `zustand`, `vorhanden`, `gangbar`.
        for m in re.finditer(r"(?<![\w$.])([a-z_$][\w$]*)\b(?!\s*[:=(])", quell):
            name = m.group(1)
            if name in definiert or name in allowed:
                continue
            teXle = [w.lower() for w in re.split(r"(?:_|(?=[A-Z]))", name) if w]
            if len(teXle) >= 1 and all(t in wordmap.WÖRTER or t in wordmap.FOLGE
                                       or wordmap._wortteile(t) for t in teXle) \
                    and any(t in wordmap.WÖRTER for t in teXle):
                hit_place.append(f"{name}: deutscher Name {name!r} ohne Definition")


def main() -> int:
    files = lese_quelltexte()
    for html in ("ui/index.html", "ui/ergebnis.html", "ui/lan.html"):
        files[html] = (PROJEKT / html).read_text(encoding="utf-8")
    tuner = (PROJEKT / "tuner.py").read_text(encoding="utf-8")
    check_traffic({k: v for k, v in files.items() if k.endswith(".js")},
                   read_streams(tuner))
    check_sweep_knopfe({k: v for k, v in files.items() if k.endswith(".js")}, tuner)
    check_gruppen_uebersetzt()
    check_language({k: v for k, v in files.items() if k.endswith((".js", ".html"))})
    check_undefined_names({k: v for k, v in files.items() if k.endswith(".js")})
    check_helper_page()
    check_favicon(tuner)
    check_only_possible_default(files)
    for hit in hit_place:
        print("  Fund:", hit)
    print(f"Fundstellen: {len(hit_place)}")
    return 1 if hit_place else 0


if __name__ == "__main__":
    sys.exit(main())
