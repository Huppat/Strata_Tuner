#!/usr/bin/env python3
"""Liest nur und prueft, dass die Datei-Tabelle die Hersteller-Bauten der Zusatz-Repos fuehrt.

Am 29.12.2026 meldete der Benutzer: „UkisAI ist da gar nicht drin“ — das Qwen4-Modell
`qwen4-35b-a3b-ukisai-gsq-rco-iq3_s` hatte seine Dateien in keiner Soll-Liste, weil das
Menue die Repos von UkisAI, SC117 und AtomicChat nicht nennt und der Builder nur die
Menue-Repos holte. Dieser Pruefer haelt die in katalog_bauen.EXTRA_REPOS nachgezogenen
Repos als Hersteller mit ihren Bauten in der Familien-JSON fest — inklusive Pruefumme.
Ein einzelner GGUF-Hauptdatei-Bau (NemoChonk GSQ-RCO) hat keine Scherbe; auch diese
Hauptdatei muss eine Pruefumme haben.

Aufruf: python3 check_katalog_geber.py   (Ausgabe: Zahlen und die Funde)
"""
from __future__ import annotations

import re
import sys

import katalog_bauen
import tabelle


def main() -> int:
    funde = 0
    for familie, urls in katalog_bauen.EXTRA_REPOS.items():
        daten = tabelle.laden(familie)
        if not daten:
            print(f"  {familie}: keine Tabellen-JSON")
            funde += 1
            continue
        for url in urls:
            owner = katalog_bauen.slug(url.split("/")[3])
            hersteller = next((h for h in daten.get("hersteller") or {}
                               if owner in h), "")
            if not hersteller:
                print(f"  {familie}: Hersteller {owner} fehlt in der Tabelle ({url})")
                funde += 1
                continue
            for bau, info in (daten["hersteller"].get(hersteller) or {}).items():
                dateien = info.get("dateien") or []
                schorben = [s for s in dateien if s.get("art") == "scherb"]
                haupte = [s for s in dateien if s.get("art") == "haupt"]
                if not schorben and not haupte:
                    print(f"  {familie}: {hersteller}/{bau} ohne Scherbe oder Hauptdatei")
                    funde += 1
                for satz in schorben + haupte:
                    if not re.fullmatch(r"[0-9a-f]{64}", str(satz.get("sha256") or "")):
                        print(f"  {familie}: {hersteller}/{bau} {satz.get('name')} ohne Pruefumme")
                        funde += 1
    if funde:
        print(f"Funde: {funde}")
        return 1
    print("ok: Zusatz-Repos stehen als Hersteller mit Haupt-/Scherben-Pruefummen in der Tabelle")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
