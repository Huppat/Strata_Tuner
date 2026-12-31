#!/usr/bin/env python3
"""Installiert den Strata Tuner in einen vom Benutzer gewählten Ordner.

Direkt aus GitHub aufrufen:
    curl -fsSL https://raw.githubusercontent.com/Huppat/Strata_Tuner/main/install.py | python3 -

Ein vorhandener Ordner wird ohne Sicherung überschrieben: Die Laufzeitdaten (data, daten, laeufe,
sessions) bleiben am Platz, weil das Paket sie nicht berührt. Der laufenden Helfer muss nach dem
Überschreiben nur das Start-Icon (oder start.sh) klicken — es beendet den alten Helfer und startet
den neuen; ein Backup-Ordner würde das zerstören, weil dann der Arbeitsordner des laufenden
Helfers wegwandert und das Icon ihn nicht mehr als seinen erkennt (Benutzerweg, 25.12.2026).

Das Skript benutzt nur die Python-Standardbibliothek. Strata und Python 3 werden vorausgesetzt.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path

REPOSITORY = "Huppat/Strata_Tuner"
ARCHIVE_URL = f"https://github.com/{REPOSITORY}/archive/refs/heads/main.zip"
APP_FOLDER = "strata-tuner"
DESKTOP_NAME = "strata-tuner.desktop"
EXCLUDED_FOLDERS = {".git", "__pycache__", "tmp", "daten", "laeufe", "sessions"}
#: data/ is package data (inventur.json, optionen-*.json) and ships with the package:
#: a machine without a source checkout can only keep the flag knowledge when the full
#: inventory arrives with the update and `keep_the_old_bestand` merges onto it.
#: Helfer-eigene Laufzeitdateien: Protokoll and the pid marker stay in the source tree and never
#: move into a package — an update would otherwise overwrite the protocol of the running helper.
EXCLUDED_FILES = {"strata-tuner.log", "strata-tuner.pid"}
# Die Ordner mit den Laufzeitdaten des Nutzers bleiben beim Überschreiben unverändert am Platz:
# das Paket enthält sie nie (siehe ignore_files), und copytree lässt bestehende Ordner in Ruhe.


def say(text: str) -> None:
    print(text, flush=True)


def fail(text: str) -> int:
    print(f"Fehler: {text}", file=sys.stderr, flush=True)
    return 1


def run_gui(command: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None


def choose_directory() -> Path | None:
    """Öffnet die Ordnerauswahl; ohne grafische Oberfläche nimmt der Installer den Standardordner."""
    home = str(Path.home())
    result = run_gui(["kdialog", "--getexistingdirectory", home, "Strata Tuner installieren"])
    if result is None:
        result = run_gui([
            "zenity", "--file-selection", "--directory", "--title=Strata Tuner installieren",
            f"--filename={home}/",
        ])
    if result is not None and result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()).expanduser()
    if result is not None and result.returncode != 0:
        return None
    # Keine Frage im Terminal (Benutzerweg, 25.12.2026): ohne Dialog-Programm ist der
    # Standardordner der Zielordner; --directory nennt einen anderen.
    return Path.home()


def ignore_files(_directory: str, names: list[str]) -> set[str]:
    """Laufzeitdaten und lokale Arbeitsdateien gehören nicht in eine Installation."""
    return {
        name for name in names
        if name in EXCLUDED_FOLDERS or name in EXCLUDED_FILES
        or name.endswith((".pyc", ".pyo")) or name == ".DS_Store"
    }


def keep_executable_bit(root: Path) -> int:
    """Set the executable bit again on every script of an installed folder.

    A zip extraction and a copytree write files with the default umask, so a script
    that starts with `#!` loses its bit and `./check_x.py` stops working (2026-12-31:
    after a self-update 58 scripts of the folder had lost it, only start.sh was
    restored). Only files ending in .py or .sh whose first two bytes are a shebang
    are touched, and the excluded folders stay out of the walk."""
    skip = {name for name in EXCLUDED_FOLDERS}
    count = 0
    for pfad in root.rglob("*"):
        if any(part in skip for part in pfad.relative_to(root).parts[:-1]):
            continue
        if pfad.suffix not in (".py", ".sh") or not pfad.is_file():
            continue
        try:
            if pfad.open("rb").read(2) != b"#!":
                continue
            pfad.chmod(0o755)
            count += 1
        except OSError:
            continue
    return count


def local_source() -> Path | None:
    try:
        candidate = Path(__file__).resolve().parent
    except (NameError, OSError):
        return None
    if (candidate / "tuner.py").is_file() and (candidate / "ui").is_dir():
        return candidate
    return None


def extract_archive(archive: Path, destination: Path) -> Path:
    """Entpackt das GitHub-Archiv und verhindert Pfade außerhalb des Zielordners."""
    root = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            target = (root / member.filename).resolve()
            if target != root and root not in target.parents:
                raise ValueError(f"unsicherer Pfad im Archiv: {member.filename}")
        bundle.extractall(root)
    for candidate in root.iterdir():
        if candidate.is_dir() and (candidate / "tuner.py").is_file():
            return candidate
    raise ValueError("im heruntergeladenen Archiv wurde der Tuner nicht gefunden")


@contextmanager
def payload_source():
    """Liefert entweder das lokale Paket oder eine temporäre GitHub-Kopie."""
    source = local_source()
    if source is not None:
        yield source
        return
    with tempfile.TemporaryDirectory(prefix="strata-tuner-install-") as temporary:
        folder = Path(temporary)
        archive = folder / "strata-tuner.zip"
        request = urllib.request.Request(ARCHIVE_URL, headers={"User-Agent": "Strata-Tuner-Installer"})
        say("Lade das Strata-Tuner-Paket von GitHub …")
        with urllib.request.urlopen(request, timeout=120) as response, archive.open("wb") as output:
            shutil.copyfileobj(response, output)
        extracted = folder / "entpackt"
        extracted.mkdir()
        yield extract_archive(archive, extracted)


def desktop_folder() -> Path:
    result = run_gui(["xdg-user-dir", "DESKTOP"])
    if result is not None and result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()).expanduser()
    return Path.home() / "Desktop"


def desktop_path(path: Path) -> str:
    """Der Wert für Exec im Desktop-Entry: der blanke Pfad, Leerzeichen mit Rückstrich.

    Doppelpunkte um den Pfad sind ein Fehler: `Exec="/pfad/start.sh" fängt jede
    Desktop-Umgebung als Programm mit Anführungszeichen im Namen und startet es nicht (15:55,
    23.12.2026 — das Start-Icon blieb ohne Wirkung)."""
    return str(path).replace("\\", "\\\\").replace(" ", "\\ ")


def install_desktop(target: Path) -> None:
    start = target / "start.sh"
    icon = target / "icon.png"
    if not start.is_file() or not icon.is_file():
        raise ValueError("start.sh oder icon.png fehlt im Paket")
    start.chmod(0o755)
    folder = desktop_folder()
    folder.mkdir(parents=True, exist_ok=True)
    desktop_file = folder / DESKTOP_NAME
    # Der Starter ruft das Skript mit `sh` auf — dann ist es egal, ob die Datei ihr
    # Ausführungsrecht behält: ein Übersiedeln ohne Rechte (Kopieren, Rüberschieben) machte
    # das Icon sonst wieder kaputt (Benutzerweg, 26.12.2026: „Das Programm … hat keine
    # Ausführungsrechte“). Kein Terminalfenster: der Starter öffnet den Helfer ohne eigenes
    # Fenster — so will der Benutzer es (29.12.2026, nach dem Zwischenstand am Icon).
    content = f"""[Desktop Entry]
Type=Application
Name=Strata Tuner
Comment=Strata-Optionen, Auto-Tuning und Messungen
Exec=sh {desktop_path(start)}
Icon={icon}
Terminal=false
Categories=Development;Utility;
StartupNotify=false
"""
    if desktop_file.exists():
        # Ein Update schreibt den Starter nur, wenn etwas anders ist: beim Überschreiben desselben
        # Ordners bleibt der Inhalt gleich, und eine Nachfrage pro Update wäre nur Ärger.
        try:
            if desktop_file.read_text(encoding="utf-8") == content:
                return
        except OSError:
            pass
    desktop_file.write_text(content, encoding="utf-8")
    desktop_file.chmod(0o755)
    say(f"Desktop-Starter: {desktop_file}")


def fern_commit() -> str:
    """Der aktuelle Stand von `main` auf GitHub; leer, wenn GitHub nicht antwortet.

    Der Helfer vergleicht seinen eigenen Stand mit diesem Zweigpunkt — die Standdatei im
    Datenordner sagt ihm, welcher das war. Ohne diese Datei bliebe der Update-Knopf nach
    jeder frischen Installation rot (Benutzer, 27.12.2026)."""
    anfrage = urllib.request.Request(
        f"https://api.github.com/repos/{REPOSITORY}/commits/main",
        headers={"User-Agent": "Strata-Tuner-Installer",
                 "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:
            return str(json.loads(antwort.read().decode("utf-8", "replace")).get("sha") or "")
    except (urllib.error.URLError, OSError, ValueError):
        return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Installiert den Strata Tuner")
    parser.add_argument("--directory", help="Zielordner ohne Dialog (für Tests und Skripte)")
    parser.add_argument("--yes", action="store_true",
                        help="angenommen; die Installation fragt nichts mehr")
    parser.add_argument("--no-desktop", action="store_true", help="keinen Desktop-Starter installieren")
    args = parser.parse_args()

    chosen = Path(args.directory).expanduser() if args.directory else choose_directory()
    if chosen is None:
        say("Installation abgebrochen.")
        return 0
    chosen = chosen.resolve()
    target = chosen / APP_FOLDER

    try:
        with payload_source() as source:
            source = source.resolve()
            if source == target or source in target.parents:
                return fail("Der Zielordner darf nicht der Quellordner oder ein Unterordner davon sein.")
            if target.exists():
                say(f"Kopiere den Tuner über {target} …")
            else:
                say(f"Kopiere den Tuner nach {target} …")
            # Kein Backup, kein Verschieben: der Ordner bleibt, wo der laufende Helfer ihn hat —
            # so erkennt das Start-Icon den alten Helfer danach wieder und kann ihn neu starten.
            shutil.copytree(source, target, ignore=ignore_files, dirs_exist_ok=True)
            (target / "start.sh").chmod(0o755)
            keep_executable_bit(target)
            # Die Standdatei des Selbstupdates: sie merkt den Zweigpunkt dieses Pakets, damit der
            # Helfer später „aktuell" meldet — nicht nur beim Installer, auch beim Selbstupdate
            # schreibt derselbe Weg die Datei (Benutzer, 27.12.2026).
            stand = fern_commit()
            if stand:
                (target / "daten").mkdir(exist_ok=True)
                (target / "daten" / "selbstupdate.json").write_text(
                    json.dumps({"commit": stand}), encoding="utf-8")
            if not args.no_desktop:
                install_desktop(target)
    except (OSError, ValueError, zipfile.BadZipFile, urllib.error.URLError) as exc:
        return fail(str(exc))

    # Eine Meldung nach der Installation: auf Englisch, wie vom Benutzer gewünscht (25.12.2026).
    if args.no_desktop:
        say("Installation complete.")
    else:
        say("Installation complete. The icon is on the desktop.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
