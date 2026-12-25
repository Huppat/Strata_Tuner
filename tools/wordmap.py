#!/usr/bin/env python3
"""Der Wortvorrat für die englische Umbenennung.

Deutsches Grundwort -> englisches Wort. Die Liste ist die einzige Quelle für die
Umbenennung: Der Prüfer `english_names.py` meldet jedes Wort aus dieser Liste, das im
Quelltext noch deutsch ist, und der Umbenenner `renamer.py` setzt genau diese Werte ein.

Zusammengesetzte Namen werden zerlegt gelesen: die Wörter `lauf` und `pruefung`
ergeben `run_check`; das Prüfstück für einen Lauf heißt deshalb so. Fachwörter stehen nicht in der Liste, weil sie
nicht übersetzt werden: Engine, Reasoning, Prompt, Token, Sweep, Cache, Thread, KV,
Prefill, Drafting, Sampling, YaRN, Rope, VRAM.
"""
import re

WÖRTER = {
    # Substantive
    "anteil": "share", "anteile": "shares", "antwort": "answer", "antworten": "answers",
    "anzeige": "display", "anzahl": "count", "arbeiter": "worker", "aktion": "action",
    "auswahl": "choice", "ausschlag": "swing", "anfang": "start", "anwendung": "apply",
    "bereich": "range", "befund": "finding", "bedingung": "condition", "bedarf": "need",
    "beleg": "proof", "befehl": "command", "beispiel": "example", 
    "boden": "floor", "blockierung": "blocking", "deckel": "cover",
    "datum": "date", "daten": "data", "datei": "file", "dateien": "files",
    "ende": "end", "eingang": "input", "eingabe": "input", "eintrag": "entry",
    "einträge": "entries", "eintraege": "entries", "ergebnis": "result",
    "ergebnisse": "results", "ereignis": "event", "ereignisse": "events",
    "fehler": "error", "fehler": "errors", "fassung": "version", "feld": "field",
    "felder": "fields", "familie": "family", "familien": "families", "fund": "finding",
    "funde": "findings", "gang": "path", "grenze": "limit", "grenzen": "limits",
    "grund": "reason", "gründe": "reasons", "gruende": "reasons", "grundwert": "base_value",
    "gruppe": "group", "gruppen": "groups", "gewinn": "gain", "güte": "quality",
    "helfer": "helper", "hilfe": "help", "hinweis": "note", "inhalt": "content",
    "jahr": "year", "kandidat": "candidate", "kandidaten": "candidates", "karte": "card",
    "karten": "cards", "klasse": "class", "klassen": "classes", "knoten": "node",
    "knoten": "nodes", "kopf": "head", "korper": "body", "körper": "body", "korb": "basket",
    "lauf": "run", "läufe": "runs", "laeufe": "runs", "laufzeit": "run_time",
    "leine": "line", "liste": "list", "melder": "reporter", "meldung": "message",
    "meldungen": "messages", "messung": "measure", "messplan": "measure_plan",
    "modell": "model", "modelle": "models", "modellfamilie": "model_family",
    "menge": "amount", "merker": "marker", "marke": "mark", "netz": "network",
    "ordnung": "order", "ordner": "folder", "paar": "pair", "anteil": "share",
    "programm": "program", "punkt": "point",
    "quelle": "source", "quellen": "sources", "reichweite": "reach", "reihe": "series",
    "schein": "sheet", "schicht": "layer", "schluessel": "key", "schluessel": "keys",
    "schnelligkeit": "speed", "schritt": "step", "schritte": "steps", "schwelle": "threshold",
    "spanne": "spread", "sprache": "language", "sprach": "language", "stelle": "index",
    "sten": "state", "stufe": "stage", "stufen": "stages", "satz": "sentence",
    "textvorrat": "text_store", "teil": "part", "teile": "parts", "titel": "title",
    "tag": "day", "urteil": "verdict", "variante": "variant", "varianten": "variants",
    "verlauf": "history", "verzeichnis": "directory", "vorlage": "template",
    "vorgabe": "default", "vorgaben": "defaults", "vorschlag": "tip", "vorschläge": "tips",
    "warnung": "warning", "weg": "path", "wert": "value", "werte": "values",
    "wort": "word", "wörter": "words", "woerter": "words", "wortschatz": "lexicon",
    "zahl": "number", "zahlen": "numbers", "zeichen": "character", "zeile": "line",
    "zeilen": "lines", "zeit": "time", "zeitpunkt": "moment", "ziel": "target",
    "zustand": "state", "zweck": "purpose", "zusatz": "extra", "übung": "trial",
    "pruefung": "check", "prüfung": "check", "rücksicht": "respect",
    "ausnahme": "exception", "ausnahme": "exception", "ausschnitt": "section",
    "aufbau": "build", "abgleich": "compare", "ablauf": "course", "anteil": "share",
    "balken": "bar", "behoelfnis": "concern", "bereitschaft": "readiness",
    "bevoelkerung": "population", "bezeichnung": "label", "bezeichnung": "label",
    "blatt": "sheet", "blick": "view", "boerse": "board", "schein": "sheet",
    "schnitt": "cut", "schluesselwort": "keyword", "schutz": "protection",
    "span": "span", "suche": "search", "satzbau": "wording", "sorte": "kind",
    "spalte": "column", "suchlauf": "search_run", "teilmenge": "subset",
    "treffer": "hit", "treffer": "hits", "uebernahme": "apply", "uebernehmen": "apply", "umfang": "extent",
    "umgebung": "environment", "ursprung": "origin", "vergleich": "compare",
    "vermerk": "remark", "vorschau": "preview", "vorlauf": "lead", "widerspruch": "objection",
    "zettel": "note", "zuwachs": "growth", "zähler": "counter",
    "zaehler": "counter", "zuordnung": "mapping", "zustand": "state",
    "herkunft": "origin", "hoehe": "height", "hoehe": "height",
    # Verben und Zustände
    "anhalten": "stop", "angelegt": "built", "brauchen": "need", "braucht": "needs",
    "bleiben": "keep", "bleibt": "keeps", "gehen": "work", "geht": "works",
    "gelten": "count", "gilt": "counts", "gruenden": "reason", "gruendet": "reasons",
    "halten": "keep", "laden": "load", "laufen": "run", "läuft": "running",
    "laeuft": "running", "messen": "measure", "mischt": "mix", "merken": "note",
    "nehmen": "take", "passen": "fit", "passt": "fits", "prüfen": "check",
    "pruefen": "check", "rechnen": "count", "sagen": "say", "schreiben": "write",
    "zeigen": "show", "zeigen": "show", "setzen": "set", "setze": "set",
    "speichern": "save", "starten": "start", "startet": "starts", "suchen": "search",
    "teilen": "split", "treten": "step", "tragen": "carry", "uebergehen": "skip",
    "variieren": "vary", "variiert": "varies", "variiere": "vary", "weiter": "on",
    "wissen": "know", "woennen": "warm", "zaehlen": "count", "zulassen": "allow",
    "zurueck": "back", "zusammen": "together",
    # Adjektive und Umstände
    "aktuell": "current", "alle": "all", "ohne": "without", "fertig": "done",
    "frei": "free", "gross": "big", "groesse": "size", "klein": "small",
    "kurz": "short", "lang": "long", "mittel": "middle", "neu": "new",
    "nichts": "nothing", "leer": "empty", "eigen": "own", "gemischt": "mixed",
    "gemessen": "measured", "genauso": "equal", "hoch": "high", "niedrig": "low",
    "offen": "open", "sofort": "instant", "voll": "full", "schnell": "fast",
    "langsam": "slow", "steif": "stiff", "unbekannt": "unknown", "wieder": "again",
    "wenig": "few", "viel": "many", "warm": "warm", "kalt": "cold",
    # Bindewörter und Reste, die in Namen stecken
    "alle": "all", "auf": "on", "aus": "off", "bei": "at", "bis": "to",
    "der": "the", "die": "the", "das": "the", "ein": "a", "eine": "a",
    "kein": "no", "keine": "no", "keiner": "none", "nicht": "not",
    "mit": "with", "nach": "after", "nur": "only", "pro": "per", "und": "and",
    "vor": "before", "zu": "to", "zur": "to_the", "über": "over", "ueber": "over",
    "sehr": "very", "heute": "today", "immer": "always", "wieder": "again",
    "wie": "as", "was": "what", "wer": "who", "wo": "where", "von": "from",
    "fuer": "for", "hat": "has", "ist": "is", "sie": "they", "es": "it",
    "hier": "here", "dort": "there", "heißt": "named", "nennt": "names",
    "genannt": "called", "heisst": "named", "selbst": "self", "jeweils": "each",
    "an": "on", "ja": "yes", "nein": "no", "etwa": "about", "rund": "about",
    "mal": "times", "dann": "then", "sonst": "else", "beide": "both",
    "jede": "each", "jeder": "each", "jedes": "each", "aller": "all",
    "erst": "first", "erste": "first", "letzter": "last", "letzte": "last",
    "naechste": "next", "neueste": "newest", "oberste": "top", "unterste": "bottom",
    "beste": "best", "bester": "best", "bestes": "best", "groesser": "bigger",
    "kleiner": "smaller", "hoeher": "higher", "tiefer": "deeper",
    "heisst": "named", "heißt": "named", "gegen": "against", "zunaechst": "first",
    "danach": "after", "danach": "after", "vorher": "before", "gleich": "same",
    "selbe": "same", "andere": "other", "anderer": "other", "weitere": "further",
    "gesamt": "whole", "einzel": "single", "einzelne": "single", "gesamt": "whole",
    "roh": "raw", "fein": "fine", "hart": "hard", "weich": "soft", "krank": "sick",
    "echt": "real", "falsch": "wrong", "richtig": "right", "gut": "good",
    "schlecht": "bad", "sicher": "safe", "sicher": "safe", "klar": "clear",
    "kalt": "cold", "heiss": "hot", "heiß": "hot", "leer": "empty",
    "voll": "full", "dicht": "dense", "hell": "light", "dunkel": "dark",
    "breit": "wide", "eng": "tight", "frisch": "fresh", "alt": "old",
    "neu": "new", "jung": "young", "lang": "long", "kurz": "short",
    "schnell": "fast", "langsamer": "slower", "teuer": "dear", "billig": "cheap",
    "genau": "exact", "ungefaehr": "rough", "wirksam": "effective",
    "sichtbar": "visible", "lesbar": "readable", "nutzbar": "usable",
    "lebendig": "live", "taeglich": "daily", "monatlich": "monthly",
    # Zahlen
    "eins": "one", "zwei": "two", "drei": "three", "vier": "four", "fuenf": "five",
    "sechs": "six", "sieben": "seven", "zehn": "ten", "halb": "half",
    "doppel": "double", "einmal": "once", "zweite": "second",
}

# Die Formen, die der erste Durchlauf nicht abdeckt: gebeugte Wörter, zusammengesetzte
# Namen und Partizien, wie sie in den Bezeichnern des Tuners stehen.
WÖRTER.update({
    "abbrechen": "abort", "abbruch": "abort", "abgebrochen": "aborted", "abgefragt": "asked",
    "abgerufen": "fetched", "abrufen": "fetch", "abschnitt": "section", "abschrift": "copy",
    "aendern": "change", "aendert": "changes", "aenderung": "change", "aenderungen": "changes",
    "anderungen": "changes", "andere": "other", "anderen": "other", "anderer": "other",
    "anderswo": "elsewhere", "anfrage": "request", "anfragen": "requests",
    "angabe": "statement", "angaben": "statements", "angeben": "state", "angebot": "offer",
    "angebote": "offers", "angeboten": "offered", "angehalten": "stopped", "anpassen": "adjust",
    "anlassen": "start", "anlegen": "build", "angekreuzt": "checked", "ankreuzen": "check",
    "anhand": "by", "anwenden": "apply", "anwendbar": "applicable",
    "anwaehlbar": "selectable", "anwaehlen": "choose", "anzeigen": "show",
    "angezeigt": "shown", "antworttext": "answer_text", "aufgebaut": "built",
    "aufgemacht": "opened", "aufgerufen": "called", "raeumen": "clear",
    "aufwaermen": "warm_up", "aufzaehlung": "list_up", "aufzeichnen": "record",
    "ausdruck": "expression", "ausfuehren": "run", "ausgabe": "output",
    "ausgegeben": "given_out", "ausgelassen": "left_out", "auskunft": "report",
    "aussen": "outer", "ausserhalb": "outside", "auswaehlen": "pick",
    "bauen": "build", "bauten": "built", "beenden": "end", "befehlszeile": "command_line",
    "beginnt": "begins", "behaelter": "container", "behalten": "keep", "behandlung": "treatment",
    "beim": "at", "bekannt": "known", "bekannte": "known", "bekannten": "known",
    "bekannter": "known", "bekommt": "gets", "bemerkung": "remark", "benannte": "named",
    "benutzt": "used", "beobachten": "watch", "bereit": "ready", "bericht": "report",
    "berichtet": "reports", "beschreibung": "description", "beschriftungen": "labels",
    "besser": "better", "bestanden": "passed", "bestfeld": "best_field", "bestimmen": "set",
    "bestwert": "best_value", "bewertung": "scoring", "bewertungs": "scoring",
    "bewertungskurz": "scoring_short", "bewerten": "score", "bilden": "form",
    "dazugekommen": "added", "denken": "think", "gedacht": "thought", "denselben": "the_same",
    "diesen": "this", "einbauen": "build_in", "eindeutig": "clear", "eingesetzt": "set",
    "eingetragen": "entered", "eingetragene": "entered", "einzelheiten": "details",
    "einheit": "unit", "einordnen": "sort", "einsetzen": "set", "einstellen": "tune",
    "einstellung": "setting", "einstellungen": "settings", "einzahlig": "single_value",
    "einzeln": "single", "empfehlung": "advice", "entgegen": "against", "erfassung": "capture",
    "erfolg": "success", "erfuellt": "meets", "erkennung": "detection", "erkannt": "detected",
    "erkennt": "detects", "erklaerung": "explanation", "erlaubt": "allowed",
    "erwartet": "expects", "erzeugt": "produces", "erzaehlen": "tell",
    "geaendert": "changed", "gefordert": "asked", "geformt": "formed", "gefunden": "found",
    "funden": "found", "gehoert": "belongs", "geladen": "loaded", "gelesen": "read",
    "gelesene": "read", "gemeldet": "reported", "generiert": "generated", "genommen": "taken",
    "geoeffnet": "opened", "geoeffnete": "opened", "geordnet": "ordered", "geprueft": "checked",
    "gerade": "just", "geraete": "devices", "gesamtbewertung": "whole_scoring",
    "geschichte": "history", "geschrieben": "written", "geschriebene": "written",
    "gesetzt": "set", "gespeichert": "saved", "gespeicherte": "saved", "gesperrt": "blocked",
    "gestartet": "started", "gestartete": "started", "gewaehlt": "chosen", "gewann": "won",
    "gewicht": "weight", "gewollt": "wanted", "gezeigt": "shown", "gezeigten": "shown",
    "gezaehlt": "counted", "gierig": "greedy", "gueltig": "valid", "haertchen": "bracket",
    "hinschreiben": "write_down", "holen": "get", "haelt": "holds", "hoehe": "height",
    "ihren": "their", "jeden": "each", "kasten": "box", "kennen": "know", "kennung": "id",
    "kommen": "come", "komponenten": "components", "konfigurationen": "configs",
    "ladbar": "loadable", "laufenden": "running", "leben": "live", "lesen": "read",
    "legen": "lay", "liegen": "lie", "loeschen": "delete", "luecken": "gaps",
    "meldet": "reports", "melden": "report", "messrauschen": "measure_noise",
    "millisekunden": "milliseconds", "mitteilung": "message", "moeglich": "possible",
    "nachlesen": "read_after", "nachricht": "message", "namen": "names", "neben": "next_to",
    "neuzeichnen": "redraw", "nichtwiederholbar": "non_repeatable", "noetig": "needed",
    "notwendig": "needed", "optionen": "options", "pausen": "pauses",
    "platzierung": "placement", "pruef": "check", "qualitaet": "quality", "rahmen": "frame",
    "rauschen": "noise", "rauschwarnung": "noise_warn", "rechnung": "count", "reihen": "series",
    "reihenfolge": "order", "rollen": "roles", "rueckgabe": "return", "sammlung": "collection",
    "schaltern": "switches", "schreibbar": "writable", "seiten": "pages", "sekunden": "seconds",
    "senden": "send", "sichern": "secure", "sicherung": "backup", "spaet": "late",
    "stattdessen": "instead", "stehen": "stand", "stellen": "place", "streuung": "spread",
    "taeglich": "daily", "tatsaechlich": "indeed", "tauglich": "fit",
    "testanfragen": "test_requests", "trennen": "separate", "tunen": "tune",
    "uebernehmbar": "can_apply", "uebernommen": "applied", "ueberschrift": "heading",
    "uebersetzbar": "translatable", "uebrig": "left", "unabhaengig": "independent",
    "ungeprueft": "unchecked", "ungetestet": "untested", "unpassend": "unfit", "unten": "below",
    "unter": "under", "unterbricht": "breaks", "unverletzt": "intact", "urspruenge": "origins",
    "verbietet": "forbids", "verborgen": "hidden", "verfuegbar": "available",
    "verfuegbare": "available", "vergeben": "given", "verglichen": "compared",
    "versionschluessel": "version_key", "versuche": "tries", "vorhanden": "present",
    "vorhandene": "present", "vorlagen": "templates", "vorlegen": "lay_out", "vorrat": "store",
    "vorschlaege": "tips", "weggefallen": "dropped", "werden": "become",
    "wiederholbar": "repeatable", "wirklich": "real", "zeichnen": "draw", "zumacht": "closes",
    "zunehmen": "grow", "zusaetze": "extras", "zusaetzliche": "extra",
    "zusammengesetzte": "compound", "zuweisung": "assignment", "zweig": "branch",
    "zwingen": "force", "aeltere": "older", "oeffnen": "open",
    "startdatei": "start_file", "startvorgabe": "start_default", "startzeit": "start_time",
    "schrittweite": "step_size", "testwert": "test_value", "testwerte": "test_values",
    "freimachen": "free_up", "freigabe": "release", "auswerten": "evaluate",
    "sprachen": "languages", "umsteller": "switcher", "werkzeugzeile": "tool_row",
    "wertebereiche": "value_ranges", "kommazahl": "decimal_number", "messlauf": "measure_run",
    "quellstelle": "source_line", "sammelkorb": "collect_basket", "spaltenkopf": "column_head",
    "ergebnisseite": "result_page", "feldnamen": "field_names", "fassungen": "versions",
    "gewinner": "winners", "fehlende": "missing", "fehlenden": "missing",
    "belegt": "busy", "reaktion": "reaction", "runde": "round", "runden": "rounds",
    "umrechnung": "conversion", "umstellung": "switch", "vorgaben": "defaults",
    "laufes": "run", "messlaufes": "measure_run", "helfers": "helper", "besten": "best",
    "pruefung": "check", "pruefungen": "checks", "bewertet": "scored", "gewaehlte": "chosen",
})

# Die Formen aus den Sprachschlüsseln: kurze Wörter, Zusammensetzungen und die
# Schlüsselwörter, die der Tuner in seinen Texten benutzt.
WÖRTER.update({
    "abgelehnt": "rejected", "abweichung": "deviation", "adresse": "address",
    "allgemein": "general", "angestossen": "triggered", "appschalter": "app_switch",
    "auch": "also", "basis": "base", "bilder": "pictures", "bisher": "so_far",
    "brauchbar": "usable", "denk": "think", "diagnose": "diagnosis", "endliche": "finite",
    "fehlen": "missing", "fehlt": "missing", "fehlgeschlagen": "failed", "feste": "fixed",
    "fremde": "other", "fremder": "other", "fruehere": "earlier", "fuss": "footer",
    "ganze": "whole", "hinzugewaehlt": "added", "je": "each", "jetzt": "now",
    "konfiguration": "config", "ladinbar": "loadable", "laedt": "loads", "laenge": "length",
    "leergeeicht": "emptied", "melde": "notice", "messvorschlag": "measure_tip",
    "messwerte": "measurements", "neuester": "newest", "neustart": "restart",
    "nirgends": "nowhere", "noch": "still", "nocheinmal": "again", "oder": "or",
    "pad": "path", "pfad": "path", "pfadliste": "path_list", "platzhalter": "placeholder",
    "prozent": "percent", "pruefstueck": "test_piece", "reiter": "tab",
    "schalter": "switch", "schon": "already", "seite": "page", "sekunde": "second",
    "stand": "state", "standard": "default", "standzeit": "elapsed", "statt": "instead",
    "steckbrief": "profile", "steht": "stands", "tabelle": "table", "tempo": "speed",
    "tut": "does", "ungueltig": "invalid", "unlesbar": "unreadable", "waehlen": "choose",
    "warnt": "warns", "wartet": "waits", "wiederholt": "repeated", "wird": "becomes",
    "von_hand": "by_hand", "im": "in",
})

# Die kurzen Funktionswörter und die Gruppen, die der erste Durchlauf ließ.
WÖRTER.update({
    "ab": "from", "als": "as", "am": "at_the", "dass": "that", "dem": "the", "den": "the",
    "des": "of_the", "etwas": "some", "für": "for", "ins": "into", "man": "one",
    "sich": "self", "um": "around", "vom": "from_the", "wenn": "when", "alles": "all", "alsso": "as",
    "kontext": "context", "entwickler": "developer", "entwurf": "draft",
    "anfrage": "request",
})

# Die Zielwörter: mehrere deutsche Wörter fallen ins selbe englische Wort. Ohne eigene Ziele entstehen
# zwei Namen, die einander überschreiben — genau die Klasse, die im Tuner schon die Options-Tabelle
# leer laufen ließ (`check_names.py`). Diese Zeilen überschreiben die früheren Einträge.
# (Abgestimmt am 22.12.2026, 14:10 Uhr, gegen die Konfliktliste des Prüfers `english_names.py`.)
WÖRTER.update({
    "abbruch": "abort", "abbrechen": "cancel",
    "anwendung": "usage", "anwenden": "apply",
    "grundwert": "base_value", "grundwerte": "base_values",
    "standard": "default", "vorgabe": "default_value",
    "beenden": "stop", "ende": "end",
    "anzahl": "count", "rechnung": "calculation",
    "inhalt": "content", "inhalts": "contents",
    "befund": "finding", "befundene": "gathered", "fund": "hit",
    "funden": "discovered", "gefunden": "found",
    "zusatz": "extra", "zusaetzliche": "additional",
    "uebrig": "rest", "uebrige": "remaining",
    "fehlen": "lack", "fehlende": "missing",
    "neu": "new", "neue": "new_value",
    "pfad": "path", "pfade": "paths", "weg": "route",
    "bericht": "report", "melden": "notify",
    "lauf": "run", "laufe": "runs", "laufend": "running",
    "laeuft": "running", "laufende": "pending",
    "alle": "all_items",
    "worter": "words", "denkt": "thinks", "einer": "one", "selbst": "oneself",
    "beste": "top",
    "bereiche": "ranges", "kennung": "identifier", "klasse": "class_name",
    "liste": "listing", "offen": "enabled", "runde": "trial",
    "von": "source", "fuer": "match_list",
    "nachmessung": "recheck", "nachmessen": "recheck",
    "families": "families",
    "anfang": "beginning", "starten": "start",
    "denken": "reasoning", "denk": "thought",
    "urteil": "verdict", "urteile": "verdicts",
    "bekannt": "known", "bekannte": "known_names", "bekannten": "known", "bekannter": "known",
    "aktuell": "current", "aktuelle": "current_value",
    "geschrieben": "written", "geschriebene": "written_files",
    "vorhanden": "present", "vorhandene": "existing",
    "gewinn": "gain", "gewinne": "gains",
    "kontext": "context", "kontexte": "contexts",
    "bedingung": "condition", "bedingungen": "conditions",
    "befehl": "command", "befehle": "commands",
    "paar": "pair", "paare": "pairs",
    "wort": "word", "woerter": "words", "wörter": "words", "örter": "words",
    "eintraege": "entries", "einträge": "entries",
})


# Die Wörter der Namensstufe: was in den Bezeichnern des Tuners steckt, inklusive der
# Satzwörter in den Prüfnamen. (Abgestimmt am 22.12.2026 gegen die Meldung des Prüfers.)
WÖRTER.update({
    "alt": "old", "arbeit": "work", "arbeits": "work", "aktive": "active",
    "aktuelle": "current", "bildschirm": "screen", "dauer": "duration", "dazu": "added",
    "denk": "thought", "doppelte": "duplicate", "hebel": "lever",
    "hebeltabelle": "lever_table", "inhabter": "owner", "kennt": "knows",
    "kontrol": "control", "macht": "makes", "merke": "note", "modus": "mode",
    "muster": "pattern", "platz": "space", "platte": "disk", "prozess": "process",
    "protokoll": "log", "pruefbar": "checkable", "schreib": "write", "schreibe": "write",
    "schlüssel": "key", "soll": "should", "speicher": "memory", "stufig": "staged",
    "sucht": "searches", "uebersetzer": "translator", "wiederherstellen": "restore",
    "wiederholung": "repetition", "warte": "wait", "qualität": "quality",
    "machen": "make", "gelesen": "read", "erkannt": "recognized", "erkennt": "recognizes",
    "haelt": "keeps", "geht": "goes", "wird": "becomes", "stehen": "stand",
    "freimachen": "make_free", "und": "and", "mit": "with", "auf": "on", "ohne": "without",
    "nicht": "not","den": "the", "die": "the", "das": "the", "dem": "the",
    "der": "the", "des": "the", "ein": "one", "eine": "one", "im": "in_the", "ins": "in_the",
    "lies": "read", "lesen": "read", "fuer": "for", "aus": "from", "in": "in",
    "koerper": "body", "körper": "body", "skript": "script", "vorgaben": "defaults",
    "gibt": "gives", "vorlegen": "prepare", "register": "register",
    "start": "start", "startet": "starts", "starten": "start", "starte": "start",
    "nimmt": "takes", "argumente": "arguments", "normalisiere": "normalize",
    "merk": "note", "fall": "case", "textwert": "text_value", "chatdatei": "chat_file",
    "flaggrund": "flag_reason", "optionstabelle": "option_table", "optionsfall": "option_case",
    "portfreigabe": "port_release", "uebernahme": "apply", "übernahme": "apply",
    "übernehmbar": "can_apply", "gesetze": "set", "namig": "named", "geschichte": "history",
    "geschicht": "history", "verbotene": "forbidden", "anfrage": "request",
    "stopp": "stop", "sprachdateien": "language_files",
    "gangbar": "viable", "trenner": "separator", "vorlegen": "prepare",
})

FOLGE = {
    "strata", "engine", "reasoning", "prompt", "token", "sweep", "cache", "thread",
    "kv", "prefill", "drafting", "sampling", "yarn", "rope", "vram", "mtp", "dsv",
    "nemochonk", "qwen", "flash", "gfx", "cuda", "hip", "sycl", "metal", "gguf",
    "mmap", "giB".lower(), "mib", "gib", "ttft", "seed", "spec", "top", "min", "max",
    "config", "api", "pid", "id", "ok", "io", "flag", "flags", "timeout", "update",
    "auto", "live", "plan", "port", "pool", "profil", "span", "slug", "backend",
    "draft", "answer", "count", "state", "base", "hand", "model", "order",
    "form", "write", "tuning", "root", "help", "build", "inet",
    "all", "items", "args", "best", "budget", "chat", "control", "detail", "dir", "end",
    "env", "error", "import", "info", "install", "key", "name", "no", "nr", "opt", "opts",
    "option", "options", "registry", "sec", "server", "settings", "s", "std", "stream",
    "status", "sources", "terminal", "test", "tests", "text", "txt", "up", "vision",
    "e", "a", "b",
}


MINDESTLAENGE = 3      # in Komposita zählt nur ein langes Stück als Wort
# Die regelmäßigen Endungen, die an Namen kleben: aktuelle, aktuellen, fehlenden,
# Kandidaten. Längere Endungen zuerst, damit nicht ein Stück zu früh abgeschnitten wird.
ENDUNGEN = ("stem", "ern", "eren", "erner", "ste", "em", "er", "en", "es", "e", "s")
PARTIZIP = ("end", "et", "t")


def stuecke(name):
    """Die Einzelteile eines Namens: laufPruefung -> ["lauf", "Pruefung"]."""
    return [t for t in re.split(r"[_\W]+", re.sub(r"(?<!^)([A-Z])", r"_\1", name)) if t]


def _wortteile(stueck):
    """Die Grundwörter eines Einzelteils, oder None, wenn es ganz fremd ist.

    Nur die vollständige Zerlegung zählt: lauf + pruefung -> ["lauf", "pruefung"],
    engine -> None (sonst würde aus `engine` ein `eng` und ein `ine`).
    In Komposita zählen nur Stücke ab MINDESTLAENGE — sonst wäre aus `planen`
    schnell `plan` + `en`.
    """
    stueck = stueck.lower()
    if stueck in WÖRTER:
        return [stueck]
    erinnerung = {}

    def woerter_am_anfang(rest):
        """Das längste Wort am Anfang von `rest`, oder None."""
        for laenge in range(len(rest), MINDESTLAENGE - 1, -1):
            if rest[:laenge] in WÖRTER:
                return rest[:laenge]
        return None

    def _suche(rest):
        if not rest:
            return []
        if rest in erinnerung:
            return erinnerung[rest]
        wort = woerter_am_anfang(rest)
        if wort:
            folge = _suche(rest[len(wort):])
            if folge is not None:
                erinnerung[rest] = [wort] + folge
                return erinnerung[rest]
        # Eine Endung kann abfallen: aktuelle -> aktuell, fehlenden -> fehlen,
        # gestartet -> starten. Nur wenn der Rest danach ganz zerlegbar ist.
        for endung in ENDUNGEN:
            if rest.endswith(endung) and len(rest) - len(endung) >= MINDESTLAENGE:
                stamm = rest[:-len(endung)]
                grund = stamm if grund_ist_bekannt(stamm) else _stamm_kurzen(stamm)
                if grund:
                    erinnerung[rest] = [grund]
                    return erinnerung[rest]
        for endung in PARTIZIP:
            if rest.endswith(endung) and len(rest) - len(endung) >= MINDESTLAENGE:
                stamm = rest[:-len(endung)]
                grund = stamm if grund_ist_bekannt(stamm) else _stamm_kurzen(stamm)
                if grund:
                    erinnerung[rest] = [grund]
                    return erinnerung[rest]
        erinnerung[rest] = None
        return None

    def grund_ist_bekannt(stamm):
        return stamm if (len(stamm) >= MINDESTLAENGE and stamm in WÖRTER) else None

    def _stamm_kurzen(stamm):
        """ Vom gebeugten Stamm auf die Grundform: fehlen -> fehl, fehlen -> fehlen. """
        for endung in ("n", "e", "en"):
            if stamm.endswith(endung) and stamm[:-len(endung)] in WÖRTER:
                return stamm[:-len(endung)]
        if stamm in WÖRTER:
            return stamm
        return None

    return _suche(stueck)


def teile(name):
    """Die deutschen Grundwörter eines Namens, in der Reihenfolge des Namens."""
    found = []
    for stueck in stuecke(name):
        found.extend(_wortteile(stueck) or [])
    return found


def englisch(name):
    """Der englische Name; None, wenn nicht jedes Teil aus dem Wortvorrat kommt."""
    stuecke_ = []
    for stueck in stuecke(name):
        zerlegt = _wortteile(stueck)
        if not zerlegt:
            return None
        stuecke_.append("_".join(WÖRTER[w] for w in zerlegt))
    return "_".join(stuecke_)
