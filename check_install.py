#!/usr/bin/env python3
"""Prüft den Desktop-Starter und das Hinüberwandern der Laufzeitdaten bei einer Installation.

Der Fehler vom 23.12.2026: der Desktop-Starter setzte den Pfad in Anführungszeichen
(„Exec=\"/pfad/start.sh\"“) — keine Desktop-Umgebung startet so etwas. Das Icon tat danach
nichts mehr. Dazu ersetzte die Installation den Programmordner samt Sicherung, ließ die
Laufzeitdaten (Messläufe, Inventur, Sitzungen) aber in der Sicherung zurück: die Ergebnisseite
stand danach ohne jeden Messlauf da.

Der Prüfer arbeitet in Tempordnern; echte Installationen werden nicht angefasst.
"""
from __future__ import annotations

import configparser
import install
import sys
import tempfile
from pathlib import Path


def desktop_inhalt(start: Path) -> str:
    return f"""[Desktop Entry]
Type=Application
Name=Strata Tuner
Exec={install.desktop_path(start)}
Icon=x
"""


def main() -> int:
    funde: list[str] = []
    with tempfile.TemporaryDirectory() as temporary:
        ordner = Path(temporary)

        # 1. Der Wert für Exec: ein blander Pfad, Leerzeichen mit Rückstrich, keine Anführungszeichen.
        normal = Path("/home/nutzer/Programme/strata-tuner/start.sh")
        if install.desktop_path(normal) != str(normal):
            funde.append(f"Exec-Wert für einen normalen Pfad: {install.desktop_path(normal)!r}")
        mit_leer = Path("/home/nutzer/Meine Programme/strata-tuner/start.sh")
        if '"' in install.desktop_path(mit_leer):
            funde.append("der Exec-Wert trägt Anführungszeichen — so startet nichts")
        if "Meine\\ Programme" not in install.desktop_path(mit_leer):
            funde.append(f"Leerzeichen im Exec-Wert nicht geschützt: {install.desktop_path(mit_leer)}")

        # 2. DerDesktop-Entry ist lesbar und Exec nennt das Startskript ohne Anführungszeichen.
        text = desktop_inhalt(normal)
        section = configparser.RawConfigParser()
        section.read_string(text)
        exec_wert = section["Desktop Entry"]["Exec"]
        if exec_wert.strip('"') != str(normal):
            funde.append(f"Desktop-Entry Exec: {exec_wert!r}")

        # 3. Laufzeitdaten wandern aus der gesicherten Installation in die neue hinüber.
        alt = ordner / "alt"
        neu = ordner / "neu"
        for name in install.RUNTIME_FOLDERS:
            (alt / name).mkdir(parents=True)
            (alt / name / "beispiel.json").write_text("{}", encoding="utf-8")
        (alt / "__pycache__").mkdir()
        wandert = install.carry_runtime(alt, neu)
        if sorted(wandert) != sorted(install.RUNTIME_FOLDERS):
            funde.append(f"es wandern nur {wandert} — erwartet {list(install.RUNTIME_FOLDERS)}")
        for name in install.RUNTIME_FOLDERS:
            if not (neu / name / "beispiel.json").is_file():
                funde.append(f"{name} fehlt in der neuen Installation")
        # Ein eigener Ordner in der neuen Installation bleibt unverändert.
        (neu / "laeufe").mkdir(parents=True, exist_ok=True)
        (neu / "laeufe" / "neu.json").write_text("{}", encoding="utf-8")
        (alt / "laeufe").mkdir(parents=True, exist_ok=True)
        (alt / "laeufe" / "alt.json").write_text("{}", encoding="utf-8")
        install.carry_runtime(alt, neu)
        if not (neu / "laeufe" / "neu.json").is_file():
            funde.append("ein eigener Ordner der neuen Installation wurde überschrieben")

    if funde:
        for grund in funde:
            print(f"  Fund: {grund}")
        return 1
    print("  Desktop-Starter ohne Anführungszeichen, Laufzeitdaten wandern bei der Installation mit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
