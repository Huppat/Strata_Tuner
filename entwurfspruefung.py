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


def _Import_vorlegen(mit_ordner: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    wenn = Path(mit_ordner).resolve() if mit_ordner else WURZEL
    sys.path.insert(0, str(wenn))


def konfiguration() -> dict:
    """Eine gelesene Config, aber nicht die echte: hier wird nichts geschrieben."""
    import strata_io
    return strata_io.lies_config(str((Path.home() /
        ".local/state/strata/launch/iq3_s-324k-dflash2.json")))


def aktuell_mit_drafting() -> bool:
    """1. Der Wert von --draft kommt aus dem Config-Schlüssel drafting."""
    import katalog
    import tuner
    opt = katalog.BY_NAME[("--draft", "engine")]
    daten = {"drafting": "dflash2", "user_args": [], "args": []}
    info = {"args": {}, "env": {}}
    wert = tuner._aktueller_wert(opt, daten, info)
    if wert != "dflash2":
        raise AssertionError(f"--draft zeigt {wert!r}, erwartet 'dflash2' aus dem Schlüssel drafting")


def dflash2_flags_dueren() -> list[str]:
    """2. Die DFlash2-Flags sind bei drafting=dflash2 offen, bei drafting=off zu."""
    import katalog
    from anwendung import Umgebung, pruefe
    fehlen_soll = {"--draft-model": "dafür muss drafting auf off stehen",
                   "--draft-conf": "", "--draft-fallback": ""}
    funde: list[str] = []
    for name in fehlen_soll:
        opt = katalog.BY_NAME[(name, "engine")]
        for modus, offen in (("dflash2", True), ("off", False)):
            umgebung = Umgebung(familie="qwen", backend="cuda", karten=2,
                                konfig={"drafting": modus, "mtp": True, "user_args": [], "args": []})
            urteil = pruefe(opt, umgebung)
            if urteil.anwendbar != offen:
                funde.append(f"{name} bei drafting={modus}: anwendbar={urteil.anwendbar}, "
                             f"erwartet {offen} (Grund: {urteil.grund})")
    return funde


def schreib_weg() -> bool:
    """3. --draft schreiben geht in den Schlüssel, ein altes Flag bleibt nicht stehen."""
    import strata_io
    daten = {"drafting": "dflash2", "user_args": ["--draft", "mtp", "--kv-grow"]}
    geschrieben = strata_io.setze_entwurf(daten, "off")
    if not geschrieben:
        raise AssertionError("setze_entwurf schreibt nicht, obwohl drafting in der Config steht")
    if daten.get("drafting") != "off":
        raise AssertionError(f"drafting = {daten.get('drafting')!r}, erwartet 'off'")
    if "--draft" in (daten.get("user_args") or []):
        raise AssertionError("das alte Flag --draft steht noch in user_args")
    ohne = {"user_args": ["--kv-grow"]}
    if strata_io.setze_entwurf(ohne, "off"):
        raise AssertionError("setze_entwurf schreibt in eine Config ohne Schlüssel drafting")


def auto_bietet_Modi() -> bool:
    """4. Die Auto-Liste nennt die Spekulation mit aus, MTP und DFlash2."""
    import auto_tune
    vorschlaege = auto_tune.zusatz_option(konfiguration())
    spekulation = next((v for v in vorschlaege if v.options_id == "spekulation"), None)
    if spekulation is None:
        raise AssertionError("die Auto-Liste bietet keine Spekulation an")
    werte = [a.wert for variante in spekulation.kandidaten() for a in variante]
    if werte != ["off", "mtp", "dflash2"]:
        raise AssertionError(f"Modi sind {werte}, erwartet ['off', 'mtp', 'dflash2']")
    klassen = {a.klasse for variante in spekulation.kandidaten() for a in variante}
    if klassen != {"server"}:
        raise AssertionError(f"Klassen sind {klassen}, erwartet 'server' (der Schlüssel sitzt oben)")


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    funde = 0
    for nam, probe in (("--draft liest drafting", aktuell_mit_drafting),
                       ("DFlash2-Flags nach drafting", dflash2_flags_dueren),
                       ("Schreiben in drafting", schreib_weg),
                       ("Auto-Liste mit Spekulation", auto_bietet_Modi)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError) as exc:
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
