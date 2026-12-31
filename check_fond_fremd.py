#!/usr/bin/env python3
"""Prueft die Katalog-Regel des Fond-Scanners: nur was der Katalog fuehrt, ist ein Strata-Bau.

Der Benutzer-Fehler vom 30.12.2026: ComfyUI-Modelle (Qwen-Image, flux) liegen zufaellig im
selben Modellordner wie die Strata-Modelle. Der Fond-Scanner ordnet Dateien allein nach Groesse
und Wortteilen zu, deshalb fiel `qwen_image_2.1_Q4_K_M.gguf` als `ornith Q4_K_M` durch und die
Modellseite bot dafuer ein Setup an. Der Katalog ist die Autorität: kennt er den Bau nicht oder
haelt der Ordner nicht die dort erwartete Hauptdatei, ist der Fund artfremd und bleibt unbekannt.

Geprueft wird in Tempordnern: ein artfremder Ordner (eine Q4_K_M-Datei, die nicht die
Katalog-Hauptdatei ist) wird auf keine Familie zurueckgefuehrt; ein echter Katalog-Ordner mit der
Hauptdatei bleibt erkannt. Kein Start, kein Download, Schreiben nur im Tempordner.

Aufruf: python3 check_fond_fremd.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def menue() -> dict:
    """Die Form des Menues, wie `models_menu` es liefert: Familie mit Titel und Baugroessen."""
    return {"ornith": {"title": "Ornith 1.5 35B A3B",
                       "bauten": [{"size": "Q4_K_M"}, {"size": "Q6_K"}]}}


def main() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        ordner = Path(temporary) / "modelle"

        # 1. Der artfremde Fond: eine Q4_K_M-Datei aus einem ComfyUI-Bildmodell. Der Scanner
        #    wuerde sie allein an der Groesse als `ornith Q4_K_M` erkennen; der Ordner haelt aber
        #    nicht die Katalog-Hauptdatei, also darf am Ende keine Familie stehen.
        fremd = ordner / "Qwen-Image-2.1"
        fremd.mkdir(parents=True)
        (fremd / "qwen_image_2.1_Q4_K_M.gguf").write_bytes(b"x" * 5_000_000)

        # 2. Der echte Katalog-Fond: die Hauptdatei, die der Katalog fuer ornith Q4_K_M erwartet.
        echt = ordner / "ornith-1.5-35b-a3b-Q4_K_M"
        echt.mkdir(parents=True)
        (echt / "Ornith-1.5-35B-Q4_K_M.gguf").write_bytes(b"y" * 6_000_000)

        funde = strata_io.model_funde([str(ordner)], menue()).get("funde") or []
        nach_stamm = {str(f.get("stamm")): f for f in funde}

        # Der artfremde Fund bleibt ohne Familie (unbekannt) und wird nie zum Setup angeboten.
        fremd_fund = nach_stamm.get("qwen_image_2.1_Q4_K_M")
        if fremd_fund is None:
            fund("der artfremde Fond wird nicht einmal gefunden: "
                 f"{[f.get('stamm') for f in funde]}")
        elif fremd_fund.get("familie") or fremd_fund.get("modell"):
            fund(f"der artfremde Fond wird als Strata-Bau erkannt: "
                 f"{fremd_fund.get('familie')!r}/{fremd_fund.get('modell')!r}")

        # Der echte Katalog-Fond bleibt erkannt.
        echt_fund = nach_stamm.get("Ornith-1.5-35B-Q4_K_M")
        if echt_fund is None:
            fund("der echte Katalog-Fond wird nicht gefunden: "
                 f"{[f.get('stamm') for f in funde]}")
        elif echt_fund.get("familie") != "ornith" or echt_fund.get("modell") != "Q4_K_M":
            fund(f"der echte Katalog-Fond wird falsch zugeordnet: "
                 f"{(echt_fund or {}).get('familie')!r}/{(echt_fund or {}).get('modell')!r}")

        print(f"Fehler: {FEHLER}")
        return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
