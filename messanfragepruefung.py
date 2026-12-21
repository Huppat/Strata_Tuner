#!/usr/bin/env python3
"""Prüft, was in die Messanfrage gehört — ohne zu messen.

Vier Tests, alle am 20.12.2026 falsch:

  1. `strata_io` liest die Chat-Vorgaben, die neben der Config-Datei liegen
     (`<Name>.shared-settings.json`). Das ist die Datei, die `POST /settings` beschreibt und die
     der Server beim Start wieder liest (serve/server_parts/http_api.py:336).
  2. Die Messanfrage nimmt diese Vorgaben: Temperatur und Reasoning-Grund stehen in der Anfrage,
     so wie sie gerade eingestellt sind. Vorher stand in jeder Anfrage `temperature: 0`.
  3. Die Anzeige der aktuellen Einstellung liest dieselbe Datei: `reasoning_effort` steht dort,
     nicht in der Config.
  4. Die Qualitätsprüfung bleibt gierig (Temperatur 0), weil ihr Vergleich mit Musterantworten
     sonst an einer freien Wortwahl scheitert; der Reasoning-Grund bleibt dabei stehen.

Ein Modellstart geschieht nicht; es wird nur in eine Abschrift geschrieben.

Aufruf:  python3 messanfragepruefung.py [mit_ordner]    (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).parent
ECHTE_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"


def _Import_vorlegen(mit_ordner: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    wenn = Path(mit_ordner).resolve() if mit_ordner else WURZEL
    sys.path.insert(0, str(wenn))


def _abschrift(verzeichnis: Path) -> Path:
    """Config und Chat-Vorgaben als Abschrift, damit die echten Dateien unberührt bleiben."""
    pfad = verzeichnis / "probe.json"
    shutil.copy2(ECHTE_CONFIG, pfad)
    neben = ECHTE_CONFIG.with_name(ECHTE_CONFIG.stem + ".shared-settings.json")
    if neben.is_file():
        shutil.copy2(neben, verzeichnis / "probe.shared-settings.json")
    return pfad


# --------------------------------------------------------------------------- 1. die Chat-Vorgaben lesen


def chat_vorgaben_gelesen() -> list[str]:
    import strata_io

    with tempfile.TemporaryDirectory() as ordner:
        pfad = _abschrift(Path(ordner))
        (pfad.parent / "probe.shared-settings.json").write_text(
            json.dumps({"reasoning_effort": "low", "temperature": 0.9}), encoding="utf-8")
        daten = strata_io.lies_chat_vorgaben(str(pfad))
        if daten.get("reasoning_effort") != "low":
            return [f"reasoning_effort aus den Chat-Vorgaben: {daten.get('reasoning_effort')!r}"]
        if daten.get("temperature") != 0.9:
            return [f"temperature aus den Chat-Vorgaben: {daten.get('temperature')!r}"]
        leer = strata_io.lies_chat_vorgaben(str(pfad.parent / "unbekannt.json"))
        if leer != {}:
            return [f"ohne Datei ein leeres Wörterbuch erwartet, bekommen {leer!r}"]
    return []


# --------------------------------------------------------------------------- 2. die Messanfrage nimmt sie


def anfrage_mit_den_vorgaben() -> list[str]:
    import messung

    koerper = messung.anfrage_koerper("Ein Prompt.", woerter=64,
                                      vorgaben={"temperature": 0.9, "reasoning_effort": "low"})
    if koerper.get("temperature") != 0.9:
        return [f"die Messanfrage schickt temperature {koerper.get('temperature')!r} statt 0,9"]
    if koerper.get("reasoning_effort") != "low":
        return [f"die Messanfrage schickt keinen Reasoning-Grund: {koerper.get('reasoning_effort')!r}"]
    if koerper.get("stream") is not True or koerper.get("max_tokens") != 64:
        return [f"Grundfelder der Anfrage fehlen: {sorted(koerper)}"]
    gemischt = messung.anfrage_koerper("Ein Prompt.", woerter=64,
                                       vorgaben={"temperature": 0.9}, zusatz={"temperature": 0.3})
    if gemischt.get("temperature") != 0.3:
        return [f"der Prüfwert setzt sich nicht durch: {gemischt.get('temperature')!r}"]
    return []


# --------------------------------------------------------------------------- 3. die Anzeige liest mit


def aktuelle_einstellung_aus_den_chat_vorgaben() -> list[str]:
    import katalog
    import tuner

    with tempfile.TemporaryDirectory() as ordner:
        pfad = _abschrift(Path(ordner))
        (pfad.parent / "probe.shared-settings.json").write_text(
            json.dumps({"reasoning_effort": "medium"}), encoding="utf-8")
        opt = katalog.BY_NAME[("reasoning_effort", "live")]
        # In der Abschrift steht der Schlüssel bewusst nicht: dann ist die Chatdatei die Quelle.
        inhalt = json.loads(pfad.read_text(encoding="utf-8"))
        inhalt.pop("reasoning_effort", None)
        pfad.write_text(json.dumps(inhalt), encoding="utf-8")
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        daten["_pfad"] = str(pfad)
        wert = tuner._aktueller_wert(opt, daten, {"args": [], "env": {}})
        if wert != "medium":
            return [f"reasoning_effort als aktuelle Einstellung: {wert!r}, erwartet 'medium'"]
    return []


# --------------------------------------------------------------------------- 4. die Qualitätsprüfung bleibt gierig


def qualitaet_bleibt_gierig() -> list[str]:
    import messung

    mische = getattr(messung, "gierige_vorgaben", None)
    if mische is None:
        return ["messung hat kein gierige_vorgaben"]
    gemischt = mische({"temperature": 0.9, "reasoning_effort": "low"})
    if gemischt.get("temperature") != 0:
        return [f"die Qualitätsanfrage schickt temperature {gemischt.get('temperature')!r}, erwartet 0"]
    if gemischt.get("reasoning_effort") != "low":
        return [f"der Reasoning-Grund fehlt in der Qualitätsanfrage: {gemischt}"]
    return []


def vorgaben_aus_config_und_Chatdatei() -> list[str]:
    """Die Messanfrage nennt, was eingestellt ist: die Config-Datei (sampling-Block,
    reasoning_budget_tokens, reasoning_effort) und die Chat-Vorgaben daneben; die Datei gewinnt,
    weil POST /settings sie schreibt und die Anfrage gegen beides gewinnt (serve/server.py:5187)."""
    import strata_io
    import sweep

    with tempfile.TemporaryDirectory() as ordner:
        pfad = _abschrift(Path(ordner))
        (pfad.parent / "probe.shared-settings.json").write_text(
            json.dumps({"reasoning_effort": "low", "temperature": 0.9}), encoding="utf-8")
        daten = strata_io.lies_config(str(pfad))
        daten["reasoning_budget_tokens"] = 512
        # Auch in der Datei muss der Schlüssel stehen: der Messlauf liest seine Config neu.
        inhalt = json.loads(pfad.read_text(encoding="utf-8"))
        inhalt["reasoning_budget_tokens"] = 512
        pfad.write_text(json.dumps(inhalt), encoding="utf-8")
        gemischt = strata_io.anfrage_vorgaben(daten)
        funde: list[str] = []
        if gemischt.get("reasoning_budget_tokens") != 512:
            funde.append(f"reasoning_budget_tokens fehlt in den Messvorgaben: {gemischt.get('reasoning_budget_tokens')!r}")
        if gemischt.get("reasoning_effort") != "low":
            funde.append(f"reasoning_effort: {gemischt.get('reasoning_effort')!r}, erwartet 'low'")
        if gemischt.get("temperature") != 0.9:
            funde.append(f"temperature: {gemischt.get('temperature')!r}, erwartet 0,9 aus der Chat-Datei")
        if "max_tokens" in gemischt:
            funde.append("max_tokens gehört nicht in die Messvorgaben")
        lauf = sweep.Lauf(config_pfad=str(pfad), gruppe=[], variiere=[])
        if lauf._chat_vorgaben().get("reasoning_budget_tokens") != 512:
            funde.append("der Messlauf nimmt die Messvorgaben nicht")
        return funde


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    funde = 0
    for nam, probe in (("Chat-Vorgaben lesen", chat_vorgaben_gelesen),
                       ("Messvorgaben aus Config und Chatdatei", vorgaben_aus_config_und_Chatdatei),
                       ("Messanfrage mit den Vorgaben", anfrage_mit_den_vorgaben),
                       ("Aktuelle Einstellung aus den Chat-Vorgaben", aktuelle_einstellung_aus_den_chat_vorgaben),
                       ("Qualitätsprüfung bleibt gierig", qualitaet_bleibt_gierig)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError, KeyError, TypeError) as exc:
            print(f"  {nam}: {exc}")
            funde += 1
            continue
        if fehl:
            for grund in fehl:
                print(f"  {nam}: {grund}")
            funde += 1
        else:
            print(f"  {nam}: in Ordnung")
    print(f"Funde: {funde}")
    return 1 if funde else 0


if __name__ == "__main__":
    raise SystemExit(main())
