#!/usr/bin/env python3
"""Liest nur und prueft die Messung, ohne ein Modell zu starten:

  - die drei Testanfragen bestehen gegen Musterantworten und fallen bei falschen Musterantworten durch
  - die Zielzahlen der drei Stufen passen zu den Prompttexten (Wortzahl des Textes, nicht des Servers)
  - die Stufen haben je ein Hauptfeld, und die Vergleichsfelder decken genau diese Hauptfelder ab
  - die Zahl der Kandidaten wird aus den Wertebereichen richtig gebildet

Kein Modellstart, kein Messlauf, kein Schreiben.
Aufruf: python3 check_measurement.py   (Ausgabe: Zahlen und die Namen der Funde)
"""
from __future__ import annotations

import sys

import measure
import language
import strata_io
import sweep

# Die Namen des Geschichttests liegen in messung.NAMEN; dieser Mustertext ist lang und jeder Satz
# verschieden, damit er als „zwei Seiten“ durchgeht.
def _pattern_history(words: int = 900) -> str:
    names = [pair[0] for pair in measure.NAMES]
    saetze = [f"{names[run % 3]} ging {run + 1} Schritte weit und dachte an {names[(run + 1) % 3]}."
              for run in range(words // 10)]
    return " ".join(saetze)


# Musterantworten: die richtige Antwort muss durchkommen, eine absichtlich falsche nicht.
# Gefunden wird die Testanfrage über ihre Prüffunktion, nicht über ihren Namen: der Name steht in der
# Sprachdatei und darf geändert werden, ohne dass dieses Prüfstück still einen Test auslässt.
EXPECTS = (
    {"muster": "Zähl-Muster", "prueft": measure._zaehlt,
     "richtig": ", ".join(str(number) for number in range(40, 0, -1)),
     "falsch": ", ".join(str(number) for number in range(1, 41)),
     "erklaerung": "zählt 40 bis 1 rückwärts durch"},
    {"muster": "Rechen-Muster", "prueft": measure._rechnet,
     "richtig": "327", "falsch": "337", "erklaerung": "nennt 327"},
    {"muster": "Geschichts-Muster", "prueft": measure._erzählt,
     "richtig": _pattern_history(), "falsch": "Kivandel, Tobrelle und Marenthal.",
     "erklaerung": "erzählt lang und ohne Aussetzer"},
)

# Die Stufenziele in Prompt-Wörtern sind auf den Texten gemessen, nicht vom Server (der zählt mehr);
# der Prüfdurchgang vergleicht deshalb die Wortzahlen des Textes miteinander.
STAGES_TEXT = {"kurz": measure.SHORT_PROMPT, "mittel": measure.MITTLERER_PROMPT, "lang": measure.LONG_PROMPT}


def prüfschritte() -> list[str]:
    finding = []
    hauptfelder = set()
    for stage in measure.STAGES:
        if stage["hauptfeld"] not in ("ttft_ms", "decode_tok_s", "prompt_tok_s"):
            finding.append(f"Stufe {stage['name']}: unbekanntes Hauptfeld {stage['hauptfeld']}")
        hauptfelder.add(stage["hauptfeld"])
        prompt = STAGES_TEXT.get(stage["name"])
        if prompt is None:
            finding.append(f"Stufe {stage['name']}: kein Prompttext gefunden")
            continue
        if not prompt.strip():
            finding.append(f"Stufe {stage['name']}: Prompttext ist leer")
    if len(hauptfelder) != len(measure.STAGES):
        finding.append("zwei Stufen haben dasselbe Hauptfeld")

    # Der lange Prompt muss der längste sein, der mittlere länger als der kurze.
    length = {name: len(text.split()) for name, text in STAGES_TEXT.items()}
    if not (length["kurz"] < length["mittel"] < length["lang"]):
        finding.append(f"Stufen sind nicht nach der Länge gestaffelt: {length}")

    # Die Antwortwortzahlen der Stufen: kurz misst die Reaktion, deshalb mit kurzer Antwort.
    answers = {stage["name"]: stage["woerter"] for stage in measure.STAGES}
    if not (answers["kurz"] < answers["mittel"]):
        finding.append(f"die kurze Stufe muss weniger Antwortwörter verlangen als die mittlere: {answers}")

    # Die Vergleichsfelder decken genau die drei Hauptfelder ab.
    compare_fields = {field["feld"] for field in measure.FIELDS}
    if compare_fields != hauptfelder:
        finding.append(f"Vergleichsfelder {sorted(compare_fields)} passen nicht zu den Hauptfeldern {sorted(hauptfelder)}")
    if not any(field["niedriger_besser"] for field in measure.FIELDS):
        finding.append("kein Vergleichsfeld ist kleiner-ist-besser (die Reaktion fehlt)")
    return finding


def prüfqualitaet() -> list[str]:
    finding = []
    tests = {test["prueft"]: test for test in measure.QUALITY}
    if len(tests) != 3:
        finding.append(f"{len(tests)} Testanfragen statt drei")
    for expects in EXPECTS:
        test = tests.get(expects["prueft"])
        if test is None:
            finding.append(f"Testanfrage {expects['muster']} fehlt")
            continue
        name = test["name"]
        if test["prompt"] == measure.SHORT_PROMPT and expects["prueft"] is not measure._zaehlt:
            finding.append(f"{name}: dieselbe Anfrage wie die Messstufe kurz")
        passed, reason = test["prueft"](expects["richtig"])
        if not passed:
            finding.append(f"{name}: die richtige Musterantwort fällt durch ({reason})")
        passed, _ = test["prueft"](expects["falsch"])
        if passed:
            finding.append(f"{name}: die falsche Musterantwort besteht")
    # Der Zähltest zählt rückwärts: eine Lücke darf nicht durchkommen, vorwärts auch nicht.
    zaehl = tests.get(measure._zaehlt)
    if zaehl is not None:
        zaehl_name = zaehl["name"]
        luecke = ", ".join(str(z) for z in list(range(40, 20, -1)) + list(range(19, 0, -2)))
        passed, _ = zaehl["prueft"](luecke)
        if passed:
            finding.append(f"{zaehl_name}: eine Lücke in der rückwärtsen Zahlenreihe besteht")
        passed, _ = zaehl["prueft"](", ".join(str(z) for z in range(1, 41)))
        if passed:
            finding.append(f"{zaehl_name}: vorwärts gezählte Zahlen bestehen")

    # Der Geschichttest: lang, mit den drei Namen, und ohne Endlosschleife.
    erzaehl = tests.get(measure._erzählt)
    if erzaehl is not None:
        erzaehl_name = erzaehl["name"]
        names = [pair[0] for pair in measure.NAMES]
        # Lang genug und mit allen drei Namen, aber ein Satz 160 Mal hintereinander.
        endlos = " ".join([f"{name} ging los." for name in names] +
                          [f"{names[0]} ging wieder los." for _ in range(160)])
        passed, reason = erzaehl["prueft"](endlos)
        if passed:
            finding.append(f"{erzaehl_name}: eine endlose Wiederholung besteht ({reason})")
        repetition = language.t(measure.KEYS_REPETITION,
                                  values={"verschieden": 0, "saetze": 0})
        vorn = repetition.split("(")[0].strip()
        if not vorn or not reason.startswith(vorn):
            finding.append(f"{erzaehl_name}: die Wiederholung wird nicht so erkannt: {reason}")
        without_names = _pattern_history()
        for _, variants in measure.NAMES:
            for variant in variants:
                without_names = without_names.replace(variant, "wer")
        passed, reason = erzaehl["prueft"](without_names)
        if passed:
            finding.append(f"{erzaehl_name}: eine Geschichte ohne die drei Namen besteht")
    return finding


def prüfkandidaten() -> list[str]:
    finding = []
    if sweep.candidate_number([]) != 1:
        finding.append("ohne Wertebereich erwartet: ein Kandidat")
    one = [sweep.Knopf("--adapt-swaps", "engine", [24, 48, 72, 96])]
    if sweep.candidate_number(one) != 4:
        finding.append("ein Wertebereich mit vier Werten ergibt vier Kandidaten")
    two = one + [sweep.Knopf("--pool-workers", "engine", [0, 4, 8])]
    if sweep.candidate_number(two) != 12:
        finding.append(f"vier mal drei Werte ergeben 12 Kandidaten, nicht {sweep.candidate_number(two)}")
    if sweep.CANDIDATES_LIMIT < 4:
        finding.append("die Kandidatengrenze ist zu niedrig angesetzt")
    return finding


def prüfumstellung() -> list[str]:
    """Die Gruppe schreibt: Config-Schlüssel oben hin, Flags in user_args, und die Vergleichsregel
    für die Testanfragen kann drei Zustände (bestanden, falsch, nicht gemessen)."""
    finding = []
    data = {"port": 8123, "effort_position": "end", "sampling": {"temperature": 0.7}, "user_args": []}
    strata_io.set_config(data, "effort_position", "start")
    if data.get("effort_position") != "start":
        finding.append("effort_position wird nicht oben in der Config geändert")
    strata_io.set_config(data, "sampling.top_p", 0.9)
    if data.get("sampling", {}).get("top_p") != 0.9:
        finding.append("sampling.top_p kommt nicht in den sampling-Block")
    strata_io.set_config(data, "mtp", "aus")
    if data.get("mtp") is not False:
        finding.append(f"der Schalter „aus“ wird nicht zu False: {data.get('mtp')!r}")
    mixed = [sweep.Change("--adapt-every", "engine", "5", ""),
                sweep.Change("effort_position", "server", "start", "")]
    kopie = {"user_args": [], "effort_position": "end"}
    sweep.Run._changes_on(None, kopie, mixed)
    if "--adapt-every" not in (kopie.get("user_args") or []):
        finding.append("ein Engine-Flag fehlt in user_args")
    if kopie.get("effort_position") != "start":
        finding.append("ein Config-Schlüssel (Klasse server) wird bei der Gruppe nicht geschrieben")

    verdict: dict = {"gruende": []}
    base = {"qualitaet": [{"name": "Zähltest", "bestanden": True}, {"name": "Formtest", "bestanden": True}]}
    candidate = {"qualitaet": [{"name": "Zähltest", "bestanden": False, "grund": "zu kurz"},
                              {"name": "Formtest", "bestanden": None, "grund": "keine Antwort"}]}
    if not measure._quality_compare(base, candidate, verdict):
        finding.append("ein durchgefallener Test verbietet das „nehmen“ nicht")
    verdict = {"gruende": []}
    if measure._quality_compare({"qualitaet": [{"name": "Zähltest", "bestanden": None}]},
                                      {"qualitaet": [{"name": "Zähltest", "bestanden": None}]}, verdict):
        finding.append("zweimal „nicht gemessen“ darf nicht verbieten")
    # Kaputte Altformate dürfen weder die Gründe noch die Namenssuche zum Absturz bringen.
    measure._quality_compare({"qualitaet": [{"name": ["kaputt"], "bestanden": True}]},
                             {"qualitaet": [{"name": "anderer", "bestanden": None}]},
                             {"gruende": None})
    return finding


def prüfumrechnung() -> list[str]:
    """Die Stufenauswertung: eine starke Streuung sperrt nicht mehr, und die beste Runde fehlt nicht."""
    finding = []

    def trial(value: float) -> measure.Round:
        r = measure.Round("Basis", "mittel")
        r.ttft_s, r.decode_tok_s, r.prompt_tok_s = 0.5, value, 0.0
        r.prompt_words, r.generated_words = 1150, 96
        r.answer_words, r.reasoning_words = 20, 76
        return r

    stage = next(s for s in measure.STAGES if s["hauptfeld"] == "decode_tok_s")
    weit = measure._stage_evaluate(stage, [trial(100.0), trial(190.0)])
    if not weit["gueltig"]:
        finding.append(f"eine weite Streuung sperrt die Stufe: {weit['grund']}")
    if "Streuung" in weit["grund"]:
        finding.append(f"die Streuung wird als Grund genannt: {weit['grund']!r}")
    if weit["streuung_prozent"] <= 25.0:
        finding.append(f"die Streuung wird nicht mehr berichtet ({weit['streuung_prozent']} %)")
    if weit["bestwert"] != 190.0 or weit["beste_runde"] != 2:
        finding.append(f"die beste Runde fehlt: {weit['bestwert']!r} / {weit['beste_runde']!r}")
    tight = measure._stage_evaluate(stage, [trial(100.0), trial(104.0)])
    if not tight["gueltig"]:
        finding.append(f"Streuung {tight['streuung_prozent']} % gilt nicht: {tight['grund']}")
    if tight["bestwert"] != 104.0:
        finding.append(f"die beste Runde einer engen Stufe ist falsch: {tight['bestwert']!r}")
    if tight["antwort_woerter"] != 20 or tight["denken_woerter"] != 76:
        finding.append(f"Antwort- und Denk-Wörter sind nicht getrennt: {tight['antwort_woerter']}/"
                      f"{tight['denken_woerter']}")
    if tight["generiert_woerter"] != 96:
        finding.append("die erzeugte Wortzahl fehlt in der Stufe")

    # Die Reaktion entscheidet nicht mehr über „nehmen, zwei Zahlen pro Feld bleiben aber erhalten.
    fields = {f["schluessel"]: f for f in measure.FIELDS}
    if fields["reaktion"]["entscheidend"]:
        finding.append("die Reaktion entscheidet noch über das Urteil")
    for keys in ("antworten", "prompt"):
        if not fields[keys]["entscheidend"] or not fields[keys]["bestfeld"]:
            finding.append(f"{keys}: ohne Entscheidungsregel oder ohne Bestfeld")

    base = {"decode_tok_s": 100.0, "decode_best": 130.0, "ttft_ms": 900.0, "ttft_best": 800.0,
             "prompt_tok_s": 1200.0, "prompt_best": 1300.0, "gueltig": {}}
    candidate = {"decode_tok_s": 118.0, "decode_best": 142.0, "ttft_ms": 700.0, "ttft_best": 650.0,
                "prompt_tok_s": 1250.0, "prompt_best": 1310.0, "gueltig": {}, "stufen": {}}
    verdict = measure.compare(base, candidate)
    if set(verdict["felder"]) != {field["anzeige"] for field in measure.FIELDS}:
        finding.append(f"die Vergleichsfelder heißen anders als die Tabelle: {sorted(verdict['felder'])}")
    if verdict["gewinn_best"] is None or verdict["gewinn"] is None:
        finding.append(f"es fehlt eine der beiden Gewinnzahlen: {verdict['gewinn']} / {verdict['gewinn_best']}")
    if not verdict["beide"]:
        finding.append("Median und beste Runde zeigen nicht beide einen positiven Gewinn")
    if verdict["felder"][fields["reaktion"]["anzeige"]].get("gewinn_best") is None:
        finding.append("die Reaktion hat keine zweite Zahl")
    only_reaction = {"decode_tok_s": 100.0, "decode_best": 100.0, "ttft_ms": 900.0, "ttft_best": 800.0,
                    "prompt_tok_s": 1200.0, "prompt_best": 1200.0, "gueltig": {}, "stufen": {}}
    verdict_reaction = measure.compare(base, only_reaction)
    if verdict_reaction["nimmt"]:
        finding.append("die Reaktion allein bringt ein nehmen zustande")
    if (verdict_reaction["gewinn"] or 0.0) > 0:
        finding.append(f"ein Reaktionssprung wird als Gewinn gezählt: {verdict_reaction['gewinn']}")

    # Alte Schwellen- und Rauschparameter bleiben lesbar, sperren aber nichts.
    klein = dict(candidate, decode_tok_s=101.0, decode_best=101.0,
                 prompt_tok_s=1200.0, prompt_best=1300.0)
    verdict_klein = measure.compare(base, klein, threshold=1000.0, noise_percent=36.5)
    if not verdict_klein["nimmt"]:
        finding.append("ein kleiner positiver Gewinn wird durch alte Parameter gesperrt")
    if verdict_klein["gewinn"] != 1.0:
        finding.append(f"der kleine Gewinn ist nicht 1 %: {verdict_klein['gewinn']}")
    if "schwelle" in verdict_klein:
        finding.append("das Urteil enthält noch eine wirksame Schwelle")
    negativ = dict(candidate, decode_tok_s=90.0, decode_best=90.0,
                   prompt_tok_s=1200.0, prompt_best=1300.0)
    if measure.compare(base, negativ)["nimmt"]:
        finding.append("ein negativer Antwortgewinn wird empfohlen")
    gemischt = dict(candidate, decode_tok_s=90.0, decode_best=90.0,
                    prompt_tok_s=1300.0, prompt_best=1300.0)
    gemischt_urteil = measure.compare(base, gemischt)
    if not gemischt_urteil["nimmt"]:
        finding.append("ein negativer Hauptwert sperrt einen anderen positiven Gewinn")
    if not any("slower" in str(grund) for grund in gemischt_urteil["gruende"]):
        finding.append("der negative Hauptwert fehlt als Warnung")
    ungueltig = measure.compare({"decode_tok_s": 0.0}, candidate)
    if ungueltig["gewinn"] is not None:
        finding.append("eine fehlende Basiszahl wird als Gewinn gewertet")
    ganz = measure.whole_verdict(base, [{"knopf": "candidate", "messung": candidate, "urteil": verdict}],
                                 threshold=1000.0, noise_percent=36.5)
    if "schwelle" in ganz:
        finding.append("die Gesamtbewertung enthält noch eine Schwelle")
    legacy = measure.whole_verdict(base, [{
        "knopf": "legacy", "messung": candidate,
        "urteil": {"gewinn": 999.0, "nimmt": False,
                   "felder": {"Antworten": {"gewinn_prozent": 999.0}}}}])
    if legacy["gewinn"] != verdict["gewinn"] or legacy["bester"] != "legacy":
        finding.append("ein altes Urteil oder ein alter Feldname überschreibt die Neubewertung")
    mixed_summary = measure.whole_verdict(base, [{"knopf": "mixed", "messung": gemischt,
                                                   "urteil": gemischt_urteil}])
    if not any("slower" in str(point) for point in mixed_summary["punkte"]):
        finding.append("eine Warnung verschwindet bei einer positiven Gesamtempfehlung")
    quality_base = dict(base, qualitaet=[{"name": "counting test", "bestanden": True}])
    high = dict(candidate, decode_tok_s=120.0,
                qualitaet=[{"name": "counting test", "bestanden": False}])
    low = dict(candidate, decode_tok_s=110.0,
               qualitaet=[{"name": "counting test", "bestanden": True}])
    quality_summary = measure.whole_verdict(quality_base, [
        {"knopf": "high", "messung": high, "urteil": {}},
        {"knopf": "low", "messung": low, "urteil": {}}])
    if quality_summary["bester"] != "low" or quality_summary["gewinn"] != 10.0:
        finding.append("ein höherer Qualitätsverlust maskiert die beste Empfehlung")
    ohne_messung = measure.whole_verdict(base, [
        {"knopf": "alt", "messung": None, "urteil": {"gewinn": 999.0}}])
    if ohne_messung["gewinn"] is not None:
        finding.append("ein Eintrag ohne Messblock wird als gemessener Gewinn gezählt")
    ungueltig_flag = measure.whole_verdict(base, [{
        "knopf": "alt", "messung": dict(candidate, gueltig={"antworten": False}),
        "urteil": {"gewinn": 999.0}}])
    if ungueltig_flag["gewinn"] is not None:
        finding.append("eine ausdrücklich ungültige Messung wird als Gewinn gezählt")
    measure.whole_verdict({"qualitaet": [{"name": ["kaputt"], "bestanden": True}]}, [{
        "knopf": "alt", "messung": dict(candidate, qualitaet=[{"name": ["kaputt"], "bestanden": False}]),
        "urteil": verdict}])
    if measure.noise_warns("kaputt") or measure.noise_warns(float("nan")):
        finding.append("ein kaputter Rauschwert erzeugt einen Hinweis oder einen Absturz")
    extreme_verdict = {"felder": {}, "gruende": []}
    extreme_gain = measure._gain({"decode_tok_s": 1e-308}, {"decode_tok_s": 1e308},
                                 measure.FIELDS[0], extreme_verdict)
    if extreme_gain != (None, None):
        finding.append("eine überlaufende Rechnung wird als endlicher Gewinn ausgegeben")

    # Hohes Rauschen ist nur ein Hinweis; es sperrt weder Messung noch Empfehlung.
    if not measure.noise_warns(36.5):
        finding.append("36,5 % Rauschen gelten nicht als Warnung")
    if measure.noise_warns(4.0):
        finding.append("4 % Rauschen werden als Warnung gemeldet")

    # Der runde Prompt: gleiche Länge, aber ein anderer Anfang, damit der Zwischenspeicher nicht trifft.
    long = next(s for s in measure.STAGES if s["name"] == "lang")
    a, b = measure._fresh_prompt(long, 1), measure._fresh_prompt(long, 2)
    if a == b:
        finding.append("zwei Runden derselben Stufe haben denselben Prompt (Zwischenspeicher-Trick)")
    if abs(len(a.split()) - len(measure.LONG_PROMPT.split())) > 8:
        finding.append("der frische Prompt verschiebt die Wortzahl des Promptes")
    short = next(s for s in measure.STAGES if s["name"] == "kurz")
    if measure._fresh_prompt(short, 1) != measure.SHORT_PROMPT:
        finding.append("die Kurzstufe soll ihren festen Prompt behalten")

    # Die Testanfragen müssen Platz für das Denken bekommen: das letzte Mal war die Antwort leer.
    for test in measure.QUALITY:
        if test["woerter"] + measure.THOUGHT_SPACE < 900:
            finding.append(f"{test['name']}: zu wenig Platz fürs Denken ({test['woerter']} + {measure.THOUGHT_SPACE})")
    return finding


def prüfe_serverzahlen() -> list[str]:
    """Die eignen Zahlen des Servers kommen von /v1/status und bleiben eine Einzelanfrage-Zahl.

    Früher standen diese Felder aus `/status` (tok_s_mean und prefill_tok_s_mean) — dieses Build
    nennt dort kein einziges davon, also blieb der Vergleich mit der Wanduhr-Messung immer leer.
    Geprüft wird auch, dass der Messblock die Zahlen überhaupt einbaut.
    """
    import inspect

    findings: list[str] = []
    ursprung = measure._v1_status
    measure._v1_status = lambda port, keys=None: (200, {
        "last_timings": {"at": 111, "predicted_per_second": 72.9, "prompt_per_second": 978.2}})
    try:
        bericht = measure.server_numbers(8080, None)
    finally:
        measure._v1_status = ursprung
    if bericht.get("server_tok_s") != 72.9 or bericht.get("server_prefill_tok_s") != 978.2:
        findings.append(f"die eignen Zahlen des Servers: {bericht}")
    if bericht.get("server_at") != 111:
        findings.append(f"der Zeitstempel der Anfrage fehlt: {bericht}")

    measure._v1_status = lambda port, keys=None: (200, {"busy": False, "generated": 345})
    try:
        leer = measure.server_numbers(8080, None)
    finally:
        measure._v1_status = ursprung
    if leer:
        findings.append(f"das schmale /status liefert Zahlen, die es nicht nennt: {leer}")

    if "server_numbers(" not in inspect.getsource(measure.messblock):
        findings.append("der Messblock baut die eignen Zahlen des Servers nicht ein")
    return findings


def prüfbeobachtung() -> list[str]:
    """Der Beobachter zählt pro Anfrage nur eine Probe und rechnet min, max und Mittel.

    Der Server nennt in `last_timings` die Zahlen seiner letzten Anfrage samt Zeitstempel `at`;
    derselbe Zeitstempel darf nicht zweimal in die Reihe. Der Anfrage-Zähler `activity.requests`
    wird als Unterschied über den Zeitraum gelesen. Geprüft wird mit einer vorgesprochenen
    /v1-status-Auskunft; es wird kein Server gefragt und nichts gestartet.
    """
    findings: list[str] = []

    def status(zeitstempel, decode, prefill, fragte, antwortete, treffer, anfragen):
        return {"model": "probe-modell", "engine": "0.1.97", "cache_max_tokens": 307200,
                "last_timings": {"at": zeitstempel, "predicted_per_second": decode,
                                  "prompt_per_second": prefill, "prompt_n": fragte,
                                  "predicted_n": antwortete, "hit_rate": treffer},
                "activity": {"requests": anfragen},
                "machine": {"gpu": {"util_pct": 40}}}

    folge = iter([status(1, 10, 500, 100, 20, 0.5, 5), status(1, 10, 500, 100, 20, 0.5, 5),
                  status(2, 30, 900, 200, 40, 0.7, 8), status(2, 30, 900, 200, 40, 0.7, 8),
                  status(3, 50, 700, 300, 60, 0.9, 12), status(3, 50, 700, 300, 60, 0.9, 12)])
    ursprung = measure._v1_status
    measure._v1_status = lambda port, keys=None: (200, next(folge))
    try:
        bericht = measure.beobachtung(8080, dauer_s=1.0, schritt_s=0.2)
    finally:
        measure._v1_status = ursprung
    antworten = bericht.get("antworten") or {}
    if antworten.get("folgen") != [10.0, 30.0, 50.0]:
        findings.append(f"derselbe Zeitstempel zählt mehrfach: {antworten.get('folgen')}")
    if antworten.get("mittel") != 30.0 or antworten.get("kleinste") != 10.0 \
            or antworten.get("groesste") != 50.0:
        findings.append(f"min, max und Mittel der Antworten stimmen nicht: {antworten}")
    if (bericht.get("lesen") or {}).get("mittel") != 700.0:
        findings.append(f"das Mittel des Lesens stimmt nicht: {bericht.get('lesen')}")
    if bericht.get("anfragen") != 7:
        findings.append(f"die Anfragen über den Zeitraum: {bericht.get('anfragen')}, erwartet 7")
    if bericht.get("prompt_wiederverwendet") != 0.7:
        findings.append(f"die Prompt-Wiederverwendung: {bericht.get('prompt_wiederverwendet')}")
    if bericht.get("worte_gefragt") != 200 or bericht.get("worte_geantwortet") != 40:
        findings.append(f"die Wortzahlen pro Anfrage: {bericht.get('worte_gefragt')} in, "
                        f"{bericht.get('worte_geantwortet')} out")
    if bericht.get("modell") != "probe-modell" or bericht.get("kontext") != 307200:
        findings.append(f"Modell und Kontext aus /status: {bericht.get('modell')}, "
                        f"{bericht.get('kontext')}")

    ohne = measure._v1_status
    measure._v1_status = lambda port, keys=None: (0, {})
    try:
        leer = measure.beobachtung(8080, dauer_s=0.4, schritt_s=0.2)
    finally:
        measure._v1_status = ohne
    if not leer.get("fehler"):
        findings.append("ein Server ohne Auskunft wird nicht als Fehler gemeldet")
    elif "8080" not in str(leer.get("fehler")):
        findings.append(f"der Fehler nennt den Port nicht: {leer.get('fehler')}")
    if (leier := leer.get("antworten") or {}).get("folgen"):
        findings.append(f"ein Server ohne Auskunft bekommt Messwerte: {leier.get('folgen')}")

    # Die weite Auskunft liegt auf /v1/status: das schmale /status nennt last_timings nicht.
    gesendet: dict[str, str] = {}

    def fanger(anfrage, *args, **kwargs):
        gesendet["weg"] = getattr(anfrage, "full_url", str(anfrage))
        raise measure.urllib.error.URLError("kein Server im Prüfstück")

    urello = measure.urllib.request.urlopen
    measure.urllib.request.urlopen = fanger
    try:
        mass = measure.beobachtung(8080, dauer_s=0.4, schritt_s=0.2)
    finally:
        measure.urllib.request.urlopen = urello
    if not str(gesendet.get("weg", "")).endswith("/v1/status"):
        findings.append(f"die Beobachtung liest nicht /v1/status: {gesendet.get('weg')!r}")
    if (mass.get("antworten") or {}).get("folgen"):
        findings.append("ein nicht erreichbarer Server bekommt Messwerte")
    return findings


def display() -> int:
    findings = (prüfschritte() + prüfqualitaet() + prüfkandidaten() + prüfumstellung()
                + prüfumrechnung() + prüfe_serverzahlen() + prüfbeobachtung())
    print(f"Stufen: {', '.join(stage['name'] for stage in measure.STAGES)}")
    print(f"Testanfragen: {', '.join(test['name'] for test in measure.QUALITY)}")
    print(f"Wortzahlen der Prompttexte: "
          f"kurz {len(measure.SHORT_PROMPT.split())}, mittel {len(measure.MITTLERER_PROMPT.split())}, "
          f"lang {len(measure.LONG_PROMPT.split())}")
    print(f"Kandidaten ohne Wertebereich: {sweep.candidate_number([])}")
    print(f"Funde: {len(findings)}")
    for hit in findings:
        print(f"  {hit}")
    return len(findings)


if __name__ == "__main__":
    sys.exit(1 if display() else 0)
