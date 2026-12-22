#!/usr/bin/env python3
"""Liest nur und prueft die Messung, ohne ein Modell zu starten:

  - die drei Testanfragen bestehen gegen Musterantworten und fallen bei falschen Musterantworten durch
  - die Zielzahlen der drei Stufen passen zu den Prompttexten (Wortzahl des Textes, nicht des Servers)
  - die Stufen haben je ein Hauptfeld, und die Vergleichsfelder decken genau diese Hauptfelder ab
  - die Zahl der Kandidaten wird aus den Wertebereichen richtig gebildet

Kein Modellstart, kein Messlauf, kein Schreiben.
Aufruf: python3 messpruefung.py   (Ausgabe: Zahlen und die Namen der Funde)
"""
from __future__ import annotations

import sys

import messung
import language
import strata_io
import sweep

# Die Namen des Geschichttests liegen in messung.NAMEN; dieser Mustertext ist lang und jeder Satz
# verschieden, damit er als „zwei Seiten“ durchgeht.
def _muster_geschichte(wörter: int = 900) -> str:
    namen = [paar[0] for paar in messung.NAMEN]
    saetze = [f"{namen[lauf % 3]} ging {lauf + 1} Schritte weit und dachte an {namen[(lauf + 1) % 3]}."
              for lauf in range(wörter // 10)]
    return " ".join(saetze)


# Musterantworten: die richtige Antwort muss durchkommen, eine absichtlich falsche nicht.
# Gefunden wird die Testanfrage über ihre Prüffunktion, nicht über ihren Namen: der Name steht in der
# Sprachdatei und darf geändert werden, ohne dass dieses Prüfstück still einen Test auslässt.
ERWARTET = (
    {"muster": "Zähl-Muster", "prueft": messung._zaehlt,
     "richtig": ", ".join(str(zahl) for zahl in range(40, 0, -1)),
     "falsch": ", ".join(str(zahl) for zahl in range(1, 41)),
     "erklaerung": "zählt 40 bis 1 rückwärts durch"},
    {"muster": "Rechen-Muster", "prueft": messung._rechnet,
     "richtig": "327", "falsch": "337", "erklaerung": "nennt 327"},
    {"muster": "Geschichts-Muster", "prueft": messung._erzählt,
     "richtig": _muster_geschichte(), "falsch": "Kivandel, Tobrelle und Marenthal.",
     "erklaerung": "erzählt lang und ohne Aussetzer"},
)

# Die Stufenziele in Prompt-Wörtern sind auf den Texten gemessen, nicht vom Server (der zählt mehr);
# der Prüfdurchgang vergleicht deshalb die Wortzahlen des Textes miteinander.
STUFEN_TEXT = {"kurz": messung.KURZER_PROMPT, "mittel": messung.MITTLERER_PROMPT, "lang": messung.LANGER_PROMPT}


def prüfschritte() -> list[str]:
    befund = []
    hauptfelder = set()
    for stufe in messung.STUFEN:
        if stufe["hauptfeld"] not in ("ttft_ms", "decode_tok_s", "prompt_tok_s"):
            befund.append(f"Stufe {stufe['name']}: unbekanntes Hauptfeld {stufe['hauptfeld']}")
        hauptfelder.add(stufe["hauptfeld"])
        prompt = STUFEN_TEXT.get(stufe["name"])
        if prompt is None:
            befund.append(f"Stufe {stufe['name']}: kein Prompttext gefunden")
            continue
        if not prompt.strip():
            befund.append(f"Stufe {stufe['name']}: Prompttext ist leer")
    if len(hauptfelder) != len(messung.STUFEN):
        befund.append("zwei Stufen haben dasselbe Hauptfeld")

    # Der lange Prompt muss der längste sein, der mittlere länger als der kurze.
    laenge = {name: len(text.split()) for name, text in STUFEN_TEXT.items()}
    if not (laenge["kurz"] < laenge["mittel"] < laenge["lang"]):
        befund.append(f"Stufen sind nicht nach der Länge gestaffelt: {laenge}")

    # Die Antwortwortzahlen der Stufen: kurz misst die Reaktion, deshalb mit kurzer Antwort.
    antworten = {stufe["name"]: stufe["woerter"] for stufe in messung.STUFEN}
    if not (antworten["kurz"] < antworten["mittel"]):
        befund.append(f"die kurze Stufe muss weniger Antwortwörter verlangen als die mittlere: {antworten}")

    # Die Vergleichsfelder decken genau die drei Hauptfelder ab.
    vergleiche_felder = {feld["feld"] for feld in messung.FELDER}
    if vergleiche_felder != hauptfelder:
        befund.append(f"Vergleichsfelder {sorted(vergleiche_felder)} passen nicht zu den Hauptfeldern {sorted(hauptfelder)}")
    if not any(feld["niedriger_besser"] for feld in messung.FELDER):
        befund.append("kein Vergleichsfeld ist kleiner-ist-besser (die Reaktion fehlt)")
    return befund


def prüfqualitaet() -> list[str]:
    befund = []
    tests = {test["prueft"]: test for test in messung.QUALITAET}
    if len(tests) != 3:
        befund.append(f"{len(tests)} Testanfragen statt drei")
    for erwartet in ERWARTET:
        test = tests.get(erwartet["prueft"])
        if test is None:
            befund.append(f"Testanfrage {erwartet['muster']} fehlt")
            continue
        name = test["name"]
        if test["prompt"] == messung.KURZER_PROMPT and erwartet["prueft"] is not messung._zaehlt:
            befund.append(f"{name}: dieselbe Anfrage wie die Messstufe kurz")
        bestanden, grund = test["prueft"](erwartet["richtig"])
        if not bestanden:
            befund.append(f"{name}: die richtige Musterantwort fällt durch ({grund})")
        bestanden, _ = test["prueft"](erwartet["falsch"])
        if bestanden:
            befund.append(f"{name}: die falsche Musterantwort besteht")
    # Der Zähltest zählt rückwärts: eine Lücke darf nicht durchkommen, vorwärts auch nicht.
    zaehl = tests.get(messung._zaehlt)
    if zaehl is not None:
        zaehl_name = zaehl["name"]
        luecke = ", ".join(str(z) for z in list(range(40, 20, -1)) + list(range(19, 0, -2)))
        bestanden, _ = zaehl["prueft"](luecke)
        if bestanden:
            befund.append(f"{zaehl_name}: eine Lücke in der rückwärtsen Zahlenreihe besteht")
        bestanden, _ = zaehl["prueft"](", ".join(str(z) for z in range(1, 41)))
        if bestanden:
            befund.append(f"{zaehl_name}: vorwärts gezählte Zahlen bestehen")

    # Der Geschichttest: lang, mit den drei Namen, und ohne Endlosschleife.
    erzaehl = tests.get(messung._erzählt)
    if erzaehl is not None:
        erzaehl_name = erzaehl["name"]
        namen = [paar[0] for paar in messung.NAMEN]
        # Lang genug und mit allen drei Namen, aber ein Satz 160 Mal hintereinander.
        endlos = " ".join([f"{name} ging los." for name in namen] +
                          [f"{namen[0]} ging wieder los." for _ in range(160)])
        bestanden, grund = erzaehl["prueft"](endlos)
        if bestanden:
            befund.append(f"{erzaehl_name}: eine endlose Wiederholung besteht ({grund})")
        wiederholung = language.t(messung.SCHLUESSEL_WIEDERHOLUNG,
                                  values={"verschieden": 0, "saetze": 0})
        vorn = wiederholung.split("(")[0].strip()
        if not vorn or not grund.startswith(vorn):
            befund.append(f"{erzaehl_name}: die Wiederholung wird nicht so erkannt: {grund}")
        ohne_namen = _muster_geschichte()
        for _, varianten in messung.NAMEN:
            for variante in varianten:
                ohne_namen = ohne_namen.replace(variante, "wer")
        bestanden, grund = erzaehl["prueft"](ohne_namen)
        if bestanden:
            befund.append(f"{erzaehl_name}: eine Geschichte ohne die drei Namen besteht")
    return befund


def prüfkandidaten() -> list[str]:
    befund = []
    if sweep.kandidat_zahl([]) != 1:
        befund.append("ohne Wertebereich erwartet: ein Kandidat")
    einer = [sweep.Knopf("--adapt-swaps", "engine", [24, 48, 72, 96])]
    if sweep.kandidat_zahl(einer) != 4:
        befund.append("ein Wertebereich mit vier Werten ergibt vier Kandidaten")
    zwei = einer + [sweep.Knopf("--pool-workers", "engine", [0, 4, 8])]
    if sweep.kandidat_zahl(zwei) != 12:
        befund.append(f"vier mal drei Werte ergeben 12 Kandidaten, nicht {sweep.kandidat_zahl(zwei)}")
    if sweep.KANDIDATENGRENZE < 4:
        befund.append("die Kandidatengrenze ist zu niedrig angesetzt")
    return befund


def prüfumstellung() -> list[str]:
    """Die Gruppe schreibt: Config-Schlüssel oben hin, Flags in user_args, und die Vergleichsregel
    für die Testanfragen kann drei Zustände (bestanden, falsch, nicht gemessen)."""
    befund = []
    daten = {"port": 8123, "effort_position": "end", "sampling": {"temperature": 0.7}, "user_args": []}
    strata_io.setze_config(daten, "effort_position", "start")
    if daten.get("effort_position") != "start":
        befund.append("effort_position wird nicht oben in der Config geändert")
    strata_io.setze_config(daten, "sampling.top_p", 0.9)
    if daten.get("sampling", {}).get("top_p") != 0.9:
        befund.append("sampling.top_p kommt nicht in den sampling-Block")
    strata_io.setze_config(daten, "mtp", "aus")
    if daten.get("mtp") is not False:
        befund.append(f"der Schalter „aus“ wird nicht zu False: {daten.get('mtp')!r}")
    gemischt = [sweep.Aenderung("--adapt-every", "engine", "5", ""),
                sweep.Aenderung("effort_position", "server", "start", "")]
    kopie = {"user_args": [], "effort_position": "end"}
    sweep.Lauf._aenderungen_an(None, kopie, gemischt)
    if "--adapt-every" not in (kopie.get("user_args") or []):
        befund.append("ein Engine-Flag fehlt in user_args")
    if kopie.get("effort_position") != "start":
        befund.append("ein Config-Schlüssel (Klasse server) wird bei der Gruppe nicht geschrieben")

    urteil: dict = {"gruende": []}
    basis = {"qualitaet": [{"name": "Zähltest", "bestanden": True}, {"name": "Formtest", "bestanden": True}]}
    kandidat = {"qualitaet": [{"name": "Zähltest", "bestanden": False, "grund": "zu kurz"},
                              {"name": "Formtest", "bestanden": None, "grund": "keine Antwort"}]}
    if not messung._qualität_vergleichen(basis, kandidat, urteil):
        befund.append("ein durchgefallener Test verbietet das „nehmen“ nicht")
    urteil = {"gruende": []}
    if messung._qualität_vergleichen({"qualitaet": [{"name": "Zähltest", "bestanden": None}]},
                                      {"qualitaet": [{"name": "Zähltest", "bestanden": None}]}, urteil):
        befund.append("zweimal „nicht gemessen“ darf nicht verbieten")
    return befund


def prüfumrechnung() -> list[str]:
    """Die Stufenauswertung: eine starke Streuung sperrt nicht mehr, und die beste Runde fehlt nicht."""
    befund = []

    def runde(wert: float) -> messung.Runde:
        r = messung.Runde("Basis", "mittel")
        r.ttft_s, r.decode_tok_s, r.prompt_tok_s = 0.5, wert, 0.0
        r.prompt_woerter, r.generiert_woerter = 1150, 96
        r.antwort_woerter, r.denken_woerter = 20, 76
        return r

    stufe = next(s for s in messung.STUFEN if s["hauptfeld"] == "decode_tok_s")
    weit = messung._stufe_auswerten(stufe, [runde(100.0), runde(190.0)])
    if not weit["gueltig"]:
        befund.append(f"eine weite Streuung sperrt die Stufe: {weit['grund']}")
    if "Streuung" in weit["grund"]:
        befund.append(f"die Streuung wird als Grund genannt: {weit['grund']!r}")
    if weit["streuung_prozent"] <= 25.0:
        befund.append(f"die Streuung wird nicht mehr berichtet ({weit['streuung_prozent']} %)")
    if weit["bestwert"] != 190.0 or weit["beste_runde"] != 2:
        befund.append(f"die beste Runde fehlt: {weit['bestwert']!r} / {weit['beste_runde']!r}")
    eng = messung._stufe_auswerten(stufe, [runde(100.0), runde(104.0)])
    if not eng["gueltig"]:
        befund.append(f"Streuung {eng['streuung_prozent']} % gilt nicht: {eng['grund']}")
    if eng["bestwert"] != 104.0:
        befund.append(f"die beste Runde einer engen Stufe ist falsch: {eng['bestwert']!r}")
    if eng["antwort_woerter"] != 20 or eng["denken_woerter"] != 76:
        befund.append(f"Antwort- und Denk-Wörter sind nicht getrennt: {eng['antwort_woerter']}/"
                      f"{eng['denken_woerter']}")
    if eng["generiert_woerter"] != 96:
        befund.append("die erzeugte Wortzahl fehlt in der Stufe")

    # Die Reaktion entscheidet nicht mehr über „nehmen, zwei Zahlen pro Feld bleiben aber erhalten.
    felder = {f["schluessel"]: f for f in messung.FELDER}
    if felder["reaktion"]["entscheidend"]:
        befund.append("die Reaktion entscheidet noch über das Urteil")
    for schluessel in ("antworten", "prompt"):
        if not felder[schluessel]["entscheidend"] or not felder[schluessel]["bestfeld"]:
            befund.append(f"{schluessel}: ohne Entscheidungsregel oder ohne Bestfeld")

    basis = {"decode_tok_s": 100.0, "decode_best": 130.0, "ttft_ms": 900.0, "ttft_best": 800.0,
             "prompt_tok_s": 1200.0, "prompt_best": 1300.0, "gueltig": {}}
    kandidat = {"decode_tok_s": 118.0, "decode_best": 142.0, "ttft_ms": 700.0, "ttft_best": 650.0,
                "prompt_tok_s": 1250.0, "prompt_best": 1310.0, "gueltig": {}, "stufen": {}}
    urteil = messung.vergleiche(basis, kandidat, schwelle=3.0)
    if set(urteil["felder"]) != {feld["anzeige"] for feld in messung.FELDER}:
        befund.append(f"die Vergleichsfelder heißen anders als die Tabelle: {sorted(urteil['felder'])}")
    if urteil["gewinn_best"] is None or urteil["gewinn"] is None:
        befund.append(f"es fehlt eine der beiden Gewinnzahlen: {urteil['gewinn']} / {urteil['gewinn_best']}")
    if not urteil["beide"]:
        befund.append("Median und beste Runde über dem Ausschlag melden nicht beide")
    if urteil["felder"][felder["reaktion"]["anzeige"]].get("gewinn_best") is None:
        befund.append("die Reaktion hat keine zweite Zahl")
    nur_reaktion = {"decode_tok_s": 100.0, "decode_best": 100.0, "ttft_ms": 900.0, "ttft_best": 800.0,
                    "prompt_tok_s": 1200.0, "prompt_best": 1200.0, "gueltig": {}, "stufen": {}}
    urteil_reaktion = messung.vergleiche(basis, nur_reaktion, schwelle=3.0)
    if urteil_reaktion["nimmt"]:
        befund.append("die Reaktion allein bringt ein nehmen zustande")
    if abs(urteil_reaktion["gewinn"] or 0.0) >= 3.0:
        befund.append(f"ein Reaktionssprung wird noch als Gewinn gezählt: {urteil_reaktion['gewinn']}")

    # Die Vergleichsschwelle ist der größere Wert aus eingetragenem Ausschlag und gemessenem Rauschen
    # der Basis: was unter der Schwankung derselben Konfiguration bleibt, ist kein Gewinn
    # (21.12.2026, Lauf von 23:46 Uhr: +11,1 % bei 36,5 % Rauschen, nachgemessen -2,8 %).
    if messung.schwelle_wirksam(3.0, 36.5) != 36.5:
        befund.append("das gemessene Rauschen hebt die Schwelle nicht an")
    if messung.schwelle_wirksam(8.0, 2.0) != 8.0:
        befund.append("ein höherer eingetragener Ausschlag bleibt nicht maßgebend")
    urteil_rauschen = messung.vergleiche(basis, kandidat, schwelle=3.0, rauschen_prozent=36.5)
    if urteil_rauschen["nimmt"]:
        befund.append(f"ein Gewinn unter dem Rauschen wird genommen: {urteil_rauschen['gewinn']} % "
                      f"bei 36,5 % Rauschen")
    if not urteil["nimmt"]:
        befund.append("ohne Rauschen gilt weiterhin der eingetragene Ausschlag")
    if abs(urteil_rauschen.get("schwelle") or 0.0) < 36.0:
        befund.append(f"das Urteil nennt die wirksame Schwelle nicht: {urteil_rauschen.get('schwelle')!r}")

    # Hohes Rauschen macht die Suche nach kleinen Gewinnen unbrauchbar: der Lauf meldet es als
    # Warnung, nicht nur als Zahl (21.12.2026: Läufe mit 27,6 % und 36,5 % Rauschen der Basis).
    if not messung.rauschen_warnt(36.5):
        befund.append("36,5 % Rauschen gelten nicht als Warnung")
    if messung.rauschen_warnt(4.0):
        befund.append("4 % Rauschen werden als Warnung gemeldet")

    # Der runde Prompt: gleiche Länge, aber ein anderer Anfang, damit der Zwischenspeicher nicht trifft.
    lang = next(s for s in messung.STUFEN if s["name"] == "lang")
    a, b = messung._frischer_prompt(lang, 1), messung._frischer_prompt(lang, 2)
    if a == b:
        befund.append("zwei Runden derselben Stufe haben denselben Prompt (Zwischenspeicher-Trick)")
    if abs(len(a.split()) - len(messung.LANGER_PROMPT.split())) > 8:
        befund.append("der frische Prompt verschiebt die Wortzahl des Promptes")
    kurz = next(s for s in messung.STUFEN if s["name"] == "kurz")
    if messung._frischer_prompt(kurz, 1) != messung.KURZER_PROMPT:
        befund.append("die Kurzstufe soll ihren festen Prompt behalten")

    # Die Testanfragen müssen Platz für das Denken bekommen: das letzte Mal war die Antwort leer.
    for test in messung.QUALITAET:
        if test["woerter"] + messung.DENK_PLATZ < 900:
            befund.append(f"{test['name']}: zu wenig Platz fürs Denken ({test['woerter']} + {messung.DENK_PLATZ})")
    return befund


def anzeige() -> int:
    funde = prüfschritte() + prüfqualitaet() + prüfkandidaten() + prüfumstellung() + prüfumrechnung()
    print(f"Stufen: {', '.join(stufe['name'] for stufe in messung.STUFEN)}")
    print(f"Testanfragen: {', '.join(test['name'] for test in messung.QUALITAET)}")
    print(f"Wortzahlen der Prompttexte: "
          f"kurz {len(messung.KURZER_PROMPT.split())}, mittel {len(messung.MITTLERER_PROMPT.split())}, "
          f"lang {len(messung.LANGER_PROMPT.split())}")
    print(f"Kandidaten ohne Wertebereich: {sweep.kandidat_zahl([])}")
    print(f"Funde: {len(funde)}")
    for fund in funde:
        print(f"  {fund}")
    return len(funde)


if __name__ == "__main__":
    sys.exit(1 if anzeige() else 0)
