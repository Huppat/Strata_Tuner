#!/usr/bin/env python3
"""Installiert den Strata Tuner in einen vom Benutzer gewählten Ordner.

Direkt aus GitHub aufrufen:
    curl -fsSL https://raw.githubusercontent.com/Huppat/Strata_Tuner/main/install.py | python3 -

Das Skript benutzt nur die Python-Standardbibliothek. Strata und Python 3 werden vorausgesetzt.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

REPOSITORY = "Huppat/Strata_Tuner"
ARCHIVE_URL = f"https://github.com/{REPOSITORY}/archive/refs/heads/main.zip"
APP_FOLDER = "strata-tuner"
DESKTOP_NAME = "strata-tuner.desktop"
EXCLUDED_FOLDERS = {".git", "__pycache__", "tmp", "data", "daten", "laeufe", "sessions"}
# Die Ordner mit den Laufzeitdaten des Nutzers: Messläufe, Inventur, Sitzungen. Beim Ersetzen einer
# Installation wandern sie in die neue Installation hinüber, sonst sind die Messläufe weg.
RUNTIME_FOLDERS = ("data", "daten", "laeufe", "sessions")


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
    """Öffnet die Ordnerauswahl; ohne grafische Oberfläche fragt das Skript nach."""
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
    try:
        answer = input(f"Zielordner für {APP_FOLDER} [Standard: {Path.home()}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return Path(answer or str(Path.home())).expanduser()


def confirm(text: str) -> bool:
    """Fragt grafisch nach; ohne Dialog bleibt die Antwort sicher bei Nein."""
    result = run_gui(["kdialog", "--warningyesno", text, "Strata Tuner"])
    if result is None:
        result = run_gui(["zenity", "--question", "--title=Strata Tuner", f"--text={text}"])
    if result is not None:
        return result.returncode == 0
    try:
        answer = input(text + " [j/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in {"j", "ja", "y", "yes"}


def ignore_files(_directory: str, names: list[str]) -> set[str]:
    """Laufzeitdaten und lokale Arbeitsdateien gehören nicht in eine Installation."""
    return {
        name for name in names
        if name in EXCLUDED_FOLDERS or name.endswith((".pyc", ".pyo")) or name == ".DS_Store"
    }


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


def carry_runtime(backup: Path, target: Path) -> list[str]:
    """Die Laufzeitdaten der gesicherten Installation in die neue hinübernehmen.

    Der Programmordner wird bei einem Austausch gesichert und neu gefüllt; die Messläufe,
    die Inventur und die Sitzungen liegen aber in eben diesem Ordner. Ohne dieses Hinüberwandern
    wäre ein Austausch ein Verlust: die Ergebnisseite fände keine Läufe mehr."""
    moved = []
    for name in RUNTIME_FOLDERS:
        old = backup / name
        new = target / name
        if old.is_dir() and not new.exists():
            shutil.move(str(old), str(new))
            moved.append(name)
    return moved


def install_desktop(target: Path) -> None:
    start = target / "start.sh"
    icon = target / "icon.png"
    if not start.is_file() or not icon.is_file():
        raise ValueError("start.sh oder icon.png fehlt im Paket")
    start.chmod(0o755)
    folder = desktop_folder()
    folder.mkdir(parents=True, exist_ok=True)
    desktop_file = folder / DESKTOP_NAME
    if desktop_file.exists():
        if not confirm(f"{desktop_file} existiert bereits. Soll der Starter ersetzt werden?"):
            raise ValueError("Desktop-Starter wurde nicht ersetzt")
    content = f"""[Desktop Entry]
Type=Application
Name=Strata Tuner
Comment=Strata-Optionen, Auto-Tuning und Messungen
Exec={desktop_path(start)}
Icon={icon}
Terminal=false
Categories=Development;Utility;
StartupNotify=false
"""
    desktop_file.write_text(content, encoding="utf-8")
    desktop_file.chmod(0o755)
    say(f"Desktop-Starter: {desktop_file}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Installiert den Strata Tuner")
    parser.add_argument("--directory", help="Zielordner ohne Dialog (für Tests und Skripte)")
    parser.add_argument("--no-desktop", action="store_true", help="keinen Desktop-Starter installieren")
    args = parser.parse_args()

    chosen = Path(args.directory).expanduser() if args.directory else choose_directory()
    if chosen is None:
        say("Installation abgebrochen.")
        return 0
    chosen = chosen.resolve()
    target = chosen / APP_FOLDER
    backup: Path | None = None

    try:
        with payload_source() as source:
            source = source.resolve()
            if source == target or source in target.parents:
                return fail("Der Zielordner darf nicht der Quellordner oder ein Unterordner davon sein.")
            if target.exists():
                if not confirm(f"{target} existiert bereits. Soll er gesichert und ersetzt werden?"):
                    say("Installation abgebrochen; die vorhandene Installation blieb unverändert.")
                    return 0
                backup = chosen / f"{APP_FOLDER}.backup-{datetime.now():%Y%m%d-%H%M%S}"
                shutil.move(str(target), str(backup))
                say(f"Vorherige Installation gesichert: {backup}")
            say(f"Kopiere den Tuner nach {target} …")
            shutil.copytree(source, target, ignore=ignore_files)
            (target / "start.sh").chmod(0o755)
            if backup is not None:
                carried = carry_runtime(backup, target)
                if carried:
                    say("Laufzeitdaten übernommen: " + ", ".join(carried))
            if not args.no_desktop:
                install_desktop(target)
    except (OSError, ValueError, zipfile.BadZipFile, urllib.error.URLError) as exc:
        return fail(str(exc))

    say(f"Fertig: {target}")
    say("Strata und Python 3 werden weiterhin vorausgesetzt.")
    if not args.no_desktop:
        say("Der Desktop-Starter heißt „Strata Tuner“.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
