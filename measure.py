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

Dazu die Zahlen des Servers selbst (last_timings von /v1/status): sie gelten seiner letzten Anfrage,
damit eine Wanduhr-Messung und die interne Messung nebeneinander stehen und nicht vermischt werden.

Nach den Messrunden kommen drei Anfragen auf die Antwortqualität: eine Zähl-, eine Rechen- und eine
Formaufgabe. Eine schnellere Konfiguration, die diese Aufgaben nicht mehr richtig beantwortet, ist
kein Gewinn - deshalb entscheidet die Qualität über „nehmen“ mit.

Warum gegen den laufenden Server und nicht gegen die Engine allein: die Engine misst "wie schnell
kann diese Konfiguration decodieren", der Nutzer spürt aber den Weg durch Warteschlange, Prompt-
Behandlung und Strom. Beides ist nicht dasselbe, also wird beides getrennt ausgewiesen.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
import language

# Der Satz, aus dem die Prompte zusammengesetzt werden. Die Wortzahlen hängen an ihm; gemessen wurde
# in der letzten Stufe 2 413 Prompt-Wörter (20.12.2026, derselbe Rechner, den der Tuner bedient).
SENTENCE = ("Der Speicher wirdknapp, also schichtet die Engine Experten zwischen Grafikspeicher, "
        "Arbeitsspeicher und Festplatte hin und her. Jede Schicht kostet Zeit, und welche Schicht "
        "gerade die richtige ist, hängt am Rechner mehr als am Modell. ")
_VORTEXT = "Fasse den folgenden Text zusammen und nenne die wichtigsten Punkte. Text: "

SHORT_PROMPT = "Nenne die ersten vierzig ganzen Zahlen, durch Kommas getrennt, ohne Erklärung."
MITTLERER_PROMPT = _VORTEXT + SENTENCE * 22
LONG_PROMPT = _VORTEXT + SENTENCE * 46

# Die drei Stufen: Prompt, Antwortwörter, Zielzahl der Prompt-Wörter und die Hauptzahl der Stufe.
# Die Zielzahlen sind Wortzahlen des Servers (prompt_tokens), nicht die Zeichen des Promptes: die
# letzte Messung zählte 2 413 Prompt-Wörter bei LANGER_PROMPT (20.12.2026, derselbe Rechner). Beim
# kurzen Prompt steht die Zielzahl auf 0 — dort geht es um die Reaktion, nicht um die Promptgröße.
STAGES = (
    {"name": "kurz", "anzeige": language.t("measure.stage.short"), "prompt": SHORT_PROMPT, "woerter": 24,
     "ziel_prompt_woerter": 0, "hauptfeld": "ttft_ms"},
    {"name": "mittel", "anzeige": language.t("measure.stage.medium"), "prompt": MITTLERER_PROMPT, "woerter": 96,
     "ziel_prompt_woerter": 1150, "hauptfeld": "decode_tok_s", "frisch": True},
    {"name": "lang", "anzeige": language.t("measure.stage.long"), "prompt": LONG_PROMPT, "woerter": 96,
     "ziel_prompt_woerter": 2400, "hauptfeld": "prompt_tok_s", "frisch": True},
)


# Ab dieser Streuung der Runden wird sie auf der Ergebnisseite als auffällig gemeldet. Bewertet
# wird sie nicht mehr (Entscheidung des Nutzers am 20.12.2026): auf einem ausgelasteten Rechner
# schwankt dieselbe Konfiguration von Haus aus, der Lauf von 17:24 Uhr maß 27,6 % Messrauschen.
STREUUNGSGRENZE = 25.0

# Der Platz, den die Testanfragen dem Denken lassen, zusätzlich zum Platz für die Antwort. Ohne ihn
# frisst das Denken das Antwortlimit und die Prüfung sieht nie eine Antwort (gemessen am 20.12.2026:
# 220 / 24 / 120 Wörter Platz, alles davon Denken, die Antwort blieb leer).
THOUGHT_SPACE = 900


def _fresh_prompt(stage: dict[str, Any], trial: int) -> str:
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
    prompt_words: int = 0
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
                "prompt_woerter": self.prompt_words, "generiert_woerter": self.generated_words,
                "antwort_woerter": self.answer_words, "denken_woerter": self.reasoning_words,
                "ttft_ms": round(self.ttft_s * 1000, 1) if self.ttft_s is not None else None,
                "decode_tok_s": round(self.decode_tok_s, 2) if self.decode_tok_s else None,
                "prompt_tok_s": round(self.prompt_tok_s, 1) if self.prompt_tok_s else None,
                "antwort": self.answer[:400], "gedacht": self.thought[:400],
                "abbruch": self.abort, "fehler": self.errors}


def request_body(prompt: str, *, words: int, defaults: dict[str, Any] | None = None,
                    extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Der Anfragekörper einer Messrunde.

    Die Wort-Auswahl und der Reasoning-Grund stehen in der Anfrage, so wie sie eingestellt sind
    (die Chat-Vorgaben neben der Config-Datei); ein Prüfwert aus `zusatz` setzt sich durch. Ohne
    diese Vorgaben ließ die Anfrage die Auswahl immer auf der Engine-Vorgabe stehen und die
    Messung sagte nichts über das, was der Nutzer eingestellt hat (20.12.2026: jede Anfrage mit
    `temperature: 0` geschrieben)."""
    body: dict[str, Any] = {"model": "strata", "stream": True, "max_tokens": words}
    body.update(defaults or {})
    body["messages"] = [{"role": "user", "content": prompt}]
    if extra:
        body.update(extra)
    return body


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
    body = request_body(prompt, words=words, defaults=defaults, extra=extra)
    request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", method="POST")
    request.add_header("content-type", "application/json")
    if keys:
        request.add_header("authorization", f"Bearer {keys}")
    request.data = json.dumps(body).encode("utf-8")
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
        with urllib.request.urlopen(request, timeout=timeout) as answer_stream:
            for line in answer_stream:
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
    prompt_words = int(usage.get("prompt_tokens") or 0)
    answer_text = "".join(answer)
    thought_text = "".join(thinks)
    trial.ttft_s = first - beginning
    trial.generated_words = generated
    trial.prompt_words = prompt_words
    # Getrennt gezählt: die Antwort ist, was der Nutzer sieht, das Denken davor ist eigene Arbeit.
    trial.answer_words = len(answer_text.split())
    trial.reasoning_words = len(thought_text.split()) or thought_words
    if generated > 1 and last > first:
        trial.decode_tok_s = (generated - 1) / (last - first)
    if prompt_words and trial.ttft_s > 0:
        trial.prompt_tok_s = prompt_words / trial.ttft_s
    trial.answer = answer_text
    trial.thought = thought_text
    trial.abort = abort
    return trial


# --------------------------------------------------------------------------- der Messblock in drei Stufen

def messblock(port: int, *, config: str, rounds: int = 3, keys: str | None = None,
              pauses_s: float = 1.0, warm_up: bool = True, extra: dict[str, Any] | None = None,
              defaults: dict[str, Any] | None = None) -> dict[str, Any]:
    """Die drei Stufen der Reihe nach: kurz, mittel, lang. Pro Stufe `runden` Runden.

    Vorweg eine weggeworfene Runde: direkt nach dem Start einer Engine sind Seiten-Cache,
    Experten-Tabelle und die wachsenden Schichten noch kalt, und eine kalte Runde ist kein
    Messwert, sondern ein Ladegeraeusch. Beim ersten Lauf auf diesem Rechner betrug die Streuung
    der Basis ohne diese Runde 21,5 %, mit ihr deutlich weniger.
    """
    if warm_up:
        a_round(port, prompt=SHORT_PROMPT, words=24, keys=keys,
                   config=config + " (warm)", stage="warmlauf", defaults=defaults)
        time.sleep(pauses_s)

    single: list[Round] = []
    stages: dict[str, Any] = {}
    errors: list[str] = []
    for stage in STAGES:
        rounds_list: list[Round] = []
        for nr in range(1, max(1, rounds) + 1):
            r = a_round(port, prompt=_fresh_prompt(stage, nr), words=stage["woerter"],
                           keys=keys,
                           config=config, stage=stage["name"], extra=extra,
                           defaults=defaults)
            rounds_list.append(r)
            single.append(r)
            if r.errors:
                errors.append(f"{stage['name']}: {r.errors}")
                break
            time.sleep(pauses_s)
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
    output.update(server_numbers(port, keys))
    return output


def server_numbers(port: int, keys: str | None) -> dict[str, Any]:
    """Die eignen Zahlen des Servers zu ihrer letzten Anfrage — die Wanduhr-Zahlen daneben stellen.

    Der Server nennt sie auf `/v1/status` unter `last_timings` (predicted_per_second und
    prompt_per_second). Das schmale `/status` (das hier früher gefragt wurde) nennt diese Felder
    nicht: gelesen am 30.12.2026, 05:40 Uhr antwortete es mit busy, queued, phase, prompt_tokens,
    generated, max_tokens, reasoning_recoveries und thinking_budget. Es sind die Zahlen **einer**
    Anfrage — der letzten des Messblockes — und kein Mittel über den Block; deshalb heißt die Zeile
    auf dem Bildschirm auch „letzte Anfrage“.
    """
    code, status = _v1_status(port, keys)
    if code != 200 or not isinstance(status, dict):
        return {}
    timings = status.get("last_timings")
    if not isinstance(timings, dict) or not timings:
        return {}
    output: dict[str, Any] = {}
    antworten = _finite_number(timings.get("predicted_per_second"))
    lesen = _finite_number(timings.get("prompt_per_second"))
    if antworten is not None:
        output["server_tok_s"] = antworten
    if lesen is not None:
        output["server_prefill_tok_s"] = lesen
    if timings.get("at") is not None:
        output["server_at"] = timings.get("at")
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
    prompt_words = statistics.median([r.prompt_words for r in ok]) if ok else 0
    target = stage["ziel_prompt_woerter"]
    next_to_at = target <= 0 or abs(prompt_words - target) <= 0.2 * target
    reasons = []
    if len(ok) < 2:
        reasons.append(language.t("helper.rounds_usable", values={"anzahl": len(ok), "gesamt": len(rounds)}))
    if not next_to_at:
        reasons.append(language.t("helper.prompt_deviation", values={"wert": f"{prompt_words:.0f}", "ziel": target}))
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
        "prompt_woerter": round(prompt_words),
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
    if words < HISTORY_MIN_WORDS:
        return False, language.t("helper.word_instead", values={"woerter": words})
    lack = [name for name, variants in NAMES
              if not any(re.search(rf"\b{re.escape(w)}\b", answer) for w in variants)]
    if lack:
        return False, language.t("helper.names_missing", values={"fehlende": ", ".join(lack)})
    saetze = [s.strip() for s in re.split(r"[.!?]+\s", answer.strip()) if s.strip()]
    if len(saetze) >= 8 and len(set(saetze)) < 0.6 * len(saetze):
        return False, language.t(KEYS_REPETITION,
                          values={"verschieden": len(set(saetze)), "saetze": len(saetze)})
    return True, ""


#: Der Schlüssel des Grundtextes bei einer Wiederholung. Ein Prüfstück vergleicht ihn über diesen
#: Schlüssel und nicht über ein Wort: das Wort steht in der Sprachdatei und darf geändert werden.
KEYS_REPETITION = "helper.answer_repeated"


# Die drei Personen der Geschichte. Geprüft wird jeder Name für sich; genannt werden darf er mit
# vollem Namen oder beim Nachnamen allein.
NAMES = (("Elon Musk", ("Elon Musk", "Musk")),
         ("Jeff Bezos", ("Jeff Bezos", "Bezos")),
         ("Bill Gates", ("Bill Gates", "Gates")))
# Zwei DIN-A4-Seiten sind rund 1 000 Wörter; 500 sind die untere Kante, die noch als zwei Seiten zählt.
HISTORY_MIN_WORDS = 500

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
     "prompt": ("Write a story of about one thousand words, roughly two full pages, about the three "
                "people Elon Musk, Jeff Bezos and Bill Gates. It has a beginning, a middle part and "
                "an ending. Answer with the story only."),
     "woerter": 2600, "prueft": _erzählt, "erklaerung": language.t("measure.query.story_explain")},
)


def quality_measure(port: int, *, config: str, keys: str | None = None,
                     pauses_s: float = 1.0,
                     extra: dict[str, Any] | None = None,
                     defaults: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Die drei Testanfragen beantworten lassen und prüfen. Läuft pro Messblock, also auch bei der Basis.

    Gefragt wird die Antwort, nicht das Denken davor: bleibt der sichtbare Teil leer (das Denken hat
    den ganzen Platz gefüllt), gilt der Test als „nicht gemessen“ und nicht als falsch. `bestanden`
    ist dann None."""
    results: list[dict[str, Any]] = []
    for test in QUALITY:
        trial = a_round(port, prompt=test["prompt"], words=test["woerter"] + THOUGHT_SPACE,
                           keys=keys,
                           config=config, stage="qualität", extra=extra,
                           defaults=greedy_defaults(defaults))
        if trial.errors:
            passed, reason = False, trial.errors
        elif not trial.answer_words:
            passed = None
            reason = language.t("measure.query.no_answer_thinking",
                               values={"gedacht": trial.reasoning_words,
                                       "platz": test["woerter"] + THOUGHT_SPACE}) + (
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
        time.sleep(pauses_s)
    return results


def _quality_compare(base: dict[str, Any], candidate: dict[str, Any], verdict: dict[str, Any]) -> bool:
    """True, wenn der Kandidat eine Testanfrage nicht besteht, die die Basis besteht.

    `bestanden` ist dreifach: True, False und None („nicht gemessen, weil keine Antwort ankam").
    Fehlt die Antwort bei beiden, ist der Vergleich neutral — er verbietet nichts, steht aber da.
    Unvollständige alte quality-Listen werden übersprungen, statt den ganzen Lauf zu stoppen."""
    base = base if isinstance(base, dict) else {}
    candidate = candidate if isinstance(candidate, dict) else {}
    if not isinstance(verdict.get("gruende"), list):
        verdict["gruende"] = []
    base_quality = base.get("qualitaet") if isinstance(base.get("qualitaet"), list) else []
    candidate_quality = candidate.get("qualitaet") if isinstance(candidate.get("qualitaet"), list) else []
    base_tests = {str(t.get("name")): t for t in base_quality
                  if isinstance(t, dict) and t.get("name")}
    forbids = False
    for test in candidate_quality:
        if not isinstance(test, dict) or not test.get("name"):
            continue
        name = str(test["name"])
        grundlage = base_tests.get(name)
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
            verdict["gruende"].append(
                f"{name} not passed: {test.get('grund') or 'answer differs'}")
            forbids = True
        elif base_has and candidate_has is None:
            verdict["gruende"].append(
                f"{name}: the candidate answer did not arrive ({test.get('grund')})")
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


# --------------------------------------------------------------------------- der Beobachter


def _v1_status(port: int, keys: str | None) -> tuple[int, Any]:
    """Die weite Auskunft des Servers über `/v1/status`: Modell, Engine-Fassung, die Zahlen der
    letzten Anfrage, sein Anfrage-Zähler und der Rechnerstand.

    Das schmale `/status` (das der Messblock für seine Tempo-Zahlen benutzt) nennt diese Felder
    nicht: gelesen am 30.12.2026, 04:55 Uhr antwortete `/status` mit busy, queued, phase,
    prompt_tokens und generated, `/v1/status` dagegen mit activity, last_timings, machine und
    cache_max_tokens.
    """
    request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/status")
    if keys:
        request.add_header("authorization", f"Bearer {keys}")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}


def beobachtung(port: int, *, dauer_s: float, keys: str | None = None,
                schritt_s: float = 1.0) -> dict[str, Any]:
    """Was der Server im Zeitraum tatsächlich liefert — ohne eine einzige eigne Anfrage.

    Gefragt wird nur `/v1/status`: der Server nennt dort die Zahlen seiner **letzten** Anfrage
    (`last_timings`) samt Zeitstempel (`at`), seinen Anfrage-Zähler (`activity.requests`) und die
    Grafik-Auslastung. Ein Probe zählt nur, wenn `at` ein neuer ist — sonst stünde dieselbe Anfrage
    zweimal in der Reihe. Mehrere Anfragen innerhalb eines Schrittes überdeckt der Beobachter nicht:
    er ist ein Beobachter, keine Zählung, und für min, max und Mittel über zwei Minuten brauchbar.

    Der Lauf blockiert `dauer_s` Sekunden; der Helfer bedient jede Anfrage in einem eignen Strang,
    die Seite bleibt also erreichbar.

    Gelesen am 30.12.2026, 04:30 Uhr an diesem Rechner: `last_timings` nannte predicted_per_second
    72,9 und prompt_per_second 978,2 bei 2.627 Prompt-Wörtern, `activity.requests` zählte 22
    Anfragen, `machine.gpu.util_pct` 98 %.
    """
    dauer = max(1.0, float(dauer_s))
    schritt = max(0.2, float(schritt_s))
    anfang = time.monotonic()
    ende = anfang + dauer
    decode: list[float] = []
    prefill: list[float] = []
    auslastung: list[float] = []
    antwort_worte: list[float] = []
    frage_worte: list[float] = []
    wiederverwendung: list[float] = []
    modell = fassung = ""
    kontext = 0
    anfragen_vorher: float | None = None
    anfragen_letzte: float | None = None
    zeitstempel_letzte: Any = None
    ohne_antwort = 0
    while True:
        code, status = _v1_status(port, keys)
        if code != 200 or not isinstance(status, dict):
            ohne_antwort += 1
        else:
            timings = status.get("last_timings")
            if isinstance(timings, dict) and timings and timings.get("at") != zeitstempel_letzte:
                # Ein Zeitstempel, der schon geholt wurde: dieselbe Anfrage, kein neuer Messwert.
                zeitstempel_letzte = timings.get("at")
                for ziel, feld in ((decode, "predicted_per_second"), (prefill, "prompt_per_second")):
                    wert = _watch_zahl(timings.get(feld))
                    if wert > 0:
                        ziel.append(wert)
                for ziel, feld in ((antwort_worte, "predicted_n"), (frage_worte, "prompt_n"),
                                   (wiederverwendung, "hit_rate")):
                    wert = _watch_zahl(timings.get(feld))
                    if wert >= 0:
                        ziel.append(wert)
            aktiv = status.get("activity")
            if isinstance(aktiv, dict) and _watch_zahl(aktiv.get("requests"), -1.0) >= 0:
                anfragen_letzte = _watch_zahl(aktiv.get("requests"))
                if anfragen_vorher is None:
                    anfragen_vorher = anfragen_letzte
            if not modell:
                modell = str(status.get("model") or "")
            if not fassung:
                fassung = str(status.get("engine") or "")
            if not kontext:
                kontext = int(_watch_zahl(status.get("cache_max_tokens")))
            maschine = status.get("machine")
            gpu = maschine.get("gpu") if isinstance(maschine, dict) else None
            if isinstance(gpu, dict) and gpu.get("util_pct") is not None:
                auslastung.append(_watch_zahl(gpu.get("util_pct")))
        if time.monotonic() >= ende:
            break
        time.sleep(min(schritt, max(0.05, ende - time.monotonic())))
    if not decode and not prefill and anfragen_letzte is None:
        return {"fehler": language.t("measure.watch.no_answer", values={"port": port}),
                "antworten": _watch_numbers([]), "lesen": _watch_numbers([])}
    anfragen = int(round(anfragen_letzte - (anfragen_vorher or 0.0))) \
        if anfragen_letzte is not None and anfragen_vorher is not None else None
    return {
        "port": port,
        "modell": modell,
        "engine": fassung,
        "kontext": kontext,
        "dauer_s": round(time.monotonic() - anfang, 1),
        "antworten": _watch_numbers(decode),
        "lesen": _watch_numbers(prefill),
        "worte_geantwortet": (round(statistics.mean(antwort_worte)) if antwort_worte else None),
        "worte_gefragt": (round(statistics.mean(frage_worte)) if frage_worte else None),
        "prompt_wiederverwendet": (round(statistics.mean(wiederverwendung), 4)
                                   if wiederverwendung else None),
        "anfragen": anfragen,
        "grafik": _watch_numbers(auslastung),
        "proben": len(decode),
        "proben_ohne_antwort": ohne_antwort,
        "fehler": "",
    }


def _watch_zahl(wert: Any, vorgabe: float = 0.0) -> float:
    """Eine Zahl aus der Server-Auskunft; Unbrauchbares wird zur Vorgabe, nie ein Absturz."""
    zahl = _finite_number(wert)
    return vorgabe if zahl is None else zahl


def _watch_numbers(werte: list[float]) -> dict[str, Any]:
    """min, max und Mittel aus einer Reihe von Proben — die Zahlen, die der Beobachter zeichnet."""
    if not werte:
        return {"folgen": [], "mittel": None, "kleinste": None, "groesste": None, "jetzt": None}
    return {"folgen": [round(wert, 2) for wert in werte],
            "mittel": round(statistics.mean(werte), 2),
            "kleinste": round(min(werte), 2),
            "groesste": round(max(werte), 2),
            "jetzt": round(werte[-1], 2)}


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
LEGACY_FIELD_NAMES = {"antworten": "Antworten", "prompt": "Prompt lesen", "reaktion": "Reaktion"}


def field_names() -> tuple[str, ...]:
    """Die Anzeigenamen der Vergleichsfelder, in der Reihenfolge von `FELDER`. Wer Felder liest oder
    vergleicht, nimmt diese Namen und schreibt keinen Text fest."""
    return tuple(field["anzeige"] for field in FIELDS)


# Das Rauschen der Basis ist nur eine Information für den Nutzer. Es sperrt keine Messung,
# keine Empfehlung und keine manuelle Übernahme.
NOISE_WARNING = 10.0


def _finite_number(value: Any) -> float | None:
    """Eine endliche JSON-Zahl; bool und Text sind keine Mess- oder Gewinnzahl."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def noise_warns(noise_percent: float, grenzwert: float = NOISE_WARNING) -> bool:
    """Ab wann der Nutzer einen Hinweis auf die Streuung der Basis sehen soll.

    Ein kaputter Altwert erzeugt keinen Hinweis und vor allem keinen Absturz. Die
    Hinweisgrenze ist keine Sperre für eine Empfehlung oder eine manuelle Auswahl.
    """
    noise = _finite_number(noise_percent)
    limit = _finite_number(grenzwert)
    return noise is not None and limit is not None and noise > limit


def compare(base: dict[str, Any], candidate: dict[str, Any], *, threshold: float = 3.0,
                noise_percent: float = 0.0) -> dict[str, Any]:
    """Was der Kandidat gegen die Basis bringt: der Median der Runden und die beste Runde.

    `threshold` und `noise_percent` bleiben für alte Aufrufer lesbar, entscheiden aber nicht mehr.
    Ein positiver Gewinn ist eine Empfehlung; die Qualitätsprüfung kann sie ausschließen.
    Die manuelle Übernahme bleibt immer eine eigene Entscheidung des Nutzers.
    """
    # Die alten Parameter bewusst nicht auswerten: Rauschen ist nur ein Hinweis.
    del threshold, noise_percent
    base = base if isinstance(base, dict) else {}
    candidate = candidate if isinstance(candidate, dict) else {}
    verdict: dict[str, Any] = {"felder": {}, "gruende": []}
    gains: list[float] = []
    top_gains: list[float] = []
    haupt: float | None = None
    for mesgroesse in FIELDS:
        gain, gain_best = _gain(base, candidate, mesgroesse, verdict)
        if mesgroesse["schluessel"] == "antworten":
            haupt = gain
        if not mesgroesse["entscheidend"]:
            continue
        if gain is not None:
            gains.append(gain)
        if gain_best is not None:
            top_gains.append(gain_best)
    verdict["gewinn"] = round(max(gains), 2) if gains else None
    verdict["gewinn_best"] = round(max(top_gains), 2) if top_gains else None
    # Median und beste Runde werden weiterhin angezeigt. Ein positiver Gewinn ist
    # eine Empfehlung, kein automatischer Apply und keine Mindestschwelle.
    verdict["beide"] = bool(gains and top_gains and max(gains) > 0 and max(top_gains) > 0)
    answers_slower = haupt is not None and haupt < 0
    better = any(g > 0 for g in gains)
    quality_forbids = _quality_compare(base, candidate, verdict)
    # Nur die Qualitaetspruefung schliesst eine positive Messung aus. Ein negativer
    # Hauptwert bleibt als Warnung sichtbar, sperrt aber keinen anderen positiven Gewinn.
    verdict["nimmt"] = bool(better and not quality_forbids)
    if answers_slower:
        verdict["gruende"].append(
            f"Answers are {abs(haupt):.1f} % slower; please decide yourself")
    elif not better:
        verdict["gruende"].append("no positive gain; please decide yourself")
    if not gains:
        verdict["gruende"].append("no valid measurement compared")
    return verdict


def _field_from(fields: dict[str, Any], mesgroesse: dict[str, Any]) -> dict[str, Any]:
    """Ein Feld in aktueller oder deutscher Altform lesen."""
    for name in (mesgroesse["anzeige"], LEGACY_FIELD_NAMES.get(mesgroesse["schluessel"], "")):
        if name and isinstance(fields.get(name), dict):
            return fields[name]
    return {}


def current_verdict(base: dict[str, Any], measurement: dict[str, Any],
                    stored: Any = None) -> dict[str, Any]:
    """Ein Urteil nach den aktuellen Regeln, auch für summary-only Altlaeufe.

    Sind Rohmesswerte vorhanden, zählt nur ihre Neuberechnung. Fehlen sie ganz,
    liest ein alter Lauf noch seine gespeicherten Feldgewinne; das alte ``nimmt``
    und eine alte Schwelle werden dabei nicht uebernommen.
    """
    current = compare(base, measurement)
    if current.get("gewinn") is not None:
        return current
    raw_names = {field[key] for field in FIELDS if field["entscheidend"]
                 for key in ("feld", "bestfeld")}
    if any(name in base or name in measurement for name in raw_names):
        return current

    stored = stored if isinstance(stored, dict) else {}
    stored_fields = stored.get("felder") if isinstance(stored.get("felder"), dict) else {}
    gains: list[float] = []
    best_gains: list[float] = []
    for mesgroesse in FIELDS:
        if not mesgroesse["entscheidend"]:
            continue
        field = _field_from(stored_fields, mesgroesse)
        gain = _finite_number(field.get("gewinn_prozent"))
        best = _finite_number(field.get("gewinn_best"))
        if gain is not None:
            gains.append(gain)
        if best is not None:
            best_gains.append(best)
    gain = _finite_number(stored.get("gewinn"))
    if gain is None and gains:
        gain = max(gains)
    best = _finite_number(stored.get("gewinn_best"))
    if best is None and best_gains:
        best = max(best_gains)
    if gain is None:
        return current

    quality = {"gruende": []}
    quality_forbids = _quality_compare(base, measurement, quality)
    reasons = quality["gruende"]
    if gain <= 0:
        reasons.append("no positive gain; please decide yourself")
    return {"felder": stored_fields, "gruende": reasons, "gewinn": gain, "gewinn_best": best,
            "beide": bool(best is not None and gain > 0 and best > 0),
            "nimmt": bool(gain > 0 and not quality_forbids)}


def whole_verdict(base: dict[str, Any], results: list[dict[str, Any]], *,
                 threshold: float = 3.0, noise_percent: float = 0.0) -> dict[str, Any]:
    """Die zusammenfassende Bewertung eines Messlaufes: Tempo, Antwortqualität und Empfehlungen.

    `threshold` und `noise_percent` bleiben nur für alte Aufrufer in der Signatur.
    Nur gültige Felder zählen; ein Kandidat ohne gültige Messung wird nicht mitgerechnet."""
    del threshold, noise_percent
    base = base if isinstance(base, dict) else {}
    results = results if isinstance(results, list) else []
    verdicts = []
    valid_pairs = []
    for entry in results:
        if not isinstance(entry, dict):
            continue
        measurement = entry.get("messung")
        # Ein fehlender oder kaputter Messblock ist kein gemessener Kandidat. Sein
        # gespeichertes Urteil darf die Gesamtbewertung nicht erfinden.
        if not isinstance(measurement, dict) or measurement.get("fehler"):
            verdicts.append((entry, {}))
            continue
        flags = measurement.get("gueltig") if isinstance(measurement.get("gueltig"), dict) else {}
        answers_valid = flags.get("antworten", _measurement_number(measurement.get("decode_tok_s")) is not None)
        # Ein ausdrücklich ungültiger oder kaputter Antwortflag sperrt den Eintrag.
        # Alte Blöcke ohne Flag nutzen die vorhandene, positive Messzahl als Fallback.
        if answers_valid is not True:
            verdicts.append((entry, {}))
            continue
        # Auch ein gespeichertes altes Urteil wird nicht als neue Entscheidungsregel
        # uebernommen: Schwelle, Rauschen und Qualitaet werden neu geprueft.
        pair = (entry, current_verdict(base, measurement, entry.get("urteil")))
        verdicts.append(pair)
        valid_pairs.append(pair)
    measured = [entry for entry, _ in valid_pairs]
    ranked = [pair for pair in valid_pairs if _finite_number(pair[1].get("gewinn")) is not None]
    top = max(ranked, key=lambda pair: float(pair[1]["gewinn"]), default=None)
    recommended = max((pair for pair in ranked if pair[1].get("nimmt") is True),
                      key=lambda pair: float(pair[1]["gewinn"]), default=None)
    # Fuer die Zusammenfassung zaehlt zuerst die beste aktuelle Empfehlung. Ohne
    # Empfehlung bleibt der beste gemessene Wert mit seinen Warnungen sichtbar.
    display_pair = recommended or top
    result: dict[str, Any] = {"felder": {}, "punkte": [], "kurz": "", "bestanden": None,
                                "bester": "", "gewinn": None}

    def number_text(number: float, before_character: str = "") -> str:
        return f"{number:{before_character}.1f}"

    names = field_names()
    if not measured:
        result["kurz"] = language.t("measure.rating.none")
        result["punkte"] = [language.t("measure.rating.none_point")]
        return result

    lines: list[str] = []
    if display_pair:
        state, verdict = display_pair
        measurement = state.get("messung") if isinstance(state.get("messung"), dict) else {}
        result["bester"] = str(state.get("knopf") or "")
        result["gewinn"] = verdict.get("gewinn")
        fields = verdict.get("felder") if isinstance(verdict.get("felder"), dict) else {}
        for mesgroesse in FIELDS:
            display = mesgroesse["anzeige"]
            field = _field_from(fields, mesgroesse)
            result["felder"][display] = field.get("gewinn_prozent")
            result["felder"][display + BEST_MARK] = field.get("gewinn_best")
        values = []
        for display in names:
            value = result["felder"].get(display)
            best = result["felder"].get(display + BEST_MARK)
            if _finite_number(value) is not None:
                values.append(language.t("measure.rating.value",
                                        values={"name": display, "wert": number_text(value, "+"),
                                                "best": (number_text(best, "+")
                                                         if _finite_number(best) is not None else "")}))
            else:
                values.append(language.t("measure.rating.without_value", values={"name": display}))
        lines.append(language.t("measure.rating.speed", values={"werte": "; ".join(values)}))
        lines.append(language.t("measure.rating.both" if verdict.get("beide") else "measure.rating.not_both"))
        ttft, base_ttft = measurement.get("ttft_ms"), base.get("ttft_ms")
        if (_finite_number(ttft) is not None and _finite_number(base_ttft) is not None
                and float(base_ttft) != 0):
            lines.append(language.t("measure.rating.reaction",
                                     values={"von": f"{float(base_ttft):.0f}", "auf": f"{float(ttft):.0f}"}))
        quality = measurement.get("qualitaet") if isinstance(measurement.get("qualitaet"), list) else []
        quality = [q for q in quality if isinstance(q, dict)]
        passed = [q for q in quality if q.get("bestanden") is True]
        wrong = [q for q in quality if q.get("bestanden") is False]
        grundlos = [q for q in quality if q.get("bestanden") is None]
        base_quality = base.get("qualitaet") if isinstance(base.get("qualitaet"), list) else []
        base_tests = {str(q.get("name")): q.get("bestanden") for q in base_quality
                      if isinstance(q, dict) and q.get("name")}
        new_added = [q.get("name") for q in wrong + grundlos
                     if base_tests.get(str(q.get("name"))) is True]
        route = [q.get("name") for q in (passed + grundlos)
                 if base_tests.get(str(q.get("name"))) is False]
        result["bestanden"] = len(passed)
        wrong_names = ", ".join(str(q.get("name", "")) for q in wrong)
        if wrong:
            lines.append(language.t("measure.rating.quality_fail",
                                     values={"bestanden": len(passed),
                                             "anzahl": len(passed + wrong + grundlos), "falsche": wrong_names}))
        else:
            unanswered = ", ".join(str(q.get("name", "")) for q in grundlos)
            if grundlos:
                lines.append(language.t("measure.rating.quality_without_answer",
                                         values={"bestanden": len(passed),
                                                 "anzahl": len(passed + grundlos), "ohne": unanswered}))
            else:
                lines.append(language.t("measure.rating.quality_ok",
                                         values={"bestanden": len(passed),
                                                 "anzahl": len(passed + grundlos)}))
        if route:
            lines.append(language.t("measure.rating.still_good",
                                     values={"namen": ", ".join(str(name) for name in route)}))
        if new_added:
            lines.append(language.t("measure.rating.new_wrong",
                                     values={"namen": ", ".join(str(name) for name in new_added)}))
        reasons = verdict.get("gruende") if isinstance(verdict.get("gruende"), list) else []
        reason_text = "; ".join(str(reason) for reason in reasons)
        if verdict.get("nimmt"):
            lines.append(language.t("measure.rating.take"))
            if reason_text:
                # Auch bei einer Empfehlung bleibt ein negativer Teilwert sichtbar.
                lines.append(language.t("measure.rating.warning", values={"grund": reason_text}))
        else:
            lines.append(language.t("measure.rating.keep", values={
                "grund": reason_text or language.t("measure.rating.no_positive_gain")}))
    schwache = [entry for entry, verdict in verdicts
                if _finite_number(verdict.get("gewinn")) is None]
    if schwache:
        lines.append(language.t("measure.rating.weak",
                                 values={"anzahl": len(schwache), "gesamt": len(verdicts)}))
    result["punkte"] = lines
    if result.get("gewinn") is not None:
        result["kurz"] = language.t("measure.rating.short",
                                      values={"anzahl": len(measured), "gewinn": result.get("gewinn")})
    else:
        result["kurz"] = language.t("measure.rating.short_without", values={"anzahl": len(measured)})
    return result


def _measurement_number(value: Any) -> float | None:
    """Eine positive, endliche Messzahl; bool und Text sind keine Messwerte."""
    number = _finite_number(value)
    return number if number is not None and number > 0 else None


def _gain(base: dict[str, Any], candidate: dict[str, Any], mesgroesse: dict[str, Any],
            verdict: dict[str, Any]) -> tuple[float | None, float | None]:
    field, keys = mesgroesse["feld"], mesgroesse["schluessel"]
    a = _measurement_number(base.get(field))
    b = _measurement_number(candidate.get(field))
    base_flags = base.get("gueltig") if isinstance(base.get("gueltig"), dict) else {}
    candidate_flags = candidate.get("gueltig") if isinstance(candidate.get("gueltig"), dict) else {}
    valid_a = base_flags.get(keys, a is not None)
    valid_b = candidate_flags.get(keys, b is not None)
    # JSON-Werte wie "false" oder 1 sind kein sicheres Gültigkeitsflag.
    if not isinstance(valid_a, bool):
        valid_a = False
    if not isinstance(valid_b, bool):
        valid_b = False
    display = mesgroesse["anzeige"]
    best_a = _measurement_number(base.get(mesgroesse["bestfeld"]))
    best_b = _measurement_number(candidate.get(mesgroesse["bestfeld"]))

    def invalid() -> tuple[None, None]:
        reasons = []
        for page in (base, candidate):
            stages = page.get("stufen") if isinstance(page.get("stufen"), dict) else {}
            stage = stages.get(mesgroesse["stufe"]) if isinstance(stages.get(mesgroesse["stufe"]), dict) else {}
            reason = str(stage.get("grund") or "")
            if reason and reason not in reasons:
                reasons.append(reason)
        verdict["felder"][display] = {
            "gewinn_prozent": None, "gewinn_best": None,
            "grund": "; ".join(reasons) or language.t("measure.invalid_value")}
        return None, None

    if a is None or b is None or not valid_a or not valid_b:
        return invalid()
    gain = _finite_number(((a - b) if mesgroesse["niedriger_besser"] else (b - a)) / a * 100.0)
    if gain is None:
        return invalid()
    gain_best = None
    if best_a is not None and best_b is not None:
        gain_best = _finite_number(((best_a - best_b) if mesgroesse["niedriger_besser"]
                                    else (best_b - best_a)) / best_a * 100.0)
    verdict["felder"][display] = {
        "gewinn_prozent": round(gain, 2), "besser": gain > 0, "schlechter": gain < 0,
        "gewinn_best": round(gain_best, 2) if gain_best is not None else None,
        "best_a": best_a, "best_b": best_b}
    return gain, gain_best
