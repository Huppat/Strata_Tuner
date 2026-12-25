#!/usr/bin/env python3
"""Prüft Beschriftungen im Automatis-Tuning gegen rohe Sprachschlüssel."""
from __future__ import annotations

from unittest.mock import patch

import auto_tune
import catalog
import language

SAMPLE = next(opt for opt in catalog.ALL_ITEMS_OPTS if opt.name == "--vram-elastic")


def catalog_labels_are_translated() -> list[str]:
    """Ein Katalogeintrag zeigt den Satz, nicht dessen Sprachschlüssel."""
    findings: list[str] = []
    label = auto_tune._catalog_label(SAMPLE)
    expected = language.t(SAMPLE.deutsch)
    if expected == SAMPLE.deutsch:
        findings.append(f"der Sprachschlüssel {SAMPLE.deutsch!r} fehlt in der Sprachdatei")
    if label.startswith("option."):
        findings.append(f"der rohe Sprachschlüssel steht weiterhin in der Beschriftung: {label}")
    if expected not in label:
        findings.append(f"die Beschriftung nennt nicht den übersetzten Text: {label!r}")
    for opt in catalog.ALL_ITEMS_OPTS:
        if not opt.deutsch:
            continue
        if language.t(opt.deutsch) == opt.deutsch and opt.deutsch.startswith(("option.", "group.")):
            findings.append(f"fehlender Sprachschlüssel bei {opt.name}: {opt.deutsch}")
    return findings


def extracted_labels_are_translated() -> list[str]:
    """Auch eine übernommene Strata-Tabelle darf keinen Sprachschlüssel anzeigen."""
    entry = {
        "id": "test",
        "familien": ["qwen"],
        "antwort": "exact",
        "flags": {"--test": "on"},
        "etikett": SAMPLE.deutsch,
    }
    with patch.object(auto_tune.options_extract, "load", return_value={"optionen": [entry]}), \
            patch.object(auto_tune, "family_of_config", return_value="qwen"), \
            patch.object(auto_tune, "backend_of_config", return_value=""), \
            patch.object(auto_tune, "unsupported_pack_changes", return_value=[]), \
            patch.object(auto_tune, "conditions_check", return_value=([], [])):
        chosen, _ = auto_tune.tips({})
    findings: list[str] = []
    if not chosen:
        findings.append("die aufgezeichnete Option wurde nicht angeboten")
        return findings
    label = chosen[0].etikett
    if label.startswith("option."):
        findings.append(f"der rohe Sprachschlüssel steht weiterhin in der Beschriftung: {label}")
    if language.t(SAMPLE.deutsch) not in label:
        findings.append(f"die aufgezeichnete Option zeigt nicht den übersetzten Text: {label!r}")
    return findings


def main() -> int:
    findings = 0
    for name, probe in (
        ("Katalog Beschriftung übersetzt", catalog_labels_are_translated),
        ("Strata-Tabelle Beschriftung übersetzt", extracted_labels_are_translated),
    ):
        try:
            reasons = probe()
        except Exception as exc:  # noqa: BLE001 - ein Prüfstück darf nicht still scheitern
            reasons = [f"{type(exc).__name__}: {exc}"]
        if reasons:
            findings += len(reasons)
            print(f"  {name}: FEHLER")
            for reason in reasons:
                print(f"    {reason}")
        else:
            print(f"  {name}: in Ordnung")
    print(f"Funde: {findings}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
