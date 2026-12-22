"""Messen, was ein laufender Strata-Server wirklich liefert, und beantworten, was er dabei sagt.

Gemessen wird über dieselbe Schnittstelle, die auch die Programme verwenden: /v1/chat/completions mit Strom.

Der Messblock läuft in drei festen Stufen, ohne Auswahl im Bildschirm:

  kurz    ein kurzer Prompt, 24 Antwortwörter     -> die Reaktion (ttft: Zeit bis zum ersten Wort)
  mittel  ein Prompt von rund 1 150 Wörtern       -> das Antworten (Wörter/s beim Erzeugen)
  lang    ein Prompt von rund 2 400 Wörtern       -> das Lesen (Wörter/s beim Prompt)

Drei Zahlen pro Runde, alle aus der gemessenen Zeit und den Wortzahlen des Servers:

  ttft        Zeit bis zum ersten Wort (der Nutzer wartet genau darauf)
  decode      Wörter pro Sekunde beim Antworten: (letzte - erste Zeit) / (Wörter - 1)
  prompt      Wörter pro Sekunde beim Lesen: Prompt-Wörter / (erste Zeit - Anfragebeginn)

Dazu die Zahlen des Servers selbst (tok_s_mean und prefill_tok_s_mean aus /status), damit eine
Wanduhr-Messung und die interne Messung nebeneinander stehen und nicht vermischt werden.

Nach den Messrunden kommen drei Anfragen auf die Antwortqualität: eine Zähl-, eine Rechen- und eine
Formaufgabe. Eine schnellere Konfiguration, die diese Aufgaben nicht mehr richtig beantwortet, ist
kein Gewinn - deshalb entscheidet die Qualität über „nehmen“ mit.

Warum gegen den laufenden Server und nicht gegen die Engine allein: die Engine misst "wie schnell
kann diese Konfiguration decodieren", der Nutzer spürt aber den Weg durch Warteschlange, Prompt-
Behandlung und Strom. Beides ist nicht dasselbe, also wird beides getrennt ausgewiesen.
"""
from __future__ import annotations

import json
import re
import statistics
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
import language

# Der Satz, aus dem die Prompte zusammengesetzt werden. Die Wortzahlen hängen an ihm; gemessen wurde
# in der letzten Stufe 2 413 Prompt-Wörter (20.12.2026, derselbe Rechner, den der Tuner bedient).
SENTENCE = ("Der Speicher wirdknapp, also schichtet die Engine Experten zwischen Grafikspeicher, "
        "Arbeitsspeicher und Festplatte hin und her. Jede Schicht kostet Zeit, und welche Schicht "
        "gerade die richtige ist, hängt am Rechner mehr als am Modell. ")
_VORTEXT = "Fasse den folgenden Text zusammen und nenne die wichtigsten Punkte. Text: "

KURZER_PROMPT = "Nenne die ersten vierzig ganzen Zahlen, durch Kommas getrennt, ohne Erklärung."
MITTLERER_PROMPT = _VORTEXT + SENTENCE * 22
LANGER_PROMPT = _VORTEXT + SENTENCE * 46

# Die drei Stufen: Prompt, Antwortwörter, Zielzahl der Prompt-Wörter und die Hauptzahl der Stufe.
# Die Zielzahlen sind Wortzahlen des Servers (prompt_tokens), nicht die Zeichen des Promptes: die
# letzte Messung zählte 2 413 Prompt-Wörter bei LANGER_PROMPT (20.12.2026, derselbe Rechner). Beim
# kurzen Prompt steht die Zielzahl auf 0 — dort geht es um die Reaktion, nicht um die Promptgröße.
STAGES = (
    {"name": "kurz", "anzeige": language.t("measure.stage.short"), "prompt": KURZER_PROMPT, "woerter": 24,
     "ziel_prompt_woerter": 0, "hauptfeld": "ttft_ms"},
    {"name": "mittel", "anzeige": language.t("measure.stage.medium"), "prompt": MITTLERER_PROMPT, "woerter": 96,
     "ziel_prompt_woerter": 1150, "hauptfeld": "decode_tok_s", "frisch": True},
    {"name": "lang", "anzeige": language.t("measure.stage.long"), "prompt": LANGER_PROMPT, "woerter": 96,
     "ziel_prompt_woerter": 2400, "hauptfeld": "prompt_tok_s", "frisch": True},
)


# Ab dieser Streuung der Runden wird sie auf der Ergebnisseite als auffällig gemeldet. Bewertet
# wird sie nicht mehr (Entscheidung des Nutzers am 20.12.2026): auf einem ausgelasteten Rechner
# schwankt dieselbe Konfiguration von Haus aus, der Lauf von 17:24 Uhr maß 27,6 % Messrauschen.
STREUUNGSGRENZE = 25.0

# Der Platz, den die Testanfragen dem Denken lassen, zusätzlich zum Platz für die Antwort. Ohne ihn
# frisst das Denken das Antwortlimit und die Prüfung sieht nie eine Antwort (gemessen am 20.12.2026:
# 220 / 24 / 120 Wörter Platz, alles davon Denken, die Antwort blieb leer).
DENK_PLATZ = 900


def _frischer_prompt(stage: dict[str, Any], trial: int) -> str:
    """Der Prompt einer Runde, dessen Anfang in jeder Runde anders lautet.

    Ohne das liegt der zweite Durchlauf desselben Promptes komplett im Zwischenspeicher des Servers:
    gemessen am 20.12.2026 Reaktion 1 750 ms gegen 58 ms und 1 378 gegen 41 633 Wörter/s in ein und
    derselben Stufe. Die Lesezahl wäre dann ein Zwischenspeicher-Treffer, kein Lesen."""
    if not stage.get("frisch"):
        return stage["prompt"]
    return f"Vorwort {trial}. " + stage["prompt"]


@dataclass
class Round:
    config: str
    stage: str = ""
    prompt_woerter: int = 0
    generated_words: int = 0
    answer_words: int = 0
    ttft_s: float | None = None
    decode_tok_s: float | None = None
    prompt_tok_s: float | None = None
    reasoning_words: int = 0
    answer: str = ""
    thought: str = ""
    abort: str = ""
    errors: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"konfiguration": self.config, "stufe": self.stage,
                "prompt_woerter": self.prompt_woerter, "generiert_woerter": self.generated_words,
                "antwort_woerter": self.answer_words, "denken_woerter": self.reasoning_words,
                "ttft_ms": round(self.ttft_s * 1000, 1) if self.ttft_s is not None else None,
                "decode_tok_s": round(self.decode_tok_s, 2) if self.decode_tok_s else None,
                "prompt_tok_s": round(self.prompt_tok_s, 1) if self.prompt_tok_s else None,
                "antwort": self.answer[:400], "gedacht": self.thought[:400],
                "abbruch": self.abort, "fehler": self.errors}


def anfrage_koerper(prompt: str, *, words: int, defaults: dict[str, Any] | None = None,
                    extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Der Anfragekörper einer Messrunde.

    Die Wort-Auswahl und der Reasoning-Grund stehen in der Anfrage, so wie sie eingestellt sind
    (die Chat-Vorgaben neben der Config-Datei); ein Prüfwert aus `zusatz` setzt sich durch. Ohne
    diese Vorgaben ließ die Anfrage die Auswahl immer auf der Engine-Vorgabe stehen und die
    Messung sagte nichts über das, was der Nutzer eingestellt hat (20.12.2026: jede Anfrage mit
    `temperature: 0` geschrieben)."""
    koerper: dict[str, Any] = {"model": "strata", "stream": True, "max_tokens": words}
    koerper.update(defaults or {})
    koerper["messages"] = [{"role": "user", "content": prompt}]
    if extra:
        koerper.update(extra)
    return koerper


def greedy_defaults(defaults: dict[str, Any] | None) -> dict[str, Any]:
    """Dieselben Vorgaben, nur mit fester Wortwahl: die Testanfragen vergleichen Antworten mit
    Musterantworten, und eine freie Wortwahl macht jeden Vergleich unzuverlässig."""
    mixed = dict(defaults or {})
    mixed["temperature"] = 0
    return mixed


def a_round(port: int, *, prompt: str, words: int = 64, keys: str | None = None,
               config: str = "", timeout: float = 900.0, remark: str = "",
               stage: str = "", extra: dict[str, Any] | None = None,
               defaults: dict[str, Any] | None = None) -> Round:
    """Ein Strom-Durchlauf; die Zeiten stammen von dieser Uhr, die Wortzahlen vom Server."""
    koerper = anfrage_koerper(prompt, words=words, defaults=defaults, extra=extra)
    request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", method="POST")
    request.add_header("content-type", "application/json")
    if keys:
        request.add_header("authorization", f"Bearer {keys}")
    request.data = json.dumps(koerper).encode("utf-8")
    trial = Round(config or remark, stage)
    beginning = time.monotonic()
    first: float | None = None
    last = beginning
    gezählt = 0
    thought_words = 0
    abort = ""
    usage: dict[str, Any] = {}
    text: list[str] = []
    thinks: list[str] = []
    answer: list[str] = []
    try:
        with urllib.request.urlopen(request, timeout=timeout) as antwort_stream:
            for line in antwort_stream:
                if not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    break
                try:
                    stueck = json.loads(payload)
                except ValueError:
                    continue
                if stueck.get("usage"):
                    usage = stueck["usage"]
                choices = stueck.get("choices") or []
                delta = (choices[0].get("delta") or {}) if choices else {}
                # Ein denkendes Modell schickt den größten Teil als reasoning_content, nicht als content.
                # Beides sind erzeugte Wörter; nur zusammen ergibt sie die wirkliche Antwortgeschwindigkeit.
                # Getrennt gehalten wird beides trotzdem: die Qualitätsprüfung sieht nur die Antwort.
                content = (delta.get("content") or "") + (delta.get("reasoning_content") or "")
                if delta.get("reasoning_content"):
                    thought_words += 1
                    thinks.append(delta["reasoning_content"])
                if delta.get("content"):
                    answer.append(delta["content"])
                end = choices[0].get("finish_reason") if choices else None
                if end:
                    abort = end
                if content:
                    now = time.monotonic()
                    if first is None:
                        first = now
                    last = now
                    text.append(content)
                    gezählt += 1
    except urllib.error.HTTPError as exc:
        trial.errors = f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}"
        return trial
    except (urllib.error.URLError, OSError) as exc:
        trial.errors = str(exc)
        return trial
    if first is None:
        trial.errors = language.t("measure.server_without_words")
        return trial
    generated = int(usage.get("completion_tokens") or 0) or max(1, gezählt)
    prompt_woerter = int(usage.get("prompt_tokens") or 0)
    antwort_text = "".join(answer)
    denk_text = "".join(thinks)
    trial.ttft_s = first - beginning
    trial.generated_words = generated
    trial.prompt_woerter = prompt_woerter
    # Getrennt gezählt: die Antwort ist, was der Nutzer sieht, das Denken davor ist eigene Arbeit.
    trial.answer_words = len(antwort_text.split())
    trial.reasoning_words = len(denk_text.split()) or thought_words
    if generated > 1 and last > first:
        trial.decode_tok_s = (generated - 1) / (last - first)
    if prompt_woerter and trial.ttft_s > 0:
        trial.prompt_tok_s = prompt_woerter / trial.ttft_s
    trial.answer = antwort_text
    trial.thought = denk_text
    trial.abort = abort
    return trial


# --------------------------------------------------------------------------- der Messblock in drei Stufen

def messblock(port: int, *, config: str, rounds: int = 3, keys: str | None = None,
              pausen_s: float = 1.0, warm_up: bool = True, extra: dict[str, Any] | None = None,
              defaults: dict[str, Any] | None = None) -> dict[str, Any]:
    """Die drei Stufen der Reihe nach: kurz, mittel, lang. Pro Stufe `runden` Runden.

    Vorweg eine weggeworfene Runde: direkt nach dem Start einer Engine sind Seiten-Cache,
    Experten-Tabelle und die wachsenden Schichten noch kalt, und eine kalte Runde ist kein
    Messwert, sondern ein Ladegeraeusch. Beim ersten Lauf auf diesem Rechner betrug die Streuung
    der Basis ohne diese Runde 21,5 %, mit ihr deutlich weniger.
    """
    if warm_up:
        a_round(port, prompt=KURZER_PROMPT, words=24, keys=keys,
                   config=config + " (warm)", stage="warmlauf", defaults=defaults)
        time.sleep(pausen_s)

    single: list[Round] = []
    stages: dict[str, Any] = {}
    errors: list[str] = []
    for stage in STAGES:
        rounds_list: list[Round] = []
        for nr in range(1, max(1, rounds) + 1):
            r = a_round(port, prompt=_frischer_prompt(stage, nr), words=stage["woerter"],
                           keys=keys,
                           config=config, stage=stage["name"], extra=extra,
                           defaults=defaults)
            rounds_list.append(r)
            single.append(r)
            if r.errors:
                errors.append(f"{stage['name']}: {r.errors}")
                break
            time.sleep(pausen_s)
        stages[stage["name"]] = _stage_evaluate(stage, rounds_list)

    short, middle, long = stages["kurz"], stages["mittel"], stages["lang"]
    output: dict[str, Any] = {
        "konfiguration": config,
        "runden": max(1, rounds),
        "stufen": stages,
        # Die Hauptzahlen der drei Stufen noch oben, damit die schmale Tabelle daran hängt.
        "ttft_ms": short["ttft_ms"],
        "ttft_streuung": short["streuung"],
        "decode_tok_s": middle["decode_tok_s"],
        "decode_streuung": middle["streuung"],
        "prompt_tok_s": long["prompt_tok_s"],
        "prompt_streuung": long["streuung"],
        "ttft_best": short["bestwert"],
        "decode_best": middle["bestwert"],
        "prompt_best": long["bestwert"],
        "gueltig": {"antworten": bool(middle["gueltig"]), "prompt": bool(long["gueltig"]),
                    "reaktion": bool(short["gueltig"])},
        "fehler": "; ".join(errors),
        "einzeln": [r.to_dict() for r in single],
    }
    code, status = _status(port, keys)
    if code == 200 and isinstance(status, dict):
        output["server_tok_s"] = status.get("tok_s_mean") or (status.get("engine") or {}).get("tok_s_mean")
        output["server_prefill_tok_s"] = status.get("prefill_tok_s_mean") or (status.get("engine") or {}).get("prefill_tok_s_mean")
    return output


def _top_round(ok: list["Runde"], field: str) -> int | None:
    """Die Nummer der besten Runde (1 gezählt, über die brauchbaren Runden). Bei ttft_s ist die
    kleinste Zahl die beste, sonst die größte — das Feld entscheidet über beide Richtungen."""
    values = [(nr, getattr(trial, field)) for nr, trial in enumerate(ok, 1) if getattr(trial, field)]
    if not values:
        return None
    smaller = field == "ttft_s"
    return min(values, key=lambda pa: pa[1])[0] if smaller else max(values, key=lambda pa: pa[1])[0]


def _stage_evaluate(stage: dict[str, Any], rounds: list[Round]) -> dict[str, Any]:
    """Die Zahlen einer Stufe. Eine Stufe gilt nicht, wenn zu wenige Runden liefen oder die
    gemessene Promptzahl mehr als 20 % vom Ziel abweicht. Die Streuung der Runden wird berichtet,
    aber nicht mehr bewertet — verglichen wird die beste Runde gegen die beste Runde."""
    ok = [r for r in rounds if not r.errors]
    decode = [r.decode_tok_s for r in ok if r.decode_tok_s]
    ttft = [r.ttft_s for r in ok if r.ttft_s is not None]
    prompt = [r.prompt_tok_s for r in ok if r.prompt_tok_s]
    prompt_woerter = statistics.median([r.prompt_woerter for r in ok]) if ok else 0
    target = stage["ziel_prompt_woerter"]
    next_to_at = target <= 0 or abs(prompt_woerter - target) <= 0.2 * target
    reasons = []
    if len(ok) < 2:
        reasons.append(language.t("helper.rounds_usable", values={"anzahl": len(ok), "gesamt": len(rounds)}))
    if not next_to_at:
        reasons.append(language.t("helper.prompt_deviation", values={"wert": f"{prompt_woerter:.0f}", "ziel": target}))
    haupt = stage["hauptfeld"]
    # Die Streuung wird nur noch berichtet, nicht mehr bewertet: auf einem ausgelasteten Rechner
     # schwanken die Runden einer Konfiguration von Haus aus (der Nutzer am 20.12.2026: „Tests werden
     # meistens auf einem voll ausgelasteten System gemacht … große Schwankungen"). Verglichen wird
     # stattdessen die beste Runde gegen die beste Runde — zwei Zahlen, die zusammenpassen müssen.
    if haupt == "decode_tok_s":
        spread = (max(decode) - min(decode)) if len(decode) > 1 else 0.0
        best_value, top_round = (max(decode), _top_round(ok, "decode_tok_s")) if decode else (None, None)
    elif haupt == "prompt_tok_s":
        spread = (max(prompt) - min(prompt)) if len(prompt) > 1 else 0.0
        best_value, top_round = (max(prompt), _top_round(ok, "prompt_tok_s")) if prompt else (None, None)
    else:
        spread = (max(ttft) - min(ttft)) * 1000 if len(ttft) > 1 else 0.0
        best_value = (min(ttft) * 1000) if ttft else None
        top_round = _top_round(ok, "ttft_s") if ttft else None
    # Die Hauptzahl selbst, damit die Streuung daran als Prozent gelesen werden kann.
    hauptzahl = {"ttft_ms": (statistics.median(ttft) * 1000 if ttft else 0),
                 "decode_tok_s": (statistics.median(decode) if decode else 0),
                 "prompt_tok_s": (statistics.median(prompt) if prompt else 0)}[haupt]
    spread_percent = round(spread / hauptzahl * 100.0, 1) if hauptzahl else 0.0
    return {
        "anzeige": stage["anzeige"],
        "hauptfeld": stage["hauptfeld"],
        "runden": len(rounds),
        "brauchbar": len(ok),
        "prompt_woerter": round(prompt_woerter),
        "generiert_woerter": round(statistics.median([r.generated_words for r in ok])) if ok else 0,
        "antwort_woerter": round(statistics.median([r.answer_words for r in ok])) if ok else 0,
        "denken_woerter": round(statistics.median([r.reasoning_words for r in ok])) if ok else 0,
        "ttft_ms": round(statistics.median([r.ttft_s for r in ok]) * 1000, 1) if ttft else None,
        "decode_tok_s": round(statistics.median(decode), 2) if decode else None,
        "prompt_tok_s": round(statistics.median(prompt), 1) if prompt else None,
        "streuung": round(spread, 3),
        "streuung_prozent": spread_percent,
        "bestwert": (round(best_value, 3) if isinstance(best_value, (int, float)) else None),
        "beste_runde": top_round,
        "gueltig": bool(len(ok) >= 2 and next_to_at and (decode or ttft or prompt)),
        "grund": "; ".join(reasons),
        "einzeln": [r.to_dict() for r in rounds],
    }


# --------------------------------------------------------------------------- die Antwortqualität

def _zaehlt(answer: str) -> tuple[bool, str]:
    """Vierzig ganze Zahlen rückwärts, von 40 herunter auf 1, lückenlos in Schritten von 1.

    Rückwärts zählt das Modell absichtlich gegen seine Gewohnheit: vorwärts liefert ein denkendes
    Modell oft 0 bis 39 (gemessen am 20. Dezember 2026), und das wäre keine Aufgabe mehr."""
    numbers = [int(w) for w in re.findall(r"\d+", answer)]
    if len(numbers) < 40:
        return False, language.t("helper.numbers_in_answer", values={"anzahl": len(numbers)})
    if numbers[:40] != list(range(40, 0, -1)):
        return False, language.t("helper.numbers_wrong", values={"erste": numbers[0]})
    return True, ""


def _rechnet(answer: str) -> tuple[bool, str]:
    """Die mehrstufige Aufgabe: 17 Kisten mit 23 Flaschen, 118 verkauft, 6 Kisten mit 9 Flaschen dazu.
    17 * 23 = 391, -118 = 273, +54 = 327.

    Die Antwort darf die Zwischenzahlen nennen; gesucht ist das Ergebnis 327."""
    numbers = [w for w in re.findall(r"\d+", answer)]
    if not numbers:
        return False, language.t("helper.no_number")
    if "327" not in numbers:
        return False, language.t("helper.number_found", values={"gefunde": ", ".join(numbers[:8])})
    return True, ""


def _erzählt(answer: str) -> tuple[bool, str]:
    """Die lange Geschichte: Wörterzahl, die drei Namen, und kein Ende in der Wiederholung.

    Zwei DIN-A4-Seiten sind rund 1 000 Wörter. Die untere Kante liegt bei 500 — wer zu früh aufhört,
    zeigt hier auch, dass ihm bei langen Antworten die Puste ausgeht."""
    words = len(answer.split())
    if words < GESCHICHT_MIN_WÖRTER:
        return False, language.t("helper.word_instead", values={"woerter": words})
    lack = [name for name, variants in NAMES
              if not any(re.search(rf"\b{re.escape(w)}\b", answer) for w in variants)]
    if lack:
        return False, language.t("helper.names_missing", values={"fehlende": ", ".join(lack)})
    saetze = [s.strip() for s in re.split(r"[.!?]+\s", answer.strip()) if s.strip()]
    if len(saetze) >= 8 and len(set(saetze)) < 0.6 * len(saetze):
        return False, language.t(SCHLUESSEL_WIEDERHOLUNG,
                          values={"verschieden": len(set(saetze)), "saetze": len(saetze)})
    return True, ""


#: Der Schlüssel des Grundtextes bei einer Wiederholung. Ein Prüfstück vergleicht ihn über diesen
#: Schlüssel und nicht über ein Wort: das Wort steht in der Sprachdatei und darf geändert werden.
SCHLUESSEL_WIEDERHOLUNG = "helper.answer_repeated"


# Die drei Personen der Geschichte. Geprüft wird jeder Name für sich; genannt werden darf er mit
# vollem Namen oder beim Nachnamen allein.
NAMES = (("Elon Musk", ("Elon Musk", "Musk")),
         ("Jeff Bezos", ("Jeff Bezos", "Bezos")),
         ("Bill Gates", ("Bill Gates", "Gates")))
# Zwei DIN-A4-Seiten sind rund 1 000 Wörter; 500 sind die untere Kante, die noch als zwei Seiten zählt.
GESCHICHT_MIN_WÖRTER = 500

QUALITY = (
    {"name": language.t("measure.query.count"),
     "prompt": "Zähle rückwärts: nenne die Zahlen von 40 bis 1, durch Kommas getrennt, ohne Erklärung.",
     "woerter": 220, "prueft": _zaehlt, "erklaerung": language.t("measure.query.count_explain")},
    {"name": language.t("measure.query.math"),
     "prompt": ("Ein Verein kauft 17 Kisten mit je 23 Flaschen. Nach einer Feier sind 118 Flaschen "
                "verkauft, und 6 weitere Kisten mit je 9 Flaschen kommen dazu. Wie viele Flaschen hat "
                "der Verein jetzt? Antworte nur mit der Zahl."),
     "woerter": 200, "prueft": _rechnet, "erklaerung": language.t("measure.query.math_explain")},
    {"name": language.t("measure.query.story"),
     "prompt": ("Schreibe eine Geschichte über zwei volle DIN-A4-Seiten, also rund 1 000 Wörter, über "
                "die drei Personen Elon Musk, Jeff Bezos und Bill Gates. Sie hat einen Anfang, einen "
                "Mittelteil und ein Ende. Antworte nur mit der Geschichte."),
     "woerter": 2600, "prueft": _erzählt, "erklaerung": language.t("measure.query.story_explain")},
)


def quality_measure(port: int, *, config: str, keys: str | None = None,
                     pausen_s: float = 1.0,
                     extra: dict[str, Any] | None = None,
                     defaults: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Die drei Testanfragen beantworten lassen und prüfen. Läuft pro Messblock, also auch bei der Basis.

    Gefragt wird die Antwort, nicht das Denken davor: bleibt der sichtbare Teil leer (das Denken hat
    den ganzen Platz gefüllt), gilt der Test als „nicht gemessen“ und nicht als falsch. `bestanden`
    ist dann None."""
    results: list[dict[str, Any]] = []
    for test in QUALITY:
        trial = a_round(port, prompt=test["prompt"], words=test["woerter"] + DENK_PLATZ,
                           keys=keys,
                           config=config, stage="qualität", extra=extra,
                           defaults=greedy_defaults(defaults))
        if trial.errors:
            passed, reason = False, trial.errors
        elif not trial.answer_words:
            passed = None
            reason = language.t("measure.query.no_answer_thinking",
                               values={"gedacht": trial.reasoning_words,
                                       "platz": test["woerter"] + DENK_PLATZ}) + (
                language.t("measure.query.cut_at_limit") if trial.abort == "length" else "")
        else:
            passed, reason = test["prueft"](trial.answer)
            if reason and trial.abort == "length":
                reason += language.t("measure.query.cut_reason")
        results.append({"name": test["name"], "erklaerung": test["erklaerung"], "bestanden": passed,
                           "grund": reason, "antwort": trial.answer[:1200], "gedacht": trial.thought[:400],
                           "antwort_woerter": trial.answer_words, "denken_woerter": trial.reasoning_words,
                           "generiert_woerter": trial.generated_words, "abbruch": trial.abort,
                           "decode_tok_s": round(trial.decode_tok_s, 2) if trial.decode_tok_s else None,
                           "ttft_ms": round(trial.ttft_s * 1000, 1) if trial.ttft_s else None})
        time.sleep(pausen_s)
    return results


def _qualität_vergleichen(base: dict[str, Any], candidate: dict[str, Any], verdict: dict[str, Any]) -> bool:
    """True, wenn der Kandidat eine Testanfrage nicht besteht, die die Basis besteht.

    `bestanden` ist dreifach: True, False und None („nicht gemessen, weil keine Antwort ankam").
    Fehlt die Antwort bei beiden, ist der Vergleich neutral — er verbietet nichts, steht aber da."""
    basis_tests = {t["name"]: t for t in (base.get("qualitaet") or [])}
    forbids = False
    for test in (candidate.get("qualitaet") or []):
        name = test["name"]
        grundlage = basis_tests.get(name)
        if grundlage is None:
            continue
        base_has, candidate_has = grundlage.get("bestanden"), test.get("bestanden")
        if candidate_has is None and base_has is None:
            verdict["gruende"].append(language.t("helper.both_without_answer", values={"name": name}))
            continue
        if base_has is None and candidate_has is False:
            verdict["gruende"].append(language.t("helper.base_without_answer", values={"name": name}))
            continue
        if base_has and candidate_has is False:
            verdict["gruende"].append(f"{name} nicht bestanden: {test.get('grund') or 'Antwort weicht ab'}")
            forbids = True
        elif base_has and candidate_has is None:
            verdict["gruende"].append(f"{name}: die Antwort des Kandidaten lief nicht ein ({test.get('grund')})")
            forbids = True
    return forbids


def _status(port: int, keys: str | None) -> tuple[int, Any]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}/status")
    if keys:
        request.add_header("authorization", f"Bearer {keys}")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return 200, json.loads(answer.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}


# --------------------------------------------------------------------------- das Urteil

FIELDS = (
    {"anzeige": language.t("measure.field.answers"), "feld": "decode_tok_s", "schluessel": "antworten", "stufe": "mittel",
     "bestfeld": "decode_best", "niedriger_besser": False, "entscheidend": True},
    {"anzeige": language.t("measure.field.read"), "feld": "prompt_tok_s", "schluessel": "prompt", "stufe": "lang",
     "bestfeld": "prompt_best", "niedriger_besser": False, "entscheidend": True},
    # Die Reaktion entscheidet nicht mehr über „nehmen“ (Entscheidung des Nutzers am 20.12.2026):
    # die kurze Stufe mit 24 Antwortwörtern ist die unzuverlässigste des Blockes. Angezeigt wird sie.
    {"anzeige": language.t("measure.field.reaction"), "feld": "ttft_ms", "schluessel": "reaktion", "stufe": "kurz",
     "bestfeld": "ttft_best", "niedriger_besser": True, "entscheidend": False},
)

#: Der Anhang, der die beste Runde eines Feldes nennt. Die Feldnamen selbst kommen aus `FELDER`
#: (`anzeige`), damit nirgends ein Anzeigename hart steht — die Sprachdatei darf ihn ändern.
#: (22.12.2026: `check_measurement.py` nannte „Reaktion“ hart und brach, nachdem die Namen in der
#: Sprachdatei standen.)
BEST_MARK = " best"


def field_names() -> tuple[str, ...]:
    """Die Anzeigenamen der Vergleichsfelder, in der Reihenfolge von `FELDER`. Wer Felder liest oder
    vergleicht, nimmt diese Namen und schreibt keinen Text fest."""
    return tuple(field["anzeige"] for field in FIELDS)


def threshold_effective(swing: float, noise_percent: float) -> float:
    """Die Vergleichsschwelle eines Laufes: der eingetragene Ausschlag, aber mindestens das
    gemessene Rauschen der Basis.

    Was unter der Schwankung liegt, die dieselbe Konfiguration in denselben Runden zeigt, ist kein
    Gewinn. Der Lauf vom 20.12.2026, 23:46 Uhr maß +11,1 % bei 36,5 % Rauschen der Basis — und
    dieselbe Gruppe noch einmal gemessen bei -2,8 %."""
    return max(float(swing or 0.0), float(noise_percent or 0.0))


# Ab dieser Rauschzahl der Basis gilt ein Lauf als unbrauchbar für die Suche nach kleinen Gewinnen:
# die wirksame Schwelle läge dann über allen Gewinnen, die überhaupt gesucht werden. Gemessen am
# 20.12.2026 auf diesem Rechner: 27,6 % und 36,5 % in zwei Läufen, ruhige Läufe um 5 %.
NOISE_WARNING = 10.0


def noise_warns(noise_percent: float, grenzwert: float = NOISE_WARNING) -> bool:
    """Ab wann das Rauschen der Basis meldend eingreift: bei einer wirksamen Schwelle in dieser
    Größe sind Gewinne von einigen Prozent nicht mehr von Messfehlern zu unterscheiden."""
    return float(noise_percent or 0.0) > float(grenzwert)


def compare(base: dict[str, Any], candidate: dict[str, Any], *, threshold: float = 3.0,
                noise_percent: float = 0.0) -> dict[str, Any]:
    """Was der Kandidat gegen die Basis bringt: der Median der Runden und die beste Runde.

    Ein Einzelfeld darf das Urteil nicht tragen: eine kalte oder fehlgeschlagene Prompt-Messung
    lieferte auf diesem Rechner 0,9 Woerter/s gegen 61 Woerter/s und damit einen Gewinn von 6756 %.
    Deshalb gilt ein Feld nur, wenn beide Messungen es als gueltig markieren, und genommen wird nur,
    wenn das Hauptfeld (Antworten) nicht schlechter ist. Bei der Reaktion ist kleiner besser, die
    Zahl wird dort umgekehrt gerechnet; die Reaktion selbst entscheidet nicht mehr (entscheidend:
    False), weil die kurze Stufe am stärksten schwankt.

    `rauschen_prozent` ist die Schwankung der Basis in diesem Lauf; gemessen wird gegen den
    größeren Wert aus eingetragenem Ausschlag und diesem Rauschen (`schwelle_wirksam`)."""
    threshold = threshold_effective(threshold, noise_percent)
    verdict: dict[str, Any] = {"felder": {}, "gruende": [], "schwelle": round(threshold, 2)}
    gains: list[float] = []
    top_gains: list[float] = []
    haupt: float | None = None
    haupt_best: float | None = None
    for mesgroesse in FIELDS:
        gain, gewinn_best = _gain(base, candidate, mesgroesse, verdict, threshold)
        if mesgroesse["schluessel"] == "antworten":
            haupt, haupt_best = gain, gewinn_best
        if not mesgroesse["entscheidend"]:
            continue
        if gain is not None:
            gains.append(gain)
        if isinstance(gewinn_best, (int, float)):
            top_gains.append(gewinn_best)
    verdict["gewinn"] = round(max(gains), 2) if gains else None
    verdict["gewinn_best"] = round(max(top_gains), 2) if top_gains else None
    # Zwei Zahlen, die dasselbe zeigen, gelten als die eigentliche Ständigkeitsaussage — sie ersetzt
    # die Streuungsprozentzahl, die auf einem ausgelasteten Rechner fast immer „zu groß“ wäre.
    verdict["beide"] = bool(gains and top_gains
                           and max(gains) >= threshold and max(top_gains) >= threshold)
    bad_as_allowed = haupt is not None and haupt <= -threshold
    better = any(g >= threshold for g in gains)
    quality_forbids = _qualität_vergleichen(base, candidate, verdict)
    verdict["nimmt"] = bool(better and not bad_as_allowed and gains and not quality_forbids)
    if bad_as_allowed:
        verdict["gruende"].append(f"Antworten sind {abs(haupt):.1f} % langsamer; das reicht nicht fuer eine Wahl")
    if not gains:
        verdict["gruende"].append("keine gueltige Messung verglichen")
    return verdict


def whole_verdict(base: dict[str, Any], results: list[dict[str, Any]], *,
                 threshold: float = 3.0, noise_percent: float = 0.0) -> dict[str, Any]:
    """Die zusammenfassende Bewertung eines Messlaufes: Tempo, Antwortqualität und was am Ende zu
    übernehmen ist. Steht oben auf der Ergebnisseite und in der Liste der Läufe — das ist der Kern
    des ganzen Werkzeuges, nicht die Einzeltabelle.

    Nur gültige Felder zählen; ein Kandidat ohne gültige Messung wird nicht mitgerechnet."""
    verdicts = [(e, e.get("urteil") or {}) for e in results]
    measured = [e for e in results if not (e.get("messung") or {}).get("fehler")]
    top = max((e for e in verdicts if e[1].get("gewinn") is not None),
                 key=lambda pa: pa[1]["gewinn"], default=None)
    result: dict[str, Any] = {"felder": {}, "punkte": [], "kurz": "", "bestanden": None,
                                "bester": "", "gewinn": None}

    def zahl_text(number: float, before_character: str = "") -> str:
        return f"{number:{before_character}.1f}"

    names = field_names()

    if not measured:
        result["kurz"] = language.t("measure.rating.none")
        result["punkte"] = [language.t("measure.rating.none_point")]
        return result

    lines: list[str] = []
    if top:
        state, verdict = top
        result["bester"] = state.get("knopf", "")
        result["gewinn"] = verdict.get("gewinn")
        for display in names:
            field = (verdict.get("felder") or {}).get(display) or {}
            result["felder"][display] = field.get("gewinn_prozent")
            result["felder"][display + BEST_MARK] = field.get("gewinn_best")
        values = []
        for display in names:
            value = result["felder"].get(display)
            best = result["felder"].get(display + BEST_MARK)
            if isinstance(value, (int, float)):
                values.append(language.t("measure.rating.value",
                                        values={"name": display, "wert": zahl_text(value, "+"),
                                                "best": (zahl_text(best, "+")
                                                         if isinstance(best, (int, float)) else "")}))
            else:
                values.append(language.t("measure.rating.without_value", values={"name": display}))
        lines.append(language.t("measure.rating.speed", values={"werte": "; ".join(values)}))
        lines.append(language.t("measure.rating.both" if verdict.get("beide") else "measure.rating.not_both"))
        ttft, basis_ttft = (state.get("messung") or {}).get("ttft_ms"), (base or {}).get("ttft_ms")
        if isinstance(ttft, (int, float)) and isinstance(basis_ttft, (int, float)) and basis_ttft:
            lines.append(language.t("measure.rating.reaction",
                                     values={"von": f"{basis_ttft:.0f}", "auf": f"{ttft:.0f}"}))
        quality = (state.get("messung") or {}).get("qualitaet") or []
        passed = [q for q in quality if q.get("bestanden") is True]
        wrong = [q for q in quality if q.get("bestanden") is False]
        grundlos = [q for q in quality if q.get("bestanden") is None]
        basis_tests = {q.get("name"): q.get("bestanden") for q in (base or {}).get("qualitaet") or []}
        neu_dazu = [q.get("name") for q in wrong if basis_tests.get(q.get("name")) is True]
        route = [q.get("name") for q in (passed + grundlos) if basis_tests.get(q.get("name")) is False]
        result["bestanden"] = len(passed)
        names = ", ".join(q.get("name", "") for q in wrong)
        if wrong:
            lines.append(language.t("measure.rating.quality_fail",
                                     values={"bestanden": len(passed),
                                             "anzahl": len(passed + wrong + grundlos), "falsche": names}))
        else:
            grundlose = ", ".join(q.get("name", "") for q in grundlos)
            if grundlos:
                lines.append(language.t("measure.rating.quality_without_answer",
                                         values={"bestanden": len(passed),
                                                 "anzahl": len(passed + grundlos), "ohne": grundlose}))
            else:
                lines.append(language.t("measure.rating.quality_ok",
                                         values={"bestanden": len(passed),
                                                 "anzahl": len(passed + grundlos)}))
        if route:
            lines.append(language.t("measure.rating.still_good", values={"namen": ", ".join(route)}))
        if neu_dazu:
            lines.append(language.t("measure.rating.new_wrong", values={"namen": ", ".join(neu_dazu)}))
        if verdict.get("nimmt"):
            lines.append(language.t("measure.rating.take"))
        else:
            lines.append(language.t("measure.rating.keep", values={
                "grund": ("; ".join(verdict.get("gruende") or []) or "the gain is not enough").rstrip(".")}))
    schwache = [e for e, u in verdicts if u.get("gewinn") is None]
    if schwache:
        lines.append(language.t("measure.rating.weak",
                                 values={"anzahl": len(schwache), "gesamt": len(verdicts)}))
    effective = threshold_effective(threshold, noise_percent)
    if effective > float(threshold or 0.0):
        lines.append(language.t("measure.rating.threshold_noise",
                                 values={"wirksam": zahl_text(effective), "rauschen": zahl_text(noise_percent),
                                         "schwelle": zahl_text(threshold)}))
    else:
        lines.append(language.t("measure.rating.threshold_margin",
                                 values={"schwelle": zahl_text(threshold), "rauschen": zahl_text(noise_percent)}))
    result["schwelle"] = round(effective, 2)

    result["punkte"] = lines
    if result.get("gewinn") is not None:
        result["kurz"] = language.t("measure.rating.short",
                                      values={"anzahl": len(measured), "gewinn": result.get("gewinn")})
    else:
        result["kurz"] = language.t("measure.rating.short_without", values={"anzahl": len(measured)})
    return result


def _gain(base: dict[str, Any], candidate: dict[str, Any], mesgroesse: dict[str, Any],
            verdict: dict[str, Any], threshold: float) -> tuple[float | None, float | None]:
    field, keys = mesgroesse["feld"], mesgroesse["schluessel"]
    a, b = base.get(field), candidate.get(field)
    gueltig_a = (base.get("gueltig") or {}).get(keys, bool(a))
    gueltig_b = (candidate.get("gueltig") or {}).get(keys, bool(b))
    display = mesgroesse["anzeige"]
    best_field = mesgroesse["bestfeld"]
    best_a, best_b = base.get(best_field), candidate.get(best_field)
    if not a or not b or not gueltig_a or not gueltig_b:
        reasons = []
        for page in (base, candidate):
            reason = ((page.get("stufen") or {}).get(mesgroesse["stufe"]) or {}).get("grund") or ""
            if reason and reason not in reasons:
                reasons.append(reason)
        verdict["felder"][display] = {"gewinn_prozent": None, "gewinn_best": None,
                                     "grund": "; ".join(reasons) or language.t("measure.incomplete")}
        return None, None
    gain = ((a - b) if mesgroesse["niedriger_besser"] else (b - a)) / a * 100.0
    gewinn_best = None
    if best_a and best_b:
        gewinn_best = ((best_a - best_b) if mesgroesse["niedriger_besser"]
                       else (best_b - best_a)) / best_a * 100.0
    verdict["felder"][display] = {"gewinn_prozent": round(gain, 2), "besser": gain >= threshold,
                                 "schlechter": gain <= -threshold,
                                 "gewinn_best": (round(gewinn_best, 2) if isinstance(gewinn_best, (int, float))
                                                else None),
                                 "best_a": best_a, "best_b": best_b}
    return gain, gewinn_best
