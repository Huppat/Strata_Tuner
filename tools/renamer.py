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

import ast
import builtins
import io
import json
import keyword
import re
import sys
import tokenize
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
    "usage.py", "auto_tune.py", "catalog.py", "language.py", "measure.py",
    "options_extract.py", "strata_io.py", "sweep.py", "text_extract.py", "tuner.py",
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


#: wordmap, Prüfer und Umbenenner selbst bleiben deutsch — der Prüfer nennt sie ausgenommen.
AUSGENOMMEN = {"wordmap.py", "english_names.py", "renamer.py"}

#: Ziele, die nie vergeben werden: reservierte Wörter und die eingebauten Namen.
#: Ein `alle => all` würde z. B. die eingebaute Funktion `all` im selben Modul verdecken.
RESERVIERT = set(keyword.kwlist) | set(dir(builtins))


#: Einzelne Namen, die der Wortschatz nicht sauber baut: Prüfsatz-Namen mit einem
#: Tippfehler im Grundwort, und die englischen Besitzfäden („familie_der_config").
#: Sie geben das Ziel vor; der Rest der Namen folgt dem Wortvorrat.
NAMEN_ZIELE = {
    "auraumen_gibt_die_Config_zurueck": "clean_returns_the_config",
    "live_Kandidaten_gehen_in_die_Anfage": "live_candidates_go_into_the_request",
    "lauf_stand_und_bildschirm_gleich_namig": "run_state_and_screen_same_names",
    "optionstabelle_einer_Anderen_Fassung": "option_table_of_other_version",
    "portfreigabe_haelt_das_Terminal_an": "port_release_keeps_the_terminal_up",
    "options_liste_kennt_die_Übernahme": "options_list_knows_the_apply",
    "gewinner_stehen_in_der_Gruppe": "winners_stand_in_the_group",
    "grund_option_geht_nicht_in_die_Config": "base_option_goes_not_into_the_config",
    "anwenden_startet_mit_der_config": "apply_starts_with_the_config",
    "neustart_nimmt_die_Config_Datei": "restart_takes_the_config_file",
    "neustart_macht_den_Port_frei": "restart_makes_the_port_free",
    "vorgaben_aus_config_und_Chatdatei": "defaults_from_config_and_chat_file",
    "gesetzes": "combined_values",
    "winners_stand_in_the_group": "winners_end_up_in_the_group",
    "tabellen_auf_der_platte": "tables_on_the_disk",
    "textwert_aus_der_Liste": "text_value_from_the_list",
    "aktuelle_einstellung_aus_den_chat_vorgaben": "current_setting_from_the_chat_defaults",
    "arbeiter_auf_port_erkennt_das_Terminal": "worker_on_port_recognizes_the_terminal",
    "arbeiter_sucht_ohne_Optionsfall": "worker_searches_without_option_case",
    "vorhanden_im_skript": "present_in_the_script",
    "_Chat_Vorgaben": "_ChatDefaults",
    "_familie_der_config": "_family_of_config",
    "familie_der_config": "family_of_config",
    "backend_der_config": "backend_of_config",
    "flags_der_engine": "flags_of_engine",
    "die_config": "the_config",
    "warte_auf_bereit": "wait_for_ready",
    "warte_auf_leere_engine": "wait_for_empty_engine",
    "speicher_aus_protokoll": "memory_from_log",
}


def bezeichner_im_wortvorrat(name: str) -> str | None:
    """Das englische Ziel eines Bezeichners, mit Vorsilbe und Schreibweise; None, wenn der
    Wortvorrat das Wort nicht ganz deckt oder das Ziel reserviert ist.

    Gefugt wird an jedem Unterstrich und an jedem Großbuchstaben: `config_pfad` zerfällt in
    `config` und `pfad`, `AutoLauf` in `Auto` und `Lauf`. Ein Stück, das nicht im Wortvorrat
    steht, lässt den Namen unangetastet; Fachwörter aus `wordmap.FOLGE` bleiben, wie sie heißen
    (22.12.2026: vorher las der Umbenenner nur das ganze Wort, und jede gefugte Name blieb deutsch).
    """
    if name.startswith("__") and name.endswith("__"):
        return None                                       # Dunder bleiben stehen
    if name in NAMEN_ZIELE:
        return NAMEN_ZIELE[name]
    vorsilbe = ""
    grund = name
    while grund.startswith("_"):
        vorsilbe += "_"
        grund = grund[1:]
    if not grund or grund in keyword.kwlist:
        return None
    fugung = "_" in grund or grund.isupper()
    fugen = []
    for stueck in grund.split("_"):
        einzeln = re.findall(r"[A-ZÄÖÜ]?[a-zäöüß]+|[A-ZÄÖÜ]+(?![a-zäöüß])", stueck)
        if not einzeln or "".join(einzeln).lower() != stueck.lower():
            return None                                  # Zahl oder Zeichen im Stück
        fugen.extend(einzeln)
    neue: list[str] = []
    fugen = fugen if fugen else [grund]
    for einzeln in fugen:
        wort = einzeln.lower()
        if wort in wordmap.WÖRTER:
            neue.extend(wordmap.WÖRTER[wort].split("_"))
        elif wort in wordmap.FOLGE:
            neue.append(einzeln)                     # Fachwort: bleibt, wie es heißt
        else:
            zerlegung = wordmap._wortteile(wort)
            if not zerlegung:
                return None
            for wortteil in zerlegung:
                neue.extend(wordmap.WÖRTER[wortteil].split("_"))
    if fugung:
        neu = "_".join(neue)
        if grund.isupper():
            neu = neu.upper()
    elif grund == grund.lower() and len(neue) > 1:
        neu = "_".join(neue)                   # ein Wort, das in mehrere zerfällt: Snake
    else:
        neu = neue[0] + "".join(w[0].upper() + w[1:] for w in neue[1:])
    neues = vorsilbe + neu
    if neues == name or neues in RESERVIERT or neues in keyword.kwlist:
        return None
    return neues


def ast_bezeichner(pfad: Path) -> set[str]:
    """Jeder Bezeichner, der in einer Datei als Name auftritt (lesend, über `ast`)."""
    astz = ast.parse(pfad.read_text(encoding="utf-8"))
    funde: set[str] = set()
    for knoten in ast.walk(astz):
        for name in (getattr(knoten, "name", None), getattr(knoten, "id", None),
                     getattr(knoten, "arg", None), getattr(knoten, "attr", None),
                     knoten.arg if isinstance(knoten, ast.keyword) else None):
            if isinstance(name, str):
                funde.add(name)
    return funde


def _token_eraseetzen(quelltext: str, karten: dict[str, str]) -> tuple[str, int]:
    """Setzt die Karten auf NAME-Token ein; Zeichenketten und Kommentare bleiben unberührt."""
    stellen = [(token.start, token.end, token.string)
               for token in tokenize.generate_tokens(io.StringIO(quelltext).readline)
               if token.type == tokenize.NAME and token.string in karten]
    if not stellen:
        return quelltext, 0
    zeilen = quelltext.splitlines(keepends=True)
    zahl = 0
    for (beginn, ende, wort) in sorted(stellen, key=lambda s: (s[0][0], s[0][1]), reverse=True):
        if beginn[0] != ende[0]:
            continue                       # ein Name liegt nie über zwei Zeilen
        zeile = zeilen[beginn[0] - 1]
        zeilen[beginn[0] - 1] = zeile[:beginn[1]] + karten[wort] + zeile[ende[1]:]
        zahl += 1
    return "".join(zeilen), zahl


def _namensraume(pfad: Path) -> list[tuple[set[str], set[str]]]:
    """Alle Namensräume einer Datei: je einer Satz (gebunden, gelesen) für Modul, Funktion,
    Klasse und Listenverständnis. Gebunden sind Parameter, Zuweisungen, Importe und die
    inneren Definitionen; gelesen die gelesenen Namen (auch die freien).

    Die Prüfung auf Namensverschmelzung braucht die Bereiche: zwei Namen im selben Bereich,
    die nach der Umbenennung denselben Namen bekommen, überschreiben einander still — ein
    `daten` und ein `data` in einem Funktionskopf werden zu zwei Parametern namens `data`."""
    astz = ast.parse(pfad.read_text(encoding="utf-8"))
    grenzen = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
               ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
    raume: list[tuple[set[str], set[str]]] = []

    def verarbeite(eroeffnung):
        gebunden: set[str] = set()
        gelesen: set[str] = set()
        raume.append((gebunden, gelesen))
        stapel = [eroeffnung]
        while stapel:
            knoten = stapel.pop()
            if knoten is not eroeffnung and isinstance(knoten, grenzen):
                name = getattr(knoten, "name", None)
                if isinstance(name, str):
                    gebunden.add(name)         # die Definition selbst bindet hier
                if isinstance(knoten, ast.ClassDef):
                    stapel.extend(knoten.bases)
                    stapel.extend(knoten.keywords)
                if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    stapel.extend(knoten.decorator_list)
                if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    args = knoten.args
                    stapel.extend(list(args.defaults) + [k for k in args.kw_defaults if k])
                    for stelle in [*args.posonlyargs, *args.args, *args.kwonlyargs,
                                   args.vararg, args.kwarg]:
                        if stelle is not None and stelle.annotation is not None:
                            stapel.append(stelle.annotation)
                if getattr(knoten, "returns", None) is not None:
                    stapel.append(knoten.returns)
                verarbeite(knoten)             # der Rumpf bekommt einen eigenen Bereich
                continue
            if isinstance(knoten, ast.Name):
                if isinstance(knoten.ctx, (ast.Store, ast.Del)):
                    gebunden.add(knoten.id)
                else:
                    gelesen.add(knoten.id)
            elif isinstance(knoten, ast.arg):
                gebunden.add(knoten.arg)
            elif isinstance(knoten, (ast.Import, ast.ImportFrom)):
                for alias in knoten.names:
                    gebunden.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(knoten, ast.ExceptHandler) and knoten.name:
                gebunden.add(knoten.name)
            elif isinstance(knoten, ast.Global):
                gelesen.update(knoten.names)   # freie Namen, die zum Modul zeigen
            stapel.extend(ast.iter_child_nodes(knoten))

    verarbeite(astz)
    return raume


def _verschmelzungsgruende(pfad: Path, karten: dict[str, str]) -> list[str]:
    """Gründe, die in dieser Datei gegen die Umbenennung sprechen: zwei gebundenen Namen,
    die im selben Bereich dasselbe Ziel bekommen, und ein freier gelesener Name, dessen Ziel
    im selben Bereich lokal gebunden ist (der Lesen läuft dann in die lokale Variable)."""
    funde: list[str] = []
    for gebunden, gelesen in _namensraume(pfad):
        traeger: dict[str, list[str]] = {}
        for name in gebunden:
            traeger.setdefault(karten.get(name, name), []).append(name)
        for ziel, quellen in sorted(traeger.items()):
            if len(quellen) > 1:
                funde.append(f"{pfad.name}: {', '.join(sorted(quellen))} binden alle als {ziel}")
        for name in sorted(gelesen):
            ziel = karten.get(name, name)
            if ziel != name and name not in gebunden and ziel in gebunden:
                funde.append(f"{pfad.name}: freier Name {name} liest nach {ziel}, "
                             f"aber {ziel} ist hier selbst gebunden")
    return funde


def bezeichner(*, trockenlauf: bool = False) -> tuple[int, int, list[str]]:
    """Benennt Python-Bezeichner englisch um — auf Token-Ebene, Zeichenketten bleiben unverändert.

    Gibt die Zahl der Namen mit Ziel, die Zahl der Ersetzungen und die Funde zurück. Ein Ziel,
    das von zwei deutschen Namen im selben Namensraum erreicht wird, oder ein Ziel, das dort
    schon als eigener Name gebunden ist, lässt die Stufe abbrechen: zwei Namen, die einander
    überschreiben, sind ein Fehler, kein Umbenennungsfall (genau die Klasse der leeren
    Options-Tabelle). Die Prüfung folgt den Bereichen aus `ast`, nicht der Datei — zwei Namen
    in verschiedenen Funktionen sind kein Konflikt."""
    dateien = sorted([p for p in list(PROJEKT.glob("*.py")) + list((PROJEKT / "tools").glob("*.py"))
                      if p.name not in AUSGENOMMEN])
    alle_namen: set[str] = set()
    for pfad in dateien:
        alle_namen |= ast_bezeichner(pfad)

    karten: dict[str, str] = {}
    for name in sorted(alle_namen):
        neues = bezeichner_im_wortvorrat(name)
        if neues:
            karten[name] = neues

    funde: list[str] = []
    for pfad in dateien:
        funde.extend(_verschmelzungsgruende(pfad, karten))

    if trockenlauf:
        return len(karten), 0, funde
    if funde:
        return 0, 0, funde

    gefundene = 0
    for pfad in dateien:
        quelltext = pfad.read_text(encoding="utf-8")
        neu, zahl = _token_eraseetzen(quelltext, karten)
        if neu != quelltext:
            pfad.write_text(neu, encoding="utf-8")
            gefundene += zahl
    return len(karten), gefundene, []


def main() -> int:
    gebiet = sys.argv[1] if len(sys.argv) > 1 else "schluessel"
    if gebiet == "schluessel":
        anzahl, gefundene, konflikte = schluessel()
        print(f"Schlüssel umbenannt: {anzahl}, Ersetzungen im Quelltext: {gefundene}")
        for konflikt in konflikte:
            print("  Konflikt:", konflikt)
        return 1 if konflikte else 0
    if gebiet == "bezeichner":
        trockenlauf = "--trocken" in sys.argv[2:]
        anzahl, gefundene, funde = bezeichner(trockenlauf=trockenlauf)
        print(("trocken: " if trockenlauf else "") + f"Bezeichner mit englischem Ziel: {anzahl}")
        for grund in funde:
            print("  ", grund)
        if not trockenlauf:
            print(f"Dateien neu geschrieben, geänderte Zeilen: {gefundene}")
        return 1 if [g for g in funde if g.startswith("Ziel")] else 0
    print(f"gebiet unbekannt: {gebiet}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
