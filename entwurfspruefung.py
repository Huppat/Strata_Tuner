#!/usr/bin/env python3
"""Prüft das Lesen, Schreiben und Anbieten der Spekulation — ohne zu messen.

Vier Tests. Jeder prüft eine Sache, die am 20.12.2026 falsch war:

  1. `--draft` zeigt die Einstellung, die der Config-Schlüssel `drafting` sagt. Control baut die
     Engine-Flags aus dem Schlüssel, in der Datei steht kein Flag — vorher stand dort „nichts“.
  2. Die DFlash2-eigenen Flags (`--draft-model`, `--draft-conf`, `--draft-fallback`) bleiben
     benutzbar, wenn `drafting` auf dflash2 steht; bei `off` gehen sie aus.
  3. Eine Änderung an `--draft` schreibt den Schlüssel `drafting` und räumt ein altes Flag weg.
  4. Die Auto-Liste bietet die Spekulation mit genau drei Modi an: aus, MTP, DFlash2.

Ein Modellstart geschieht dabei nicht. Geschrieben wird nur in eine Abschrift: Alle Änderungen
laufen an einem ausgeliehenen Wörterbuch, die echte Datei bleibt unberührt.

Aufruf:  python3 entwurfspruefung.py [mit_ordner]    (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import sys
from pathlib import Path

WURZEL = Path(__file__).parent


def _Import_vorlegen(with_folder: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


def config() -> dict:
    """Eine gelesene Config, aber nicht die echte: hier wird nichts geschrieben."""
    import strata_io
    return strata_io.lies_config(str((Path.home() /
        ".local/state/strata/launch/iq3_s-324k-dflash2.json")))


def aktuell_mit_drafting() -> bool:
    """1. Der Wert von --draft kommt aus dem Config-Schlüssel drafting."""
    import katalog
    import tuner
    opt = katalog.BY_NAME[("--draft", "engine")]
    data = {"drafting": "dflash2", "user_args": [], "args": []}
    info = {"args": {}, "env": {}}
    value = tuner._current_value(opt, data, info)
    if value != "dflash2":
        raise AssertionError(f"--draft zeigt {value!r}, erwartet 'dflash2' aus dem Schlüssel drafting")


def dflash2_flags_dueren() -> list[str]:
    """2. Die DFlash2-Flags sind bei drafting=dflash2 offen, bei drafting=off zu."""
    import katalog
    from usage import Environment, check
    fehlen_soll = {"--draft-model": "dafür muss drafting auf off stehen",
                   "--draft-conf": "", "--draft-fallback": ""}
    findings: list[str] = []
    for name in fehlen_soll:
        opt = katalog.BY_NAME[(name, "engine")]
        for modus, enabled in (("dflash2", True), ("off", False)):
            environment = Environment(family="qwen", backend="cuda", cards=2,
                                konfig={"drafting": modus, "mtp": True, "user_args": [], "args": []})
            verdict = check(opt, environment)
            if verdict.applicable != enabled:
                findings.append(f"{name} bei drafting={modus}: anwendbar={verdict.applicable}, "
                             f"erwartet {enabled} (Grund: {verdict.reason})")
    return findings


def schreib_weg() -> bool:
    """3. --draft schreiben geht in den Schlüssel, ein altes Flag bleibt nicht stehen."""
    import strata_io
    data = {"drafting": "dflash2", "user_args": ["--draft", "mtp", "--kv-grow"]}
    written = strata_io.set_draft(data, "off")
    if not written:
        raise AssertionError("setze_entwurf schreibt nicht, obwohl drafting in der Config steht")
    if data.get("drafting") != "off":
        raise AssertionError(f"drafting = {data.get('drafting')!r}, erwartet 'off'")
    if "--draft" in (data.get("user_args") or []):
        raise AssertionError("das alte Flag --draft steht noch in user_args")
    without = {"user_args": ["--kv-grow"]}
    if strata_io.set_draft(without, "off"):
        raise AssertionError("setze_entwurf schreibt in eine Config ohne Schlüssel drafting")


def auto_bietet_Modi() -> bool:
    """4. Die Auto-Liste nennt die Spekulation mit aus, MTP und DFlash2."""
    import auto_tune
    tips = auto_tune.zusatz_option(config())
    spekulation = next((v for v in tips if v.options_id == "spekulation"), None)
    if spekulation is None:
        raise AssertionError("die Auto-Liste bietet keine Spekulation an")
    values = [a.value for variant in spekulation.candidates() for a in variant]
    if values != ["off", "mtp", "dflash2"]:
        raise AssertionError(f"Modi sind {values}, erwartet ['off', 'mtp', 'dflash2']")
    classes = {a.class_name for variant in spekulation.candidates() for a in variant}
    if classes != {"server"}:
        raise AssertionError(f"Klassen sind {classes}, erwartet 'server' (der Schlüssel sitzt oben)")


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("--draft liest drafting", aktuell_mit_drafting),
                       ("DFlash2-Flags nach drafting", dflash2_flags_dueren),
                       ("Schreiben in drafting", schreib_weg),
                       ("Auto-Liste mit Spekulation", auto_bietet_Modi)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError) as exc:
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
