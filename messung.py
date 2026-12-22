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
SATZ = ("Der Speicher wirdknapp, also schichtet die Engine Experten zwischen Grafikspeicher, "
        "Arbeitsspeicher und Festplatte hin und her. Jede Schicht kostet Zeit, und welche Schicht "
        "gerade die richtige ist, hängt am Rechner mehr als am Modell. ")
_VORTEXT = "Fasse den folgenden Text zusammen und nenne die wichtigsten Punkte. Text: "

KURZER_PROMPT = "Nenne die ersten vierzig ganzen Zahlen, durch Kommas getrennt, ohne Erklärung."
MITTLERER_PROMPT = _VORTEXT + SATZ * 22
LANGER_PROMPT = _VORTEXT + SATZ * 46

# Die drei Stufen: Prompt, Antwortwörter, Zielzahl der Prompt-Wörter und die Hauptzahl der Stufe.
# Die Zielzahlen sind Wortzahlen des Servers (prompt_tokens), nicht die Zeichen des Promptes: die
# letzte Messung zählte 2 413 Prompt-Wörter bei LANGER_PROMPT (20.12.2026, derselbe Rechner). Beim
# kurzen Prompt steht die Zielzahl auf 0 — dort geht es um die Reaktion, nicht um die Promptgröße.
STUFEN = (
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


def _frischer_prompt(stufe: dict[str, Any], runde: int) -> str:
    """Der Prompt einer Runde, dessen Anfang in jeder Runde anders lautet.

    Ohne das liegt der zweite Durchlauf desselben Promptes komplett im Zwischenspeicher des Servers:
    gemessen am 20.12.2026 Reaktion 1 750 ms gegen 58 ms und 1 378 gegen 41 633 Wörter/s in ein und
    derselben Stufe. Die Lesezahl wäre dann ein Zwischenspeicher-Treffer, kein Lesen."""
    if not stufe.get("frisch"):
        return stufe["prompt"]
    return f"Vorwort {runde}. " + stufe["prompt"]


@dataclass
class Runde:
    konfiguration: str
    stufe: str = ""
    prompt_woerter: int = 0
    generiert_woerter: int = 0
    antwort_woerter: int = 0
    ttft_s: float | None = None
    decode_tok_s: float | None = None
    prompt_tok_s: float | None = None
    denken_woerter: int = 0
    antwort: str = ""
    gedacht: str = ""
    abbruch: str = ""
    fehler: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"konfiguration": self.konfiguration, "stufe": self.stufe,
                "prompt_woerter": self.prompt_woerter, "generiert_woerter": self.generiert_woerter,
                "antwort_woerter": self.antwort_woerter, "denken_woerter": self.denken_woerter,
                "ttft_ms": round(self.ttft_s * 1000, 1) if self.ttft_s is not None else None,
                "decode_tok_s": round(self.decode_tok_s, 2) if self.decode_tok_s else None,
                "prompt_tok_s": round(self.prompt_tok_s, 1) if self.prompt_tok_s else None,
                "antwort": self.antwort[:400], "gedacht": self.gedacht[:400],
                "abbruch": self.abbruch, "fehler": self.fehler}


def anfrage_koerper(prompt: str, *, woerter: int, vorgaben: dict[str, Any] | None = None,
                    zusatz: dict[str, Any] | None = None) -> dict[str, Any]:
    """Der Anfragekörper einer Messrunde.

    Die Wort-Auswahl und der Reasoning-Grund stehen in der Anfrage, so wie sie eingestellt sind
    (die Chat-Vorgaben neben der Config-Datei); ein Prüfwert aus `zusatz` setzt sich durch. Ohne
    diese Vorgaben ließ die Anfrage die Auswahl immer auf der Engine-Vorgabe stehen und die
    Messung sagte nichts über das, was der Nutzer eingestellt hat (20.12.2026: jede Anfrage mit
    `temperature: 0` geschrieben)."""
    koerper: dict[str, Any] = {"model": "strata", "stream": True, "max_tokens": woerter}
    koerper.update(vorgaben or {})
    koerper["messages"] = [{"role": "user", "content": prompt}]
    if zusatz:
        koerper.update(zusatz)
    return koerper


def gierige_vorgaben(vorgaben: dict[str, Any] | None) -> dict[str, Any]:
    """Dieselben Vorgaben, nur mit fester Wortwahl: die Testanfragen vergleichen Antworten mit
    Musterantworten, und eine freie Wortwahl macht jeden Vergleich unzuverlässig."""
    gemischt = dict(vorgaben or {})
    gemischt["temperature"] = 0
    return gemischt


def eine_runde(port: int, *, prompt: str, woerter: int = 64, schluessel: str | None = None,
               konfiguration: str = "", timeout: float = 900.0, bemerkung: str = "",
               stufe: str = "", zusatz: dict[str, Any] | None = None,
               vorgaben: dict[str, Any] | None = None) -> Runde:
    """Ein Strom-Durchlauf; die Zeiten stammen von dieser Uhr, die Wortzahlen vom Server."""
    koerper = anfrage_koerper(prompt, woerter=woerter, vorgaben=vorgaben, zusatz=zusatz)
    anfrage = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", method="POST")
    anfrage.add_header("content-type", "application/json")
    if schluessel:
        anfrage.add_header("authorization", f"Bearer {schluessel}")
    anfrage.data = json.dumps(koerper).encode("utf-8")
    runde = Runde(konfiguration or bemerkung, stufe)
    anfang = time.monotonic()
    erster: float | None = None
    letzter = anfang
    gezählt = 0
    denk_woerter = 0
    abbruch = ""
    usage: dict[str, Any] = {}
    text: list[str] = []
    denkt: list[str] = []
    antwort: list[str] = []
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as antwort_stream:
            for zeile in antwort_stream:
                if not zeile.startswith(b"data:"):
                    continue
                payload = zeile[5:].strip()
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
                inhalt = (delta.get("content") or "") + (delta.get("reasoning_content") or "")
                if delta.get("reasoning_content"):
                    denk_woerter += 1
                    denkt.append(delta["reasoning_content"])
                if delta.get("content"):
                    antwort.append(delta["content"])
                ende = choices[0].get("finish_reason") if choices else None
                if ende:
                    abbruch = ende
                if inhalt:
                    jetzt = time.monotonic()
                    if erster is None:
                        erster = jetzt
                    letzter = jetzt
                    text.append(inhalt)
                    gezählt += 1
    except urllib.error.HTTPError as exc:
        runde.fehler = f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}"
        return runde
    except (urllib.error.URLError, OSError) as exc:
        runde.fehler = str(exc)
        return runde
    if erster is None:
        runde.fehler = language.t("measure.server_without_words")
        return runde
    generiert = int(usage.get("completion_tokens") or 0) or max(1, gezählt)
    prompt_woerter = int(usage.get("prompt_tokens") or 0)
    antwort_text = "".join(antwort)
    denk_text = "".join(denkt)
    runde.ttft_s = erster - anfang
    runde.generiert_woerter = generiert
    runde.prompt_woerter = prompt_woerter
    # Getrennt gezählt: die Antwort ist, was der Nutzer sieht, das Denken davor ist eigene Arbeit.
    runde.antwort_woerter = len(antwort_text.split())
    runde.denken_woerter = len(denk_text.split()) or denk_woerter
    if generiert > 1 and letzter > erster:
        runde.decode_tok_s = (generiert - 1) / (letzter - erster)
    if prompt_woerter and runde.ttft_s > 0:
        runde.prompt_tok_s = prompt_woerter / runde.ttft_s
    runde.antwort = antwort_text
    runde.gedacht = denk_text
    runde.abbruch = abbruch
    return runde


# --------------------------------------------------------------------------- der Messblock in drei Stufen

def messblock(port: int, *, konfiguration: str, runden: int = 3, schluessel: str | None = None,
              pausen_s: float = 1.0, aufwaermen: bool = True, zusatz: dict[str, Any] | None = None,
              vorgaben: dict[str, Any] | None = None) -> dict[str, Any]:
    """Die drei Stufen der Reihe nach: kurz, mittel, lang. Pro Stufe `runden` Runden.

    Vorweg eine weggeworfene Runde: direkt nach dem Start einer Engine sind Seiten-Cache,
    Experten-Tabelle und die wachsenden Schichten noch kalt, und eine kalte Runde ist kein
    Messwert, sondern ein Ladegeraeusch. Beim ersten Lauf auf diesem Rechner betrug die Streuung
    der Basis ohne diese Runde 21,5 %, mit ihr deutlich weniger.
    """
    if aufwaermen:
        eine_runde(port, prompt=KURZER_PROMPT, woerter=24, schluessel=schluessel,
                   konfiguration=konfiguration + " (warm)", stufe="warmlauf", vorgaben=vorgaben)
        time.sleep(pausen_s)

    einzeln: list[Runde] = []
    stufen: dict[str, Any] = {}
    fehler: list[str] = []
    for stufe in STUFEN:
        rundenliste: list[Runde] = []
        for nr in range(1, max(1, runden) + 1):
            r = eine_runde(port, prompt=_frischer_prompt(stufe, nr), woerter=stufe["woerter"],
                           schluessel=schluessel,
                           konfiguration=konfiguration, stufe=stufe["name"], zusatz=zusatz,
                           vorgaben=vorgaben)
            rundenliste.append(r)
            einzeln.append(r)
            if r.fehler:
                fehler.append(f"{stufe['name']}: {r.fehler}")
                break
            time.sleep(pausen_s)
        stufen[stufe["name"]] = _stufe_auswerten(stufe, rundenliste)

    kurz, mittel, lang = stufen["kurz"], stufen["mittel"], stufen["lang"]
    ausgabe: dict[str, Any] = {
        "konfiguration": konfiguration,
        "runden": max(1, runden),
        "stufen": stufen,
        # Die Hauptzahlen der drei Stufen noch oben, damit die schmale Tabelle daran hängt.
        "ttft_ms": kurz["ttft_ms"],
        "ttft_streuung": kurz["streuung"],
        "decode_tok_s": mittel["decode_tok_s"],
        "decode_streuung": mittel["streuung"],
        "prompt_tok_s": lang["prompt_tok_s"],
        "prompt_streuung": lang["streuung"],
        "ttft_best": kurz["bestwert"],
        "decode_best": mittel["bestwert"],
        "prompt_best": lang["bestwert"],
        "gueltig": {"antworten": bool(mittel["gueltig"]), "prompt": bool(lang["gueltig"]),
                    "reaktion": bool(kurz["gueltig"])},
        "fehler": "; ".join(fehler),
        "einzeln": [r.to_dict() for r in einzeln],
    }
    code, status = _status(port, schluessel)
    if code == 200 and isinstance(status, dict):
        ausgabe["server_tok_s"] = status.get("tok_s_mean") or (status.get("engine") or {}).get("tok_s_mean")
        ausgabe["server_prefill_tok_s"] = status.get("prefill_tok_s_mean") or (status.get("engine") or {}).get("prefill_tok_s_mean")
    return ausgabe


def _beste_runde(ok: list["Runde"], feld: str) -> int | None:
    """Die Nummer der besten Runde (1 gezählt, über die brauchbaren Runden). Bei ttft_s ist die
    kleinste Zahl die beste, sonst die größte — das Feld entscheidet über beide Richtungen."""
    werte = [(nr, getattr(runde, feld)) for nr, runde in enumerate(ok, 1) if getattr(runde, feld)]
    if not werte:
        return None
    kleiner = feld == "ttft_s"
    return min(werte, key=lambda pa: pa[1])[0] if kleiner else max(werte, key=lambda pa: pa[1])[0]


def _stufe_auswerten(stufe: dict[str, Any], runden: list[Runde]) -> dict[str, Any]:
    """Die Zahlen einer Stufe. Eine Stufe gilt nicht, wenn zu wenige Runden liefen oder die
    gemessene Promptzahl mehr als 20 % vom Ziel abweicht. Die Streuung der Runden wird berichtet,
    aber nicht mehr bewertet — verglichen wird die beste Runde gegen die beste Runde."""
    ok = [r for r in runden if not r.fehler]
    decode = [r.decode_tok_s for r in ok if r.decode_tok_s]
    ttft = [r.ttft_s for r in ok if r.ttft_s is not None]
    prompt = [r.prompt_tok_s for r in ok if r.prompt_tok_s]
    prompt_woerter = statistics.median([r.prompt_woerter for r in ok]) if ok else 0
    ziel = stufe["ziel_prompt_woerter"]
    nebenbei = ziel <= 0 or abs(prompt_woerter - ziel) <= 0.2 * ziel
    gruende = []
    if len(ok) < 2:
        gruende.append(language.t("helper.rounds_usable", values={"anzahl": len(ok), "gesamt": len(runden)}))
    if not nebenbei:
        gruende.append(language.t("helper.prompt_deviation", values={"wert": f"{prompt_woerter:.0f}", "ziel": ziel}))
    haupt = stufe["hauptfeld"]
    # Die Streuung wird nur noch berichtet, nicht mehr bewertet: auf einem ausgelasteten Rechner
     # schwanken die Runden einer Konfiguration von Haus aus (der Nutzer am 20.12.2026: „Tests werden
     # meistens auf einem voll ausgelasteten System gemacht … große Schwankungen"). Verglichen wird
     # stattdessen die beste Runde gegen die beste Runde — zwei Zahlen, die zusammenpassen müssen.
    if haupt == "decode_tok_s":
        streuung = (max(decode) - min(decode)) if len(decode) > 1 else 0.0
        bestwert, beste_runde = (max(decode), _beste_runde(ok, "decode_tok_s")) if decode else (None, None)
    elif haupt == "prompt_tok_s":
        streuung = (max(prompt) - min(prompt)) if len(prompt) > 1 else 0.0
        bestwert, beste_runde = (max(prompt), _beste_runde(ok, "prompt_tok_s")) if prompt else (None, None)
    else:
        streuung = (max(ttft) - min(ttft)) * 1000 if len(ttft) > 1 else 0.0
        bestwert = (min(ttft) * 1000) if ttft else None
        beste_runde = _beste_runde(ok, "ttft_s") if ttft else None
    # Die Hauptzahl selbst, damit die Streuung daran als Prozent gelesen werden kann.
    hauptzahl = {"ttft_ms": (statistics.median(ttft) * 1000 if ttft else 0),
                 "decode_tok_s": (statistics.median(decode) if decode else 0),
                 "prompt_tok_s": (statistics.median(prompt) if prompt else 0)}[haupt]
    streuung_prozent = round(streuung / hauptzahl * 100.0, 1) if hauptzahl else 0.0
    return {
        "anzeige": stufe["anzeige"],
        "hauptfeld": stufe["hauptfeld"],
        "runden": len(runden),
        "brauchbar": len(ok),
        "prompt_woerter": round(prompt_woerter),
        "generiert_woerter": round(statistics.median([r.generiert_woerter for r in ok])) if ok else 0,
        "antwort_woerter": round(statistics.median([r.antwort_woerter for r in ok])) if ok else 0,
        "denken_woerter": round(statistics.median([r.denken_woerter for r in ok])) if ok else 0,
        "ttft_ms": round(statistics.median([r.ttft_s for r in ok]) * 1000, 1) if ttft else None,
        "decode_tok_s": round(statistics.median(decode), 2) if decode else None,
        "prompt_tok_s": round(statistics.median(prompt), 1) if prompt else None,
        "streuung": round(streuung, 3),
        "streuung_prozent": streuung_prozent,
        "bestwert": (round(bestwert, 3) if isinstance(bestwert, (int, float)) else None),
        "beste_runde": beste_runde,
        "gueltig": bool(len(ok) >= 2 and nebenbei and (decode or ttft or prompt)),
        "grund": "; ".join(gruende),
        "einzeln": [r.to_dict() for r in runden],
    }


# --------------------------------------------------------------------------- die Antwortqualität

def _zaehlt(antwort: str) -> tuple[bool, str]:
    """Vierzig ganze Zahlen rückwärts, von 40 herunter auf 1, lückenlos in Schritten von 1.

    Rückwärts zählt das Modell absichtlich gegen seine Gewohnheit: vorwärts liefert ein denkendes
    Modell oft 0 bis 39 (gemessen am 20. Dezember 2026), und das wäre keine Aufgabe mehr."""
    zahlen = [int(w) for w in re.findall(r"\d+", antwort)]
    if len(zahlen) < 40:
        return False, language.t("helper.numbers_in_answer", values={"anzahl": len(zahlen)})
    if zahlen[:40] != list(range(40, 0, -1)):
        return False, language.t("helper.numbers_wrong", values={"erste": zahlen[0]})
    return True, ""


def _rechnet(antwort: str) -> tuple[bool, str]:
    """Die mehrstufige Aufgabe: 17 Kisten mit 23 Flaschen, 118 verkauft, 6 Kisten mit 9 Flaschen dazu.
    17 * 23 = 391, -118 = 273, +54 = 327.

    Die Antwort darf die Zwischenzahlen nennen; gesucht ist das Ergebnis 327."""
    zahlen = [w for w in re.findall(r"\d+", antwort)]
    if not zahlen:
        return False, language.t("helper.no_number")
    if "327" not in zahlen:
        return False, language.t("helper.number_found", values={"gefunde": ", ".join(zahlen[:8])})
    return True, ""


def _erzählt(antwort: str) -> tuple[bool, str]:
    """Die lange Geschichte: Wörterzahl, die drei Namen, und kein Ende in der Wiederholung.

    Zwei DIN-A4-Seiten sind rund 1 000 Wörter. Die untere Kante liegt bei 500 — wer zu früh aufhört,
    zeigt hier auch, dass ihm bei langen Antworten die Puste ausgeht."""
    woerter = len(antwort.split())
    if woerter < GESCHICHT_MIN_WÖRTER:
        return False, language.t("helper.word_instead", values={"woerter": woerter})
    fehlen = [name for name, varianten in NAMEN
              if not any(re.search(rf"\b{re.escape(w)}\b", antwort) for w in varianten)]
    if fehlen:
        return False, language.t("helper.names_missing", values={"fehlende": ", ".join(fehlen)})
    saetze = [s.strip() for s in re.split(r"[.!?]+\s", antwort.strip()) if s.strip()]
    if len(saetze) >= 8 and len(set(saetze)) < 0.6 * len(saetze):
        return False, language.t(SCHLUESSEL_WIEDERHOLUNG,
                          values={"verschieden": len(set(saetze)), "saetze": len(saetze)})
    return True, ""


#: Der Schlüssel des Grundtextes bei einer Wiederholung. Ein Prüfstück vergleicht ihn über diesen
#: Schlüssel und nicht über ein Wort: das Wort steht in der Sprachdatei und darf geändert werden.
SCHLUESSEL_WIEDERHOLUNG = "helper.answer_repeated"


# Die drei Personen der Geschichte. Geprüft wird jeder Name für sich; genannt werden darf er mit
# vollem Namen oder beim Nachnamen allein.
NAMEN = (("Elon Musk", ("Elon Musk", "Musk")),
         ("Jeff Bezos", ("Jeff Bezos", "Bezos")),
         ("Bill Gates", ("Bill Gates", "Gates")))
# Zwei DIN-A4-Seiten sind rund 1 000 Wörter; 500 sind die untere Kante, die noch als zwei Seiten zählt.
GESCHICHT_MIN_WÖRTER = 500

QUALITAET = (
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


def qualitaet_messen(port: int, *, konfiguration: str, schluessel: str | None = None,
                     pausen_s: float = 1.0,
                     zusatz: dict[str, Any] | None = None,
                     vorgaben: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Die drei Testanfragen beantworten lassen und prüfen. Läuft pro Messblock, also auch bei der Basis.

    Gefragt wird die Antwort, nicht das Denken davor: bleibt der sichtbare Teil leer (das Denken hat
    den ganzen Platz gefüllt), gilt der Test als „nicht gemessen“ und nicht als falsch. `bestanden`
    ist dann None."""
    ergebnisse: list[dict[str, Any]] = []
    for test in QUALITAET:
        runde = eine_runde(port, prompt=test["prompt"], woerter=test["woerter"] + DENK_PLATZ,
                           schluessel=schluessel,
                           konfiguration=konfiguration, stufe="qualität", zusatz=zusatz,
                           vorgaben=gierige_vorgaben(vorgaben))
        if runde.fehler:
            bestanden, grund = False, runde.fehler
        elif not runde.antwort_woerter:
            bestanden = None
            grund = language.t("measure.query.no_answer_thinking",
                               values={"gedacht": runde.denken_woerter,
                                       "platz": test["woerter"] + DENK_PLATZ}) + (
                language.t("measure.query.cut_at_limit") if runde.abbruch == "length" else "")
        else:
            bestanden, grund = test["prueft"](runde.antwort)
            if grund and runde.abbruch == "length":
                grund += language.t("measure.query.cut_reason")
        ergebnisse.append({"name": test["name"], "erklaerung": test["erklaerung"], "bestanden": bestanden,
                           "grund": grund, "antwort": runde.antwort[:1200], "gedacht": runde.gedacht[:400],
                           "antwort_woerter": runde.antwort_woerter, "denken_woerter": runde.denken_woerter,
                           "generiert_woerter": runde.generiert_woerter, "abbruch": runde.abbruch,
                           "decode_tok_s": round(runde.decode_tok_s, 2) if runde.decode_tok_s else None,
                           "ttft_ms": round(runde.ttft_s * 1000, 1) if runde.ttft_s else None})
        time.sleep(pausen_s)
    return ergebnisse


def _qualität_vergleichen(basis: dict[str, Any], kandidat: dict[str, Any], urteil: dict[str, Any]) -> bool:
    """True, wenn der Kandidat eine Testanfrage nicht besteht, die die Basis besteht.

    `bestanden` ist dreifach: True, False und None („nicht gemessen, weil keine Antwort ankam").
    Fehlt die Antwort bei beiden, ist der Vergleich neutral — er verbietet nichts, steht aber da."""
    basis_tests = {t["name"]: t for t in (basis.get("qualitaet") or [])}
    verbietet = False
    for test in (kandidat.get("qualitaet") or []):
        name = test["name"]
        grundlage = basis_tests.get(name)
        if grundlage is None:
            continue
        basis_hat, kandidat_hat = grundlage.get("bestanden"), test.get("bestanden")
        if kandidat_hat is None and basis_hat is None:
            urteil["gruende"].append(language.t("helper.both_without_answer", values={"name": name}))
            continue
        if basis_hat is None and kandidat_hat is False:
            urteil["gruende"].append(language.t("helper.base_without_answer", values={"name": name}))
            continue
        if basis_hat and kandidat_hat is False:
            urteil["gruende"].append(f"{name} nicht bestanden: {test.get('grund') or 'Antwort weicht ab'}")
            verbietet = True
        elif basis_hat and kandidat_hat is None:
            urteil["gruende"].append(f"{name}: die Antwort des Kandidaten lief nicht ein ({test.get('grund')})")
            verbietet = True
    return verbietet


def _status(port: int, schluessel: str | None) -> tuple[int, Any]:
    anfrage = urllib.request.Request(f"http://127.0.0.1:{port}/status")
    if schluessel:
        anfrage.add_header("authorization", f"Bearer {schluessel}")
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:
            return 200, json.loads(antwort.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}


# --------------------------------------------------------------------------- das Urteil

FELDER = (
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
#: (22.12.2026: `messpruefung.py` nannte „Reaktion“ hart und brach, nachdem die Namen in der
#: Sprachdatei standen.)
BEST_MARK = " best"


def feld_namen() -> tuple[str, ...]:
    """Die Anzeigenamen der Vergleichsfelder, in der Reihenfolge von `FELDER`. Wer Felder liest oder
    vergleicht, nimmt diese Namen und schreibt keinen Text fest."""
    return tuple(feld["anzeige"] for feld in FELDER)


def schwelle_wirksam(ausschlag: float, rauschen_prozent: float) -> float:
    """Die Vergleichsschwelle eines Laufes: der eingetragene Ausschlag, aber mindestens das
    gemessene Rauschen der Basis.

    Was unter der Schwankung liegt, die dieselbe Konfiguration in denselben Runden zeigt, ist kein
    Gewinn. Der Lauf vom 20.12.2026, 23:46 Uhr maß +11,1 % bei 36,5 % Rauschen der Basis — und
    dieselbe Gruppe noch einmal gemessen bei -2,8 %."""
    return max(float(ausschlag or 0.0), float(rauschen_prozent or 0.0))


# Ab dieser Rauschzahl der Basis gilt ein Lauf als unbrauchbar für die Suche nach kleinen Gewinnen:
# die wirksame Schwelle läge dann über allen Gewinnen, die überhaupt gesucht werden. Gemessen am
# 20.12.2026 auf diesem Rechner: 27,6 % und 36,5 % in zwei Läufen, ruhige Läufe um 5 %.
RAUSCHEN_WARNUNG = 10.0


def rauschen_warnt(rauschen_prozent: float, grenzwert: float = RAUSCHEN_WARNUNG) -> bool:
    """Ab wann das Rauschen der Basis meldend eingreift: bei einer wirksamen Schwelle in dieser
    Größe sind Gewinne von einigen Prozent nicht mehr von Messfehlern zu unterscheiden."""
    return float(rauschen_prozent or 0.0) > float(grenzwert)


def vergleiche(basis: dict[str, Any], kandidat: dict[str, Any], *, schwelle: float = 3.0,
                rauschen_prozent: float = 0.0) -> dict[str, Any]:
    """Was der Kandidat gegen die Basis bringt: der Median der Runden und die beste Runde.

    Ein Einzelfeld darf das Urteil nicht tragen: eine kalte oder fehlgeschlagene Prompt-Messung
    lieferte auf diesem Rechner 0,9 Woerter/s gegen 61 Woerter/s und damit einen Gewinn von 6756 %.
    Deshalb gilt ein Feld nur, wenn beide Messungen es als gueltig markieren, und genommen wird nur,
    wenn das Hauptfeld (Antworten) nicht schlechter ist. Bei der Reaktion ist kleiner besser, die
    Zahl wird dort umgekehrt gerechnet; die Reaktion selbst entscheidet nicht mehr (entscheidend:
    False), weil die kurze Stufe am stärksten schwankt.

    `rauschen_prozent` ist die Schwankung der Basis in diesem Lauf; gemessen wird gegen den
    größeren Wert aus eingetragenem Ausschlag und diesem Rauschen (`schwelle_wirksam`)."""
    schwelle = schwelle_wirksam(schwelle, rauschen_prozent)
    urteil: dict[str, Any] = {"felder": {}, "gruende": [], "schwelle": round(schwelle, 2)}
    gewinne: list[float] = []
    beste_gewinne: list[float] = []
    haupt: float | None = None
    haupt_best: float | None = None
    for mesgroesse in FELDER:
        gewinn, gewinn_best = _gewinn(basis, kandidat, mesgroesse, urteil, schwelle)
        if mesgroesse["schluessel"] == "antworten":
            haupt, haupt_best = gewinn, gewinn_best
        if not mesgroesse["entscheidend"]:
            continue
        if gewinn is not None:
            gewinne.append(gewinn)
        if isinstance(gewinn_best, (int, float)):
            beste_gewinne.append(gewinn_best)
    urteil["gewinn"] = round(max(gewinne), 2) if gewinne else None
    urteil["gewinn_best"] = round(max(beste_gewinne), 2) if beste_gewinne else None
    # Zwei Zahlen, die dasselbe zeigen, gelten als die eigentliche Ständigkeitsaussage — sie ersetzt
    # die Streuungsprozentzahl, die auf einem ausgelasteten Rechner fast immer „zu groß“ wäre.
    urteil["beide"] = bool(gewinne and beste_gewinne
                           and max(gewinne) >= schwelle and max(beste_gewinne) >= schwelle)
    schlechter_als_erlaubt = haupt is not None and haupt <= -schwelle
    besser = any(g >= schwelle for g in gewinne)
    qualitaet_verbietet = _qualität_vergleichen(basis, kandidat, urteil)
    urteil["nimmt"] = bool(besser and not schlechter_als_erlaubt and gewinne and not qualitaet_verbietet)
    if schlechter_als_erlaubt:
        urteil["gruende"].append(f"Antworten sind {abs(haupt):.1f} % langsamer; das reicht nicht fuer eine Wahl")
    if not gewinne:
        urteil["gruende"].append("keine gueltige Messung verglichen")
    return urteil


def gesamturteil(basis: dict[str, Any], ergebnisse: list[dict[str, Any]], *,
                 schwelle: float = 3.0, rauschen_prozent: float = 0.0) -> dict[str, Any]:
    """Die zusammenfassende Bewertung eines Messlaufes: Tempo, Antwortqualität und was am Ende zu
    übernehmen ist. Steht oben auf der Ergebnisseite und in der Liste der Läufe — das ist der Kern
    des ganzen Werkzeuges, nicht die Einzeltabelle.

    Nur gültige Felder zählen; ein Kandidat ohne gültige Messung wird nicht mitgerechnet."""
    urteile = [(e, e.get("urteil") or {}) for e in ergebnisse]
    gemessen = [e for e in ergebnisse if not (e.get("messung") or {}).get("fehler")]
    beste = max((e for e in urteile if e[1].get("gewinn") is not None),
                 key=lambda pa: pa[1]["gewinn"], default=None)
    ergebnis: dict[str, Any] = {"felder": {}, "punkte": [], "kurz": "", "bestanden": None,
                                "bester": "", "gewinn": None}

    def zahl_text(zahl: float, vorzeichen: str = "") -> str:
        return f"{zahl:{vorzeichen}.1f}"

    namen = feld_namen()

    if not gemessen:
        ergebnis["kurz"] = language.t("measure.rating.none")
        ergebnis["punkte"] = [language.t("measure.rating.none_point")]
        return ergebnis

    zeilen: list[str] = []
    if beste:
        stand, urteil = beste
        ergebnis["bester"] = stand.get("knopf", "")
        ergebnis["gewinn"] = urteil.get("gewinn")
        for anzeige in namen:
            feld = (urteil.get("felder") or {}).get(anzeige) or {}
            ergebnis["felder"][anzeige] = feld.get("gewinn_prozent")
            ergebnis["felder"][anzeige + BEST_MARK] = feld.get("gewinn_best")
        werte = []
        for anzeige in namen:
            wert = ergebnis["felder"].get(anzeige)
            best = ergebnis["felder"].get(anzeige + BEST_MARK)
            if isinstance(wert, (int, float)):
                werte.append(language.t("measure.rating.value",
                                        values={"name": anzeige, "wert": zahl_text(wert, "+"),
                                                "best": (zahl_text(best, "+")
                                                         if isinstance(best, (int, float)) else "")}))
            else:
                werte.append(language.t("measure.rating.without_value", values={"name": anzeige}))
        zeilen.append(language.t("measure.rating.speed", values={"werte": "; ".join(werte)}))
        zeilen.append(language.t("measure.rating.both" if urteil.get("beide") else "measure.rating.not_both"))
        ttft, basis_ttft = (stand.get("messung") or {}).get("ttft_ms"), (basis or {}).get("ttft_ms")
        if isinstance(ttft, (int, float)) and isinstance(basis_ttft, (int, float)) and basis_ttft:
            zeilen.append(language.t("measure.rating.reaction",
                                     values={"von": f"{basis_ttft:.0f}", "auf": f"{ttft:.0f}"}))
        qualitaet = (stand.get("messung") or {}).get("qualitaet") or []
        bestanden = [q for q in qualitaet if q.get("bestanden") is True]
        falsch = [q for q in qualitaet if q.get("bestanden") is False]
        grundlos = [q for q in qualitaet if q.get("bestanden") is None]
        basis_tests = {q.get("name"): q.get("bestanden") for q in (basis or {}).get("qualitaet") or []}
        neu_dazu = [q.get("name") for q in falsch if basis_tests.get(q.get("name")) is True]
        weg = [q.get("name") for q in (bestanden + grundlos) if basis_tests.get(q.get("name")) is False]
        ergebnis["bestanden"] = len(bestanden)
        namen = ", ".join(q.get("name", "") for q in falsch)
        if falsch:
            zeilen.append(language.t("measure.rating.quality_fail",
                                     values={"bestanden": len(bestanden),
                                             "anzahl": len(bestanden + falsch + grundlos), "falsche": namen}))
        else:
            grundlose = ", ".join(q.get("name", "") for q in grundlos)
            if grundlos:
                zeilen.append(language.t("measure.rating.quality_without_answer",
                                         values={"bestanden": len(bestanden),
                                                 "anzahl": len(bestanden + grundlos), "ohne": grundlose}))
            else:
                zeilen.append(language.t("measure.rating.quality_ok",
                                         values={"bestanden": len(bestanden),
                                                 "anzahl": len(bestanden + grundlos)}))
        if weg:
            zeilen.append(language.t("measure.rating.still_good", values={"namen": ", ".join(weg)}))
        if neu_dazu:
            zeilen.append(language.t("measure.rating.new_wrong", values={"namen": ", ".join(neu_dazu)}))
        if urteil.get("nimmt"):
            zeilen.append(language.t("measure.rating.take"))
        else:
            zeilen.append(language.t("measure.rating.keep", values={
                "grund": ("; ".join(urteil.get("gruende") or []) or "the gain is not enough").rstrip(".")}))
    schwache = [e for e, u in urteile if u.get("gewinn") is None]
    if schwache:
        zeilen.append(language.t("measure.rating.weak",
                                 values={"anzahl": len(schwache), "gesamt": len(urteile)}))
    wirksam = schwelle_wirksam(schwelle, rauschen_prozent)
    if wirksam > float(schwelle or 0.0):
        zeilen.append(language.t("measure.rating.threshold_noise",
                                 values={"wirksam": zahl_text(wirksam), "rauschen": zahl_text(rauschen_prozent),
                                         "schwelle": zahl_text(schwelle)}))
    else:
        zeilen.append(language.t("measure.rating.threshold_margin",
                                 values={"schwelle": zahl_text(schwelle), "rauschen": zahl_text(rauschen_prozent)}))
    ergebnis["schwelle"] = round(wirksam, 2)

    ergebnis["punkte"] = zeilen
    if ergebnis.get("gewinn") is not None:
        ergebnis["kurz"] = language.t("measure.rating.short",
                                      values={"anzahl": len(gemessen), "gewinn": ergebnis.get("gewinn")})
    else:
        ergebnis["kurz"] = language.t("measure.rating.short_without", values={"anzahl": len(gemessen)})
    return ergebnis


def _gewinn(basis: dict[str, Any], kandidat: dict[str, Any], mesgroesse: dict[str, Any],
            urteil: dict[str, Any], schwelle: float) -> tuple[float | None, float | None]:
    feld, schluessel = mesgroesse["feld"], mesgroesse["schluessel"]
    a, b = basis.get(feld), kandidat.get(feld)
    gueltig_a = (basis.get("gueltig") or {}).get(schluessel, bool(a))
    gueltig_b = (kandidat.get("gueltig") or {}).get(schluessel, bool(b))
    anzeige = mesgroesse["anzeige"]
    bestfeld = mesgroesse["bestfeld"]
    best_a, best_b = basis.get(bestfeld), kandidat.get(bestfeld)
    if not a or not b or not gueltig_a or not gueltig_b:
        gruende = []
        for seite in (basis, kandidat):
            grund = ((seite.get("stufen") or {}).get(mesgroesse["stufe"]) or {}).get("grund") or ""
            if grund and grund not in gruende:
                gruende.append(grund)
        urteil["felder"][anzeige] = {"gewinn_prozent": None, "gewinn_best": None,
                                     "grund": "; ".join(gruende) or language.t("measure.incomplete")}
        return None, None
    gewinn = ((a - b) if mesgroesse["niedriger_besser"] else (b - a)) / a * 100.0
    gewinn_best = None
    if best_a and best_b:
        gewinn_best = ((best_a - best_b) if mesgroesse["niedriger_besser"]
                       else (best_b - best_a)) / best_a * 100.0
    urteil["felder"][anzeige] = {"gewinn_prozent": round(gewinn, 2), "besser": gewinn >= schwelle,
                                 "schlechter": gewinn <= -schwelle,
                                 "gewinn_best": (round(gewinn_best, 2) if isinstance(gewinn_best, (int, float))
                                                else None),
                                 "best_a": best_a, "best_b": best_b}
    return gewinn, gewinn_best
