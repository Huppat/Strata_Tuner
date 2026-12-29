#!/usr/bin/env python3
"""Prüft den Desktop-Starter und das direkte Überschreiben bei einer Installation.

Der Fehler vom 23.12.2026: der Desktop-Starter setzte den Pfad in Anführungszeichen
(„Exec=\"/pfad/start.sh““) — keine Desktop-Umgebung startet so etwas. Das Icon tat danach
nichts mehr.

Der Fehler vom 25.12.2026 (Benutzerweg): ein Backup-Ordner beim Ersetzen machte den laufenden
Helfer pfadlos — das Start-Icon fand ihn nicht mehr als seinen eigenen und konnte ihn nicht
beenden; der alte Server blieb stehen und die neue Fassung kam nie an. Die Installation
überschreibt den Ordner deshalb direkt ohne Sicherung: die Laufzeitdaten bleiben am Platz, der
Arbeitsordner des laufenden Helfers bleibt identisch, und das Icon startet ihn danach neu.

Der Prüfer arbeitet in Tempordordnern; echte Installationen werden nicht angefasst.

Seit 25.12.2026 (Benutzer): Die Installation fragt nirgends mehr nach — höchstens eine Meldung
danach („Installation complete. The icon is on the desktop.“). Der Prüfer schaut im Quelltext nach,
dass keine Frage mehr drinsteht.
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
Exec=konsole --title Strata-Tuner --hold -e sh {install.desktop_path(start)}
Icon=x
"""


def main() -> int:
    funde: list[str] = []

    # 0. Die Installation stellt keine Fragen mehr: kein input, kein Frage-Dialog, und die
    #    Meldung am Ende heißt auf Englisch „Installation complete. The icon is on the desktop.“
    quelltext = Path(install.__file__).read_text(encoding="utf-8")
    for verbot in ("input(", "warningyesno", "--question", "confirm("):
        if verbot in quelltext:
            funde.append(f"die Installation fragt noch: {verbot}")
    if "Installation complete. The icon is on the desktop." not in quelltext:
        funde.append("die Meldung nach der Installation fehlt")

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

        # 2. Der Desktop-Entry ist lesbar und Exec startet das Startskript im Terminal-
        #    fenster (konsole --hold) mit sh und ohne Anführungszeichen: ohne eigenes
        #    Terminalfenster steckt KDE den Helfer in eine Dienste-Hülle, die beim
        #    Helfer-Neustart die Modell-Engine mit killt (29.12.2026); das verloreene
        #    Ausführungsrecht ist mit `sh` vor dem Pfad ebenfalls egal (26.12.2026).
        text = desktop_inhalt(normal)
        section = configparser.RawConfigParser()
        section.read_string(text)
        exec_wert = section["Desktop Entry"]["Exec"]
        if exec_wert != "konsole --title Strata-Tuner --hold -e sh " + str(normal):
            funde.append(f"Desktop-Entry Exec: {exec_wert!r}")
        if "Exec=konsole --title Strata-Tuner --hold -e sh {desktop_path(start)}" not in Path(install.__file__).read_text(encoding="utf-8"):
            funde.append("der Desktop-Starter ruft start.sh nicht im Terminalfenster auf")

        # 3. Das Update: ein echter Durchlauf in Tempordordnern. Der Zielordner ist da wie im
        #    Leben — alte Dateien, Laufzeitdaten, Protokoll und Startskript; danach muss gelten:
        #    kein Sicherungsordner nebenan, die Messläufe bleiben, die neue Fassung ist da.
        ziel_elter = ordner / "zu"
        ziel = ziel_elter / install.APP_FOLDER
        (ziel / "ui").mkdir(parents=True)
        (ziel / "ui" / "eigene.js").write_text("ALT", encoding="utf-8")
        (ziel / "tuner.py").write_text("# alt\n", encoding="utf-8")
        (ziel / "start.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (ziel / "start.sh").chmod(0o755)
        (ziel / "strata-tuner.log").write_text("alt", encoding="utf-8")
        for ordnername in ("data", "daten", "laeufe", "sessions"):
            (ziel / ordnername).mkdir()
            (ziel / ordnername / "beispiel.json").write_text('{"alt": true}', encoding="utf-8")
        vorher = {p: p.read_bytes() for p in ziel.rglob("*") if p.is_file()}

        alter_argv = list(sys.argv)
        try:
            sys.argv = ["install.py", "--directory", str(ziel_elter), "--yes", "--no-desktop"]
            rc = install.main()
        finally:
            sys.argv = alter_argv
        if rc != 0:
            funde.append(f"Die Überschreib-Installation meldete Fehler (Status {rc})")

        # 3a. Kein Sicherungsordner neben dem Ziel: der Ordner heißt jetzt wieder genauso wie
        #     vorher, damit das Start-Icon den laufenden Helfer weiterhin als seinen erkennt.
        neben = sorted(p.name for p in ziel_elter.iterdir())
        if neben != [install.APP_FOLDER]:
            funde.append(f"neben der Installation steht: {neben} — erwartet nur den Programmordner")

        # 3b. Die neue Fassung ist da: tuner.py aus dem Quellpaket, nicht mehr das alte „# alt“.
        quell_tuner = Path(install.__file__).resolve().parent / "tuner.py"
        if quell_tuner.is_file():
            if (ziel / "tuner.py").read_bytes() != quell_tuner.read_bytes():
                funde.append("tuner.py wurde nicht gegen die neue Fassung getauscht")
        else:
            funde.append("der Quellordner des Prüfers findet tuner.py nicht")

        # 3c. Alle Laufzeitdaten und das Protokoll blieben unverändert am Platz.
        for ordnername in ("data", "daten", "laeufe", "sessions"):
            datei = ziel / ordnername / "beispiel.json"
            if vorher.get(datei) != (datei.read_bytes() if datei.is_file() else None):
                funde.append(f"die Laufzeitdaten in {ordnername}/ sind verändert worden")
        if (ziel / "strata-tuner.log").read_text(encoding="utf-8") != "alt":
            funde.append("das Helfer-Protokoll ist verschwunden")

        # 3d. Das Startskript bleibt ausführbar; die eigene Datei daneben bleibt beim Überschreiben
        #     stehen, weil nichts gelöscht wird.
        if not (ziel / "start.sh").stat().st_mode & 0o111:
            funde.append("start.sh ist nach dem Überschreiben nicht mehr ausführbar")
        if not (ziel / "ui" / "eigene.js").is_file():
            funde.append("ui/eigene.js wurde gelöscht, obwohl Überschreiben nichts löscht")

    if funde:
        for grund in funde:
            print(f"  Fund: {grund}")
        return 1
    print("  Desktop-Starter ohne Anführungszeichen; die Installation überschreibt ohne Backup,"
          " die Laufzeitdaten bleiben am Platz")
    return 0


if __name__ == "__main__":
    sys.exit(main())
