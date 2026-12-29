#!/usr/bin/env python3
"""Prüft den Selbstupdate-Kopf des Helfers: Prüfen, Vergleichen, Einbauen, Neustart.

Der Wunsch vom 26.12.2026 (Benutzer): den Tuner direkt über die Seite aktualisieren statt
über GitHub und Terminal. Der „Update"-Knopf in der Kopfzeile vergleicht den gemerkten
GitHub-Zweigpunkt mit dem von `main` und baut bei Unterschied das neue Paket in den
eigenen Ordner; danach startet der Starter den Helfer neu, und die Seite erkennt den
neuen Helfer an seiner Marke.

Der Prüfer legt GitHub-Auskunft, Paket und Starter als Kunststücke daneben — es läuft kein
echter GitHub-Zugriff und kein echter Neustart.

Aufruf: python3 check_selfupdate.py
"""
from __future__ import annotations

import io
import json
import subprocess
import tempfile
from pathlib import Path

#: The real Popen before the pieces below replace it (section 5 fakes it on the module).
echt_popen = subprocess.Popen

import tuner

FEHLER = 0

echt_start = tuner.tuner_update_start
echt_run = tuner.tuner_update_run
echt_lokal = tuner.tuner_commit_lokal


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


class FakeResponse(io.BytesIO):
    """Ein Kunststück für den Netzwerkflug: lässt sich als Kontext öffnen und lesen."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def main() -> int:
    wurzel = Path(tempfile.mkdtemp(prefix="selbstupdate-pruefer-"))
    tuner.WURZEL = wurzel
    tuner.SELBSTUPDATE_DATEN = wurzel / "daten" / "selbstupdate.json"

    # 1. Gleicher Stand: die Antwort heißt „gleich“, es läuft nichts an.
    tuner.tuner_commit_lokal = lambda: "fest0"
    tuner.tuner_commit_fern = lambda: "fest0"
    antwort = echt_start()
    if not antwort.get("gleich") or "fehler" in antwort:
        fund("gleicher Stand heißt nicht gleich: %r" % antwort)
    if tuner.TUNER_UPDATE["laufend"]:
        fund("bei gleichem Stand läuft etwas")

    # 2. GitHub antwortet nicht: Fehlermeldung, kein Lauf.
    tuner.tuner_commit_fern = lambda: ""
    if "fehler" not in echt_start():
        fund("ohne GitHub-Antwort bleibt die Fehlermeldung aus")
    if tuner.TUNER_UPDATE["laufend"]:
        fund("ohne GitHub-Antwort läuft etwas")

    # 3. Neuer Stand: der Lauf wird angestoßen und bekommt den neuen Zweigpunkt.
    angefragt = {}
    tuner.tuner_update_run = lambda fern: angefragt.update({"fern": fern})
    tuner.tuner_commit_lokal = lambda: "fest0"
    tuner.tuner_commit_fern = lambda: "neu1"
    antwort = echt_start()
    if not antwort.get("ok") or antwort.get("gleich"):
        fund("neuer Stand startet nicht: %r" % antwort)
    if angefragt.get("fern") != "neu1":
        fund("der Lauf bekam den neuen Zweigpunkt nicht: %r" % angefragt)

    # 4. Ohne Standdatei und ohne Git-Ordner ist der Stand unbekannt; der Update holt dann
    #    sicherheitshalber das ganze Paket (auch hier nur als Kunststück, ohne echten Lauf).
    tuner.tuner_commit_lokal = echt_lokal
    if tuner.tuner_commit_lokal() != "":
        fund("der unbekannte Stand meldet sich nicht als leer")
    if echt_start().get("gleich"):
        fund("bei unbekanntem Stand heißt es gleich, obwohl das Paket fehlt")

    # 5. Der Lauf selbst: Paket holen, einbauen, Zweigpunkt merken, Starter mit --no-open.
    poppen = []
    tuner.subprocess.Popen = lambda befehl, **kw: poppen.append(befehl)
    tuner.urllib.request.urlopen = lambda anfrage, timeout=0: FakeResponse(b"paket")

    def auspacken(paket, ziel):
        quell = ziel / "tuner-paket"
        quell.mkdir()
        (quell / "tuner.py").write_text("neu", encoding="utf-8")
        (quell / "start.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        # Die Paket-Inventur (29.12.2026: --mtp-Falschkarte auf dem zweiten Rechner):
        # ohne data/inventur.json im Paket und ohne data/ in den Ausnahmen kennt ein
        # Rechner ohne Quelltext-Checkout bald keine Quelltext-Flags mehr.
        (quell / "data").mkdir()
        (quell / "data" / "inventur.json").write_text('{"qwen": {"--mtp": {}}}', encoding="utf-8")
        return quell

    tuner.install.extract_archive = auspacken
    tuner.TUNER_UPDATE.update({"laufend": False, "status": None, "meldung": ""})
    tuner.tuner_update_run = echt_run
    tuner.tuner_update_run("neu1")
    if tuner.TUNER_UPDATE["status"] != 0:
        fund("der Lauf meldet keinen Erfolg: %r" % tuner.TUNER_UPDATE["meldung"])
    if (wurzel / "tuner.py").read_text(encoding="utf-8") != "neu":
        fund("das Paket wurde nicht in den eigenen Ordner gebaut")
    if not (wurzel / "data" / "inventur.json").is_file():
        fund("die Paket-Inventur wurde nicht mitgebaut (data/ in install.EXCLUDED_FOLDERS?)")
    if not (wurzel / "start.sh").stat().st_mode & 0o111:
        fund("das Starter-Skript behielt kein Ausführungsrecht")
    stand = json.loads((wurzel / "daten" / "selbstupdate.json").read_text(encoding="utf-8"))
    if stand.get("commit") != "neu1":
        fund("der neue Zweigpunkt blieb nicht stehen: %r" % stand)
    if not poppen or "--no-open" not in poppen[0] or "--port" not in poppen[0]:
        fund("der Starter lief nicht wie gewünscht: %r" % poppen)
    if tuner.TUNER_UPDATE["neuer_stand"] is not False:
        fund("nach demUpdate heißt die Farbauskunft nicht aktuell")

    # 6. Beim zweiten Hinsehen zählt die Standdatei als eigener Stand: jetzt heißt es
    #    „gleich“, weil sie denselben Zweigpunkt nennt wie GitHub.
    tuner.tuner_commit_lokal = echt_lokal
    tuner.tuner_commit_fern = lambda: "neu1"
    if echt_start().get("gleich") is not True:
        fund("die Standdatei gilt nicht als eigener Stand")

    # 7. Die Farbauskunft des Knopfs: gleicher Stand wird grün (False), anderer Stand rot
    #    (True) und ohne GitHub-Antwort bleibt sie neutral (None).
    tuner.tuner_commit_fern = lambda: "neu1"
    tuner.tuner_commit_lokal = lambda: "neu1"
    tuner.tuner_update_pruefen()
    if tuner.TUNER_UPDATE["neuer_stand"] is not False:
        fund("gleicher Stand heißt nicht grün: %r" % tuner.TUNER_UPDATE["neuer_stand"])
    tuner.tuner_commit_lokal = lambda: "alt0"
    tuner.tuner_update_pruefen()
    if tuner.TUNER_UPDATE["neuer_stand"] is not True:
        fund("anderer Stand heißt nicht rot: %r" % tuner.TUNER_UPDATE["neuer_stand"])
    tuner.tuner_commit_fern = lambda: ""
    tuner.tuner_update_pruefen()
    if tuner.TUNER_UPDATE["neuer_stand"] is not None:
        fund("ohne GitHub-Antwort bleibt die Farbe nicht neutral: %r" % tuner.TUNER_UPDATE["neuer_stand"])

    # 8. Die Paket-Inventur muß im Git-Ordner stehen: das GitHub-Paket wird aus dem
    #    Git-Stand gebaut, und ohne data/inventur.json (und ohne die Ausnahmeneintragung
    #    in .gitignore) wäre sie auf jeder frischen Installation dun (29.12.2026).
    probe = echt_popen(["git", "-C", str(Path(__file__).resolve().parent), "ls-files",
                        "--error-unmatch", "--", "data/inventur.json"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if probe.wait() != 0:
        fund("data/inventur.json ist nicht im Git-Ordner — das GitHub-Paket hätte sie nicht")

    # 9. Der Desktop-Starter startet den Helfer im Terminalfenster (29.12.2026): KDE steckt
    #    Icon-Anwendungen in eine Dienste-Hülle, und die macht beim Helfer-Neustart die
    #    Modell-Engine mit kaputt. Der Starter muss deshalb `konsole --hold` nennen.
    icon_ordner = wurzel / "starter"
    icon_ordner.mkdir()
    (icon_ordner / "start.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (icon_ordner / "icon.png").write_text("png", encoding="utf-8")
    echt_ordner = tuner.install.desktop_folder
    tuner.install.desktop_folder = lambda: icon_ordner
    try:
        tuner.install.install_desktop(icon_ordner)
    finally:
        tuner.install.desktop_folder = echt_ordner
    starter = (icon_ordner / tuner.install.DESKTOP_NAME).read_text(encoding="utf-8")
    if "konsole" not in starter or "--hold" not in starter:
        fund(f"der Desktop-Starter startet nicht im Terminalfenster: {starter!r}")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
