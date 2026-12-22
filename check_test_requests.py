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

Aufruf:  python3 check_test_requests.py [mit_ordner]    (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).parent
ECHTE_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"


def _Import_vorlegen(with_folder: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


def _copy(directory: Path) -> Path:
    """Config und Chat-Vorgaben als Abschrift, damit die echten Dateien unberührt bleiben."""
    path = directory / "probe.json"
    shutil.copy2(ECHTE_CONFIG, path)
    next_to = ECHTE_CONFIG.with_name(ECHTE_CONFIG.stem + ".shared-settings.json")
    if next_to.is_file():
        shutil.copy2(next_to, directory / "probe.shared-settings.json")
    return path


# --------------------------------------------------------------------------- 1. die Chat-Vorgaben lesen


def chat_vorgaben_gelesen() -> list[str]:
    import strata_io

    with tempfile.TemporaryDirectory() as folder:
        path = _copy(Path(folder))
        (path.parent / "probe.shared-settings.json").write_text(
            json.dumps({"reasoning_effort": "low", "temperature": 0.9}), encoding="utf-8")
        data = strata_io.lies_chat_vorgaben(str(path))
        if data.get("reasoning_effort") != "low":
            return [f"reasoning_effort aus den Chat-Vorgaben: {data.get('reasoning_effort')!r}"]
        if data.get("temperature") != 0.9:
            return [f"temperature aus den Chat-Vorgaben: {data.get('temperature')!r}"]
        empty = strata_io.lies_chat_vorgaben(str(path.parent / "unbekannt.json"))
        if empty != {}:
            return [f"ohne Datei ein leeres Wörterbuch erwartet, bekommen {empty!r}"]
    return []


# --------------------------------------------------------------------------- 2. die Messanfrage nimmt sie


def request_with_the_defaults() -> list[str]:
    import measure

    koerper = measure.anfrage_koerper("Ein Prompt.", words=64,
                                      defaults={"temperature": 0.9, "reasoning_effort": "low"})
    if koerper.get("temperature") != 0.9:
        return [f"die Messanfrage schickt temperature {koerper.get('temperature')!r} statt 0,9"]
    if koerper.get("reasoning_effort") != "low":
        return [f"die Messanfrage schickt keinen Reasoning-Grund: {koerper.get('reasoning_effort')!r}"]
    if koerper.get("stream") is not True or koerper.get("max_tokens") != 64:
        return [f"Grundfelder der Anfrage fehlen: {sorted(koerper)}"]
    mixed = measure.anfrage_koerper("Ein Prompt.", words=64,
                                       defaults={"temperature": 0.9}, extra={"temperature": 0.3})
    if mixed.get("temperature") != 0.3:
        return [f"der Prüfwert setzt sich nicht durch: {mixed.get('temperature')!r}"]
    return []


# --------------------------------------------------------------------------- 3. die Anzeige liest mit


def aktuelle_einstellung_aus_den_chat_vorgaben() -> list[str]:
    import catalog
    import tuner

    with tempfile.TemporaryDirectory() as folder:
        path = _copy(Path(folder))
        (path.parent / "probe.shared-settings.json").write_text(
            json.dumps({"reasoning_effort": "medium"}), encoding="utf-8")
        opt = catalog.BY_NAME[("reasoning_effort", "live")]
        # In der Abschrift steht der Schlüssel bewusst nicht: dann ist die Chatdatei die Quelle.
        content = json.loads(path.read_text(encoding="utf-8"))
        content.pop("reasoning_effort", None)
        path.write_text(json.dumps(content), encoding="utf-8")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["_pfad"] = str(path)
        value = tuner._current_value(opt, data, {"args": [], "env": {}})
        if value != "medium":
            return [f"reasoning_effort als aktuelle Einstellung: {value!r}, erwartet 'medium'"]
    return []


# --------------------------------------------------------------------------- 4. die Qualitätsprüfung bleibt gierig


def quality_keeps_greedy() -> list[str]:
    import measure

    mische = getattr(measure, "greedy_defaults", None)
    if mische is None:
        return ["messung hat kein greedy_defaults"]
    mixed = mische({"temperature": 0.9, "reasoning_effort": "low"})
    if mixed.get("temperature") != 0:
        return [f"die Qualitätsanfrage schickt temperature {mixed.get('temperature')!r}, erwartet 0"]
    if mixed.get("reasoning_effort") != "low":
        return [f"der Reasoning-Grund fehlt in der Qualitätsanfrage: {mixed}"]
    return []


def vorgaben_aus_config_und_Chatdatei() -> list[str]:
    """Die Messanfrage nennt, was eingestellt ist: die Config-Datei (sampling-Block,
    reasoning_budget_tokens, reasoning_effort) und die Chat-Vorgaben daneben; die Datei gewinnt,
    weil POST /settings sie schreibt und die Anfrage gegen beides gewinnt (serve/server.py:5187)."""
    import strata_io
    import sweep

    with tempfile.TemporaryDirectory() as folder:
        path = _copy(Path(folder))
        (path.parent / "probe.shared-settings.json").write_text(
            json.dumps({"reasoning_effort": "low", "temperature": 0.9}), encoding="utf-8")
        data = strata_io.lies_config(str(path))
        data["reasoning_budget_tokens"] = 512
        # Auch in der Datei muss der Schlüssel stehen: der Messlauf liest seine Config neu.
        content = json.loads(path.read_text(encoding="utf-8"))
        content["reasoning_budget_tokens"] = 512
        path.write_text(json.dumps(content), encoding="utf-8")
        mixed = strata_io.request_defaults(data)
        findings: list[str] = []
        if mixed.get("reasoning_budget_tokens") != 512:
            findings.append(f"reasoning_budget_tokens fehlt in den Messvorgaben: {mixed.get('reasoning_budget_tokens')!r}")
        if mixed.get("reasoning_effort") != "low":
            findings.append(f"reasoning_effort: {mixed.get('reasoning_effort')!r}, erwartet 'low'")
        if mixed.get("temperature") != 0.9:
            findings.append(f"temperature: {mixed.get('temperature')!r}, erwartet 0,9 aus der Chat-Datei")
        if "max_tokens" in mixed:
            findings.append("max_tokens gehört nicht in die Messvorgaben")
        run = sweep.Run(config_pfad=str(path), group=[], vary=[])
        if run._chat_vorgaben().get("reasoning_budget_tokens") != 512:
            findings.append("der Messlauf nimmt die Messvorgaben nicht")
        return findings


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("Chat-Vorgaben lesen", chat_vorgaben_gelesen),
                       ("Messvorgaben aus Config und Chatdatei", vorgaben_aus_config_und_Chatdatei),
                       ("Messanfrage mit den Vorgaben", request_with_the_defaults),
                       ("Aktuelle Einstellung aus den Chat-Vorgaben", aktuelle_einstellung_aus_den_chat_vorgaben),
                       ("Qualitätsprüfung bleibt gierig", quality_keeps_greedy)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError, KeyError, TypeError) as exc:
            print(f"  {nam}: {exc}")
            findings += 1
            continue
        if fehl:
            for reason in fehl:
                print(f"  {nam}: {reason}")
            findings += 1
        else:
            print(f"  {nam}: in Ordnung")
    print(f"Funde: {findings}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
