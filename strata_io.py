"""Alles, was Strata auf dieser Maschine ausmacht: Configs finden, lesen, schreiben, Engine anhalten
und wieder starten, und dem laufenden Server etwas befehlen.

Die Laufzeit-Konfiguration (strata-<name>.json) kennt zwei Argument-Listen:

  "args"        das, was Setup oder App geschrieben haben
  "user_args"   die Optionen, die von Hand gesetzt wurden und bei jedem Start obendrauf kommen

Dieses Modul schreibt immer in user_args und ersetzt dort nur die Gruppe desselben Schalters.
Das ist dieselbe Regel, die Strata selbst seit #3216 benutzt; sie verhindert, dass eine von Hand
gesetzte Option beim nächsten Neuaufbau verschwindet. Vor jedem Schreiben bleibt die alte
Fassung im Sicherungsordner `Backup` erhalten.
"""
from __future__ import annotations

import json
import hashlib
import math
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import catalog
import language
import tabelle

HOME = Path.home()

#: Die Stellen, an denen Strata Teile derselben Konfiguration ablegt. Eine Konfiguration trägt
#: ihren Slug in allen Ordnern gleich: launch-presets/iq3_s-324k-dflash2.json und
#: state/strata/launch/iq3_s-324k-dflash2.json gehören zum selben Startvorgang.
DEFAULTS_FOLDER = HOME / ".config/strata/launch-presets"        # gespeicherte Startvorgaben
RUN_FOLDER = HOME / ".local/state/strata/launch"               # Lauf-Config: args und user_args
INSTALL_FOLDER = HOME / ".local/share/strata/install"           # Modellinstallation (App-Weg)
PROFIL_FOLDER = HOME / ".config/strata/profiles"                # Serving-Profile (host, port)
TUNING_FOLDER = HOME / ".config/strata/presets"                 # Ergebnisse von strata tune
ENGINE_ROOT = HOME / ".local/share/strata/components/engine"
#: Seit den Familien-Bauten liegt die Engine nicht mehr nur in einem Ordner, sondern nach Familie
#: sortiert: components/shapes/<Familie>/engine/<Bau>.
SHAPE_ROOT = HOME / ".local/share/strata/components/shapes"
TERMINAL_ROOT = HOME / ".local/share/strata/terminal"

#: Ordner, an denen der Tuner seine Configs schreibt; die alten Fassungen liegen seit 0.1.38
#: nicht mehr nebenan, sondern im Sicherungsordner.
BACKEN_FOLDER = HOME / ".local/share/strata-tuner/Backup"

# --------------------------------------------------------------------------- Pfade im Haus

#: Die Ordner, an denen ein Pfad sein Haus zeigt. Ab dem Hausordner ist der Strang bei Strata und
#: beim Tuner auf jeder Installation gleich — ob das Haus `/home/anna` heißt oder auf einem
#: anderen Laufwerk als `/mnt/media/System/home/anna` eingehängt ist. Der Tuner schreibt deshalb
#: keinen Hausordner wörtlich in eine Datei: er merkt sich den Strang und setzt ihn ins aktuelle
#: Haus. Ein Pfad, den eine andere Installation geschrieben hat, wird über diese Ordner in das
#: eigene Haus zurückgeholt; Pfade auf anderen Laufwerken bleiben, wie sie sind.
HAUS_ORDNER: tuple[str, ...] = (
    ".config/strata/launch-presets",
    ".config/strata/profiles",
    ".config/strata/presets",
    ".local/state/strata/launch",
    ".local/share/strata/install",
    ".local/share/strata/components",
    ".local/share/strata/terminal",
)


def haus_wurzel(pfad: str | Path) -> str:
    """Der Hausordner zu einem Pfad: alles vor einem der Hausordner, sonst leer."""
    teile = list(Path(str(pfad)).expanduser().parts)
    for hausteil in HAUS_ORDNER:
        muster = Path(hausteil).parts
        groesse = len(muster)
        for stelle in range(len(teile) - groesse, -1, -1):
            if tuple(teile[stelle:stelle + groesse]) == muster:
                return str(Path(*teile[:stelle])) if stelle else ""
    return ""


def heim_relative(pfad: str | Path) -> str:
    """Ein Pfad im aktuellen Haus wird als `~/.…` gemerkt; alles andere bleibt, wie es ist."""
    p = Path(str(pfad)).expanduser()
    try:
        return "~/" + str(p.relative_to(HOME))
    except ValueError:
        return str(p)


def heim_lesen(text: str) -> str:
    """Ein gemerkter Pfad, wieder aufgelöst: `~/.…` zeigt immer ins aktuelle Haus."""
    text = str(text or "")
    if text == "~":
        return str(HOME)
    if text.startswith("~/") or text.startswith("~" + os.sep):
        return str(HOME / text[2:])
    return text


def neu_verankern(text: str, haus: str) -> str:
    """Einen Pfad aus dem Haus einer anderen Installation in dieses Haus setzen.

    Nur was wirklich in jenem Haus liegt, wandert; ein Modellordner auf einem anderen Laufwerk
    bleibt, wo er ist. Ein Hausordner, der hier nicht existiert, bleibt ebenfalls stehen — die
    Prüfung sagt, was fehlt."""
    p = str(text or "")
    if not p or not haus or haus == str(HOME):
        return p
    vorher = str(haus)
    if not p.startswith(vorher + os.sep):
        return p
    return str(HOME / p[len(vorher) + 1:])

#: Optionen, die mehr als einen Wert brauchen (--control-vector-layer-range 4 44)
MEHRWERT = {"--control-vector-layer-range": 2}
#: Optionen ohne Wert (da = an, weg = aus)
BOOLEAN = frozenset({
    "--kv-grow", "--no-kv-grow", "--peer-auto", "--peer-pool", "--trim-stage-weights", "--no-host-worker", "--no-pool", "--mmap-experts",
    "--resident-experts", "--prompt-cache-tail", "--vram-elastic", "--split-skip-if-fits",
    "--resident-cpu-experts", "--no-hit-poke", "--expert-cache-per-layer", "--batch-mtp", "--vision",
    "--vram-elastic", "--session-save-reclaim", "--prompt-cache-spread", "--prefill-head-alias",
    "--deterministic", "--greedy", "--stats", "--stage-timing", "--gpu-only-full", "--graph-only",
    "--no-capture", "--sync-every-layer", "--serve", "--no-ple-prefetch", "--no-prefill-borrow",
    "--no-fused-gr", "--no-token-graph", "--shared-late", "--keep-canonical", "--no-ple",
})

#: Schalter, die sagen, welches Modell auf welchen Karten läuft. Ein leeres Feld darf sie nicht
#: entfernen: die Engine startet dann nicht mehr oder mit einer andern Speicheraufteilung.
#: Gelesen am 28.12.2026 auf diesem Rechner: die Hilfsseite von strata-glimmer nennt --model
#: ohne Klammer (Pflicht), die Pack-Config `iq3_s-324k-dflash2.json` schreibt --pack, --native
#: und --ple-gguf in args, und die Karten-Aufteilung steht dort als --gpus.
STARTPFLICHTIG = frozenset({"--model", "--pack", "--native", "--ple-gguf", "--gpus", "--gpu",
                            "--serve", "--serve-stdio", "--info", "--version", "--selfcheck",
                            "--export-tokenizer"})

#: The only engine flags that ncx accepts for a .strata pack.  This is the pack side of
#: strata_control/nemochonk_fit.PACK_ENGINE_FLAGS; the GGUF engine has a different, larger set.
#: Keep the spellings here, because the tuner writes these flags itself and must not rely on an
#: installed Control version being importable from the tuner process.
PACK_ENGINE_FLAGS = frozenset({
    "--model", "--ctx", "--kv", "--vision", "--vision-mode", "--dmtp5", "--peer-device",
    "--peer-auto", "--peer-pool", "--vram-gib", "--vram-gib1", "--ram-gib", "--cpu-experts",
    "--prefix-cache", "--kv-resident", "--kv-grow", "--no-kv-grow",
})

#: Additional ncx flags which a person can put in user_args. Control's pack planner does not
#: generate them, but serve/nemochonk_kind.py merges user_args into every start and the
#: installed 03bfd7fa6b43 parser reads and uses all four values. Keep these separate from
#: Control's PACK_ENGINE_FLAGS: that set describes generated arguments, not the whole manual ABI.
#: `--parallel` and its alias `--batch` are here because serve/nemochonk_kind.py:604-611 reads
#: a saved group of either spelling back; the ncx binary 0.1.100 names both words (strings of
#: this machine, 31.12.2026), so a start file may carry them.
NCX_USER_ARGS_FLAGS = frozenset({
    "--max-ckpts", "--conversation-cache-mib", "--conversation-cache-slots",
    "--conversation-cache-min-tokens", "--parallel", "--batch",
})

#: The Metal pack engine has its own small ABI, kept here only for compatibility with existing
#: Metal configs.  It is not part of the Linux option catalogue.  In particular --spec-pack is
#: its DMTP5 shard flag; it must not be confused with the GGUF engine's --spec or with ncx's
#: --dmtp5.  Vision and the KV controls are shared with ncx; the other Metal-only flags are not.
METAL_PACK_ENGINE_FLAGS = frozenset({
    "--model", "--ctx", "--eos", "--metallib", "--spec-pack",
    "--vision", "--vision-mode", "--no-vision",
    "--kv-resident", "--kv-grow", "--no-kv-grow",
})

#: NemoChonk flags of the community GGUF engine which a pack engine silently ignores.  They are
#: kept as a separate list rather than removing every unknown flag: server and worker flags also
#: live in args.  --spec-pack is deliberately not here: it is valid on Metal.
NEMO_GGUF_ONLY_FLAGS = frozenset({
    "--chunk", "--kv", "--promote", "--elastic", "--kv-init", "--lookup", "--mtp", "--mtp-dir",
    "--mtp-gguf", "--mtp-depth", "--mtp-sample", "--mtp-adaptive", "--mmproj", "--expert-profile",
    "--vram-reserve-gb", "--vram-experts-gb", "--cpu-threads", "--pool-workers", "--gpus", "--gpu-ids",
    "--peer-direct", "--kv-grow", "--no-kv-grow", "--overlap", "--cuda-graph",
    "--max-context", "--threads", "--draft", "--draft-model", "--draft-conf", "--draft-fallback",
    "--spec",
})

#: Flags of the other pack ABI.  They are useful for cleaning an old config when the backend
#: changes; they are not all GGUF-only flags.
NEMO_OTHER_PACK_FLAGS = frozenset({
    "--dmtp5", "--vision", "--vision-mode", "--peer-device", "--peer-auto", "--peer-pool",
    "--vram-gib", "--vram-gib1", "--ram-gib", "--cpu-experts", "--prefix-cache",
    "--kv-resident", "--spec-pack", "--eos", "--metallib", "--no-vision",
    *NCX_USER_ARGS_FLAGS,
})

#: The five official ISTA-DASLab GGUFs use the same unified ncx runtime as .strata packs
#: (Control 0.1.99 serve/nemochonk_kind.py::_is_ncx_model).  Other community GGUFs stay on
#: the legacy engine and must not inherit the pack flag filter.
NEMOCHONK_GSQRCO_FILES = frozenset({
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq3_s.gguf",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq3_xxs.gguf",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_s.gguf",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_xs.gguf",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_xxs.gguf",
})
#: Control's two shared .strata companions are not main models.  Keep the exact
#: names here; a pack with another word in its name is not a companion merely
#: because it contains "vision" or "dmtp5".
NEMOCHONK_COMPANION_FILES = frozenset({
    "nemochonk-nano-95b-a7b-dmtp5.strata",
    "nemochonk-nano-95b-a7b-vision.strata",
})

#: Flags that exist only on one of the two Linux ABIs.  These are deliberately
#: separate from PACK_ENGINE_FLAGS/ENGINE_FLAGS: --ctx, --kv and --peer-device are
#: shared, while the other flags must not be silently ignored by the wrong engine.
#: A few ncx flags (Vision and KV growth/resident cells) are also accepted by Metal;
#: usage.py makes that compatibility exception explicitly.  Control 0.1.99
#: nemochonk_fit.py and serve/nemochonk_kind.py, read from source.
NEMO_NCX_ONLY_FLAGS = frozenset({
    "--dmtp5", "--vision", "--vision-mode", "--peer-auto", "--peer-pool",
    "--vram-gib", "--vram-gib1", "--ram-gib", "--cpu-experts", "--prefix-cache",
    "--kv-resident", "--kv-grow", "--no-kv-grow", *NCX_USER_ARGS_FLAGS,
})
NEMO_LEGACY_ONLY_FLAGS = frozenset({
    "--chunk", "--promote", "--elastic", "--kv-init", "--lookup", "--mtp",
    "--mtp-depth", "--mtp-dir", "--mtp-gguf", "--mmproj", "--expert-profile",
    "--vram-reserve-gb", "--vram-experts-gb", "--cpu-threads", "--gpus",
    "--gpu-ids", "--peer-direct", "--pool-workers", "--overlap",
    "--cuda-graph", "--mtp-adaptive", "--mtp-sample",
})


# --------------------------------------------------------------------------- finden

def _time(path: Path) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))


def _time_value(text: str) -> float:
    """Aus „2026-12-20 03:02“ eine Zahl zum Sortieren; ohne Angabe ganz nach hinten."""
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %Hh", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime((text or "")[:19], pattern))
        except ValueError:
            continue
    return 0.0


def _readable(path: Path) -> bool:
    """Ja für eine Datei, die zu einer Konfiguration gehört; nein für Backups, Kopien,
    Nebendateien und Fremdordner."""
    name = path.name
    if path.suffix != ".json" or name.startswith("."):
        return False
    if ".bak" in name or ".vor-" in name:
        return False
    if name.endswith((".choices.json", ".tune.json")) or name in {"active.json", "history.jsonl"}:
        return False
    if "shared-settings" in name:
        return False
    if "kopie" in name.lower() or "copy" in name.lower():
        return False
    if "moe-mtp" in path.parts:
        return False
    return True


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _terminal_json(extra: list[str], timeout: int = 120) -> dict[str, Any]:
    """Das Wörterbuch, das das Terminal auf diese Befehle antwortet; leer, wenn keines kommt.

    Das Terminal meldet erst Text und dann die JSON-Zeile, deshalb zählt die erste Zeile, die mit
    einer Klammer anfängt. Diese Datei wird nicht über `_ausfuehren` gelesen: das kürzt die Ausgabe
    auf die letzten Zeichen, und eine abgeschnittene Modell-Liste wäre ein halbes JSON."""
    try:
        proc = subprocess.run(strata_command() + extra, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return {}
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if isinstance(data, dict):
                return data
    return {}


#: Die zwei Terminal-Auskünfte, die jede Config-Aufzählung braucht: jeder Aufruf kostet einen
#: vollen Unterprozess des mitgebrachten Python (Interpreter und Bibliotheken einige hundert MB).
#: Seit dem 28.12.2026 gemessen: der Helfer las 1-2 GB/s von der Platte, weil bei jedem Seiten-
#: abfrage dieselben Abfragen neu gestartet wurden und der Modellserver (47 GB RAM) alles aus dem
#: Speicherhalter warf. Beide Antworten dienen deshalb aus kurzem Vorrat; die Sperre hindert
#: gleichzeitige Seitenanfragen daran, dieselbe Abfrage mehrfach zu starten.
REGISTRY_ALT = 15.0
registry_sperre = threading.Lock()
registry_vorrat: list[dict[str, Any]] = []
registry_zeit = 0.0


def model_registry() -> list[dict[str, Any]]:
    """Die Modellinstallationen, wie Strata sie selbst meldet: `id`, `name`, `source_config`,
    `component_status`.

    Die Registry entscheidet, welche Installationsdatei zu einem Modell gehört. Ein Vergleich der
    Modellpfade greift daneben: `strata-iq3_xxs.json` und `strata-iq3_xxs Kopie.json` zeigen auf
    verschiedene Mounts, und nur die Registry kennt die maßgebliche Datei."""
    global registry_vorrat, registry_zeit
    with registry_sperre:
        if registry_vorrat and time.time() - registry_zeit < REGISTRY_ALT:
            return [dict(m) for m in registry_vorrat]
        modelle = [m for m in
                   (_terminal_json(["models", "list", "--output", "json"]).get("models") or [])
                   if isinstance(m, dict)]
        if modelle:
            registry_vorrat, registry_zeit = modelle, time.time()
        return [dict(m) for m in modelle]


#: Die Familienwörter der Startvorgaben: dort steht oft nur der Engine-Name.
_FAM_WÖTERBUCH = {"qwen": "Qwen", "qwen4": "Qwen4 35B A3B", "qwen4-35b-a3b": "Qwen4 35B A3B",
                  "qwen3.6-35b-a3b": "Qwen3.6 35B A3B", "unsloth": "Qwen3.8 Flash Next",
                  "nemochonk": "Mistral 5 NemoChonk", "inkling-2-mini": "Inkling 2 Mini",
                  "inkling2": "Inkling 2 Mini", "dsv41": "DeepSeek V4.1", "ling32": "Ling 3.2",
                  "hy4": "Hy4", "glimmer": "Glimmer"}


def _familien_name(model: str) -> str:
    """Der Familienname zum Modellnamen, lesbar und sauber getrennt: qwen3.8-flash-next-iq3_s →
    Qwen3.8 Flash Next, qwen4-35b-a3b-ultra → Qwen4 35B A3B, qwen3.6-35b-a3b → Qwen3.6 35B A3B.
    Die drei Qwen-Zweige bleiben getrennt: bis 23.12.2026 liefen alle unter „qwen“ zusammen,
    auf der Config-Seite war das nicht zu unterscheiden (Konfigurations-Auswahl). Achtung:
    weiter unten im Modul steht `_family` für die Engine-Familie — derselbe Name, andere Frage."""
    m = (model or "").lower().lstrip()
    if not m:
        return ""
    if m.startswith("swift"):
        return "Swift 1.5"
    if m.startswith("qwen3.8") or "flash-next" in m:
        return "Qwen3.8 Flash Next"
    if m.startswith("qwen3.6"):
        return "Qwen3.6 35B A3B"
    if m.startswith("qwen4"):
        return "Qwen4 35B A3B"
    if m.startswith("nemochonk"):
        return "Mistral 5 NemoChonk"
    if m.startswith("inkling"):
        return "Inkling 2 Mini" if "mini" in m else "Inkling 2"
    if m.startswith("hy3"):
        return "Hy3"
    if m.startswith("hy4"):
        return "Hy4"
    if m.startswith("ling"):
        return "Ling 3.2"
    if "dsv41" in m or m.startswith("deepseek"):
        return "DeepSeek V4.1"
    if m.startswith("ornith"):
        return "Ornith"
    if "glimmer" in m or "muse" in m:
        return "Glimmer"
    return _FAM_WÖTERBUCH.get(m.split("-")[0], "")


def configs(additional: list[str] | None = None) -> list[dict[str, Any]]:
    """Die Konfigurationen dieser Installation: eine pro gespeicherter Startvorgabe.

    Strata verteilt eine Konfiguration auf bis zu fünf Dateien in vier Ordnern. Diese Funktion
    sucht sie zusammen und meldet daraus genau einen Eintrag. Der Pfad des Eintrags ist die
    Lauf-Config, denn nur sie enthält `args` und `user_args`, die der Tuner schreibt; die übrigen
    Dateien stehen unter `dateien` daneben.

    Was nicht zur Standardkonfiguration gehört, bleibt weg: Backups und .vor-Dateien, Kopien,
    Läufe ohne gespeicherten Startvorgang, Fremdordner und die Tuning-Vorlagen.

    `zusaetzliche` sind Ordner, die der Nutzer über die Dateiauswahl hinzugnommen hat; ihre Dateien
    kommen als eigene Punkte dazu, damit eine frei gewählte Config weiter ladinbar bleibt.
    """
    registry = {str(m.get("name") or ""): m for m in model_registry() if m.get("name")}
    pending = {str(l.get("config") or "") for l in run_info()}

    defaults: dict[str, dict[str, Any]] = {}
    if DEFAULTS_FOLDER.is_dir():
        for p in sorted(DEFAULTS_FOLDER.glob("*.json")):
            if _readable(p):
                defaults[p.stem] = _load(p)

    runs: dict[str, dict[str, Any]] = {}
    if RUN_FOLDER.is_dir():
        for p in sorted(RUN_FOLDER.glob("*.json")):
            if not _readable(p):
                continue
            data = _load(p)
            if "args" in data:
                runs[p.stem] = data

    off: list[dict[str, Any]] = []
    used: set[str] = set()        # Modellnamen, die schon einer Konfiguration gehören

    def build(slug: str, default_value: dict | None, run: dict | None, source: Path | None,
               art: str, note: str = "") -> dict[str, Any]:
        """Ein Eintrag: die Dateien derselben Konfiguration beisammen, die Lauf-Config als Pfad."""
        model = str((run or {}).get("model_name") or "")
        reason = registry.get(model)
        if not reason and source is not None:
            # Eine Modellinstallation hat keine Lauf-Config: die Registry-Grundlage über den Pfad finden.
            reason = next((m for m in registry.values()
                          if str(m.get("source_config") or "") == str(source)), None)
        if reason:
            used.add(str(reason.get("name") or ""))
        files: dict[str, str] = {}
        if run is not None and source is not None:
            files["Lauf-Config"] = str(source)
        defaults_path = DEFAULTS_FOLDER / f"{slug}.json"
        if slug in defaults:
            files["Startvorgabe"] = str(defaults_path)
        values = RUN_FOLDER / f"{slug}.choices.json"
        if values.is_file():
            files["gewählte Werte"] = str(values)
        profil = PROFIL_FOLDER / f"launch-{slug}.json"
        if profil.is_file():
            files["Serving-Profil"] = str(profil)
        if reason and reason.get("source_config"):
            installation = Path(str(reason["source_config"]))
            files["Modellinstallation"] = str(installation)
            script = INSTALL_FOLDER / f"run-{installation.stem.removeprefix('strata-')}.sh"
            if script.is_file():
                files["Startskript"] = str(script)
        tuning: dict[str, Any] = {}
        identifier = str((default_value or {}).get("tuned_preset") or "")
        if identifier:
            tuning_path = TUNING_FOLDER / f"{identifier}.json"
            if tuning_path.is_file():
                result = _load(tuning_path)
                files["Tuning-Ergebnis"] = str(tuning_path)
                tuning = {"name": str(result.get("name") or identifier),
                          "gewinn": (result.get("measured") or {}).get("gain_decode_pct"),
                          "seit": str(result.get("created") or "")[:16]}
        quellwert = run or default_value or (_load(source) if source and source.is_file() else {})
        return {
            "slug": slug,
            "pfad": str(source) if source else "",
            "art": art,
            "engine_form": engine_form(quellwert),
            # braucht diese Config eine eigene Engine, die hier nicht liegt? Die Liste zeigt es,
            # bevor jemand prüft — gefragt wird sonst nichts, nur nachgesehen.
            "engine_da": bool(_engine_path(str(quellwert.get("exe") or ""))),
            "anzeige": str((default_value or {}).get("name") or slug),
            "modell": model or str((default_value or {}).get("model") or ""),
            "familie": _familien_name(model or str((default_value or {}).get("model") or ""))
                       or _FAM_WÖTERBUCH.get(str((default_value or {}).get("family") or ""),
                                            str((default_value or {}).get("family") or "")),
            "modell_zustand": str((reason or {}).get("component_status") or ""),
            "port": (run or {}).get("port") or (default_value or {}).get("port")
                    or (source and _load(source).get("port") if source and source.is_file() else None),
            "laeuft": bool(source) and str(source) in pending,
            "schreibbar": source is not None and source.is_file() and "args" in _load(source),
            "geaendert": _time(source) if source and source.is_file() else "",
            "zuletzt": str((default_value or {}).get("last_used") or "")[:16],
            "dateien": files,
            "tuning": tuning,
            "hinweis": note,
        }

    for slug, default_value in defaults.items():
        run_path = RUN_FOLDER / f"{slug}.json"
        defaults_path = DEFAULTS_FOLDER / f"{slug}.json"
        run = runs.get(slug)
        off.append(build(slug, default_value, run, run_path if run else defaults_path, "startvorgabe",
                          "" if run else "diese Startvorgabe wurde noch nie gestartet; die "
                                          "Lauf-Config legt Strata beim ersten Start an"))

    # Läufe ohne gespeicherte Startvorgabe: nur behalten, wenn ihr Modell sonst nirgends vorkommt.
    # Sonst wäre es ein alter Lauf genau derselben Konfiguration, die oben schon steht.
    for slug, run in runs.items():
        if slug in defaults:
            continue
        model = str(run.get("model_name") or "")
        if not model or model not in registry or model in used:
            continue
        off.append(build(slug, None, run, RUN_FOLDER / f"{slug}.json", "lauf",
                          "nicht als Startvorgabe gespeichert"))

    # Modelle, die nie gestartet wurden: über ihre Installations-Config zu erreichen. Die
    # unvollständigen unter ihnen (qwen4, qwen4-test) sind alte Eigenanlegen und bleiben weg.
    for name, reason in registry.items():
        if name in used or str(reason.get("component_status")) == "missing_or_invalid":
            continue
        installation = Path(str(reason.get("source_config") or ""))
        if not installation.is_file():
            continue
        entry = build(installation.stem, None, None, installation, "modell",
                         "kein Startvorgang: diese Modellinstallation wurde nie gestartet")
        entry["anzeige"] = name                 # der Name der Registry, nicht der Dateiname
        entry["modell"] = name
        entry["familie"] = _familien_name(name)
        off.append(entry)

    # Frei hinzugewählte Ordner: ihre Configs bleiben ladinbar, soweit sie nicht schon dabei sind.
    known = {e["pfad"] for e in off}
    for folder in (additional or []):
        d = Path(folder)
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.json")):
            if not _readable(p) or str(p) in known or "args" not in _load(p):
                continue
            known.add(str(p))
            off.append(build(p.stem, None, _load(p), p, "zusatz",
                              "außerhalb der bekannten Ordner hinzugewählt"))

    off.sort(key=lambda e: (not e["laeuft"], -_time_value(e["zuletzt"] or e["geaendert"]),
                            e["anzeige"].lower()))
    return off


def in_haus(text: str, haus: str) -> str:
    """Einen Pfad in ein bestimmtes Haus setzen: der Strang ab dem Hausordner bleibt gleich."""
    p = str(text or "")
    grund = haus_wurzel(p)
    if not grund or not haus:
        return p
    return str(Path(haus) / p[len(grund):].lstrip(os.sep))


# --------------------------------------------------- die Dateien einer Konfiguration zusammenfinden

#: Die Rollen der Dateien, aus denen eine Konfiguration besteht — dieselben Namen, die die
#: Oberfläche in der Konfigurationsliste zeigt.
ROLLEN: tuple[str, ...] = ("Lauf-Config", "Startvorgabe", "gewählte Werte", "Serving-Profil",
                           "Modellinstallation", "Startskript", "Tuning-Ergebnis")


def _haus_ordner(haus: str) -> dict[str, Path]:
    """Die Ordner eines Hauses, in denen die Rollen liegen."""
    grund = Path(haus)
    return {"Lauf-Config": grund / ".local/state/strata/launch",
            "Startvorgabe": grund / ".config/strata/launch-presets",
            "Serving-Profil": grund / ".config/strata/profiles",
            "Modellinstallation": grund / ".local/share/strata/install"}


def _datei_rolle(pfad: Path) -> tuple[str, str]:
    """Die Rolle einer Datei und der Slug, nach dem ihre Geschwister zu suchen sind."""
    name, ordner = pfad.name, pfad.parent.name
    if name.endswith(".choices.json"):
        return "gewählte Werte", name[: -len(".choices.json")]
    if name.startswith("run-") and name.endswith(".sh"):
        return "Startskript", name[len("run-"): -len(".sh")]
    if ordner == "profiles" and name.startswith("launch-") and name.endswith(".json"):
        return "Serving-Profil", name[len("launch-"): -len(".json")]
    if name.startswith("strata-") and name.endswith(".json"):
        return "Modellinstallation", name[len("strata-"): -len(".json")]
    if ordner == "launch-presets" and name.endswith(".json"):
        return "Startvorgabe", name[: -len(".json")]
    if ordner == "launch" and name.endswith(".json"):
        return "Lauf-Config", name[: -len(".json")]
    if ordner == "presets" and name.endswith(".json"):
        return "Tuning-Ergebnis", ""
    return "", ""


def config_aus_datei(pfad: str) -> dict[str, Any]:
    """Die Konfiguration zu einer beliebigen Datei, die zu ihr gehört.

    Eine Startdatei, eine Startvorgabe, gewählte Werte, ein Serving-Profil, eine
    Modellinstallation oder ein Startskript führen zur selben Konfiguration: alle diese Dateien
    tragen denselben Namen, und die Ordner gehören zu einem Haus. Steht die gewählte Datei auf
    einem anderen Laufwerk, werden ihre Geschwister in diesem Haus gesucht — nicht im aktuellen.
    Ein Serving-Profil nennt in `source_config` seine Startdatei: zuerst wird dieser Pfad
    versucht, und wenn er in einem anderen Haus steht, wandert er in das Haus der gewählten Datei.
    """
    p = Path(str(pfad)).expanduser()
    if not p.is_file():
        return {"fehler": language.t("helper.no_file", values={"datei": p.name}), "pfad": str(p)}
    haus = haus_wurzel(p)
    if not haus:
        return {"fehler": language.t("helper.config_no_house", values={"datei": p.name}),
                "pfad": str(p)}
    rolle, slug = _datei_rolle(p)
    if not slug:
        # Ein Serving-Profil weiß, wo seine Startdatei lag; der Name dort gilt, auch wenn der
        # gemerkte Pfad aus einem anderen Haus kommt.
        zeiger = str(_load(p).get("source_config") or "")
        for kandidat in (zeiger, in_haus(zeiger, haus)) if zeiger else ():
            ziel = Path(heim_lesen(kandidat))
            if ziel.is_file():
                rolle, slug = _datei_rolle(ziel)
                if slug:
                    p = ziel
                    break
    if not slug:
        return {"fehler": language.t("helper.config_no_sibling", values={"datei": p.name}),
                "pfad": str(p)}

    dateien: dict[str, str] = {rolle: str(p)} if rolle else {}
    ordner = _haus_ordner(haus)
    lauf = ordner["Lauf-Config"] / f"{slug}.json"
    if lauf.is_file():
        dateien["Lauf-Config"] = str(lauf)
    vorgabe = ordner["Startvorgabe"] / f"{slug}.json"
    if vorgabe.is_file():
        dateien["Startvorgabe"] = str(vorgabe)
    werte = ordner["Lauf-Config"] / f"{slug}.choices.json"
    if werte.is_file():
        dateien["gewählte Werte"] = str(werte)
    profil = ordner["Serving-Profil"] / f"launch-{slug}.json"
    if profil.is_file():
        dateien["Serving-Profil"] = str(profil)

    # Die Modellinstallation gehört zur Konfiguration, wenn diese Startdatei ihr Modell startet.
    laufdaten = _load(lauf) if lauf.is_file() else {}
    modell = str(laufdaten.get("model_name") or "")
    for name, eintrag in _install_records().items():
        if str(eintrag.get("model_name") or "") != modell or not modell:
            continue
        ort = Path(str(eintrag.get("_datei") or ""))
        if ort.is_file():
            dateien["Modellinstallation"] = str(ort)
            skript = ort.parent / f"run-{ort.name[len('strata-'):-len('.json')]}.sh"
            if skript.is_file():
                dateien["Startskript"] = str(skript)
        break

    if not dateien.get("Lauf-Config") and not dateien.get("Startvorgabe"):
        return {"fehler": language.t("helper.config_no_sibling", values={"datei": p.name}),
                "pfad": str(p)}
    return {"ok": True, "slug": slug, "haus": haus, "rolle": rolle, "dateien": dateien,
            "lauf_config": dateien.get("Lauf-Config", ""),
            "startvorgabe": dateien.get("Startvorgabe", ""), "modell": modell}


def _haus_ankern(wert: Any, haus: str) -> Any:
    """Jeden Pfad in einer übernommenen Datei in das eigene Haus setzen; anderes bleibt stehen."""
    if isinstance(wert, str):
        return neu_verankern(wert, haus)
    if isinstance(wert, dict):
        return {schluessel: _haus_ankern(wert[schluessel], haus) for schluessel in wert}
    if isinstance(wert, list):
        return [_haus_ankern(einzel, haus) for einzel in wert]
    return wert


def _uebernahme_gemerkt(quell_pfad: str) -> str:
    """Der eigene Name, unter dem diese Datei schon übernommen wurde — oder „“."""
    notiert = str(((einstellungen_lesen().get("uebernommen") or {}).get(str(quell_pfad)) or ""))
    if not notiert or not re.fullmatch(r"[A-Za-z0-9._-]+", notiert):
        return ""
    return notiert if (RUN_FOLDER / f"{notiert}.json").is_file() else ""


def _uebernahme_merken(quell_pfad: str, ziel_name: str) -> None:
    """Merken, welche eigene Konfiguration aus dieser Datei hervorgegangen ist.

    Ohne dieses Merken wäre dieselbe Datei zweimal aufgenommen eine zweite Konfiguration mit
    „-2“ daneben — in der Liste steht dann dieselbe Konfiguration zweimal."""
    try:
        werte = einstellungen_lesen()
        notiert = werte.get("uebernommen") or {}
        notiert[str(quell_pfad)] = str(ziel_name)
        werte["uebernommen"] = notiert
        einstellungen_schreiben(werte)
    except OSError:
        pass


def config_importieren(pfad: str, *, reporter=None) -> dict[str, Any]:
    """Eine Konfiguration aus einem anderen Haus in die eigene Anlage übernehmen.

    Startdatei, Startvorgabe und gewählte Werte kommen als Kopie in die eigenen Ordner. Jeder Pfad,
    der in dem anderen Haus liegt, zeigt danach in dieses Haus; jeder Pfad auf einem anderen
    Laufwerk bleibt, wo er ist, und tote Paketordner heilt `heal_paths` auf die Fassung, die hier
    installiert ist. Das Original auf dem anderen Laufwerk wird nicht angefasst.

    Der Name bleibt, wo er frei ist; sonst hängt der Tuner -2, -3 … an, wie Strata es selbst
    macht. Ohne diese Übernahme wäre die Datei nicht speicherbar: die Konfigurationsliste kennt
    nur, was in den eigenen Ordnern liegt.
    """
    grund = config_aus_datei(pfad)
    if not grund.get("ok"):
        return grund
    haus = grund["haus"]
    if haus == str(HOME):
        return {"ok": True, "pfad": grund["lauf_config"] or grund["startvorgabe"],
                "slug": grund["slug"], "hinweis": language.t("helper.config_already_own"),
                "dateien": sorted(grund["dateien"].values())}

    slug = str(grund["slug"] or Path(str(pfad)).stem)
    schon = _uebernahme_gemerkt(str(pfad))
    if schon:
        return {"ok": True, "pfad": str(RUN_FOLDER / f"{schon}.json"), "slug": schon,
                "hinweis": language.t("helper.config_taken_over_before", values={"name": schon})}
    ziel = slug
    folge = 1
    while (RUN_FOLDER / f"{ziel}.json").is_file() or (DEFAULTS_FOLDER / f"{ziel}.json").is_file():
        folge += 1
        ziel = f"{slug}-{folge}"

    geschrieben: list[str] = []
    lauf_pfad = ""
    for rolle, ort in ((r, grund["dateien"].get(r)) for r in
                       ("Lauf-Config", "Startvorgabe", "gewählte Werte")):
        if not ort:
            continue
        daten = _haus_ankern(_load(Path(ort)), haus)
        if rolle == "Lauf-Config":
            bestimmung = RUN_FOLDER / f"{ziel}.json"
            daten["log"] = str(RUN_FOLDER / f"{ziel}.engine.log")
            lauf_pfad = str(bestimmung)
        elif rolle == "Startvorgabe":
            bestimmung = DEFAULTS_FOLDER / f"{ziel}.json"
            daten["name"] = str(daten.get("name") or ziel)
        else:
            bestimmung = RUN_FOLDER / f"{ziel}.choices.json"
        bestimmung.parent.mkdir(parents=True, exist_ok=True)
        tmp = bestimmung.with_name(bestimmung.name + ".tmp-tuner")
        tmp.write_text(json.dumps(daten, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, bestimmung)
        geschrieben.append(str(bestimmung))
        if reporter:
            reporter(language.t("helper.config_taken_over",
                                values={"rolle": rolle, "datei": bestimmung.name}))

    # Tote Paketordner der alten Installation auf die Fassung hier herüberziehen.
    if lauf_pfad:
        daten = read_config(lauf_pfad)
        if heal_paths(daten):
            write_config(daten, backup=False)
    _uebernahme_merken(str(pfad), ziel)
    return {"ok": True, "pfad": lauf_pfad or geschrieben[0], "slug": ziel,
            "herkunft": haus, "dateien": geschrieben,
            "hinweis": language.t("helper.config_taken_over_note", values={"name": ziel})}


def read_config(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    data["_pfad"] = str(p)
    return data


def config_for_name(name: str) -> str:
    """Die Lauf-Config zu einem Startvorgang-Namen, oder „“ wenn es sie nicht gibt.

    Ein Messlauf trägt nur den Namen der Config; über ihn lässt sich die Datei wiederfinden, die der
    Lauf beim Anwenden brauchen würde."""
    if not name or not re.fullmatch(r"[A-Za-z0-9._-]+", str(name)):
        return ""
    p = RUN_FOLDER / f"{name}.json"
    return str(p) if p.is_file() else ""


def _raw_model_path(data: dict[str, Any]) -> str:
    """Den Modellpfad ohne die Flag-Typregeln lesen; nötig, bevor ``arguments`` läuft."""
    # user_args are merged over args by Control, so the same precedence is needed here.
    for listing in (data.get("user_args") or [], data.get("args") or []):
        for i, token in enumerate(listing[:-1]):
            if str(token) == "--model":
                return str(listing[i + 1])
    return str(data.get("model") or "")


def model_kind(data: dict[str, Any]) -> str:
    """``pack``/ncx für .strata und the five official GSQ-RCO GGUFs, else legacy ``gguf``.

    The file name, not the engine name, decides.  Control 0.1.99 treats exactly those five
    GGUFs as ncx; an arbitrary community GGUF keeps the larger legacy flag set.
    """
    model = _raw_model_path(data)
    basis = model.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if basis in NEMOCHONK_COMPANION_FILES or basis.startswith(("mtp-", "mmproj-")):
        return "gguf"
    if model.lower().endswith(".strata") or basis in NEMOCHONK_GSQRCO_FILES:
        return "pack"
    # This is the other half of Control's is_gsqrco_path: old staging names are
    # accepted too, while mmproj/MTP companions never are.
    if basis.endswith(".gguf") and basis.startswith("nemochonk") and "gsq-rco" in basis \
            and not basis.startswith(("mtp-", "mmproj-")):
        return "pack"
    return "gguf"


def _nemochonk_ncx_datei(name: str) -> bool:
    """A NemoChonk main file (not a DMTP5/Vision or legacy community companion)."""
    nied = str(name).replace("\\", "/").rsplit("/", 1)[-1].lower()
    if not nied.startswith("nemochonk") or nied.startswith(("mtp-", "mmproj-")):
        return False
    if nied in NEMOCHONK_COMPANION_FILES:
        return False
    if nied.endswith(".strata"):
        return True
    return model_kind({"args": ["--model", nied]}) == "pack"


def _ncx_program(data: dict[str, Any]) -> bool:
    """True when the start names the ncx engine by its short program name.

    Control 0.1.100 (serve/nemochonk_kind.py: is_nemochonk_exe) accepts `ncx` and `ncx.exe`
    beside `strata-nemochonk`, so a start file may name the family engine that way."""
    for wert in (data.get("exe"), data.get("engine"), data.get("engine_path")):
        basis = str(wert or "").replace("\\", "/").split("/")[-1].lower()
        if basis.endswith(".exe"):
            basis = basis[:-4]
        if basis == "ncx":
            return True
    return False


def is_nemochonk_pack(data: dict[str, Any]) -> bool:
    """Ob diese Config ein NemoChonk-Pack und damit die ncx-Pack-Engine benutzt."""
    text = " ".join(str(data.get(key) or "") for key in
                    ("family", "arch", "exe", "model_name", "model")).lower()
    return ("nemochonk" in text or _ncx_program(data)) and model_kind(data) == "pack"


def is_nemochonk_metal(data: dict[str, Any]) -> bool:
    """Ob dieser Pack-Start die Metal-Engine mit --spec-pack benutzt."""
    backend = str(data.get("backend") or "").strip().lower()
    program = " ".join(str(data.get(key) or "") for key in ("exe", "engine", "engine_path")).lower()
    return backend == "metal" or "metal" in program


def pack_engine_flags(data: dict[str, Any], backend: str = "") -> frozenset[str]:
    """Die Engine-Flags, die dieser NemoChonk-Pack-Start tatsächlich parsed.

    ``backend`` kommt aus der Laufzeitumgebung. Sie ist wichtig, wenn eine Config das Backend
    nicht selbst speichert: ``usage.Environment.backend`` darf sonst nicht als Linux-ABI behandelt
    werden, nur weil das Config-Dict leer ist.
    """
    metal = str(backend or "").strip().lower() == "metal" or is_nemochonk_metal(data)
    if metal:
        return METAL_PACK_ENGINE_FLAGS
    return PACK_ENGINE_FLAGS | NCX_USER_ARGS_FLAGS


NEMO_DMTP5_NAME = "NemoChonk-Nano-95B-A7B-DMTP5.strata"


def nemo_dmtp5_path(data: dict[str, Any]) -> str:
    """Den DMTP5-Shard zum Pack: zuerst im Ordner des Packs, so tief wie Ordner da sind,
    danach eine Ebene höher im Familienordner — die Umsortierung legt die Shard-Dateien
    neben den Pack, wo Strata sie liest (`companion_of`); was noch nicht umgezogen ist,
    findet sich als Übergang eine Ebene darüber. Ein bereits gesetzter Schlüssel hat
    Vorrang; in jeder Ebene gilt der exakte Name zuerst, sonst jede `dmtp5`-Datei."""
    current = data.get("nemochonk_dmtp5")
    if current:
        return str(current)
    # Auch ein bereits manuell gesetzter Shard-Flag ist ein gültiger Ausgangspunkt.
    for listing in (data.get("user_args") or [], data.get("args") or []):
        for i, token in enumerate(listing[:-1]):
            if str(token) in ("--dmtp5", "--spec-pack") and not str(listing[i + 1]).startswith("--"):
                return str(listing[i + 1])
    model = _raw_model_path(data)
    if not model:
        return ""
    ordner = Path(model).parent
    stufen: list[tuple[Path, bool]] = [(ordner, True)]
    if ordner.parent != ordner:
        stufen.append((ordner.parent, False))   # Familien-Ebene nur direkt: sonst greift
                                                # die Suche in den Ordner eines Nachbar-Baus
    for grund, rekursion in stufen:
        try:
            dateien = sorted((grund.rglob("*.strata") if rekursion else grund.glob("*.strata")))
        except OSError:
            continue
        dateien = [p for p in dateien if p.is_file() and str(p) != str(model)]
        for genau in (True, False):
            for candidate in dateien:
                nied = candidate.name.lower()
            # der exakte Name der Strata-Installation zuerst, danach jeder dmtp5-Namen
                if (nied == NEMO_DMTP5_NAME.lower() if genau else "dmtp5" in nied):
                    return str(candidate)
    return ""


def _manual_nemo_draft_flag(data: dict[str, Any]) -> bool:
    """Ob Control einen DMTP5-Flag aus user_args oder geänderten args übernimmt.

    Das ist dieselbe capture-Regel wie strata_control/user_args.py: Ein unveränderter Flag in
    den Basis-args ist keine manuelle Option und wird von _pack_keys beim Pack-Start entfernt.
    """
    flags = {"--dmtp5", "--spec-pack"}
    mine = {group[0]: group for group in groups(data.get("user_args") or [])
            if group and group[0] in flags}
    args = data.get("args")
    written = data.get("args_written")
    if isinstance(args, list) and isinstance(written, list):
        current = {group[0]: group for group in groups(args) if group and group[0] in flags}
        previous = {group[0]: group for group in groups(written) if group and group[0] in flags}
        for flag, group in current.items():
            if previous.get(flag) != group:
                mine[flag] = group
        for flag in list(mine):
            if flag in previous and flag not in current:
                del mine[flag]
    return bool(mine)


def nemo_drafting_mode(data: dict[str, Any]) -> str:
    """The logical drafting value shown by the tuner for a NemoChonk config.

    For a pack the shard key, not the old ``drafting`` word, decides what Control passes to ncx.
    A hand-written --dmtp5/--spec-pack flag is also an explicit on, until the tuner replaces it
    by the key.  An unchanged flag in the generated args is not enough.
    """
    if not is_nemochonk_pack(data):
        return str(data.get("drafting") or "auto")
    if data.get("nemochonk_dmtp5") or _manual_nemo_draft_flag(data):
        return "mtp"
    if data.get("drafting") == "off" or data.get("mtp") is False:
        return "off"
    return "auto"


def arguments(data: dict[str, Any]) -> dict[str, str]:
    """args und user_args zu einer Flag-Zuordnung; user_args gewinnt. Eine Boolean-Flag ohne Wert
    steht als leerer String drin, eine Flag mit Wert mit ihren (einzelnen oder mehreren) Werten."""
    out: dict[str, str] = {}
    pack = is_nemochonk_pack(data)
    for listing in (data.get("args") or [], data.get("user_args") or []):
        i = 0
        while i < len(listing):
            tok = str(listing[i])
            if tok.startswith("--"):
                values: list[str] = []
                # Bei NemoChonk ist --vision ein Pfad, nicht der boolesche Qwen-Schalter.
                takes_value = tok not in BOOLEAN or (tok == "--vision" and pack)
                if takes_value:
                    allowed = MEHRWERT.get(tok, 1)
                    n = 1
                    while n <= allowed and i + n < len(listing) and not str(listing[i + n]).startswith("--"):
                        values.append(str(listing[i + n]))
                        n += 1
                out[tok] = " ".join(values)
            i += 1
    return out


def environment(data: dict[str, Any]) -> dict[str, str]:
    env = data.get("env")
    return {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}


# --------------------------------------------------------------------------- schreiben

def groups(listing: Any) -> list[list[str]]:
    """Eine Argumentliste in Gruppen teilen: eine Option und die Werte dahinter (bis zur nächsten Option)."""
    out: list[list[str]] = []
    for a in listing if isinstance(listing, list) else []:
        a = str(a)
        if a.startswith("--") or not out:
            out.append([a])
        else:
            out[-1].append(a)
    return out


def set_value(data: dict[str, Any], flag: str, value: Any) -> None:
    """Eine Option in user_args setzen (None oder False: entfernen). Nur ihre eigene Gruppe wird ersetzt.

    Die UI liefert bei Schaltern oft die Wörter on/off. Sie müssen hier zu True/False werden,
    sonst würde auch ``off`` als vorhandenes Flag geschrieben. Bei einem NemoChonk-Pack ist
    ``--vision`` dagegen ein Pfad und kein Boolean-Schalter.
    """
    pack_vision = flag == "--vision" and is_nemochonk_pack(data)
    if flag in BOOLEAN and not pack_vision and isinstance(value, str):
        word = value.strip().lower()
        if word in ("aus", "nein", "false", "off", "0"):
            value = None
        elif word in ("an", "ein", "ja", "true", "on", "1"):
            value = True
    grp = [g for g in groups(data.get("user_args") or []) if g and g[0] != flag]
    takes_value = flag not in BOOLEAN or pack_vision
    if value is not None and value is not False:
        new_value = [flag]
        if value is not True and takes_value:
            if isinstance(value, (list, tuple)):
                # Listenwerte (pfadliste und MEHRWERT) bleiben einzelne Argumente. Ein Pfad mit
                # Leerzeichen oder Komma wird dadurch nicht in mehrere Werte zerlegt.
                parts = [str(v) for v in value]
                n = MEHRWERT.get(flag, len(parts))
            elif flag in MEHRWERT:
                # Nur die ausdrücklich mehrwertigen Flags akzeptieren einen Text mit mehreren
                # Werten. Bei allen anderen Flags ist ein skalarer Wert genau ein Argument.
                parts = [t for t in re.split(r"[,;\s]+", str(value)) if t]
                n = MEHRWERT[flag]
            else:
                parts = [str(value)]
                n = 1
            new_value.extend(parts[:n])
        grp.append(new_value)
    data["user_args"] = [t for g in grp for t in g]


def remove_value(data: dict[str, Any], flag: str) -> bool:
    """Einen Wert ganz aus der Config holen: aus user_args **und** aus args.

    Ein leeres Feld auf dem Bildschirm meint „diese Option soll weg". set_value alone trifft nur
    user_args; was die Steuerung vorher in args geschrieben hat, bliebe in der Startzeile stehen
    (28.12.2026: das Bildlese-Feld der Glimmer-Config — sein --mmproj steht in args, ein
    Löschen über das leere Feld tat nichts). Der Snapshot args_written bleibt absichtlich
    stehen: strata_control/user_args.py, capture liest ein Verschwinden aus args ausdrücklich
    als „der Mensch hat die Flag von Hand entfernt" — genau das ist gemeint.

    False (und nichts geschrieben) bei den Start-Schaltern: sie sagen, welches Modell auf welchen
    Karten läuft. Ein leeres Feld würde sie entfernen, und die Engine startet nicht mehr oder
    mit einer andern Speicheraufteilung (Benutzer, 28.12.2026: „idiotensicher").
    """
    if flag in STARTPFLICHTIG:
        return False
    set_value(data, flag, None)
    args = data.get("args")
    if isinstance(args, list):
        data["args"] = [token for g in groups(args) if g and g[0] != flag for token in g]
    return True


def set_draft(data: dict[str, Any], value: Any) -> bool:
    """Den Entwurf über den jeweils verwendeten Config-Schlüssel schreiben.

    Bei Qwen ist ``drafting`` die Quelle für --draft/--draft-model/--draft-fallback. Ein
    NemoChonk-.strata-Pack benutzt dagegen ``nemochonk_dmtp5``: Control baut daraus beim Start
    --dmtp5 FILE. Ein manuell gesetztes --dmtp5 in user_args würde diesen Schlüssel überstimmen,
    deshalb wird es beim Schreiben entfernt. ``auto`` benutzt den vorhandenen Shard; Control
    prüft weiterhin, ob die Karte Spekulation überhaupt unterstützt.

    Wahr zurück heißt: der Schlüssel wurde geschrieben. Für eine Config ohne drafting-Schlüssel
    bleibt die alte Fallback-Regel: nur das Engine-Flag wird gesetzt.
    """
    if is_nemochonk_pack(data):
        word = str(value or "off").strip().lower()
        if word in ("off", "aus", "false", "0", "none"):
            data["drafting"] = "off"
            data["mtp"] = False
            data.pop("nemochonk_dmtp5", None)
            # Auch ein vom Launcher erzeugtes Flag im Basis-args muss weg; sonst liest die
            # Anzeige weiterhin mtp, obwohl Control den Shard eigentlich abgeschaltet hätte.
            for key in ("args", "user_args", "args_written", "args_derived"):
                listing = data.get(key)
                if isinstance(listing, list):
                    data[key] = [token for group in groups(listing)
                                 if not group or group[0] not in ("--dmtp5", "--spec-pack")
                                 for token in group]
            return True
        if word in ("auto", "mtp", "on", "an", "true", "1"):
            shard = nemo_dmtp5_path(data)
            if not shard:
                raise ValueError(language.t("helper.dmtp5_missing"))
            data["drafting"] = "auto" if word == "auto" else "mtp"
            data["mtp"] = True
            data["nemochonk_dmtp5"] = shard
            # Der Schlüssel ist jetzt die Quelle; alte Flags in args, user_args oder den
            # Snapshots würden ihn beim Start überstimmen. Metal heisst --spec-pack, ncx --dmtp5.
            for key in ("args", "user_args", "args_written", "args_derived"):
                listing = data.get(key)
                if isinstance(listing, list):
                    data[key] = [token for group in groups(listing)
                                 if not group or group[0] not in ("--dmtp5", "--spec-pack")
                                 for token in group]
            return True
        allowed = "auto, mtp, off"
        raise ValueError(language.t("helper.rejected_values", values={"name": "drafting", "werte": allowed}))
    if not data.get("drafting") and "drafting" not in data:
        return False
    data["drafting"] = "off" if value in (None, False, "", "aus") else str(value)
    set_value(data, "--draft", None)
    return True


def set_env(data: dict[str, Any], name: str, value: Any) -> None:
    """Eine Umgebungsvariable der Engine in die Config schreiben (None oder False: entfernen).

    Die Engine schaltet ihre eigenen Tempowege ueber Umgebungsvariaben; der mitgelieferte Tuner
    nennt sie in seiner Optionstabelle genauso wie ihre Schalter."""
    environment = dict(data.get("env") or {})
    if value is None or value is False:
        environment.pop(name, None)
    else:
        environment[name] = str(value)
    data["env"] = environment


# Die Felder, die eine Anfrage selbst nennen kann; `max_tokens` nicht: die Messung setzt sie selbst.
REQUEST_FIELDS = ("temperature", "top_p", "top_k", "min_p", "seed",
                  "reasoning_effort", "reasoning_budget_tokens")


def request_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """Was eine Messanfrage nennen muss, damit sie misst, was eingestellt ist.

    Die Config-Datei nennt die Wort-Auswahl im `sampling`-Block und die Denkschlüssel
    `reasoning_effort` und `reasoning_budget_tokens` (serve/runconfig.py::EDITABLE); die Datei
    `<Name>.shared-settings.json` daneben nennt dasselbe für den laufenden Server, weil
    `POST /settings` dorthin schreibt. Beides kommt in die Anfrage, die Datei zuerst als Grund und
    dann ihre Werte darüber: die Anfrage gewinnt gegen beide (serve/server.py:5187
    `reasoning_budget`, serve/server_parts/http_api.py `sampling_defaults_from_config`)."""
    defaults: dict[str, Any] = {}
    block = data.get("sampling")
    if isinstance(block, dict):
        defaults.update({k: v for k, v in block.items() if k in REQUEST_FIELDS and v is not None})
    defaults.update({k: data[k] for k in REQUEST_FIELDS if data.get(k) is not None})
    chat = read_chat_defaults(str(data.get("_pfad") or ""))
    defaults.update({k: v for k, v in chat.items() if k in REQUEST_FIELDS and v is not None})
    return defaults


def read_chat_defaults(config_path: str) -> dict[str, Any]:
    """Die Chat-Vorgaben neben der Config-Datei: `<Name>.shared-settings.json`.

    `POST /settings` schreibt dorthin, und der Server liest die Datei beim nächsten Start wieder
    (serve/server_parts/http_api.py `load_shared_settings`, Zeile 336). Was hier steht, ist also die
    Einstellung des laufenden Servers — für `reasoning_effort` und die Wort-Auswahl ist sie die
    einzige Stelle, die beim Lauf zählt. Fehlt die Datei, kommt ein leeres Wörterbuch."""
    when = str(config_path or "")
    if not when:
        return {}
    path = Path(when)
    next_to = path.with_name(path.stem + ".shared-settings.json")
    if not next_to.is_file():
        return {}
    try:
        content = json.loads(next_to.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}
    return content if isinstance(content, dict) else {}


def number_value(value: Any) -> Any:
    """Zahlen aus dem Bildschirm als Zahlen, nicht als Text.

    Der Bildschirm meldet jede Eingabe als Text; den Server und die Config-Regeln (serve/runconfig.py
    `_number`, serve/server_parts/http_api.py:396) kümmern Zahlen. Ohne diese Umrechnung lehnt der
    Server `top_p: 0 < top_p <= 1` ab. Alles, was nicht wie eine Zahl aussieht, bleibt unangetastet."""
    if not isinstance(value, str):
        return value
    parts = value.strip().replace(",", ".")
    if re.fullmatch(r"[-+]?\d+", parts):
        return int(parts)
    if re.fullmatch(r"[-+]?\d*\.\d+", parts):
        number = float(parts)
        # Auch „1,0“ ist eine Zahl. Für Integer-Optionen wird sie hier zu 1, für
        # Kommazahlen bleibt die Dezimaldarstellung erhalten, wenn sie nötig ist.
        return int(number) if number.is_integer() else number
    return value


def normalize_value(opt: Any, value: Any) -> tuple[Any, str]:
    """Einen Katalogwert vor dem Schreiben in das richtige Format bringen.

    Der Bildschirm liefert häufig Text. Komma-Dezimalwerte werden deshalb erst hier in Zahlen
    umgewandelt und danach gegen Typ, Wertebereich und feste Werteliste geprüft. Die Rückgabe ist
    ``(wert, fehler)``; ein leerer Fehlertext bedeutet, dass der Wert geschrieben werden darf.
    """
    typ = opt.typ
    if value is None or value == "":
        return None, ""
    if typ == "bool":
        if isinstance(value, bool):
            return value, ""
        if isinstance(value, str):
            word = value.strip().lower()
            if word in ("an", "ein", "ja", "true", "on", "1"):
                return True, ""
            if word in ("aus", "nein", "false", "off", "0"):
                return False, ""
        return value, f"abgelehnt: {opt.name} braucht an oder aus"

    if typ in ("int", "number"):
        if isinstance(value, bool):
            return value, language.t("helper.rejected_number", values={"name": opt.name})
        nummer = number_value(value)
        if isinstance(nummer, str):
            return value, language.t("helper.rejected_number", values={"name": opt.name})
        try:
            number = float(nummer)
        except (TypeError, ValueError):
            return value, language.t("helper.rejected_number", values={"name": opt.name})
        if not math.isfinite(number):
            return value, language.t("helper.rejected_finite_number", values={"name": opt.name})
        if typ == "int":
            if not number.is_integer():
                return value, language.t("helper.rejected_whole_number", values={"name": opt.name, "wert": value})
            nummer = int(number)
        if opt.min is not None and nummer < opt.min:
            return value, language.t("helper.rejected_below", values={"name": opt.name, "min": f"{opt.min:g}"})
        if opt.max is not None and nummer > opt.max:
            return value, language.t("helper.rejected_over", values={"name": opt.name, "max": f"{opt.max:g}"})
        return nummer, ""

    if typ == "reasoning":
        # Inkling nimmt neben den benannten Stufen auch eine Zahl von 0 bis 1; die Engine zählt
        # alles über 0,99 als Maximum (serve/inkling_dialect.py::normalize_effort).
        if isinstance(value, str):
            word = value.strip().lower()
            for fixed in opt.values:
                if word == str(fixed).lower():
                    return fixed, ""
        if not isinstance(value, bool):
            nummer = number_value(value)
            if not isinstance(nummer, str):
                try:
                    number = float(nummer)
                except (TypeError, ValueError):
                    number = -1.0
                if math.isfinite(number) and 0.0 <= number <= 1.0:
                    return (int(number) if number.is_integer() else number), ""
        return value, language.t("helper.rejected_inkling", values={"name": opt.name})

    if typ in ("enum", "enums"):
        if str(value) in [str(v) for v in opt.values]:
            return str(value), ""
        return value, language.t("helper.rejected_values", values={"name": opt.name, "werte": ", ".join(map(str, opt.values))})

    if typ == "path_list":
        if isinstance(value, (list, tuple)):
            parts = [str(v).strip() for v in value if str(v).strip()]
        elif isinstance(value, str):
            # Die pfadliste-Optionen sind Kartenlisten; Komma, Semikolon und neue Zeile trennen.
            parts = [t.strip() for t in re.split(r"[;,\n]+", value) if t.strip()]
        else:
            return value, language.t("helper.rejected_path_list", values={"name": opt.name})
        return parts, ""

    if typ in ("text", "path"):
        if isinstance(value, (list, tuple, dict)):
            return value, language.t("helper.rejected_text", values={"name": opt.name})
        return str(value), ""
    return value, ""


def set_config(data: dict[str, Any], name: str, value: Any) -> None:
    """Einen Schlüssel der Laufzeit-Konfiguration setzen (None: entfernen).

    Diese Schlüssel stehen oben in der Config, nicht in user_args — der Arbeiter liest sie beim Start.
    `sampling.` steht im Unterblock, ein Schalter als „an“/„aus“ wird zu True/False."""
    if value is None:
        data.pop(name, None)
        return
    if isinstance(value, str) and value.strip().lower() in {"an", "wahr", "ja", "true"}:
        value = True
    elif isinstance(value, str) and value.strip().lower() in {"aus", "falsch", "nein", "false"}:
        value = False
    else:
        value = number_value(value)
    if name.startswith("sampling."):
        block = data.setdefault("sampling", {})
        if isinstance(block, dict):
            block[name.split(".", 1)[1]] = value
        return
    data[name] = value


def normalize_nemochonk_pack(data: dict[str, Any]) -> dict[str, Any]:
    """Entfernt bekannte Flags, die diese Pack-Engine nicht parsed.

    ncx und die Metal-Engine ignorieren unbekannte Flags stillschweigend. Das ist besonders
    gefährlich beim Tuning: ein Kandidat könnte sonst als gemessen gelten, obwohl seine
    Engine-Kommandozeile nur einen wirkungslosen Schalter enthält. Der zulässige Satz hängt vom
    Backend ab: Metal braucht --spec-pack statt --dmtp5; Vision und KV-Regelung sind dort gemeinsam
    mit ncx. Nur bekannte
    NemoChonk-Flags werden entfernt; Server- und Worker-Flags bleiben unangetastet. Auch die
    Snapshots args_written/args_derived werden bereinigt, damit Control keine entfernte Option
    als manuelle Änderung wieder einsetzt. Die alte Datei bleibt als Backup erhalten.
    """
    if not is_nemochonk_pack(data):
        return data
    allowed = pack_engine_flags(data, engine_info(data).get("backend", ""))
    ignored = (NEMO_GGUF_ONLY_FLAGS | NEMO_OTHER_PACK_FLAGS) - allowed
    for key in ("args", "user_args", "args_written", "args_derived"):
        listing = data.get(key)
        if not isinstance(listing, list):
            continue
        kept = [group for group in groups(listing)
                if not group or group[0] not in ignored]
        data[key] = [token for group in kept for token in group]
    return data


def write_config(data: dict[str, Any], *, backup: bool = True) -> str:
    """Die Config zurück schreiben; die alte Fassung bleibt im Sicherungsordner `Backup`
    erhalten — seit 28.12.2026 nicht mehr neben dem Original, damit keine Suche sie als
    weiteren Eintrag zählt."""
    normalize_nemochonk_pack(data)
    path = Path(data["_pfad"])
    if backup and path.is_file():
        BACKEN_FOLDER.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, BACKEN_FOLDER / (path.name + ".vor-tuner"))
    sauber = {k: v for k, v in data.items() if not k.startswith("_")}
    tmp = path.with_name(path.name + ".tmp-tuner")
    tmp.write_text(json.dumps(sauber, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return str(path)


def backen_umzug() -> int:
    """Bis 0.1.37 lagen die `.vor-tuner`-Kopien neben ihren Configs — bis zu 32 Stück. Die
    alten Kopien wandern in den Sicherungsordner; eine doppelte Kopie gewinnt die jüngere
    Fassung. Meldet, wie viele gewandert sind."""
    verschoben = 0
    try:
        BACKEN_FOLDER.mkdir(parents=True, exist_ok=True)
        quellen = [q for ordner in (DEFAULTS_FOLDER, RUN_FOLDER, INSTALL_FOLDER)
                   for q in ordner.glob("*.vor-tuner")]
    except OSError:
        return 0
    for quelle in quellen:
        ziel = BACKEN_FOLDER / quelle.name
        try:
            if not ziel.exists():
                quelle.replace(ziel)
            elif ziel.stat().st_mtime_ns < quelle.stat().st_mtime_ns:
                quelle.replace(ziel)                   # the newer copy wins
            else:
                quelle.unlink()                        # the backup keeps the older one
            verschoben += 1
        except OSError:
            pass
    return verschoben


#: Der Komponentenordner: hier richtet ein Update Pakete ein und aus. Zeigt ein Pfad in einer
#: Startdatei auf ein gelöschtes Paket, stirbt der Arbeiter mit „FileNotFoundError“ in diesem
#: Ordner (23.12.2026: das cwd der Nemochonk-Datei zeigte auf control/0.1.90, der Helfer von
#: 0.1.93 fand es nicht mehr). heal_paths schreibt solche Verweise vor dem Start um.
KOMPONENTEN = HOME / ".local/share/strata/components"
_PFADART = re.compile(r"components/(control|engine|shapes/[^/]+/engine)/([^/\"']+)")
#: the terminal folder under ~/.local/share/strata/terminal — same old-path problem as components
_TERMINALPFAD = re.compile(r"/strata/terminal/([^/\"' \t;|\n]+)")


def _neuster_ordner(order: Path, bisher: str) -> str | None:
    """Der installierte Paketordner, der zu einem gelöschten paßt: gleiche Bau-Endung, sonst
    die höchste Zahl. Für control entscheidet die active.json der Steuerung."""
    if not order.is_dir():
        return None
    if order == KOMPONENTEN / "control":
        chosen = str(_load(order / "active.json").get("folder") or "")
        return chosen if chosen and (order / chosen).is_dir() else None
    ende = bisher.split("-", 1)[1] if "-" in bisher else ""
    moeglich = [p.name for p in order.iterdir() if p.is_dir() and re.match(r"\d+\.", p.name)]
    gleich = [n for n in moeglich if (n.split("-", 1)[1] if "-" in n else "") == ende] if ende else moeglich
    pool = gleich or moeglich
    if not pool:
        return None
    return max(pool, key=lambda n: [int(z) for z in re.findall(r"\d+", n.split("-")[0])])


def form_eines_paketpfads(wert: str) -> str:
    """Der Name einer Modellform, wenn ein Pfad auf den Bau ihres Engine-Pakets zeigt und dieser
    Bau hier fehlt; sonst leer. Eine Datei in so einem Ordner gehört zum Paket und nicht zum
    Modell: was dort fehlt, ist mit dem Paket zu holen (strata_control/qwen4_move.py setzt das
    Bildprogramm auf `Path(engine ordner) / VEXE`), und heal_paths zieht den Pfad um, sobald
    das Paket da ist."""
    treffer = _PFADART.search(str(wert or ""))
    if not treffer or not treffer.group(1).startswith("shapes/"):
        return ""
    artalt, name = treffer.group(1), treffer.group(2)
    ordner = KOMPONENTEN / artalt
    if (ordner / name).is_dir() or _neuster_ordner(ordner, name):
        # Der genannte Bau ist da, oder ein anderer Bau derselben Form ist installiert — dann ist
        # die Datei wirklich weg, und heal_paths stellt den Pfad vor dem nächsten Start um.
        return ""
    return artalt.split("/")[1]


def heal_dopplungen(data: dict[str, Any]) -> list[str]:
    """Eine Flag, die mit verschiedenen Werten in args und user_args steht, einmal stehen lassen.

    user_args gewinnt: strata_control/user_args.py, `merge` ersetzt jede Gruppe in `args`, deren
    Flag der Mensch gesetzt hat, durch die seine. Fällt also die Gruppe in `args` weg, bleibt der
    Wert derselbe, und die Meldung „the same flag stands twice with different values" endet.
    Nur verschiedene Werte werden angerührt: steht derselbe Wert an beiden Stellen, ist nichts
    zu übernehmen, und die Datei bleibt, wie sie ist. Zu jeder Heilung paßt der Snapshot:
    Control vergleicht die args mit args_written; fehlt dort dieselbe Flag noch, aber nicht
    mehr in den args, liest Control „der Mensch hat sie entfernt“ und wirft sogar die
    user_args-Gruppe des Menschen weg — die eigene Angabe ginge beim nächsten Start verloren
    (25.12.2026: die Kontrolle fand --ctx 32768 nach der Heilung nicht mehr im Engine-argv).
    Darum verliert der Snapshot die Gruppe immer dann, wenn eine Flag nur noch in user_args
    steht — auch ohne frische Heilung; eine alte, un-synced hinterlassene Datei repariert
    das so beim nächsten Helfer-Start."""
    args, mine = data.get("args"), data.get("user_args")
    if not isinstance(args, list) or not isinstance(mine, list):
        return []
    werte = arguments(data)
    alle = groups(args)
    flaggen = {str(g[0]) for g in groups(mine) if g}
    fallen = [g for g in alle if g and str(g[0]) in flaggen
              and werte.get(str(g[0])) != " ".join(g[1:])]
    meldungen = [f"{g[0]}: der Wert {str(g[1]) if len(g) > 1 else ''} in args fiel weg, "
                 f"user_args gewinnt ({werte.get(str(g[0]))})" for g in fallen]
    if fallen:
        behalten = [g for g in alle if g not in fallen]
        data["args"] = [t for g in behalten for t in g]
        alle = behalten
    nur_user = {str(g[0]) for g in groups(mine) if g} - {str(g[0]) for g in alle}
    if nur_user:
        for schluessel in ("args_written", "args_derived"):
            schnapp = data.get(schluessel)
            if isinstance(schnapp, list):
                gehaltene = [g for g in groups(schnapp)
                             if not g or str(g[0]) not in nur_user]
                neu = [t for g in gehaltene for t in g]
                if neu != [str(t) for t in schnapp]:
                    data[schluessel] = neu
                    meldungen.extend(f"{g[0]}: der Snapshot {schluessel} nannte die Flag noch — "
                                     f"user_args behält sie, die Datei steht jetzt richtig"
                                     for g in groups(schnapp)
                                     if g and str(g[0]) in nur_user)
    return meldungen


def update_fix_configs(zusatz_ordner: list[str] | None = None) -> list[str]:
    """Nach dem Update: alle bekannten Startdateien auf die jetzigen Paketordner stellen.
    Nicht nur die Lauf-Config: auch Startvorgabe, gewählte Werte, Serving-Profil,
    Modellinstallation und Tuning-Ergebnis gehören zur selben Konfiguration und können
    denselben alten Paketpfad tragen (24.12.2026: die Installationsdatei von iq3_s hielt
    die Vision-Engine 0.1.73 fest, und die Modelle-Seite ließ sich beim --help-Prüfen
    genau diesen Kern schreiben). Meldet einen Satz pro geändertem Pfad; eine Config, die
    keine toten oder veralteten Verweise hat, bleibt unberührt. Die alte Fassung bleibt je
    Config im Sicherungsordner `Backup` erhalten.

    Seit dem 25.12.2026 gehen die Dateien auch über die Startordner direkt durch: eine
    Lauf-Config ohne gespeicherte Startvorgabe (eine Witwen-Datei) fehlte bisher in
    `configs()` immer — so zeigten `dsv41-131k`, `ornith-122b-131k`, `iq3_s-200k` und
    `ud-iq4_xs-v31-314k` nach dem Update auf 0.1.96 weiterhin control/0.1.92 und die
Engine 0.1.93, obwohl die Heilung das gekonnt hätte."""
    meldungen: list[str] = []
    gesehen: set[str] = set()

    def heilen(pfad: str) -> None:
        if not pfad or pfad in gesehen:
            return
        gesehen.add(pfad)
        try:
            daten = read_config(pfad)
        except (OSError, ValueError):
            return
        geändert = heal_paths(daten)
        geändert += heal_dopplungen(daten)
        geändert += heal_grenzen(daten)
        geändert += heal_chunk_kontext(daten)
        geändert += heal_foreign_flags(daten)
        geändert += heal_parallel_slots(daten)
        if not geändert:
            return
        try:
            write_config(daten)
        except OSError:
            return
        meldungen.extend(f"{Path(pfad).name}: {f} für die Datei gesetzt" for f in geändert)

    for eintrag in configs():
        heilen(str(eintrag.get("pfad") or ""))
        for nebendatei in (eintrag.get("dateien") or {}).values():
            if str(nebendatei).endswith(".json"):
                heilen(str(nebendatei))
            elif str(nebendatei).endswith(".sh"):
                meldungen.extend(f"{Path(str(nebendatei)).name}: {f} für die Datei gesetzt"
                                 for f in heal_skript(str(nebendatei)))
    # Alles, was `configs()` ausspart (Witwen-Läufe, Kopien, fremde Slugs): dieselben Ordner,
    # die Strata selbst mit Startdateien füllt. Hier heilt jede JSON: auch Witwen- und
    # Neben dateien (.tune, .choices) und Kopien können tote Paketpfade tragen — die Datei-
    # filter von `configs()` gelten hier nicht, nur Backups (.bak, .vor-) bleiben unberührt.
    def heilbar(datei: Path) -> bool:
        name = datei.name.lower()
        return (name.endswith(".json") and not name.startswith(".")
                and ".bak" not in name and ".vor-" not in name)

    for ordner in (RUN_FOLDER, DEFAULTS_FOLDER, INSTALL_FOLDER):
        if not ordner.is_dir():
            continue
        for datei in sorted(ordner.glob("*")):
            if heilbar(datei):
                heilen(str(datei))
            elif datei.name.startswith("run-") and datei.name.endswith(".sh"):
                meldungen.extend(f"{datei.name}: {f} für die Datei gesetzt"
                                 for f in heal_skript(str(datei)))
    for ordner_text in (zusatz_ordner or []):
        ordner = Path(ordner_text)
        if not ordner.is_dir():
            continue
        for datei in sorted(ordner.glob("*.json")):
            if heilbar(datei):
                heilen(str(datei))
    return meldungen


def heal_config_file(path: str) -> list[str]:
    """Repair one single start file: the whole heal chain.

    The Options-page repair button uses this: the same rules the Update-Lauf applies to
    every file (heal_paths, heal_dopplungen, heal_grenzen, heal_chunk_kontext, heal_foreign_flags)
    run on the one file the page shows; the file is written only when something changed,
    and write_config keeps the old Fassung in the Backup folder."""
    try:
        daten = read_config(path)
    except (OSError, ValueError):
        return []
    changed = heal_paths(daten) + heal_dopplungen(daten) + heal_grenzen(daten)
    changed += heal_chunk_kontext(daten) + heal_foreign_flags(daten)
    changed += heal_parallel_slots(daten)
    if not changed:
        return []
    write_config(daten)
    return changed


def _pfad_rest(match: re.Match) -> str:
    """Was im Wert nach dem Paketordner steht, z. B. `/strata-vision`. In einer Zeile mit
    Anführungszeichen oder Leerzeichen zählt nur der Teil bis zum nächsten Trenner."""
    rest = match.string[match.end():]
    for trenner in ('"', "'", " ", "\t", ";", "|", "\n"):
        rest = rest.split(trenner)[0]
    return rest.lstrip("/")


def _heal_pfad_text(text: Any, meldungen: list[str]) -> Any:
    """Jede Paket- und Terminalverweisung in einem Text auf das jetzige Paket stellen; meldet mit.

    heal_paths und heal_skript teilen sich das: dasselbe Muster läuft über JSON-Werte wie über
    die Zeilen eines Startskripts (run-*.sh)."""

    def ausweg(match: re.Match) -> str:
        artalt, name = match.group(1), match.group(2)
        ordner = KOMPONENTEN / artalt
        lebendig = (ordner / name).is_dir()
        neu = _neuster_ordner(ordner, name)
        if not neu or neu == name:
            return match.group(0)
        if lebendig:
            rest = _pfad_rest(match)
            if rest and not (ordner / neu / rest).exists():
                return match.group(0)
        meldungen.append(f"{artalt}/{name} → {artalt}/{neu}")
        return match.group(0).replace(f"/{artalt}/{name}", f"/{artalt}/{neu}")

    def terminalweg(match: re.Match) -> str:
        name = match.group(1)
        if not TERMINAL_ROOT.is_dir() or name == "current":
            return match.group(0)
        verkettet = TERMINAL_ROOT / "current"
        aktuell = verkettet.resolve().name if verkettet.is_dir() else ""
        if not aktuell or aktuell == name:
            return match.group(0)
        rest = _pfad_rest(match)
        if rest and not (TERMINAL_ROOT / aktuell / rest).exists():
            return match.group(0)
        meldungen.append(f"terminal/{name} → terminal/{aktuell}")
        return match.group(0).replace(f"/terminal/{name}", f"/terminal/{aktuell}")

    if "components/" in text:
        text = _PFADART.sub(ausweg, text)
    if "/strata/terminal/" in text:
        text = _TERMINALPFAD.sub(terminalweg, text)
    return text


def heal_skript(datei: Path | str) -> list[str]:
    """Die Paketordner eines Startskripts (run-*.sh) auf die jetzigen Pakete stellen.

    Die Skripte gehören zu derselben Modellinstallation wie die JSON-Dateien, stehen aber als
    Shellzeilen da, die kein read_config liest (27.12.2026, Benutzer: „hat er wieder die
    Versionen in den Configs nicht angepasst"): run-qwen36 hielt control 0.1.62 fest, während
    die Pakete längst 0.1.96 kannten. Dasselbe Muster wie in heal_paths zieht auch hier die
    Fassung nach vorn; die Rechte der Datei bleiben, weil nur der Text neu geschrieben wird."""
    pfad = Path(str(datei))
    try:
        text = pfad.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    meldungen: list[str] = []
    neu = _heal_pfad_text(text, meldungen)
    if not meldungen or neu == text:
        return []
    try:
        pfad.write_text(neu, encoding="utf-8")
    except OSError:
        return []
    return meldungen


def heal_paths(data: dict[str, Any]) -> list[str]:
    """Komponentenpfade der Config auf installierte Pakete stellen; meldet die geänderten Felder.

    Pfade, deren Ordner nicht mehr da sind, gehen auf das nächste passende Paket über. Seit dem
    24.12.2026 zieht die Heilung auch veraltete Pfade nach vorn: ein Pfad auf ein Paket, das
    zwar noch auf der Platte liegt, aber eine ältere Fassung ist als die neueste gleiche Bauart,
    wird umgeschrieben — eine Startdatei zeigte so monatelang auf die Engine 0.1.73, deren
    `--help` einen Segfault schreibt, während das System längst 0.1.93 installiert hatte.
    Ersetzt wird nur, wenn die neue Fassung dieselbe Datei ebenfalls hat; sonst bleibt der
    lebendige alte Pfad stehen. Die Werte bleiben variabel: wer später ein anderes Paket
    installiert, dessen Update zieht die Verweisung beim nächsten Start nach."""
    änderungen: list[str] = []

    def besuch(feld: Any) -> Any:
        if isinstance(feld, str):
            return _heal_pfad_text(feld, änderungen)
        if isinstance(feld, dict):
            for schluessel in list(feld):
                feld[schluessel] = besuch(feld[schluessel])
            return feld
        if isinstance(feld, list):
            return [besuch(wert) for wert in feld]
        return feld

    besuch(data)
    return änderungen


# --------------------------------------------------------------------------- Engine und Lauf

def _version_key(path: Path) -> tuple[int, ...]:
    """Die Versionsnummer als Zahlenfolge; 0.1.10 ist neuer als 0.1.9."""
    manifest = _load(path / "engine-component.json")
    version = str(manifest.get("version") or "")
    if not version:
        m = re.match(r"\d+(?:\.\d+)+", path.name)
        version = m.group(0) if m else ""
    return tuple(int(part) for part in re.findall(r"\d+", version))


#: Der Engine-Vorrat wird kurz gemerkt: beim Nachsehen über alle Configs wird er mehrfach gebraucht
#: (jede Config fragt nach ihrer Engine), und zwei Sekunden später ist er meist noch derselbe.
_ENGINE_VORRAT: tuple[float, list[Path]] = (0.0, [])


def engine_vorrat_vergessen() -> None:
    """Nach einem Download oder einer Löschung von Engine-Pakten: der Vorrat ist neu zu lesen,
    und mit ihm die Flag-Kenntnis dieser Engine."""
    global _ENGINE_VORRAT
    _ENGINE_VORRAT = (0.0, [])
    _FLAG_KENNTNIS.clear()


def _engine_built() -> list[Path]:
    """Die Engine-Bauten auf der Platte, neueste zuerst. Frueher lag jeder in einem Ordner
    (components/engine/<Bau>), seit den Familien-Bauten in components/shapes/<Familie>/engine/<Bau>
    — deshalb werden beide Stellen gesammelt und zusammen sortiert."""
    global _ENGINE_VORRAT
    if time.time() - _ENGINE_VORRAT[0] > 5:
        built: list[Path] = []
        if ENGINE_ROOT.is_dir():
            built += [b for b in ENGINE_ROOT.glob("*") if b.is_dir()]
        if SHAPE_ROOT.is_dir():
            built += [b for b in SHAPE_ROOT.glob("*/engine/*") if b.is_dir()]
        _ENGINE_VORRAT = (time.time(), sorted(built, key=lambda b: (_version_key(b), b.name),
                                              reverse=True))
    return _ENGINE_VORRAT[1]


def _engine_path(exe: str) -> str:
    """Die Engine-Datei zu einer Config-Referenz, aus dem eigenen Familienordner und der neuesten
    passenden Version. Ein generisches strata darf nicht als NemoChonk-Engine eingesetzt werden."""
    if not exe.startswith("component:"):
        return exe if exe and Path(exe).is_file() else ""
    name, _, program = exe[len("component:"):].partition("/")
    name, program = name.strip(), program.strip()
    if program.lower().endswith(".exe"):
        program = program[:-4]
    if not name.startswith("strata-") or "/" in program or "\\" in program:
        return ""
    if name == "strata-inkling":
        shape = "inkling2"
    elif name not in {"strata-engine", "strata-dsv41"}:
        shape = name[len("strata-"):].replace("-", "_")
    else:
        shape = ""
    for bau in _engine_built():
        manifest = _load(bau / "engine-component.json")
        ident = str(manifest.get("id") or manifest.get("name") or "")
        if name in {"strata-engine", "strata-dsv41"}:
            if bau.parent != ENGINE_ROOT:
                continue
            if ident and ident not in {"strata-engine", "strata-dsv41"}:
                continue
            if name == "strata-engine" and ident == "strata-dsv41":
                continue
        elif shape:
            if bau.parent.parent != SHAPE_ROOT / shape:
                continue
            if ident and ident != name:
                continue
        elif ident and ident != name:
            continue
        if program:
            programma = program
        else:
            programma = str(manifest.get("entrypoint") or "")
            if not programma:
                if name == "strata-dsv41" and (bau / "strata-dsv41").is_file():
                    programma = "strata-dsv41"
                elif name in {"strata-engine", "strata-q4-lite"}:
                    programma = "strata"
                else:
                    programma = name
            if name == "strata-dsv41" and (bau / "strata-dsv41").is_file():
                programma = "strata-dsv41"
        rel = Path(programma)
        if rel.is_absolute() or ".." in rel.parts:
            continue
        candidates = [bau / rel]
        if rel.suffix.lower() != ".exe":
            candidates.append(bau / (programma + ".exe"))
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return ""


def model_family(data: dict[str, Any], exe: str = "", path: str = "") -> str:
    """Die feinere Modellfamilie für die Reasoning-Regeln.

    Maßgeblich ist die **Startdatei**: Qwen4, Inkling und Nemotron haben je eine eigene Engine und
    damit eigene Reasoning-Stufen. Ist eine genannt, entscheidet allein sie (21.12.2026: die
    `iq3_s`-Vorlage sieht aus wie eine Qwen4-Vorlage, läuft aber mit `component:strata-engine`).
    Nur wenn die Config keine Startdatei nennt, hilft die Namenssuche weiter.
    """
    exe = str(exe or data.get("exe") or "")
    # Die Architektur der Datei entscheidet zuerst: `qwen35moe` läuft im q36-Zweig der allgemeinen
    # Engine (src/qwen35/q36_engine.cu) und hat dort einen eigenen, schmalen Parse-Block — die
    # Startdatei `component:strata-engine` wäre dagegen zu allgemein (0.1.71).
    if str((data or {}).get("arch") or "").strip().casefold() == "qwen35moe":
        return "qwen36"
    template = catalog.template_for(exe)
    if template is not None:
        return template.model_family
    texte = " ".join(str(data.get(field) or "") for field in
                     ("model_name", "model", "family", "pack", "profil", "arch", "engine"))
    text = f"{texte} {exe} {path}".lower()
    if "nemochonk" in text or "mistral 5 nano" in text or "mistral-5-nano" in text \
            or _ncx_program(data):
        return "nemochonk"
    if "inkling" in text or "strata-inkling" in text:
        return "inkling2"
    if re.search(r"qwen\s*4|qwen4|q4[-_ ]?lite|strata-q4", text):
        return "qwen4"
    if "glimmer" in text or "muse" in text:
        return "glimmer"
    if "ling32" in text or "ling-3.2" in text or "ling 3.2" in text:
        return "ling32"
    if "hy4" in text or "hy-4" in text:
        return "hy4"
    if "deepseek" in text or "dsv41" in text or "dsv-41" in text:
        return "dsv41"
    if "qwen" in text:
        return "qwen3"
    return ""


def _family(exe: str, path: str = "", data: dict[str, Any] | None = None) -> str:
    """Zu welcher Familie diese Engine gehört. Der Name steht in exe, im Pfad und — bei den
    DeepSeek-Paketen — im Modellnamen; alles andere läuft unter dem alten Namen qwen. An anderen
    Stellen wird nur der Modellname gegeben, dann fällt die DeepSeek-Auskunft weg."""
    text = f"{exe} {path}".lower()
    for name in ("nemochonk", "dsv41", "ling32", "hy4"):
        if name in text:
            return name
    if "inkling" in text:
        return "inkling2"
    if "glimmer" in text or "muse" in text:
        # Beide Programmnamen gehören zur Familie (serve/muse_kind.py::EXE_PREFIXES).
        return "glimmer"
    if "deepseek" in str((data or {}).get("model_name", "")).lower():
        return "dsv41"
    return "qwen"


def engine_info(data: dict[str, Any]) -> dict[str, Any]:
    """Woher die Engine kommt, welche Version, welches Backend und ob das Bildprogramm dabei ist."""
    exe = str(data.get("exe") or "")
    path = _engine_path(exe)
    version = ""
    backend = str(data.get("backend") or "").strip().lower()
    if path:
        version = Path(path).parent.name
        if not backend:
            m = re.search(r"-(cuda|hip|sycl|metal)-", version) or re.search(r"-(cuda|hip|sycl|metal)", version)
            backend = (m.group(1) if m else "")
    family = _family(exe, path, data)
    fine = model_family(data, exe, path)
    if fine == "inkling2":
        family = "inkling2"
    elif fine in ("nemochonk", "dsv41", "glimmer", "ling32", "hy4"):
        family = fine
    elif fine in ("qwen3", "qwen4", "qwen36"):
        family = "qwen"
    args = arguments(data)
    return {"pfad": path, "version": version, "backend": backend, "familie": family,
            "modellfamilie": fine,
            "vision_programm": bool(data.get("vision")), "args": args, "env": environment(data)}


def _core_sperren():
    """Vorlagen für Kindprozesse, die abstürzen dürfen (Engine-`--help`): ohne diese Zeile
    landet jeder Segfault als ~128 MB großer Kern in /var/lib/systemd/coredump. Auf Windows
    gibt es resource nicht; dort ist die Vorlage None und ändert nichts."""
    try:
        import resource
    except ImportError:
        return None

    def kind() -> None:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return kind


#: Die Flag-Kenntnis je Engine bleibt stehen: der Hilfetext-Probelauf kostet Sekunden, und eine
#: Engine tauscht sich höchstens bei einem Update. engine_vorrat_vergessen() wirft sie weg.
_FLAG_KENNTNIS: dict[str, tuple[float, frozenset[str]]] = {}
FLAG_ALT = 300.0


def flags_of_engine(path: str) -> frozenset[str]:
    """Die Flags, die diese Engine annimmt. Der Hilfetext bricht bei der Qwen-Engine mit einem
    Segfault ab und nennt längst nicht alles, deshalb wird er mit der Inventur aus dem Quelltext
    zusammengeführt, wenn sie vorhanden ist. Der Absturz schreibt keinen Kern mehr: eine
    128-MB-Core-Datei je Seitenaufruf warre die Protokollseite mit systemd-Meldungen zu.
    Gefragt wird die Engine höchstens einmal je Viertelstunde."""
    global _FLAG_KENNTNIS
    merke = str(path or "")
    vorrat = _FLAG_KENNTNIS.get(merke)
    if vorrat and time.time() - vorrat[0] < FLAG_ALT:
        return vorrat[1]
    off_help: set[str] = set()
    if path and Path(path).is_file():
        try:
            proc = subprocess.run([path, "--help"], capture_output=True, text=True, timeout=30,
                                  preexec_fn=_core_sperren())
            text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
            off_help = set(re.findall(r"^\s+(--[a-z0-9-]+)", text, re.MULTILINE))
            # Die Form-Engines (glimmer, inkling2, nemochonk, ling32, hy4) nennen ihre Schalter in
            # der Aufrufzeile, immer in Klammern: `[--mmproj PATH]`. Die Zeilenanfang-Regel alone
            # ließe sie alle weg (28.12.2026: die Glimmer-Hilfsseite auf diesem Rechner, 18 Zeilen,
            # keine einzige Beschreibung). Nur wenn die Hilfsseite aus der Aufrufzeile besteht,
            # wird deshalb breit gelesen — die Qwen-Engine mit ihren Beschreibungszeilen bleibt
            # bei der strengen Regel.
            if "Usage:" in text and not re.search(r"^\s+--[a-z0-9-]+\s+\S", text, re.MULTILINE):
                off_help |= set(re.findall(r"--[a-z][a-z0-9-]*", text))
        except (OSError, subprocess.SubprocessError):
            off_help = set()
    extra = inventur_flags(inventur_reihe(path))
    ergebnis = frozenset(off_help | extra) if (off_help | extra) else frozenset()
    _FLAG_KENNTNIS[merke] = (time.time(), ergebnis)
    return ergebnis


_HILFS_TEXT: dict[str, tuple[float, str]] = {}


def engine_help(path: str) -> str:
    """The help text of the engine that stands at this path, read from the binary itself.

    Cached like flags_of_engine(); empty when no engine file is there."""
    merke = str(path or "")
    if not merke:
        return ""
    vorrat = _HILFS_TEXT.get(merke)
    if vorrat and time.time() - vorrat[0] < FLAG_ALT:
        return vorrat[1]
    text = ""
    if Path(merke).is_file():
        try:
            proc = subprocess.run([merke, "--help"], capture_output=True, text=True, timeout=30,
                                  preexec_fn=_core_sperren())
            text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        except (OSError, subprocess.SubprocessError):
            text = ""
    _HILFS_TEXT[merke] = (time.time(), text)
    return text


def kv_resident_floor(data: dict[str, Any]) -> int:
    """The lower bound of `--kv-resident`, as this engine writes it in its own help line.

    The bound moved with 0.1.100: the q4_lite build of that state says "(min 4096;
    STRATA_KV_RESIDENT_MIN=N overrides)" while the general engine 0.1.97 still says
    "(min 20480)" — reading the line keeps one Tuner honest for engines of several ages.
    `STRATA_KV_RESIDENT_MIN` in the config's environment lifts the bound when the engine
    names it. Without a help line the fallback is 20480, the rule read on 25.12.2026."""
    hilfe = engine_help(str((engine_info(data) or {}).get("pfad") or ""))
    zeile = next((z for z in hilfe.splitlines() if re.match(r"\s*--kv-resident\b", z)), "")
    treffer = re.search(r"\bmin\s+(\d+)", zeile)
    boden = int(treffer.group(1)) if treffer else 20480
    umgebung = (data or {}).get("env")
    if treffer and "STRATA_KV_RESIDENT_MIN" in zeile and isinstance(umgebung, dict):
        gesetzt = str(umgebung.get("STRATA_KV_RESIDENT_MIN") or "").strip()
        if gesetzt.isdigit():
            boden = int(gesetzt)
    return boden


_INVENTUR: dict[str, Any] | None = None


def inventur() -> dict[str, Any]:
    """Die Inventur aus dem Quelltext (data/inventur.json): eine Reihe pro Engine, dazu die
    Liste der gelesenen Engine-Hilfetexte. None, wenn die Datei fehlt."""
    global _INVENTUR
    if _INVENTUR is None:
        pfad = Path(__file__).resolve().parent / "data" / "inventur.json"
        try:
            gel = json.loads(pfad.read_text(encoding="utf-8"))
            _INVENTUR = gel if isinstance(gel, dict) else {}
        except (OSError, ValueError):
            _INVENTUR = {}
    return _INVENTUR


def inventur_reihe(path: str) -> str:
    """Der Name der Inventur-Reihe, die zu diesem Engine-Pfad gehört ('', wenn keine passt).

    Die `engines`-Liste der Inventur nennt Pfad, Bau und Familie jeder Engine, deren Hilfetext
    gelesen ist; die Familie sagt, welche Quelle die Schalter beschreibt: „“ ist die allgemeine
    Engine (ihre Reihe heißt „qwen“), eine Form-Engine heißt nach ihrer Form. Hilft die Liste
    nicht, nimmt der Pfad selbst die Form-Engine beim Ordner `shapes/<name>`.

    Bis 0.1.70 wurden alle Reihen zusammen genommen: damit kannte jede Engine die Schalter jeder
    andern, und die Optionsseite einer q36-Datei zeigte die MoE-Schalter der allgemeinen Engine,
    die der q36-Zweig beim Start selbst verwirft („ignoring … not an option of this engine“)."""
    data = inventur()
    wenn = str(path or "")
    if not wenn:
        return ""
    eigen = str(Path(wenn).expanduser())
    for eintrag in data.get("engines") or ():
        if not isinstance(eintrag, dict):
            continue
        genannt = str(eintrag.get("path") or "")
        if not genannt:
            continue
        fremd = str(Path(genannt).expanduser())
        genau = fremd == eigen
        # dieselbe Bauart in einer andern Fassung:components/…/<bau>/<name>
        gleich = (Path(fremd).name == Path(eigen).name
                  and bool(str(eintrag.get("build") or "")) and str(eintrag["build"]) in eigen)
        if genau or gleich:
            return str(eintrag.get("family") or "") or "qwen"
    for teil in eigen.replace("\\", "/").split("/"):        # components/shapes/<form>/engine/…
        if teil in data and isinstance(data[teil], dict):
            return teil
    return ""


def inventur_flags(reihe: str) -> frozenset[str]:
    """Die Schalter einer Inventur-Reihe, die die Quelle annimmt (ohne die verworfenen)."""
    entries = inventur().get(reihe or "")
    if not isinstance(entries, dict):
        return frozenset()
    return frozenset(flag for flag, e in entries.items()
                     if isinstance(e, dict) and e.get("accepted_by_source") and not e.get("not_taken"))


def q36_flags() -> frozenset[str]:
    """The switches of the q36 branch, as its parse block names them (inventory row "q36").

    `--kv` is missing from the source inventory but belongs: the installed engine's own
    q36 start banner reads "K / V cache --kv fp4 (q4_0, rotated)" (binary string of
    0.1.97, and the live log of a q36 start), and --kv never appears in the branch's
    "ignoring ... (not an option of this engine)" lines — the family switch hands it
    the KV variant. Without it the check page wrongly said "this engine version does
    not name --kv" for every q36 Config (2026-12-30)."""
    kenn = inventur_flags("q36")
    if not kenn:
        return kenn
    return kenn | {"--kv"}


def akzeptierte_flags(data: dict[str, Any]) -> frozenset[str]:
    """Die Schalter, die dieser Configs Engine-Zweig annimmt — nicht die der Datei nach ihrem
    Namen, sondern nach dem Zweig, den sie beim Start tatsächlich spricht.

    Der q36-Zweig (Architektur `qwen35moe`, siehe `q36_pfad`) hat einen eigenen, schmalen
    Parse-Block in `src/qwen35/q36_engine.cu`; er läuft mit derselben Engine-Datei wie die
    allgemeine Qwen-Engine, nimmt aber ganz andere Schalter. Alles andre nach der Engine-Datei."""
    if q36_pfad(data):
        kenn = q36_flags()
        if kenn:
            return kenn
    info = engine_info(data or {})
    return flags_of_engine(str(info.get("pfad") or ""))


def akzeptierte_umgebung(data: dict[str, Any]) -> frozenset[str]:
    """Die Umgebungsvariaten, die dieser Engine-Zweig liest — eine leere Menge, wenn die Quelle
    das nicht hergibt und die Optionen deshalb nicht gegengehalten werden können.

    Nur der q36-Zweig gibt das her (seine Inventur-Reihe `q36_umgebung`, gelesen aus
    `src/qwen35/q36_engine.cu`): er liest ausschließlich `STRATA_Q36_*` und drei gemeinsame
    Variaten, die 11 Umgebungszeilen der allgemeinen Qwen-Engine tun dort nichts."""
    if not q36_pfad(data):
        return frozenset()
    gelesen = inventur().get("q36_umgebung")
    if not isinstance(gelesen, list):
        return frozenset()
    return frozenset(str(e.get("name")) for e in gelesen if isinstance(e, dict) and e.get("name"))


def akzeptierte_reihe(data: dict[str, Any]) -> str:
    """Der Name der Inventur-Reihe, die zu diesem Lauf passt — dasselbe Muster wie
    `akzeptierte_flags`, nur als Name (leer, wenn keine Reihe bekannt ist)."""
    if q36_pfad(data):
        return "q36"
    info = engine_info(data or {})
    return inventur_reihe(str(info.get("pfad") or ""))


def config_schluessel_reihe() -> dict[str, dict]:
    """Die Config-Schlüssel der Steuerung, die beim Start Schalter der Engine schreiben (Inventur-
    Reihe `config_schluessel`). Ein leerer Wörterbuch heißt: die Steuerung ist ungelesen, also
    weiß niemand Bescheid — dann hält die Prüfstelle diese Zeilen nicht gegen die Engine."""
    reihe = inventur().get("config_schluessel")
    if not isinstance(reihe, dict):
        return {}
    return {str(name): eintrag for name, eintrag in reihe.items() if isinstance(eintrag, dict)}


def config_fahnen(schluessel: str) -> list[dict]:
    """Die Engine-Schalter, die dieser Config-Schlüssel beim Start schreibt — mit den Wertformen,
    die die Steuerung dafür nennt. Leere Liste heißt: kein Engine-Schalter (der Schlüssel handelt
    selbst im Server) oder die Steuerung ist ungelesen."""
    eintrag = config_schluessel_reihe().get(str(schluessel or ""))
    if not eintrag:
        return []
    return [f for f in (eintrag.get("flags") or []) if isinstance(f, dict) and f.get("flag")]


def fahne_nutzt(data: dict[str, Any], fahne: dict[str, Any]) -> bool:
    """Ob dieser Schalter in diesem Lauf ankommt — das Schalterwort und die Wertform zusammen.

    Der q36-Zweig nimmt `--mtp` nur als Zahl der Entwürfe und verwirft die Ordner-Angabe der
    Steuerung selbst („ignoring --mtp … this family's MTP is the GGUF's own block“,
    src/qwen35/q36_engine.cu:3758, gemerkt als `wertform_ablehnung` in seiner Inventurreihe).
    Dasselbe Wort in anderer Form ist dort also kein Platz, den die Config erreichen kann."""
    flag = str(fahne.get("flag") or "")
    if not flag:
        return False
    kenn = akzeptierte_flags(data or {})
    if kenn and flag not in kenn:
        return False
    if not kenn:
        return False          # keine Schalter bekannt: nichts behaupten
    forms = {str(f) for f in (fahne.get("wertformen") or []) if f}
    if not forms:
        return True           # die Quelle nennt keine Form: nur das Wort hält die Prüfung
    reihe = inventur().get(akzeptierte_reihe(data or {})) or {}
    eintrag = reihe.get(flag) if isinstance(reihe, dict) else None
    if isinstance(eintrag, dict) and eintrag.get("wertform_ablehnung"):
        return "zahl" in forms
    return True


# ------------------------------------------------------------------- Startbarkeits-Prüfung
#: Flags, deren Wert ein Pfad auf der Platte ist. Die Prüfung schaut, ob die Datei da ist, und
#: nennt die Größe, die beim Start gelesen werden will.
PFAD_FLAGS: tuple[str, ...] = (
    "--native", "--ple-gguf", "--pack", "--mtp", "--draft-model", "--expert-profile",
    "--mtp-draft-vocab", "--tokenizer", "--mmproj", "--shared-expert-arena",
)

#: Regeln, die die Engine beim Start selbst anstellt. Jede Regel nennt die Stelle, die sie belegt:
#: eine Meldung aus dem Engine-Protokoll oder eine Zeile im Hilfetext der Engine. Eine Regel ohne
#: solche Stelle gehört nicht hierhin — der Tuner erfindet keine Engine-Regeln.
START_REGELN: tuple[dict[str, Any], ...] = (
    {
        "wenn": "--resident-cpu-experts",
        "brauch": ("--mmap-experts", "--resident-experts"),
        "any": True,
        "und": ("--expert-profile",),
        "text": "--resident-cpu-experts requires --mmap-experts and a static --expert-profile "
                "(--resident-experts is the setup's shorthand for both)",
        "quelle": "engine 0.1.93 and 0.1.94 wrote this in the engine log, 7 times on 24.12.2026; "
                  "--help names --resident-experts as '--mmap-experts --resident-cpu-experts'",
    },
    {
        "wenn": "--draft",
        "wert_ist": ("dflash2",),
        "brauch": ("--draft-model",),
        "text": "--draft dflash2 needs --draft-model PACK",
        "quelle": "--help of engine 0.1.94: 'the draft source (default mtp); dflash2 needs "
                  "--draft-model PACK'",
    },
    {
        "wenn": "--prefill",
        "brauch": ("--native",),
        "text": "--prefill needs --native",
        "quelle": "--help of engine 0.1.94: '--prefill CHUNK ... (needs --native)'",
    },
    {
        "wenn": "--batch-mtp",
        "brauch": ("--mtp", "--spec"),
        "text": "--batch-mtp needs --mtp and --spec",
        "quelle": "--help of engine 0.1.94: '--batch-mtp --batch (opt-in, needs --mtp and --spec)'",
    },
    {
        "wenn": "--prompt-cache-tail",
        "brauch": ("--prompt-cache", "--prompt-cache-every"),
        "text": "--prompt-cache-tail requires --prompt-cache and --prompt-cache-every > 0",
        "quelle": "--help of engine 0.1.94: '--prompt-cache-tail ... (requires --prompt-cache "
                  "and --prompt-cache-every > 0)'",
    },
    {
        "wenn": "--native-ple-key",
        "brauch": ("--native-dense-gguf",),
        "text": "--native-ple-key requires --native-dense-gguf",
        "quelle": "--help of engine 0.1.94",
    },
    {
        "wenn": "--native-head-gguf",
        "brauch": ("--stream-token",),
        "text": "--native-head-gguf requires --stream-token",
        "quelle": "--help of engine 0.1.94",
    },
)

#: Zahlen, die die Engine an einer Stelle nicht annimmt. Wieder mit der Stelle, die sie nennt.
START_GRENZEN: tuple[dict[str, Any], ...] = (
    {
        "flag": "--kv-resident",
        "boden": kv_resident_floor,
        "prüfung": lambda value, boden: 0 < value < boden,
        "heilung": lambda value: 32768,
        "text": "--kv-resident takes 0 or at least {boden} cells",
        "quelle": "the engine's own help line, read at the installed build: 0.1.94 and the "
                  "q4_lite builds 0.1.89 and 0.1.93 say '--kv-resident N ... (min 20480)' "
                  "(read 25.12.2026), the q4_lite build 0.1.100 says '(min 4096; "
                  "STRATA_KV_RESIDENT_MIN=N overrides)'; this PC's other configs serve with 32768",
    },
    {
        "flag": "--logits-stride",
        "prüfung": lambda value, boden: value > 1,
        "mit": ("--max-new", 1),
        "text": "--logits-stride N with N > 1 requires --max-new 1",
        "quelle": "--help of engine 0.1.94: '--logits-stride N ... N>1 requires --max-new 1'",
    },
)


def heal_grenzen(data: dict[str, Any]) -> list[str]:
    """Zahlen, die die Engine an ihrer Stelle nicht annimmt, auf den erlaubten Wert stellen.

    Zu jeder Grenze in START_GRENZEN steht die `heilung`: Sie macht aus dem abgelehnten Wert
    den bewährten — bei `--kv-resident` seit 29.12.2026 das 32768, mit dem alle andern Configs
    dieses Rechners dienen (die Engine nimmt 0 oder ab 20480; der kleinste erlaubte Wert 20480
    war zu knapp gemessen, Benutzer: „den KV-Cache für alle Qwen-Modelle hochsetzen“).
    Am 27.12.2026 schrieb der Q8-Lauf `--kv-resident 4096` (und die Steuerung vorher 16384),
    obwohl die Engine 0 oder ab 20480 nimmt — das Modell ließ sich nicht starten. Die Werte
    bleiben in allen vier Arg-Listen konsistent, damit Control den Snapshot nicht als vom
    Menschen entfernt liest (derselbe Grund wie bei heal_dopplungen)."""
    meldungen: list[str] = []
    werte = arguments(data)
    for grenze in START_GRENZEN:
        heilung = grenze.get("heilung")
        if not heilung:
            continue
        flag = str(grenze["flag"])
        text = str(werte.get(flag) or "").split()
        if not text:
            continue
        try:
            zahl = number_value(text[0])
        except (TypeError, ValueError):
            continue
        boden = grenze["boden"](data) if grenze.get("boden") else 0
        if not isinstance(zahl, (int, float)) or not grenze["prüfung"](zahl, boden):
            continue
        neu = str(heilung(zahl))
        geändert = False
        for schluessel in ("args", "user_args", "args_written", "args_derived"):
            liste = data.get(schluessel)
            if not isinstance(liste, list):
                continue
            gruppen = groups(liste)
            if not any(g and str(g[0]) == flag for g in gruppen):
                continue
            neu_flach = [str(t) for g in gruppen
                         for t in ([flag, neu] if g and str(g[0]) == flag else g)]
            if neu_flach != [str(t) for t in liste]:
                data[schluessel] = neu_flach
                geändert = True
        if geändert:
            meldungen.append(f"{flag}: der Wert {zahl} steht unter der Engine-Grenze — "
                             f"auf {neu} gesetzt ("
                             + str(grenze["text"]).replace("{boden}", str(boden)) + ")")
    return meldungen


def q36_pfad(data: dict[str, Any]) -> bool:
    """Läuft diese Config im q36-Zweig der allgemeinen Engine? Stratas Familien-Schalter in
    `generate.cpp` entscheidet allein nach der GGUF-Architektur `qwen35moe` um in
    `src/qwen35/q36_engine.cu` (Zeile 2942) — dasselbe Signal, nicht die Modellfamilie
    (2.1.2027). q36 hat einen eigenen, schmalen Parse-Block und eine eigene Chunk-Grenze."""
    return str((data or {}).get("arch") or "").strip().casefold() == "qwen35moe"


def gguf_kopf(pfad: str, schlüssel: tuple[str, ...]) -> dict[str, Any]:
    """Ein paar Zahlen aus dem GGUF-Kopf, ohne die Tensorliste zu lesen.

    Nur Zahlen (und Zahlenfelder) werden geholt; Texte und Felder bleiben leer. Eine nicht lesbare
    Datei gibt eine leere Menge. Gelesen wird bis zum ersten unbekannten Schalter, nicht der ganze
    Kopf — der GGUF-Kopf vor der Tensorliste ist klein (Ornith 1.5 35B: 49 Paare, 29,2 GB Datei)."""
    ergebnis: dict[str, Any] = {}
    gewollt = set(schlüssel)
    try:
        with open(pfad, "rb") as datei:
            if datei.read(4) != b"GGUF":
                return {}
            version = struct.unpack("<I", datei.read(4)[0:4])[0]

            def text() -> str:
                laenge = struct.unpack("<Q" if version >= 3 else "<I", datei.read(8 if version >= 3 else 4))[0]
                if laenge > 1_000_000:                   # ein gelesener Quatsch darf kein Speicher holen
                    raise ValueError(f"zu lange Zeichenkette im GGUF-Kopf: {laenge}")
                return datei.read(laenge).decode("utf-8", "replace")

            datei.read(8 if version >= 3 else 4)           # nur die Tensoranzahl; die Paaranzahl folgt
            paare = struct.unpack("<Q" if version >= 3 else "<I", datei.read(8 if version >= 3 else 4))[0]
            form = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f",
                    7: "<?", 9: "<Q", 10: "<d"}
            groesse = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 9: 8, 10: 8}
            for _ in range(paare):
                schluessel = text()
                art = struct.unpack("<I", datei.read(4))[0]
                if art == 8:                                   # Zeichenkette
                    wert: Any = text()
                elif art == 9:                                 # Feld: Art, Anzahl, Werte
                    unter = struct.unpack("<I", datei.read(4))[0]
                    anzahl = struct.unpack("<Q", datei.read(8))[0]
                    if schluessel in gewollt and unter in form:
                        wert = list(struct.unpack(form[unter] * anzahl,
                                                  datei.read(groesse[unter] * anzahl)))
                    elif unter == 8:
                        wert = [text() for _ in range(anzahl)]
                    else:
                        datei.read(groesse.get(unter, 0) * anzahl)
                        wert = None
                elif art in form:
                    wert = struct.unpack(form[art], datei.read(groesse[art]))[0]
                else:
                    break
                if schluessel in gewollt and wert is not None:
                    ergebnis[schluessel] = wert
            return ergebnis
    except (OSError, ValueError, struct.error):
        return ergebnis


def q36_kontext_speicher(data: dict[str, Any]) -> dict[str, Any] | None:
    """Was der eingestellte Kontext eines q36-Laufs an Grafikspeicher will, so wie der q36-Zweig
    ihn zuteilt — oder None, wenn das Modell nicht zu lesen ist.

    Der q36-Zweig teilt den K/V-Speicher in FP32 zu (`src/qwen35/q36_engine.cu:1455`):
    `n_head_kv * head_dim * 2 * 4` Bytes je Schicht und Zelle, für die vollen
    Aufmerkschichten (eine von je `full_attention_interval`) und den MTP-Baustein dazu. Dazu
    holt sich der Prompt-Pfad fp16-Abschriften je Zelle (:3830 `kv_shared = 5120`). q36 kennt
    keinen halbierten K/V-Speicher (`--kv`) und kein Nachladen in den Arbeitsspeicher
    (`--kv-resident`): was hier steht, muss auf die Karte.

    Die Schlüssel kommen aus dem GGUF selbst (Ornith 1.5 35B A3B Q6_K auf diesem Rechner:
    41 Schichten, volle Aufmerkschicht jede vierte, zwei KV-Köpfe zu 256, ein MTP-Baustein,
    262144 Zellen trainiert)."""
    modell = ""
    werte = arguments(data)
    for schluessel in ("--native", "--model", "--pack"):
        text = str(werte.get(schluessel) or "").split()
        if text and Path(text[0]).is_file():
            modell = text[0]
            break
    if not modell:
        return None
    arch = str((data or {}).get("arch") or "").strip().casefold()
    maß = gguf_kopf(modell, (f"{arch}.block_count", f"{arch}.attention.head_count_kv",
                             f"{arch}.attention.key_length", f"{arch}.full_attention_interval",
                             f"{arch}.nextn_predict_layers", f"{arch}.context_length",
                             f"{arch}.attention.value_length"))
    schichten = maß.get(f"{arch}.block_count")
    köpfe = maß.get(f"{arch}.attention.head_count_kv")
    maße = maß.get(f"{arch}.attention.key_length") or maß.get(f"{arch}.attention.value_length")
    if not (isinstance(schichten, int) and isinstance(köpfe, int) and isinstance(maße, int)):
        return None
    interval = maß.get(f"{arch}.full_attention_interval") or 1
    volle = sum(1 for laufbahn in range(schichten) if (laufbahn + 1) % int(interval or 1) == 0)
    volle = volle + int(maß.get(f"{arch}.nextn_predict_layers") or 0)
    je_zelle = int(köpfe) * int(maße) * 2 * 4 * volle + 5120
    zellen = _arg_zahl(werte, "--max-context", "--ctx")
    räume = int(werte.get("--batch") or werte.get("--slots") or 0) or 1
    return {"je_zelle": je_zelle, "zellen": zellen, "schichten": volle,
            "trainiert": int(maß.get(f"{arch}.context_length") or 0),
            "sessions": räume, "bytes": je_zelle * zellen * räume, "datei": modell}


def _arg_zahl(args: dict[str, str], *flags: str) -> int:
    """Die erste Zahl dieser Schalter (0, wenn keiner gesetzt ist oder er kein Zahlwort trägt —
    `auto` und `auto:32768` rechnet die Engine selbst aus)."""
    for flag in flags:
        wort = str(args.get(flag) or "").split()
        if not wort:
            continue
        try:
            return int(number_value(wort[0]))
        except (TypeError, ValueError):
            return 0
    return 0


def heal_chunk_kontext(data: dict[str, Any]) -> list[str]:
    """Die Zahlengrenzen des q36-Zweigs, die sonst mit „bad --chunk / --max-context" und
    Exit-Code 2 abbrechen (src/qwen35/q36_engine.cu:3794-3795):

    - `--chunk` (bei q36 auch `--prefill`) nimmt nur Werte bis 4096; ein größerer Chunk wird
      auf 4096 gesetzt.
    - `--mtp` nimmt 0 bis 7 Entwürfe; ein größerer Wert rückt auf 7.

    Die Werte bleiben in allen Arg-Listen konsistent (wie bei `heal_grenzen`), damit Control den
    Schnappschuss nicht als Handänderung liest. Die Grenzen gelten nur im q36-Zweig (Architektur
    qwen35moe); jede andere Engine bleibt unangetastet. Eine Regel für ein Vielfaches des Chunks
    gibt es nicht: die Quelle nennt sie nicht, und ein Kontext, der nicht auf den Chunk passt,
    läuft beim Start durch (2.1.2027 mit 40960 und 8192/45012)."""
    werte = arguments(data)
    if not q36_pfad(data):
        return []
    meldungen: list[str] = []

    def setze(flag: str, neu: str) -> None:
        """Ein Flag in allen Arg-Listen auf `neu` setzen."""
        for schluessel in ("args", "user_args", "args_written", "args_derived"):
            liste = data.get(schluessel)
            if not isinstance(liste, list):
                continue
            gruppen = groups(liste)
            if not any(g and str(g[0]) == flag for g in gruppen):
                continue
            neu_flach = [str(t) for g in gruppen
                         for t in ([flag, neu] if g and str(g[0]) == flag else g)]
            if neu_flach != [str(t) for t in liste]:
                data[schluessel] = neu_flach

    schachtel = _arg_zahl(werte, "--chunk", "--prefill")
    if schachtel > 4096:
        setze("--chunk" if "--chunk" in werte else "--prefill", "4096")
        meldungen.append(f"der q36-Chunk {schachtel} steht über der Grenze "
                         f"(src/qwen35/q36_engine.cu:3795: chunk > 4096) — auf 4096 gesetzt")
    entwurf = _arg_zahl(werte, "--mtp")
    if entwurf > 7:
        setze("--mtp", "7")
        meldungen.append(f"--mtp {entwurf} nimmt der q36-Zweig nicht "
                         f"(src/qwen35/q36_engine.cu:3794: --mtp takes 0 .. 7 drafts) — auf 7 gesetzt")
    return meldungen


#: Every engine switch of the catalogue, all families — the family rule of heal_foreign_flags
#: works on these names.
ALL_ENGINE_FLAGS = frozenset(o.name for o in catalog.ALL_ITEMS_OPTS
                             if o.name.startswith("--") and o.class_name == "engine")


def heal_foreign_flags(data: dict[str, Any]) -> list[str]:
    """Remove from the Arg-Lists the switches that do not belong to this model family's engine.

    Two rules:

    - Family-foreign: a catalogue engine switch that is not in the option palette of the
      Config's Template (2026-12-30: the Mistral 5 nano starts carried the Qwen-only
      --vram-elastic and --conversation-cache-min-free-mib, and the check page warned
      about them without any way to repair it).
    - q4: the q4exp compile names a narrower set than the palette (control 0.1.99
      qwen4_family.py: ENGINE_FILE_FLAGS hands it --native, --ple-gguf, --mtp, --vision,
      --loop-*; the engine rejects a flag it does not know), so a palette switch the
      installed q4 binary does not name is removed as well.

    A switch that fits the family but only this engine version lacks (an older Qwen
    engine) stays: that is a version question, not a wrong entry. Only catalogue names
    are touched, so a flag the --help merely did not list, and every unknown entry,
    stay untouched."""
    template = catalog.template_for(str((data or {}).get("exe") or ""))
    if not template:
        return []
    fein = model_family(data)
    palette = {o.name for o in catalog.options_for_template(template.start_file, fein)}
    foreign = {f for f in ALL_ENGINE_FLAGS if f not in palette}
    if fein == "qwen4":
        annimmt = akzeptierte_flags(data)
        if annimmt:
            foreign |= {f for f in palette if f.startswith("--") and f not in annimmt}
    if not foreign:
        return []
    meldungen: list[str] = []
    for schluessel in ("args", "user_args", "args_written", "args_derived"):
        liste = data.get(schluessel)
        if not isinstance(liste, list):
            continue
        gruppen = groups(liste)
        found = {str(g[0]) for g in gruppen
                 if g and str(g[0]).startswith("--") and str(g[0]) in foreign}
        if not found:
            continue
        data[schluessel] = [str(t) for g in gruppen
                            if not (g and str(g[0]) in found) for t in g]
        meldungen.append(f"{', '.join(sorted(found))}: this engine does not name "
                         f"{'them' if len(found) > 1 else 'it'} — removed from {schluessel}")
    return meldungen


def _parallel_slots(data: dict[str, Any], werte: dict[str, str]) -> int:
    """How many chats run at once, as Control 0.1.100 reads that number.

    Control 0.1.100 (serve/nemochonk_kind.py:601-634) reads the number from a `--parallel` or
    `--batch` group in the manual arguments, from the saved start line, or from the key
    `parallel`; 0.1.99 had PARALLEL_CHOICES = (1,) and could not ask for more."""
    slots = 0
    for name in ("--parallel", "--batch"):
        try:
            slots = max(slots, int(str(werte.get(name) or "").split()[0]))
        except (ValueError, IndexError, TypeError, AttributeError):
            continue
    if slots < 2:
        try:
            slots = max(slots, int(str((data or {}).get("parallel") or 0)))
        except (ValueError, TypeError):
            pass
    return slots


def _nemo_multi_card(data: dict[str, Any], werte: dict[str, str]) -> bool:
    """Whether this start puts more than one card to work, as the Control checks it.

    Control 0.1.100 (serve/nemochonk_kind.py:620-626) looks at the peer switches, at a `--gpus`
    group with anything but exactly one value of \"1\" (--gpus names the index of the card, not
    the number of cards, so `--gpus 0` counts as more than one too) and at a `--gpu-ids` group
    whose value is not a single number; the keys `gpu` and `gpus` of the start file as well."""
    for name in ("--peer-device", "--peer-pool", "--peer-auto"):
        if name in werte:
            return True
    gpus = [str(v) for v in str(werte.get("--gpus") or "").split()]
    if gpus and gpus != ["1"]:
        return True
    ids = [str(v) for v in str(werte.get("--gpu-ids") or "").split()]
    if ids and (len(ids) != 1 or not ids[0].isdigit()):
        return True
    for schluessel in ("gpu", "gpus"):
        raw = (data or {}).get(schluessel)
        if isinstance(raw, (list, tuple)):
            if len([v for v in raw if str(v).strip()]) > 1:
                return True
        elif len([v for v in str(raw or "").replace(",", " ").split()]) > 1:
            return True
    return bool(str(werte.get("--gpu-roles") or "").strip())


def heal_parallel_slots(data: dict[str, Any]) -> list[str]:
    """A NemoChonk start with several chats: keep the file in step with what Control starts.

    Control 0.1.100 (serve/nemochonk_kind.py:601-634) reads the slot count from the key
    `parallel` or from a saved `--parallel`/`--batch` group, then drops `--dmtp5` and `--spec`
    (drafting is off when several chats run) and needs growing GPU KV: with `--no-kv-grow` or a
    `--kv-resident` above zero the start stops with "NemoChonk --parallel requires growing GPU
    KV". A start file that still holds those flags shows an error the repair can take away.
    Every Arg-List is kept consistent, as in heal_grenzen, so Control does not read the
    snapshot as a hand change.

    Only an ncx pack start on one card is healed; a start over several cards is left to the
    check page, because Control refuses `--parallel` there and only the person knows which
    card should serve."""
    if not is_nemochonk_pack(data) or is_nemochonk_metal(data):
        return []
    werte = arguments(data)
    slots = _parallel_slots(data, werte)
    if slots < 2:
        return []
    if _nemo_multi_card(data, werte):
        return []
    weg = {"--dmtp5", "--spec"}
    if "--no-kv-grow" in werte:
        weg.add("--no-kv-grow")
    try:
        if float(str(werte.get("--kv-resident") or "0").split()[0]) > 0:
            weg.add("--kv-resident")
    except (ValueError, IndexError, TypeError, AttributeError):
        pass
    meldungen: list[str] = []
    for schluessel in ("args", "user_args", "args_written", "args_derived"):
        liste = data.get(schluessel)
        if not isinstance(liste, list):
            continue
        gruppen = groups(liste)
        found = {str(g[0]) for g in gruppen if g and str(g[0]) in weg}
        if not found:
            continue
        data[schluessel] = [str(t) for g in gruppen
                            if not (g and str(g[0]) in found) for t in g]
        meldungen.append(f"{', '.join(sorted(found))}: {slots} chats run at once, drafting is "
                         f"off and the KV must grow here — removed from {schluessel}")
    return meldungen


#: Die Zeilen im Engine-Protokoll, die einen fehlgeschlagenen Start anzeigen.
START_BRUCH: tuple[str, ...] = (
    "exited before it was ready", "the engine process ended", "out of memory",
    "requires --", "exit code", "Traceback (most recent call last)",
)


def _pfad_prüfung(flag: str, wert: str) -> dict[str, Any] | None:
    """Ein Pfad-Wert einer Flag: ist die Datei oder der Ordner da, und wie groß ist er?"""
    if not wert or ("/" not in wert and "\\" not in wert):
        return None                                    # eine Zahl oder ein Kürzel, kein Pfad
    p = Path(wert)
    if p.is_file():
        return {"zustand": "da", "bytes": p.stat().st_size}
    if p.is_dir():
        try:
            groesse = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        except OSError:
            return {"zustand": "da", "bytes": None}
        return {"zustand": "da", "bytes": groesse}
    return {"zustand": "fehlt", "bytes": None}


def _flag_dopplungen(data: dict[str, Any]) -> list[str]:
    """Dieselbe Flag mit verschiedenen Werten in args und user_args. Die Zuordnung der Engine
    nimmt den letzten Wert stillschweigend; auf dem Bildschirm muss stehen, dass zwei Werte da
    stehen, sonst rätselt eine Person, welcher Wert wirklich gilt."""
    gruppen = groups(list(data.get("args") or []) + list(data.get("user_args") or []))
    sehen: dict[str, list[str]] = {}
    for gruppe in gruppen:
        if not gruppe or not gruppe[0].startswith("--"):
            continue
        sehen.setdefault(gruppe[0], []).append(" ".join(gruppe[1:]))
    funde = []
    for flag, werte in sehen.items():
        verschieden = {w for w in werte if w}
        if len(werte) > 1 and len(verschieden) > 1:
            funde.append(f"{flag}: {' / '.join(sorted(verschieden))}")
    return sorted(funde)


def _protokoll_bruch(*pfade: str) -> str:
    """The reason of the last failed start, as the engine itself wrote it.

    Only the last run counts: the launcher writes an "engine started:" line per start,
    and a break line of an older run must not accuse a later, healthy one (2026-12-30:
    an old "cudaMalloc ... out of memory" line kept the check page saying "the last
    start failed" although the last start served requests). Without a marker line
    the whole tail is searched, as before."""
    for pfad in pfade:
        if not pfad:
            continue
        p = Path(pfad)
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        zeilen = [z.strip() for z in text.splitlines() if z.strip()]
        start = 0
        for n in range(len(zeilen) - 1, -1, -1):
            if "engine started:" in zeilen[n]:
                start = n + 1
                break
        for zeile in reversed(zeilen[start:][-400:]):
            if any(marke in zeile for marke in START_BRUCH):
                return zeile[:400]
    return ""


def _speicher_stand() -> dict[str, Any]:
    """Der freie Platz, den ein Start braucht: Arbeitsspeicher und Kartenspeicher. Fehlt die
    Abfrage (andere Plattform, kein Treiber), bleibt der Stand leer und die Prüfung sagt nichts."""
    stand: dict[str, Any] = {}
    try:
        for zeile in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if zeile.startswith("MemAvailable:"):
                stand["ram_frei_bytes"] = int(zeile.split()[1]) * 1024
                break
    except (OSError, ValueError):
        pass
    try:
        proc = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.free",
                               "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=10)
        zeilen = [z for z in (proc.stdout or "").strip().splitlines() if z.strip()]
        if proc.returncode == 0 and zeilen:
            total, frei = (int(float(x)) for x in zeilen[0].split(",")[:2])
            stand["karte_gesamt_bytes"] = total * 1024 * 1024
            stand["karte_frei_bytes"] = frei * 1024 * 1024
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return stand


def steuerung_ordner() -> Path:
    """Der Ordner der aktiven Steuerung (control/active.json), sonst die neueste Steuerung."""
    ordner = KOMPONENTEN / "control"
    gewaehlt = str(_load(ordner / "active.json").get("folder") or "")
    if gewaehlt and (ordner / gewaehlt).is_dir():
        return ordner / gewaehlt
    moeglich = [p for p in ordner.glob("*") if p.is_dir() and re.match(r"\d+\.", p.name)]
    # by the numbers, not the name: 0.1.100 is newer than 0.1.99 (found 31.12.2026)
    moeglich.sort(key=lambda p: (_version_key(p), p.name))
    return moeglich[-1] if moeglich else ordner


def _steuerung_python() -> str:
    """Die Python der Steuerung: sie kennt `strata_control` mitsamt ihrer Pakete."""
    ordner = steuerung_ordner()
    eingebaute = sorted((ordner / "python" / "bin").glob("python3*")) if (ordner / "python").is_dir() else []
    if eingebaute:
        return str(eingebaute[0])
    return sys.executable


#: Der Name einer Form, so wie die Engine ihn in ihrem Geometrie-Header führt
#: (strata_control/shape_engine.py: SHAPE_RE)
FORM_NAME = re.compile(r"[a-z][a-z0-9_]{1,21}[a-z0-9]")


def engine_form(data: dict[str, Any]) -> str:
    """Der Formen-Name einer Config, die eine eigene Engine braucht — „“ für die allgemeine Engine.

    Eine Config nennt `exe` als `component:strata-<form>`; nur die allgemeine Engine läuft ohne
    eigene Form, alle anderen liegen in components/shapes/<form>/engine. Umgebrochen wird wie in
    Strata (`shape_engine.component_id` / `shape_of_component`): `q4_lite` -> `strata-q4-lite`,
    `inkling2` -> `strata-inkling`."""
    exe = str(data.get("exe") or "")
    if not exe.startswith("component:"):
        return ""
    baustein = exe[len("component:"):].partition("/")[0].strip()
    if baustein in ("", "strata-engine"):
        return ""
    if baustein == "strata-inkling":
        return "inkling2"
    if not baustein.startswith("strata-"):
        return ""
    form = baustein[len("strata-"):].replace("-", "_")
    return form if FORM_NAME.fullmatch(form) else ""


#: Liest in der Steuerung, was der Feed für eine Form bietet: die hier installierte Fassung, das
#: passende Paket mit Größe und den Grund, wenn nichts paßt. Geladen wird dabei nichts.
def _feed_quelle() -> str:
    """Wo Strata seine Pakete liest: die Quelle, die zuletzt benutzt wurde (state.json der
    Steuerung), wie `strata update` sie ohne Angabe nimmt. Die Umgebungsvariable
    `STRATA_UPDATE_FEED` sagt ihr den Vorrang. Leer: die Steuerung nennt den Grund selbst."""
    umgebung = str(os.environ.get("STRATA_UPDATE_FEED") or "").strip()
    if umgebung:
        return umgebung
    return str((_load(KOMPONENTEN / ".updates" / "state.json").get("feed") or {}).get("source") or "")


_FORM_LESEN = '''
import json, sys
from pathlib import Path
sys.path.insert(0, {steuerung!r})
from strata_control import feed as feedmod, shape_engine, signing, updater
bauteile = Path({bauteile!r})
form = {form!r}
quelle = {quelle!r}
zustand = updater.State(bauteile)
kwargs = {{"components": bauteile, "source": quelle, "trusted": signing.load_trusted_keys(),
          "hardware": updater.detect_hardware(), "feed_timeout": 40.0, "emit": lambda e: None}}
try:
    ctx = updater.Context(channel=(zustand.data.get("feed") or {{}}).get("channel") or "stable",
                          **kwargs)
except TypeError:
    ctx = updater.Context(**kwargs)
ausgabe = {{"form": form, "hier": shape_engine.newest_version(form, bauteile), "paket": None, "fehler": ""}}
try:
    speis = updater.open_feed(ctx, zustand)
except Exception as exc:
    ausgabe["fehler"] = str(exc)
else:
    bestes = None
    for p in speis.shape_engines:
        if p.shape != form or feedmod.engine_fit_reasons(p, ctx.hardware):
            continue
        if bestes is None or str(p.version) > str(bestes.version):
            bestes = p
    if bestes is None:
        ausgabe["fehler"] = "no engine of this shape is offered for this PC"
    else:
        ausgabe["paket"] = {{"fassung": str(bestes.version), "datei": str(bestes.url),
                            "download": int(bestes.size or 0), "platte": int(bestes.installed_bytes or 0)}}
print(json.dumps(ausgabe))
'''

#: Holt die Formen-Engine über Stratas eigenen Weg: shape_engine.refresh() liest denselben
#: unterschriebenen Feed, prüft Signatur und Datei-Hashes, startet die Engine einmal zur Probe und
#: legt sie erst dann neben die alten. Die allgemeine Engine wird dabei nicht angefaßt.
_FORM_HOLEN = '''
import json, sys
from pathlib import Path
sys.path.insert(0, {steuerung!r})
from strata_control import shape_engine, updater
bauteile = Path({bauteile!r})
form = {form!r}
quelle = {quelle!r}
def meldung(text):
    print(text, flush=True)
def fortschritt(an, ganz):
    print("PROZENT {{}} {{}}".format(int(an), int(ganz)), flush=True)
ergebnis = shape_engine.refresh(form, quelle, components=bauteile, emit=meldung, progress=fortschritt)
print("ERGEBNIS " + json.dumps(ergebnis), flush=True)
sys.exit(0 if ergebnis.get("ok") else 1)
'''


def engine_form_info(form: str, quelle: str = "") -> dict[str, Any]:
    """Was für eine Form hier installiert ist und was der Feed für sie anbietet (nichts wird geladen).

    `quelle` ist der Feed, so wie `strata update` ihn nimmt; ohne Angabe wird er aus dem Stand der
    Steuerung geholt (`_feed_quelle`).
    """
    if not form:
        return {"fehler": language.t("helper.engine_no_shape")}
    steuerung = steuerung_ordner()
    if not steuerung.is_dir():
        return {"fehler": language.t("helper.engine_no_control")}
    schnitt = _FORM_LESEN.format(steuerung=str(steuerung), bauteile=str(KOMPONENTEN), form=form,
                                 quelle=quelle or _feed_quelle())
    try:
        proc = subprocess.run([_steuerung_python(), "-c", schnitt], capture_output=True, text=True,
                              timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"fehler": f"{type(exc).__name__}: {exc}"}
    zeile = (proc.stdout or "").strip().splitlines()
    if proc.returncode != 0 or not zeile:
        return {"fehler": (proc.stderr or proc.stdout or "").strip()[:300] or
                language.t("helper.engine_feed_refused")}
    try:
        return json.loads(zeile[-1])
    except ValueError:
        return {"fehler": language.t("helper.engine_feed_refused")}


def engine_holen(form: str, reporter=None, fortschritt=None,
                 quelle: str = "") -> tuple[int, dict[str, Any]]:
    """Die Formen-Engine nachholen, so wie Strata es selbst tut; meldet jede Zeile mit.

    Gibt (Rückgabe, Ergebnis) zurück. Ergebnis ist die letzte Zeile `ERGEBNIS …` als Wörterbuch —
    mit `status` (installed, updated, current, none-for-this-pc) und `note` als Grundtext.
    `fortschritt(haben, sind)` bekommt die Prozentzeile des Downloads, haben/sind in Bytes.
    `quelle` ist der Feed, ohne Angabe der, wie `strata update` ihn ohne Angabe nimmt.
    """
    steuerung = steuerung_ordner()
    if not form or not steuerung.is_dir():
        return 2, {"ok": False, "note": language.t("helper.engine_no_control")}
    schnitt = _FORM_HOLEN.format(steuerung=str(steuerung), bauteile=str(KOMPONENTEN), form=form,
                                 quelle=quelle or _feed_quelle())
    try:
        proc = subprocess.Popen([_steuerung_python(), "-c", schnitt], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
    except (OSError, subprocess.SubprocessError) as exc:
        return 2, {"ok": False, "note": f"{type(exc).__name__}: {exc}"}
    ergebnis: dict[str, Any] = {}
    for zeile in proc.stdout:
        zeile = zeile.strip()
        if not zeile:
            continue
        if zeile.startswith("ERGEBNIS "):
            try:
                ergebnis = json.loads(zeile[len("ERGEBNIS "):])
            except ValueError:
                pass
            continue
        if zeile.startswith("PROZENT "):
            _, _, paar = zeile.partition(" ")
            haben, _, sind = paar.partition(" ")
            try:
                if fortschritt:
                    fortschritt(int(haben), int(sind))
            except (ValueError, TypeError):
                pass
            continue
        if reporter:
            reporter(zeile)
    return int(proc.wait(timeout=4 * 3600)), ergebnis


def start_check(path: str, *, suche: dict[str, Any] | None = None,
                wurzeln: list[Path] | None = None) -> dict[str, Any]:
    """Ist diese Startdatei startbar? Geprüft wird, was die Engine beim Start selbst prüft:

    - die Dateien, die zu dieser Konfiguration gehören (bis zu fünf in vier Ordnern),
    - die Engine-Datei und ihre Fassung,
    - jeder Pfad, den die Datei nennt (Modell, Pack, Vorlage, Bildprogramm,Tokenizer),
    - jede Flag, die diese Engine-Fassung gar nicht annimmt,
    - jede Flag-Kombination, die die Engine ablehnt (`START_REGELN`), und jede Zahl außerhalb
      ihrer Grenze (`START_GRENZEN`),
    - der Port: frei, von derselben Config belegt, oder von einer anderen — mit den anderen
      Configs, die denselben Port nennen (die Konfliktkarte),
    - der Grund des letzten fehlgeschlagenen Starts aus dem Engine-Protokoll.

    Ein Pfad, der fehlt, bekommt zusätzlich `gefunden`: liegt dieselbe Datei oder derselbe
    Ordner in Stratas Standardordner oder den gewählten Modellordnern, zeigt die Prüfung dorthin.
    Mehrere gleich wahrscheinliche Kandidaten stehen in `kandidaten` und werden nicht automatisch
    ausgewählt. `suche` ist der Suchspeicher, wenn mehrere Startdateien desselben Modells geprüft werden;
    `wurzeln` sind die Suchordner (sonst `such_ordner()`).

    Die Prüfung ändert nichts. Sie ist die Antwort auf den Knopf „check“ und sagt, woran ein
    Start scheitern würde, bevor jemand startet.
    """
    funde: list[dict[str, Any]] = []
    memo: dict[str, str] = {} if suche is None else suche

    def punkt(art: str, befund: str, text: str, wert: Any = "", **felder: Any) -> None:
        funde.append({"punkt": art, "befund": befund, "text": text, "wert": wert, **felder})

    p = Path(path)
    if not p.is_file():
        punkt("datei", "fehler", language.t("helper.check.file_gone"), str(p))
        return {"pfad": path, "ok": False, "befund": "nicht_startbar", "prüfung": funde,
                "dateien": [], "port": {}}
    try:
        data = read_config(path)
    except (OSError, ValueError) as exc:
        punkt("datei", "fehler", language.t("helper.check.file_unreadable",
                                            values={"exc": exc}), str(p))
        return {"pfad": path, "ok": False, "befund": "nicht_startbar", "prüfung": funde,
                "dateien": [], "port": {}}
    punkt("datei", "ok", language.t("helper.check.file_here"), str(p))

    # 1. die Dateien derselben Konfiguration über alle Ordner
    eintrag = next((k for k in configs() if k["pfad"] == str(p)), None)
    dateien = []
    for art, ort in sorted((eintrag or {}).get("dateien", {}).items()):
        da = Path(ort).is_file()
        dateien.append({"art": art, "pfad": ort, "da": da})
        if not da:
            punkt("dateien", "warnung",
                  language.t("helper.check.config_file_gone", values={"art": art}), ort)
    if dateien:
        punkt("dateien", "ok",
              language.t("helper.check.config_files", values={"zahl": len(dateien)}))

    # 2. die Engine
    info = engine_info(data)
    engine = info["pfad"]
    exe = str(data.get("exe") or "")
    form = engine_form(data)
    if not engine:
        # strata_control/shape_engine.py, WORDS["missing"]: „{model} needs its own engine, which is
        # not installed or does not fit this PC … Starting a model never downloads an engine.“
        # Eine Config mit component:strata-nemochonk startet auf einem Rechner ohne
        # components/shapes/nemochonk deshalb nicht, auch wenn alle Modelldateien da sind.
        if form:
            punkt("engine", "fehler", language.t("helper.check.engine_shape_missing",
                                                 values={"name": exe}),
                  "strata_control/shape_engine.py: needs its own engine, not installed here",
                  form=form)
        else:
            punkt("engine", "fehler", language.t("helper.check.engine_missing"), exe)
    elif not Path(engine).is_file():
        punkt("engine", "fehler", language.t("helper.check.engine_gone"), engine)
    else:
        punkt("engine", "ok", language.t("helper.check.engine_here",
                                         values={"fassung": info["version"]}), engine)

    # 3. der Ordner, in dem die Engine startet
    cwd = str(data.get("cwd") or "")
    if cwd:
        if Path(cwd).is_dir():
            punkt("cwd", "ok", language.t("helper.check.cwd_here"), cwd)
        else:
            punkt("cwd", "fehler", language.t("helper.check.cwd_gone"), cwd)

    # 4. jeder Pfad, den die Datei nennt
    args = arguments(data)
    gesamt = 0
    orte = wurzeln if wurzeln is not None else such_ordner()
    for flag in PFAD_FLAGS:
        wert = str(args.get(flag) or "")
        fund = _pfad_prüfung(flag, wert)
        if fund is None:
            continue
        if fund["zustand"] == "fehlt":
            punkt("pfade", "fehler", language.t("helper.check.path_gone",
                                                values={"flag": flag}), wert,
                  **_pfad_suchfelder(wert, memo, orte))
        else:
            if fund["bytes"]:
                gesamt += fund["bytes"]
            punkt("pfade", "ok", language.t("helper.check.path_here",
                                            values={"flag": flag}), wert)
    for feld in ("tokenizer",):
        wert = str(data.get(feld) or "")
        if wert and not Path(wert).exists():
            punkt("pfade", "fehler", language.t("helper.check.path_gone",
                                                values={"flag": feld}), wert,
                  **_pfad_suchfelder(wert, memo, orte))
    vision = data.get("vision")
    if isinstance(vision, dict):
        # Die Felder des Bildprogramms heißen exe, mmproj und model — auf dem Bildschirm liest man
        # darunter, was gemeint ist: das Bildprogramm selbst, sein Modellteil und sein Modell.
        namen = {"exe": "picture reader program", "mmproj": "picture reader model file",
                 "model": "picture reader model"}
        for feld in ("exe", "mmproj", "model"):
            wert = str(vision.get(feld) or "")
            if not wert:
                continue
            grund = namen.get(feld, feld)
            # Ein `component:`-Ziel (z. B. das Bildlese-Programm `component:strata-engine/strata-vision`)
            # ist keine Pfadspur, sondern eine Engine-Referenz: erst auflösen, dann prüfen. Sonst
            # steht ein vorhandenes strata-vision als „weg" da, obwohl Modell und mmproj längst da
            # sind (2.1.2027, Benutzer: Vision-Modell ist da, der Start wird trotzdem blockiert).
            ziel = _engine_path(wert) if wert.startswith("component:") else wert
            form_fehlt = form_eines_paketpfads(wert)
            if not ziel or (form_fehlt and not Path(wert).exists()):
                # Diese Datei gehört zum Paket der Modellform, und dieses Paket ist hier nicht
                # installiert — die Engine-Prüfung oben sagt das schon. Als eigener Fehler wäre
                # es derselbe Grund zweimal, und im Modellordner ist es zu suchen ist falsch.
                punkt("vision", "hinweis",
                      language.t("helper.check.vision_shape_missing",
                                 values={"name": form_fehlt or "engine"})
                      + " (strata_control/qwen4_move.py: the picture reader comes from the "
                        "engine package of this shape)", wert, form=form_fehlt)
            elif not Path(ziel).exists():
                punkt("vision", "fehler", language.t("helper.check.path_gone",
                                                     values={"flag": grund}), wert,
                      **_pfad_suchfelder(wert, memo, orte))
            else:
                punkt("vision", "ok", language.t("helper.check.path_here",
                                                 values={"flag": grund}), wert)

    # 5. Flags, die dieser Engine-Zweig nicht annimmt, und Flag-Kombinationen, die er ablehnt
    annimmt = akzeptierte_flags(data) or (flags_of_engine(engine) if engine else frozenset())
    for flag in sorted(args):
        if annimmt and flag.startswith("--") and flag not in annimmt:
            # The flag stands in the text already; repeating it as the value showed it twice.
            punkt("flags", "warnung", language.t("helper.check.flag_unknown",
                                                 values={"flag": flag}), "")
    for regel in START_REGELN:
        if regel["wenn"] not in args:
            continue
        wert = str(regel.get("wert_ist") or ())
        if wert and str(args.get(regel["wenn"]) or "").strip() not in wert:
            continue
        brauch = [f for f in regel["brauch"] if f not in args]
        if brauch and not (regel.get("any") and any(f in args for f in regel["brauch"])):
            punkt("regeln", "fehler", regel["text"], regel["quelle"])
        for flag in regel.get("und") or ():
            fund = _pfad_prüfung(flag, str(args.get(flag) or ""))
            if flag not in args:
                punkt("regeln", "fehler", regel["text"], regel["quelle"])
            elif fund and fund["zustand"] == "fehlt":
                punkt("regeln", "fehler", language.t("helper.check.rule_path_gone",
                                                     values={"flag": flag}), regel["quelle"])
    for grenze in START_GRENZEN:
        if grenze["flag"] not in args:
            continue
        try:
            zahl = number_value(str(args[grenze["flag"]]).split()[0])
        except (IndexError, ValueError, TypeError):
            continue
        boden = grenze["boden"](data) if grenze.get("boden") else 0
        if isinstance(zahl, (int, float)) and grenze["prüfung"](zahl, boden):
            mit = grenze.get("mit")
            if mit and str(args.get(str(mit[0])) or "") == str(mit[1]):
                continue
            punkt("regeln", "fehler", str(grenze["text"]).replace("{boden}", str(boden)),
                  grenze["quelle"])
    # Die Grenzen des q36-Zweigs, Wort für Wort aus seinem Parse-Block: `chunk < 0 || chunk >
    # 4096 || ctx < 256` bricht mit „bad --chunk / --max-context“ ab (Exit-Code 2), und
    # „--mtp takes 0 .. 7 drafts“ (src/qwen35/q36_engine.cu:3794-3795). `--prefill` ist dort
    # dasselbe Schalterwort wie `--chunk`. Eine Regel, dass der Kontext ein Vielfaches des
    # Chunks sein muss, nennt die Quelle nicht: der letzte Teil eines Prompts wird auch so in
    # einem kleineren Stück gelesen (q36_engine.cu::process), und ein Kontext, der es nicht
    # trifft, läuft beim Start durch (2.1.2027: 40960 und 8192/45012 scheitern nur am Chunk).
    if q36_pfad(data):
        schachtel = _arg_zahl(args, "--chunk", "--prefill")
        grenze = _arg_zahl(args, "--max-context", "--ctx")
        entwurf = _arg_zahl(args, "--mtp")
        if schachtel and schachtel > 4096:
            punkt("regeln", "fehler", language.t("helper.check.q36_chunk_grenze",
                  values={"chunk": str(schachtel)}),
                  "src/qwen35/q36_engine.cu:3795: chunk < 0 || chunk > 4096")
        if grenze and grenze < 256:
            punkt("regeln", "fehler", language.t("helper.check.q36_kontext_grenze",
                  values={"kontext": str(grenze)}),
                  "src/qwen35/q36_engine.cu:3795: ctx < 256")
        if entwurf and not 1 <= entwurf <= 7:
            punkt("regeln", "fehler", language.t("helper.check.q36_mtp_grenze",
                  values={"mtp": str(entwurf)}),
                  "src/qwen35/q36_engine.cu:3794: --mtp takes 0 .. 7 drafts")
        # Die Steuerung schreibt `--mtp <Ordner>` der eigenen Entwurfsschicht; derselbe Zweig
        # nimmt dort nur die Zahl der Entwürfe und verwirft die Ordner-Angabe mit einer eigenen
        # Warnung. Die Config läuft dann durch, ohne dass ein einziger Entwurf kommt.
        if "--mtp" in args and not str(args.get("--mtp") or "").strip().lstrip("-").isdigit():
            punkt("regeln", "warnung", language.t("helper.check.q36_mtp_ordner",
                  values={"wert": str(args.get("--mtp") or "")}),
                  "src/qwen35/q36_engine.cu:3754-3758 (--mtp takes a number of drafts)")
    # NemoChonk with several chats: Control 0.1.100 (serve/nemochonk_kind.py:601-634) makes the
    # slot count from the key `parallel` or a saved --parallel/--batch group, and stops the start
    # when the file names more than one card or a KV cache that does not grow.
    if (is_nemochonk_pack(data) and not is_nemochonk_metal(data)
            and str(data.get("backend") or "cuda").strip().lower() == "cuda"):
        ladung = _parallel_slots(data, args)
        if ladung > 1:
            if _nemo_multi_card(data, args):
                punkt("regeln", "fehler", language.t("helper.check.nemo_parallel_card",
                                                     values={"flag": f"--parallel {ladung}"}),
                      "serve/nemochonk_kind.py:620-626 (Control 0.1.100)")
            elif "--no-kv-grow" in args or (_arg_zahl(args, "--kv-resident") or 0) > 0:
                punkt("regeln", "fehler", language.t("helper.check.nemo_parallel_kv"),
                      "serve/nemochonk_kind.py:627-629 (Control 0.1.100)")
    for doppel in _flag_dopplungen(data):
        punkt("regeln", "warnung", language.t("helper.check.flag_twice"), doppel)

    # 6. der Port: frei, von dieser Config belegt oder von einem laufenden Modell belegt. Dass
    # mehrere Configs denselben Port nennen, ist die Regel — es kann immer nur eine laufen — und
    # wird deshalb nicht gemeldet.
    port = int(data.get("port") or 0)
    port_stand: dict[str, Any] = {}
    if port:
        pid = worker_on_port(port)
        eigene = config_on_port(port)
        if pid is None:
            port_stand = {"port": port, "zustand": "frei"}
            punkt("port", "ok", language.t("helper.check.port_free"), port)
        elif eigene and Path(eigene).resolve() == p.resolve():
            port_stand = {"port": port, "zustand": "dieselbe", "wer": eigene}
            punkt("port", "ok", language.t("helper.check.port_itself"), eigene)
        else:
            # Der Tuner macht den Port frei und startet diese Datei; das laufende Modell geht aus.
            port_stand = {"port": port, "zustand": "fremd", "wer": eigene or f"pid {pid}"}
            punkt("port", "hinweis", language.t("helper.check.port_other"),
                  eigene or f"pid {pid}")
    else:
        punkt("port", "warnung", language.t("helper.check.port_missing"), "")

    # 7. der Grund des letzten Fehlstarts, so wie die Engine ihn selbst geschrieben hat
    bruch = _protokoll_bruch(str(data.get("log") or ""),
                             str(p.with_suffix(p.suffix + ".tuner.log")))
    if bruch:
        punkt("zuletzt", "warnung", language.t("helper.check.last_failed"), bruch)

    # 8. was der Start an Speicher will, gegen den freien Platz. Die Engine entscheidet selbst,
    # wie viel davon wirklich im Arbeitsspeicher stehen muss (gestreamte Experten lesen vom
    # Datenträger), und ein laufendes Modell belegt den Platz selbst: die Zeile sagt deshalb,
    # was die Dateien füllen und was frei ist, und behauptet keinen Startfehler.
    speicher = _speicher_stand()
    if gesamt and speicher.get("ram_frei_bytes"):
        punkt("speicher", "hinweis",
              language.t("helper.check.ram_note", values={"füllt": gesamt,
                                                          "frei": speicher["ram_frei_bytes"]}), "")
    if speicher.get("karte_frei_bytes"):
        punkt("speicher", "hinweis",
              language.t("helper.check.card_free",
                         values={"frei": speicher["karte_frei_bytes"]}), "")
    # Der q36-Zweig hält den K/V-Speicher in FP32 auf der Karte und hat keinen Schalter, ihn zu
    # halbieren oder in den Arbeitsspeicher zu legen. Was hier steht, ist die Zuweisungsformel der
    # Quelle (src/qwen35/q36_engine.cu:1455, :3830) mit den GGUF-Schlüsseln des Modells gerechnet.
    if q36_pfad(data):
        kv = q36_kontext_speicher(data)
        if kv and kv.get("zellen") and kv.get("bytes"):
            zellen = str(kv["zellen"])
            bedarf = f"{kv['bytes'] / 2**30:.1f} GiB"
            quelle = "src/qwen35/q36_engine.cu:1455, :3830 (K / V in fp32, kv_shared)"
            if kv.get("trainiert") and kv["zellen"] > kv["trainiert"]:
                punkt("speicher", "warnung", language.t("helper.check.q36_geige", values={
                    "zellen": zellen, "trainiert": str(kv["trainiert"])}),
                      "src/qwen35/q36_engine.cu:3743 (--max-context; no rope scaling in this branch)")
            if speicher.get("karte_gesamt_bytes") and kv["bytes"] > speicher["karte_gesamt_bytes"]:
                punkt("speicher", "warnung", language.t("helper.check.q36_kv_passt", values={
                    "zellen": zellen, "bedarf": bedarf,
                    "karte": f"{speicher['karte_gesamt_bytes'] / 2**30:.1f} GiB"}), quelle)
            else:
                punkt("speicher", "hinweis", language.t("helper.check.q36_kv_groesse", values={
                    "zellen": zellen, "bedarf": bedarf, "je_zelle": f"{kv['je_zelle'] / 1024:.0f} KiB",
                    "schichten": str(kv["schichten"]),
                    "trainiert": str(kv.get("trainiert") or "")}), quelle)

    fehler = [f for f in funde if f["befund"] == "fehler"]
    warnungen = [f for f in funde if f["befund"] == "warnung"]
    befund = "nicht_startbar" if fehler else ("startbar_mit_warnung" if warnungen else "startbar")
    return {"pfad": str(p), "ok": not fehler, "befund": befund, "prüfung": funde,
            "dateien": dateien, "port": port_stand,
            "engine": {"pfad": engine, "version": info["version"], "familie": info["familie"]},
            "modell": str(data.get("model_name") or ""), "speicher": speicher}


def model_start_check(name: str) -> dict[str, Any]:
    """Die Startbarkeit eines installierten Modells: jede Startdatei, die dieses Modell startet,
    einzeln geprüft, dazu die Dateien der Modellinstallation selbst."""
    ergebnisse: list[dict[str, Any]] = []
    memo: dict[str, str] = {}
    orte = such_ordner()
    for k in configs():
        if str(k.get("modell") or "") != str(name):
            continue
        if k["pfad"]:
            ergebnisse.append(start_check(k["pfad"], suche=memo, wurzeln=orte))
    datensatz = next((d for d in models_installed() if str(d["modellname"]) == str(name)), None)
    fehlende_dateien = list((datensatz or {}).get("fehlende_pfade") or [])
    zustand = models_inspect(str((datensatz or {}).get("id") or name))
    befunde = [e["befund"] for e in ergebnisse]
    if any(b == "nicht_startbar" for b in befunde):
        gesamt = "nicht_startbar"
    elif fehlende_dateien:
        gesamt = "nicht_startbar"
    elif any(b == "startbar_mit_warnung" for b in befunde):
        gesamt = "startbar_mit_warnung"
    elif ergebnisse:
        gesamt = "startbar"
    else:
        gesamt = "keine_startdatei"
    return {"modell": name, "befund": gesamt, "prüfungen": ergebnisse,
            "fehlende_dateien": fehlende_dateien,
            "pfad_plan": pfad_wiederherstellung(name, suche=memo, wurzeln=orte),
            "modell_dateien": sorted((datensatz or {}).get("alle_pfade") or []),
            "gesamt_bytes": int((datensatz or {}).get("gesamt_bytes") or 0),
            "inspektion": zustand}


#: Dasselbe Muster wie bei `model_registry`: die Dienen-Auskunft braucht jede Aufzählung, und
#: ihr Terminal-Aufruf startet denselben schweren Unterprozess. Fünf Sekunden Vorrat, damit der
#: Seitenknopf „dient gerade“ nicht jeden Anfragetakt ein Terminal starten lässt.
RUN_INFO_ALT = 5.0
run_info_sperre = threading.Lock()
run_info_vorrat: list[dict[str, Any]] = []
run_info_zeit = 0.0


def vergesse_vorrat() -> None:
    """Nach Einstand, Löschung oder eigenem Start: die Terminal-Auskünfte sind neu zu holen."""
    global registry_vorrat, registry_zeit, run_info_vorrat, run_info_zeit
    with registry_sperre, run_info_sperre:
        registry_vorrat, registry_zeit = [], 0.0
        run_info_vorrat, run_info_zeit = [], 0.0


def run_info() -> list[dict[str, Any]]:
    global run_info_vorrat, run_info_zeit
    with run_info_sperre:
        if run_info_vorrat and time.time() - run_info_zeit < RUN_INFO_ALT:
            return [dict(lauf) for lauf in run_info_vorrat]
        dient = _run_info_lesen()
        run_info_vorrat, run_info_zeit = dient, time.time()
        return [dict(lauf) for lauf in dient]


def _run_info_lesen() -> list[dict[str, Any]]:
    """Was gerade dient: über das Terminal, damit Adresse und Port stimmen.

    Dient ein Modell, das der Tuner selbst gestartet hat (nach einem Messlauf mit „übernehmen“),
    kennt das Terminal nichts davon. Dann wird der Port der Config direkt gefragt."""
    cmd = strata_command() + ["launch", "--status", "--output", "json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                continue
            pending = data.get("running") or []
            for l in pending:
                l.setdefault("profil_ordner", str(HOME / ".local/state/strata/launch"))
            if pending:
                return pending
            break
    return own_runs()


def process_args(pid: int) -> list[str]:
    """Die Argumente eines Prozesses, so wie er sie bekommen hat."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [arg.decode("utf-8", "replace") for arg in raw.split(b"\0") if arg]


def config_on_port(port: int) -> str:
    """Die Config-Datei, die der Server auf diesem Port tatsächlich liest.

    Die Config-Datei ist die einzige Stelle, an der die abgestimmten Werte stehen. `/health` nennt
    zwar das Modell, aber nicht die Datei: zwei Configs mit demselben Modell können sich in einer
    Option unterscheiden (21.12.2026: `mistral-5-nano-ultra-200k-2.json` mit Prefix-Cache gegen
    `mistral-5-nano-ultra-200k.json` ohne ihn)."""
    pid = worker_on_port(port)
    if pid is None:
        return ""
    args = process_args(pid)
    for i, arg in enumerate(args):
        if arg == "--config" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--config="):
            return arg.split("=", 1)[1]
    return ""


def own_runs() -> list[dict[str, Any]]:
    """Die Ports, auf denen Strata-Modelle dienen — direkt gefragt.

    Auf diesem Rechner dient jedes Modell auf Port 8080, deshalb werden die Ports der bekannten
    Configs nur gesammelt und jeder einmal gefragt; welche Config dort gerade läuft, steht in der
    Befehlszeile des Servers. Der Name kommt aus der Config (`model_name`), damit der Bildschirm das
    Modell nennt und nicht zweimal den Port.
    """
    out: list[dict[str, Any]] = []
    halter: dict[int, tuple[str, str]] = {}
    for d in (RUN_FOLDER, INSTALL_FOLDER):
        if not d.is_dir():
            continue
        for p in d.glob("*.json"):
            if not _readable(p) or p.name.endswith(".choices.json"):
                continue
            try:
                data = _load(p)
                port = int(data.get("port") or 0)
            except (TypeError, ValueError):
                continue
            if port and port not in halter:
                halter[port] = (str(data.get("model_name") or p.stem), p.stem)
    for port in sorted(p for p in halter if p):
        code, answer = frage(port, "/health", timeout=1.5)
        if code != 200:
            continue
        path = config_on_port(port)
        data: dict[str, Any] = {}
        if path:
            p = Path(path)
            if p.is_file():
                try:
                    data = _load(p)
                except (OSError, ValueError):
                    data = {}
        name, slug = halter.get(port, ("", ""))
        out.append({"name": str(data.get("model_name") or answer.get("model") or name),
                    "profile": Path(path).stem if path else slug,
                    "state": "ready", "port": port,
                    "url": url(port), "config": path or None,
                    "von": language.t("helper.not_started_by_launch")})
    return out


def strata_command() -> list[str]:
    """Den Terminal-Befehl finden: das eingetragene `strata`, sonst das kopierte Terminal unter ~/.local/share."""
    for folder in (HOME / ".local/bin", HOME / ".local/share/strata/terminal/current"):
        p = folder / "strata"
        if p.is_file() and os.access(p, os.X_OK):
            return [str(p)]
        p = folder / "strata.py"
        if p.is_file():
            return [sys.executable, str(p)]
    for d in sorted(TERMINAL_ROOT.glob("*"), reverse=True) if TERMINAL_ROOT.is_dir() else []:
        p = d / "strata.py"
        if p.is_file():
            return [sys.executable, str(p)]
    return ["strata"]


def update_command(*, model_stop: bool = False) -> list[str]:
    """Der Befehl, der Strata tatsächlich updad.

    Ohne `modell_stopp` verweigert Strata das Update, solange ein Modell lädt — es sei denn, man
    will das ausdrücklich (`--stop-model --start-again` hält das Modell an und startet es danach
    wieder). Das ist die einzige Variante, die einen laufenden Betrieb unterbricht.
    """
    command = strata_command() + ["update", "--yes"]
    if model_stop:
        command += ["--stop-model", "--start-again"]
    return command + ["--output", "json"]


def update_check_command() -> list[str]:
    """Der Befehl, der nur den Feed liest und sagt, was sich ändern würde — ohne etwas zu ändern."""
    return strata_command() + ["update", "--check", "--output", "json"]


def engine_line(engine: dict[str, Any]) -> str:
    """Die Engine-Aussage in einem Satz, mit der Karte, die gemeint ist.

    „Engine: aktuell" ist zu wenig: Die Engine-Fassung gilt je Plattform und je Backend, und für
    cuda13 kann der Feed eine neuere Fassung haben, die es für diese Karte gar nicht gibt
    (21.12.2026: 0.1.89 liegt nur als Metal-Build bei, die CUDA-Builds fehlen im Feed).
    """
    installiert = engine.get("installiert") or "?"
    card = " ".join(x for x in (engine.get("plattform"), engine.get("karte")) if x)
    if engine.get("status") == "available":
        return (language.t("helper.engine_new", values={"installiert": installiert,
                        "angeboten": engine.get("angeboten"), "karte": card})
                if installiert and engine.get("angeboten")
                else language.t("helper.engine_state", values={"installiert": installiert, "karte": card}))
    card_text = f" for {card}" if card else ""
    return language.t("helper.engine_no_new", values={"installiert": installiert, "karte": card_text})


def update_evaluate(answer: str) -> dict[str, Any]:
    """Die JSON-Auskunft von `strata update --check` in die Form des Tuners bringen.

    Die Antwort nennt je Modellform die **Startdatei** (`component`) samt installierter und
    angebotener Fassung — genau die Zuordnung, nach der der Tuner seine Optionen-Vorlagen pflegt.
    """
    try:
        data = json.loads(answer)
    except ValueError as exc:
        return {"fehler": f"die Update-Auskunft ist kein JSON: {exc}", "komponenten": [],
                "aktualisiert_notwendig": False, "modell_laeuft": False, "control": {}}
    if data.get("ok") is False:                 # Strata meldet Fehler im JSON (Status 7: noch
        err = data.get("error") or {}           # läuft einander) — der Grund gehört in die Karte
        grund = str(err.get("message") or "")
        if err.get("code") == 7 or "already running" in grund:
            grund = language.t("helper.update_busy")
        elif not grund:
            grund = language.t("helper.update_no_reason")
        return {"fehler": grund, "komponenten": [], "aktualisiert_notwendig": False,
                "modell_laeuft": False, "control": {}, "feed": "",
                "engine": {"status": "", "installiert": "", "angeboten": "", "plattform": "",
                           "karte": "", "download_bytes": 0}}
    components = []
    for entry in data.get("shape_engines") or []:
        components.append({
            "name": catalog._start_file_name(str(entry.get("component") or "")),
            "form": entry.get("shape", ""),
            "installiert": entry.get("installed") or "",
            "angeboten": entry.get("offered") or "",
            "status": entry.get("status") or "",
            "download_bytes": int(entry.get("download_bytes") or 0),
        })
    control = data.get("control") or {}
    engine_box = data.get("engine") or {}
    installiert = engine_box.get("installed") or {}
    offered = engine_box.get("offered") or {}
    engine = {
        "status": engine_box.get("status") or "",
        "installiert": installiert.get("version") or "",
        "angeboten": offered.get("version") or "",
        "plattform": installiert.get("platform") or offered.get("platform") or "",
        "karte": installiert.get("variant") or offered.get("variant")
                 or installiert.get("backend") or "",
        "download_bytes": int(offered.get("size") or engine_box.get("download_bytes") or 0),
    }
    to_get = [k["status"] for k in components if k["status"] == "available"]
    if control.get("status") == "available":
        to_get.append("control")
    if engine.get("status") == "available":
        to_get.append("engine")
    running = any(str(e.get("state")) == "serving" for e in data.get("serving") or [])
    return {"fehler": None, "komponenten": components, "control": control, "engine": engine,
            "aktualisiert_notwendig": bool(to_get), "modell_laeuft": running,
            "feed": str(((data.get("feed") or {}).get("source")) or "")}


def update_check(timeout: int = 180) -> dict[str, Any]:
    """`strata update --check` lesen: ändert nichts, nennt aber jede verfügbare Fassung."""
    try:
        result = subprocess.run(update_check_command(), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"fehler": f"die Prüfung läuft nicht: {exc}", "komponenten": [],
                "aktualisiert_notwendig": False, "modell_laeuft": False, "control": {}}
    report = update_evaluate(result.stdout)
    if report["fehler"] is not None and result.stderr:
        report = update_evaluate("")                       # Grund ist die Fehlerausgabe, nicht das JSON
        report["fehler"] = f"die Update-Auskunft kommt nicht: {result.stderr.strip().splitlines()[-1]}"
    elif report["fehler"] is None and result.returncode not in (0, None):
        report["fehler"] = f"strata update --check meldete Fehler (Status {result.returncode})"
    return report


def update_success(output: str) -> dict[str, Any]:
    """Die Ausgabe von `strata update` lesen: ok, Grund und die Meldung, die Strata nennt.

    Strata antwortet im JSON-Format, auch wenn es ablent — Fehler 7 heißt zum Beispiel, dass ein
    Server dient, den Strata nicht selbst gestartet hat und den es deshalb nicht anhalten kann.
    Diese Meldung aufzuschreiben ist der Unterschied zwischen „geht nicht" und einem Grund, den
    der Nutzer verstehen kann.
    """
    try:
        data = json.loads(output)
    except ValueError:
        text = (output or "").strip()
        return {"ok": False, "code": None, "meldung": text or "keine Ausgabe", "daten": {}}
    errors = data.get("error") or {}
    return {"ok": bool(data.get("ok")), "code": errors.get("code"),
            "meldung": str(errors.get("message") or ""), "daten": data}


def stop(profil: str | None = None) -> dict[str, Any]:
    if check_safe():
        raise PortBusyError(language.t("helper.test_piece_stop"))
    cmd = strata_command() + ["launch", "--stop"]
    if profil:
        cmd += ["--preset", profil]
    return _run(cmd)


def stop_every_instance(ports: list[int] | None = None, *, own: bool = True,
                        reporter=None) -> dict[str, Any]:
    """Alle Strata-Instanzen anhalten, die hier dienen — unabhängig davon, wer sie gestartet hat.

    Der Knopf auf der Optionsseite tut das, was `strata launch --stop` nicht kann: das Terminal kennt
    nur seine eigenen Startvorgänge. Ein Modell, das der Tuner gestartet hat (ein Neustart nach dem
    Übernehmen oder Messlauf), bleibt dem Terminal unbekannt — der Terminal-Befehl meldet
    „Nothing from `strata launch` is running“, obwohl das Modell weiter dient.

    Die Ports: ohne `ports` die laufend erkannten aus `own_runs()` und die Standard-Adresse 8080,
    damit auch ein Modell endet, das nirgends als laufend gilt. Ein Aufruf mit `ports` (der
    LAN-Helfer) hält nur diese Adressen an. Angehalten wird nur, was als Strata-Server erkannt wird;
    ein fremder Prozess auf dem Port wird gemeldet, aber nicht beendet.
    """
    if check_safe():
        raise PortBusyError(language.t("helper.test_piece_stop"))
    known: list[int] = [int(p) for p in (ports or []) if str(p).strip()]
    if not known and own:
        for item in own_runs():
            try:
                known.append(int(item.get("port") or 0))
            except (TypeError, ValueError):
                continue
        known.append(8080)            # die Adresse, die Strata ohne Angabe nimmt
    angehalten: list[int] = []
    gefunden: list[int] = []
    gruende: list[str] = []
    for port in dict.fromkeys(p for p in known if p > 0):
        pid = worker_on_port(port)
        if pid is None:
            if not port_free(port):
                gruende.append(language.t("helper.other_server", values={"port": port}))
            continue
        gefunden.append(pid)
        if not worker_stop(port, reporter=reporter):
            gruende.append(language.t("helper.stop_failed", values={"port": port, "pid": pid}))
            continue
        angehalten.append(port)
        if not port_becomes_free(port, timeout=10.0):
            gruende.append(language.t("helper.port_keeps_busy", values={"port": port,
                                                                       "pid": worker_on_port(port)}))
    return {"ok": bool(angehalten) and not gruende, "ports": angehalten, "gefunden": gefunden,
            "anzahl": len(angehalten), "meldung": "; ".join(gruende)}


def run_config_ports() -> list[int]:
    """Die Ports in den Lauf-Confs und Modellinstallationen — ohne zu fragen, ob dort etwas dient."""
    ports: list[int] = []
    for folder in (RUN_FOLDER, INSTALL_FOLDER):
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.json")):
            if not _readable(p) or p.name.endswith(".choices.json"):
                continue
            try:
                port = int(_load(p).get("port") or 0)
            except (OSError, ValueError, TypeError):
                continue
            if port and port not in ports:
                ports.append(port)
    return ports


def pgrep_server_argv(port: int) -> list[str]:
    """Der pgrep-Befehl, der einen Strata-Server auf diesem Port findet.

    Der Strich `--` vor dem Muster ist nötig: ein Muster, das mit `--port` anfängt, gilt pgrep sonst
    als eigene Option und der Suchlauf meldet nichts zurück (so geschehen am 21.12.2026, 00:36 Uhr,
    als der Tuner das laufende Modell des Terminals nicht fand)."""
    return ["pgrep", "-f", "--", rf"--port {port}( |$)"]


def server_command_recognized(command_line: str, port: int) -> bool:
    """Ob eine Befehlszeile einen Strata-Server auf diesem Port nennt.

    Zwei Formen: der Arbeiter des Tuners (`…/serve/server.py --config … --port 8080`) und der Server
    des Terminals oder der App (`… -m serve.server --config … --port 8080`). Die zweite Form wurde am
    21.12.2026, 00:36 Uhr nicht erkannt: ein über `strata launch` laufendes Modell galt als „Server,
    der kein Strata-Arbeiter ist", und der Neustart brach ab, obwohl die Config geschrieben war."""
    if f"--port {port}" not in command_line and f"--port={port}" not in command_line:
        return False
    return "serve/server.py" in command_line or "-m serve.server" in command_line


def port_becomes_free(port: int, timeout: float = 30.0) -> bool:
    """Auf das Freiwerden des Portes warten — ein angehaltenes Modell gibt seine Adresse erst nach
    dem Herunterfahren frei."""
    end = time.time() + timeout
    while time.time() < end:
        if port_free(port):
            return True
        time.sleep(0.5)
    return port_free(port)


def port_make_free(port: int, reporter=None, profil: str | None = None) -> tuple[bool, str]:
    """Den Port eines Strata-Servers frei machen, bevor etwas Neues startet.

    Der Worker und seine Engine werden zuerst sofort beendet. Erst danach wartet
    `port_becomes_free` bis zu 30 Sekunden darauf, dass der Port wirklich frei ist.
    `strata launch --stop` bleibt nur ein Fallback, wenn das direkte Beenden nicht
    möglich war: sein SIGTERM lässt den Server bis zu 30 Sekunden Anfragen abarbeiten.
    Gibt (angehalten, grund) zurück."""
    if port_free(port):
        return False, ""
    pid = worker_on_port(port)
    if pid is None:
        return False, language.t("helper.other_server", values={"port": port})
    t0 = time.monotonic()
    signalled = worker_stop(port, reporter=reporter)
    if signalled and port_becomes_free(int(port)):
        if reporter:
            reporter(language.t("helper.worker_stopped",
                        values={"port": port, "zeit": f"{time.monotonic() - t0:.1f}"}))
        return True, ""
    if not signalled and profil:
        if stop(profil).get("ok") and port_becomes_free(int(port)):
            if reporter:
                reporter(language.t("helper.over_terminal_stopped",
                                 values={"profil": profil, "port": port,
                                        "zeit": f"{time.monotonic() - t0:.1f}"}))
            return True, ""
        if reporter:
            reporter(language.t("helper.over_terminal_nothing",
                             values={"port": port, "pid": pid,
                                    "zeit": f"{time.monotonic() - t0:.1f}"}))
    return False, language.t("helper.port_keeps_busy", values={"port": port, "pid": pid})


def stop_all(ports: list[int] | None = None, reporter=None) -> dict[str, Any]:
    """Alle Strata-Server anhalten, die hier dienen — ohne Rücksicht darauf, wer sie gestartet hat.

    `strata launch --stop` kennt nur die eigenen Startvorgänge. Ein Modell, das der Tuner gestartet
    hat (beim Übernehmen oder Messlauf), bleibt dem Terminal unbekannt: der Terminal-Befehl meldet
    „Nothing from `strata launch` is running“, obwohl das Modell dient. Deshalb wird hier jeder
    bekannte Port direkt gefragt und der Arbeiter samt Engine beendet.

    Die Ports: die laufenden aus `own_runs()`, dazu der eingetragene Standard-Port. Es wird nur
    angehalten, was als Strata-Server erkannt wird — ein fremder Prozess auf dem Port bleibt stehen.
    """
    if check_safe():
        raise PortBusyError(language.t("helper.test_piece_stop"))
    known: list[int] = []
    for port in (ports or []):
        try:
            known.append(int(port))
        except (TypeError, ValueError):
            continue
    if not known:
        for item in own_runs():
            try:
                known.append(int(item.get("port") or 0))
            except (TypeError, ValueError):
                continue
        known.append(8080)                       # die Adresse, die Strata ohne Angabe nimmt
    angehalten: list[int] = []
    gefunden: list[int] = []
    grund: list[str] = []
    for port in dict.fromkeys(p for p in known if p):
        pid = worker_on_port(port)
        if pid is None:
            continue
        gefunden.append(pid)
        if worker_stop(port, reporter=reporter):
            angehalten.append(port)
        else:
            grund.append(language.t("helper.stop_failed", values={"port": port, "pid": pid}))
    waiting = [p for p in angehalten if not port_becomes_free(p, timeout=10.0)]
    for port in waiting:
        grund.append(language.t("helper.port_keeps_busy", values={"port": port,
                                                                 "pid": worker_on_port(port)}))
    return {"ok": bool(angehalten) and not grund, "ports": angehalten,
            "gefunden": gefunden, "meldung": "; ".join(grund),
            "anzahl": len(angehalten)}


def new_start(profil: str | None = None, config: str | None = None, port: int | None = None,
                *, force: bool = False, reporter=None) -> dict[str, Any]:
    """Dasselbe Modell mit derselben Vorgabe neu starten. Mit config: eine geänderte Fassung starten.

    `zwingen` hält vorher den Arbeiter auf dem Port an: ohne das scheitert der Neustart an
    „Port already in use", wenn der laufende Arbeiter dem Terminal nicht bekannt ist."""
    before = ""
    if force and port and not config:
        stopped, before = port_make_free(int(port), reporter=reporter, profil=profil)
        if before:
            return {"ok": False, "befehl": "Portfreigabe", "quelle": str(config or profil or ""),
                    "ausgabe": "", "fehler": before}
        if stopped and reporter:
            reporter(f"der Arbeiter auf Port {port} wurde angehalten")
    if config:
        # Vor dem Start: tote Paketverweisungen auf die jetzigen Ordner stellen (heal_paths —
        # derselbe Grund wie im Update-Lauf; ein directer Start nach einem Update erwischt
        # sonst wieder den gelöschten Ordner).
        try:
            daten = read_config(config)
            geaendert = (heal_paths(daten) + heal_dopplungen(daten) + heal_grenzen(daten)
                         + heal_chunk_kontext(daten) + heal_foreign_flags(daten)
                         + heal_parallel_slots(daten))
            if geaendert:
                write_config(daten)
                if reporter:
                    reporter(f"die Pfade und Flags der Datei {Path(config).name} wurden "
                             f"auf die jetzigen Pakete und Werte gesetzt")
        except (OSError, ValueError):
            pass                                   # Startversuch läuft mit der alten Datei weiter
        # Die Datei ist die Stelle, in der die abgestimmten Werte stehen: das Preset kennt sie nicht
        # (es hält die Aufbaustreit fest, nicht die Flags), und `strata launch --preset` schreibt die
        # Lauf-Config neu. Also direkt den Arbeiter mit dieser Datei starten.
        worker = Worker(str(config), int(port or 8080))
        worker.profil = profil if force else None
        try:
            ready, reason = worker.start(timeout=900.0, reporter=reporter)
        except PortBusyError as exc:
            ready, reason = False, str(exc)
        vergesse_vorrat()          # was hier dient, hat sich gerade geändert
        return {"ok": ready, "befehl": f"Arbeiter auf Port {int(port or 8080)} aus {config}",
                "quelle": str(config), "ausgabe": reason or "",
                "fehler": "" if ready else (reason or "der Arbeiter startet nicht")}
    cmd = strata_command() + ["launch", "--yes", "--no-tui", "--restart"]
    if profil:
        cmd += ["--preset", profil]
    if port:
        cmd += ["--port", str(port)]
    result = _run(cmd)
    vergesse_vorrat()              # das Terminal hat gerade ein anderes Modell übernommen
    if before and not result.get("ok"):
        result["vorher"] = before
    return result


def _run(cmd: list[str], timeout: int = 900) -> dict[str, Any]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "befehl": " ".join(cmd), "fehler": str(exc)}
    return {"ok": proc.returncode == 0, "befehl": " ".join(cmd),
            "ausgabe": (proc.stdout or "").strip()[-4000:], "fehler": (proc.stderr or "").strip()[-2000:]}


# --------------------------------------------------------------------------- der laufende Server

def url(port: int, host: str = "127.0.0.1") -> str:
    return f"http://{host}:{port}"


def frage(port: int, path: str, *, data: dict | None = None, methode: str = "GET",
          timeout: float = 30.0, keys: str | None = None) -> tuple[int, Any]:
    """Eine Anfrage an den laufenden Strata-Server; der API-Schluessel wird nur weitergegeben, wenn er gegeben ist."""
    req = urllib.request.Request(url(port) + path, method=methode)
    if data is not None:
        req.add_header("content-type", "application/json")
        req.data = json.dumps(data).encode("utf-8")
    if keys:
        req.add_header("authorization", f"Bearer {keys}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as answer:
            text = answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(text)
        except ValueError:
            return exc.code, {"roh": text[:2000]}
    except (urllib.error.URLError, OSError) as exc:
        return 0, {"fehler": str(exc)}
    try:
        return 200, json.loads(text)
    except ValueError:
        return 200, {"roh": text[:2000]}


def wait_for_ready(port: int, timeout: float = 900.0, process: subprocess.Popen | None = None,
                     config: str | None = None) -> bool:
    """Auf /health warten; ein toter Prozess zählt sofort als Scheitern.

    Mit `prozess` und `config` wird nicht nur irgendein Server auf dem Port akzeptiert: der neue
    Arbeiter muss selbst dienen und genau diese Datei lesen. Ein `/health` des alten Servers ist sonst
    schon bereit, während der neue noch gar nicht gebunden hat (21.12.2026, beim Messlauf)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if process is not None and process.poll() is not None:
            return False
        code, _ = frage(port, "/health", timeout=2.0)
        if code == 200:
            pid = getattr(process, "pid", None)
            if pid is None:
                return True
            if worker_on_port(port) == pid and (not config or config_on_port(port) == str(config)):
                return True
        time.sleep(0.4)
    return False


# --------------------------------------------------------------------------- ein Arbeiter für Messläufe

class PortBusyError(RuntimeError):
    """Auf dem Port dient ein Server, den der Tuner nicht selbst gestartet hat. Ein Messlauf darf
    dann nicht einfach weiterlaufen: er würde sonst die alten Werte des laufenden Modells messen und
    das Ergebnis für die neuen halten (so geschehen am 20.12.2026 ab 17:04 Uhr)."""


def check_safe() -> bool:
    """True, während ein Prüfstück läuft: nichts auf dieser Maschine darf ein laufendes Modell
    anhalten, solange ein Prüfstück es nicht wieder hochfährt.

    Am 21.12.2026, 00:47 Uhr hat ein Prüfstück das laufende Modell des Terminals beendet — es hat
    `worker_stop` nicht durchgespielt bekommen und der Port war durch die echte Engine belegt.
    Die Prüfstücke setzen die Umgebungsvariable `STRATA_TUNER_PRUEFUNG`; wer ein echtes Anhalten
    wirklich prüfen will, schaltet die Variable bewusst ab."""
    return bool(os.environ.get("STRATA_TUNER_PRUEFUNG"))


def _last(pattern: str, text: str) -> re.Match | None:
    """Der letzte Fund des Musters: ein Kandidat schreibt seine Zahlen erst am Ende seiner Engine."""
    hit = None
    for versuch in re.finditer(pattern, text):
        hit = versuch
    return hit


def memory_from_log(path: Path | str) -> dict[str, Any]:
    """Die Speicher- und Expertenzahlen aus der Engine-Ausgabe eines Kandidaten.

    Die Engine nennt sie beim Start und beim Ablauf (`expert cache: 13 cached, 0 missed, 10442 MB`
    und `Memory: 22.12 / 4.58 / 31.98 GB (38.8%), processes: total 22.12 GB = 17.44 GPU + 4.68 CPU`).
    Gelesen wird die **letzte** Zeile jeder Art, weil ein Kandidat seine eigene Engine hat."""
    output: dict[str, Any] = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return output
    counter = _last(r"experts cached:\s*(\d+) cached,\s*(\d+) missed(?:,\s*(\d+) MB)?", text)
    without_e = _last(r"expert cache:\s*(\d+) cached,\s*(\d+) missed(?:,\s*(\d+) MB)?", text)
    hit = counter or without_e
    if hit:
        output["experten_im_cache"] = int(hit.group(1))
        output["experten_verworfen"] = int(hit.group(2))
        if hit.group(3):
            output["experten_mib"] = int(hit.group(3))
    hits = _last(r"Memory:\s*([\d.]+)\s*/\s*([\d.]+)\s*/\s*([\d.]+)\s*GB", text)
    when = _last(r"=\s*([\d.]+)\s*GPU\s*\+\s*([\d.]+)\s*CPU", text)
    if hits:
        output["engine_belegt_ganz"] = float(hits.group(1))
        output["engine_leer_ganz"] = float(hits.group(2))
        output["engine_ganz_gesamt"] = float(hits.group(3))
    if when:
        output["grafik_belegt_ganz"] = float(when.group(1))
        output["arbeiter_belegt_ganz"] = float(when.group(2))
    lader = _last(r"experts loaded:\s*([\d.]+)\s*GiB", text)
    if lader:
        output["experten_ganz_giB"] = float(lader.group(1))
    return output


def memory_state() -> dict[str, Any]:
    """Der freie Speicher des Rechners in MiB: RAM aus `/proc/meminfo`, Grafik aus `nvidia-smi`.

    Beide Zahlen gehören zu jedem Kandidaten dazu: ein Wert, der Grafikspeicher oder RAM knapper
    macht, ist kein Tempo-Gewinn, sondern eine andere Rechnung."""
    output = {"ram_ganz": 0, "ram_leer": 0, "vram_belegt": 0, "vram_ganz": 0, "vram_leer": 0}
    try:
        lines = Path("/proc/meminfo").read_text(encoding="utf-8").splitlines()
        spalten = {line.split(":")[0]: int(line.split()[1]) for line in lines}
        output["ram_ganz"] = spalten.get("MemTotal", 0)
        output["ram_belegt"] = spalten.get("MemTotal", 0) - spalten.get("MemAvailable", 0)
        output["ram_leer"] = spalten.get("MemAvailable", 0)
    except (OSError, ValueError):
        pass
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free",
                                   "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=6.0)
        spalten = [float(value) for value in result.stdout.strip().splitlines()[0].split(",")]
        output["vram_ganz"], output["vram_belegt"], output["vram_leer"] = spalten[:3]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return output


def port_free(port: int) -> bool:
    """Ist der Port wirklich frei? `/health` allein reicht nicht: während des Herunterfahrens
    antwortet der Server oft schon nicht mehr, während sein Socket den Port noch belegt."""
    code, _ = frage(port, "/health", timeout=1.5)
    if code == 200:
        return False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            # Der neue Server bindet auf POSIX mit SO_REUSEADDR; genau so prüfen wir hier auch.
            # Sonst steht ein Port als „belegt" da, obwohl der neue Server problemlos starten würde.
            if os.name != "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", int(port)))
    except OSError:
        return False
    return True


def server_pids_on_port(port: int) -> list[int]:
    """Alle Prozessnummern eines Strata-Servers auf diesem Port — nicht nur die erste.

    Mehrere Prozesse auf demselben Port kommen vor, wenn ein Server gerade neu startet: der alte
    arbeitet Anfragen ab, während der neue schon die Adresse hält. Die einzelnen Prozesse sind
    die Suche von `worker_on_port`, die hier nur gesammelt werden (23.12.2026: ein Knopf
    „stop engine“ musste alle treffen, sonst blieb eine Instanz dienen."""
    try:
        proc = subprocess.run(pgrep_server_argv(port),
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for pid in (proc.stdout or "").split():
        if not (pid.isdigit() and int(pid) != os.getpid()):
            continue
        try:
            command_line = Path(f"/proc/{int(pid)}/cmdline").read_text(encoding="utf-8")
        except OSError:
            continue
        if server_command_recognized(command_line.replace("\0", " "), port):
            found.append(int(pid))
    return found


def worker_on_port(port: int) -> int | None:
    """Der Prozess des Strata-Arbeiters auf diesem Port — gleich, ob das Terminal, die App oder der
    Tuner ihn gestartet hat.

    Ein Modell, das der Tuner am Laufende wieder hochgeladen hat, kennt das Terminal nicht — ein
    `strata launch --stop` läuft dann ins Leere und hält trotzdem weiter. Deshalb wird hier der
    Arbeiter direkt gesucht (seine Befehlszeile enthält serve/server.py und den Port)."""
    try:
        proc = subprocess.run(pgrep_server_argv(port),
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = (proc.stdout or "").split()
    for pid in lines:
        if not (pid.isdigit() and int(pid) != os.getpid()):
            continue
        try:
            command_line = Path(f"/proc/{int(pid)}/cmdline").read_text(encoding="utf-8")
        except OSError:
            continue
        if server_command_recognized(command_line.replace("\0", " "), port):
            return int(pid)
    return None


def process_start_time(pid: int) -> float | None:
    """Der Zeitpunkt (Sekunden seit Epoch) des Prozessstarts; der /proc-Eintrag entsteht mit dem
    Prozess, sein `st_ctime` ist deshalb dessen Startzeit."""
    try:
        return Path(f"/proc/{pid}").stat().st_ctime
    except OSError:
        return None


def _worker_engine_processes(pid: int) -> list[int]:
    """Die Engine-Prozesse in der eigenen Session des Workers, ohne fremde Modelle zu treffen."""
    getsid = getattr(os, "getsid", None)
    if getsid is None:
        return []
    try:
        session = getsid(pid)
    except OSError:
        return []
    result: list[int] = []
    for engine_pid in engine_process():
        if engine_pid == pid:
            continue
        try:
            if getsid(engine_pid) == session:
                result.append(engine_pid)
        except OSError:
            continue
    return result


def worker_stop(port: int, reporter=None) -> bool:
    """Worker und dessen Engine sofort beenden; das Warten auf den Port ist Aufgabe des Aufrufers.

    SIGTERM würde der Server mit bis zu 30 Sekunden Drain-Zeit beantworten. SIGKILL beendet
    stattdessen sofort. Nur Engine-Prozesse in der Session des Workers werden mitgenommen;
    eine Prozessgruppe oder alle Engines auf dem Rechner werden nicht angefasst."""
    if check_safe():
        raise PortBusyError(
            f"ein Prüfstück darf auf Port {port} kein laufendes Modell anhalten — es startet es "
            f"nicht wieder hoch; für eine echte Prüfung die Variable STRATA_TUNER_PRUEFUNG absetzen")
    pid = worker_on_port(port)
    if pid is None:
        return port_free(port)
    if reporter:
        reporter(f"der eigene Arbeiter auf Port {port} (Prozess {pid}) wird sofort beendet")
    engines = _worker_engine_processes(pid)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        return False
    for engine_pid in engines:
        try:
            os.kill(engine_pid, signal.SIGKILL)
        except OSError:
            pass
    vergesse_vorrat()              # der Port ist wieder frei: die Dienen-Auskunft neu holen
    return True


def engine_process() -> list[int]:
    """Die Prozesse, die hier eine Strata-Engine darstellen und Grafikspeicher halten können.

    Seit den Familien-Bauten liegen die Engine-Programme nicht mehr nur unter `components/engine`,
    sondern auch unter `components/shapes/<familie>/engine` (NemoChonk heißt dort
    `strata-nemochonk`). Die alten Suchmuster haben diesen Prozess übersehen und hielten einen noch
    laufenden Engine-Prozess für leer (21.12.2026, gemessen an PID 777229)."""
    paths = {str(d) for d in (HOME / ".local/share/strata/components/engine",
                              HOME / ".local/share/strata/components/shapes") if d.is_dir()}
    if not paths or not Path("/proc").is_dir():
        try:
            proc = subprocess.run(["pgrep", "-f", "components/(engine|shapes)/[^ ]*/strata( |-|$)"],
                                  capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return []
        return [int(pid) for pid in (proc.stdout or "").split()
                if pid.isdigit() and int(pid) != os.getpid()]
    out: list[int] = []
    for entry in Path("/proc").glob("[0-9]*"):
        pid = int(entry.name)
        if pid == os.getpid():
            continue
        args = process_args(pid)
        if not args:
            continue
        exe = str(Path(args[0]))
        if not Path(exe).name.startswith("strata"):
            continue
        if any(exe.startswith(str(p) + "/") for p in paths):
            out.append(pid)
    return out


def engine_stop(timeout: float = 20.0, reporter=None) -> str:
    """Engine-Prozesse, die nach einem Arbeiter sterben wollten und es nicht taten, hart beenden.

    Ein hängender Engine-Prozess hält den Grafikspeicher: der nächste Start schlägt beim ersten
    cudaMalloc fehl, statt neu zu messen. Angehalten wird nur, was der Tuner selbst übernommen hat."""
    pids = engine_process()
    if not pids:
        return ""
    vergesse_vorrat()              # hier stirbt ein Engine-Prozess: die Dienen-Auskunft neu holen
    if reporter:
        reporter(f"die Engine (Prozess {' '.join(map(str, pids))}) gibt den Speicher nicht frei; "
               f"sie wird hart beendet")
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    end = time.time() + timeout
    while time.time() < end:
        if not engine_process():
            return ""
        time.sleep(0.5)
    for pid in engine_process():
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    end = time.time() + 5.0
    while time.time() < end:
        if not engine_process():
            return ""
        time.sleep(0.5)
    return language.t("helper.engine_keeps",
                      values={"prozesse": ", ".join(map(str, engine_process()))})


def wait_for_empty_engine(timeout: float = 45.0, reporter=None) -> bool:
    """Warten, bis kein Engine-Prozess mehr läuft, der den Grafikspeicher hält.

    Ein beendeter Arbeiter gibt den Speicher erst beim letzten Kind ab. Wer zu früh startet, scheitert
    am ersten cudaMalloc — gemessen am 20.12.2026: 9 804 MiB eines noch sterbenden Prozesses gegen
    980 MiB frei. `melder` bekommt einmal den Satz fürs Protokoll, damit ein Warten nicht bloß
    stillsteht. Wahr zurück gibt an, ob alles frei ist; nach der Frist wird trotzdem gestartet."""
    end = time.time() + timeout
    reported = False
    while time.time() < end:
        pids = engine_process()
        if not pids:
            return True
        if not reported and reporter:
            reported = True
            reporter("wartet, bis der vorige Engine-Prozess den Grafikspeicher freigibt")
        time.sleep(1.0)
    return not engine_process()


def prozess_anhalten(proc: "subprocess.Popen", timeout: int) -> None:
    """Eine abgekoppelte Prozessgruppe sauber anhalten: erst SIGTERM (trifft auch ihre Kinder),
    nach `timeout` Sekunden SIGKILL. Der Starter läuft mit `start_new_session` in einer eigenen
    Gruppe — nur über die Gruppe ist auch sein Downloader-Kind zu erreichen (27.12.2026). Ist die
    Gruppe schon weg, fällt der Helper auf das einzelne Kind zurück; ein bereits beendeter
    Prozess wirft nicht. Dieselbe Regel für Pause und Engine-Stop (davor zweimal derselbe Code)."""
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except OSError:
        try:
            proc.terminate()
        except OSError:
            pass
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()


class Worker:
    """Startet den Strata-Arbeiter mit einer gegebenen Config selbst, damit ein Messlauf die
    laufende Konfiguration nicht anfassen muss, solange genug Speicher frei ist."""

    def __init__(self, config: str, port: int, *, protokol: str | None = None) -> None:
        self.config = str(config)
        self.port = int(port)
        self.log = Path(protokol) if protokol else Path(config).with_suffix(".tuner.log")
        self.process: subprocess.Popen | None = None
        self.profil: str | None = None

    def _argv(self) -> list[str]:
        data = json.loads(Path(self.config).read_text(encoding="utf-8"))
        exe = str(data.get("exe") or "")
        worker_dir = _worker_folder(data)
        python = _python(data, worker_dir)
        # Die Adresse der Config, nicht die schlechteste: ein Modell, das dem Rechner im Netz dient,
        # soll nach dem Lauf wieder im Netz dienen (access lan, gemerkt am 20.12.2026, 19:28 Uhr).
        host = str(data.get("host") or "127.0.0.1")
        return [python, str(Path(worker_dir) / "serve" / "server.py"), "--engine", "strata",
                "--config", self.config, "--host", host, "--port", str(self.port)]

    def _port_make_free(self, reporter=None) -> tuple[bool, str]:
        """Den eigenen Port frei machen, bevor der Arbeiter startet.

        Ohne das läuft der neue Arbeiter nicht an („port is already in use“), die alte Engine aber
        antwortet weiter auf /health — der Lauf misst dann still gegen das alte Modell mit den alten
        Werten. Ein Strata-Arbeiter auf dem Port wird übernommen, weil das in diesem Modus der Zweck
        ist; ein anderer Server ist ein Grund abzubrechen. Gibt (übernommen, grund) zurück."""
        stopped, reason = port_make_free(int(self.port), reporter=reporter, profil=self.profil)
        if reason:
            raise PortBusyError(language.t("helper.port_change", values={"grund": reason}))
        return stopped, ""


    def start(self, timeout: float = 900.0, reporter=None) -> tuple[bool, str]:
        argv = self._argv()
        taken_over, reason = self._port_make_free(reporter)
        if reason:
            return False, reason
        if not wait_for_empty_engine(reporter=reporter) and taken_over:
            # Der übernommene Arbeiter hat seine Engine nicht mitgenommen: ohne das hier bliebe der
            # Speicher belegt und der nächste Start scheitert beim ersten cudaMalloc.
            reason = engine_stop(reporter=reporter)
            if reason:
                return False, reason
        self.log.parent.mkdir(parents=True, exist_ok=True)
        file = self.log.open("w", encoding="utf-8")
        self.process = subprocess.Popen(argv, cwd=_worker_folder(json.loads(Path(self.config).read_text(encoding="utf-8"))),
                                        stdout=file, stderr=subprocess.STDOUT, start_new_session=True)
        if wait_for_ready(self.port, timeout, self.process, self.config):
            return True, ""
        end = self._errors_log()
        self.stop()
        return False, end

    def _errors_log(self) -> str:
        """Das Protokoll des gescheiterten Starts: die Arbeiterausgabe und die Engine-Datei.

        Die Engine schreibt bei Familien wie NemoChonk in ihre eigene Log-Datei; der eigentliche
        Fehler (zum Beispiel „VRAM budget too small for the expert pool“) steht dort und nicht in der
        kurzen Arbeiterausgabe (21.12.2026, Messlauf)."""
        parts: list[str] = []
        paths = [self.log]
        try:
            engine_path = str(json.loads(Path(self.config).read_text(encoding="utf-8")).get("log") or "")
            if engine_path:
                paths.append(Path(engine_path))
        except (OSError, ValueError):
            pass
        for path in paths:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                parts.append(text[-4000:])
        return "\n\n--- ---\n\n".join(parts)[-8000:]

    def stop(self) -> None:
        if self.process is None:
            return
        prozess_anhalten(self.process, 60)
        self.process = None


def _worker_folder(data: dict[str, Any]) -> str:
    cwd = str(data.get("cwd") or "")
    if cwd and (Path(cwd) / "serve" / "server.py").is_file():
        return cwd
    for build in sorted((HOME / ".local/share/strata/components/control").glob("*"),
                        key=lambda p: (_version_key(p), p.name), reverse=True) \
            if (HOME / ".local/share/strata/components/control").is_dir() else []:
        if (build / "serve" / "server.py").is_file():
            return str(build)
    return str(HOME / ".local/share/strata/terminal/current")


def _python(data: dict[str, Any], worker_dir: str) -> str:
    p = Path(worker_dir) / "python"
    if p.is_dir():
        for candidate in sorted(p.glob("bin/python3*")):
            return str(candidate)
    return sys.executable


# --------------------------------------------------------------- Modelle: Menü, Stand, Löschen

#: Das Menü aus der Control-Fassung liest der Tuner mit dem mitgelieferten Python aus
#: `setup.py` (nur importieren, kein setup-Lauf); so bleiben Familie, Baugrößen, RAM-Plan
#: und Formate genau so, wie Strata sie ausliefert. Jede Baugröße trägt eine Quelle-Kategorie
#: in `weg`: "strata" (Strata lädt sie), "strata_name" (Strata lädt sie, wenn man den Namen
#: nennt — Glimmers erweiterte Quants), "datei" (die Person holt die Datei selbst, meist von
#: Hugging Face, und fügt sie hinzu) und "alt" (ehemals angeboten; Strata lädt sie nicht mehr,
#: eine installierte Kopft funktioniert weiter). Die `hf`-Liste nennt die Hugging-Face-Ordner
#: der Familie, damit die Seite auf ihre Online-Quellen verlinken kann.
_MENU_AUSWERTUNG = """
import json
import setup
ALLEN = {}
for tabelle in ("FAMILIES", "OWN_PATH_FAMILIES", "HY4_FAMILIES", "INKLING_FAMILIES",
                "LING32_FAMILIES", "QWEN4_FAMILIES", "NEMOCHONK_FAMILIES",
                "GLIMMER_FAMILIES", "DSV41_FAMILIES"):
    ALLEN.update(getattr(setup, tabelle, {}) or {})
FIT_MODULES = {"inkling-2-mini": getattr(setup, "inkling_fit", None),
               "hy4-flash": getattr(setup, "hy4_fit", None)}
#: what each family's legacy_models table really means (read at 0.1.93):
#: glimmer lists its extended quants (setup fetch them when --model names them),
#: nemochonk lists the sizes of the person's own community files, and inkling lists
#: the 0.2.22 Unsloth quants — those are not in the interactive menu, but install_inkling2
#: takes the --model name and sources_for() still has their pinned HF sources: downloadable.
WEG_LEGACY = {"glimmer": "strata_name", "nemochonk": "datei", "inkling-2-mini": "strata_name"}
#: the maker of each build (its own credit field, else the build name): the page groups by it,
#: so 41 Glimmer rows read as Unsloth 16 · Kujirachan 16 · GSQ-RCO 8 · Meta 1 · Strata pack.
def geber(bauname, credit, format, weg):
    credit = str(credit or "")
    if str(weg) == "datei":
        return "community / own files"
    if "Kujirachan" in credit:
        return "Kujirachan (CHiPS-Abliterated)"
    if "IST Austria DASLab" in credit:
        return "GSQ-RCO · ISTA-DASLab"
    if "Unsloth" in credit:
        return "Unsloth"
    if "Meta official" in credit:
        return "Meta"
    if credit.startswith("Strata quantization") or "Strata pack base" in credit:
        return "Strata pack"
    if credit.strip():
        return credit[:48]
    n = str(bauname)
    if n.startswith("UkisAI"):
        return "UkisAI (Swift fine-tune)"
    if n.startswith("AD-Uncensored"):
        return "AtomicChat Uncensored"
    if n.endswith("-abliterated"):
        return "Abiray (Uncensored)" if n == "GSQ-RCO-Q4_K_S-abliterated" else "SC117 (abliterated)"
    if n.startswith("GSQ-RCO"):
        return "GSQ-RCO · ISTA-DASLab"
    if n.startswith("UD-"):
        return "Unsloth"
    if str(format) == "strata" or not str(format):
        return "Strata pack"
    return ""
REPO_ATTR = {"inkling-2-mini": ("inkling_family", ("STRATA_REPO", "UNSLOTH_REPO", "GSQ_REPO")),
             "glimmer": ("glimmer_family", ("ORIGINAL_REPO", "GSQ_REPO", "UNSLOTH_REPO",
                                            "KUJIRACHAN_GSQ_REPO", "KUJIRACHAN_UNSLOTH_REPO")),
             "nemochonk": ("nemochonk_family", ("HF_REPO", "ORIGINAL_REPO", "CHIPS_REPO")),
             "deepseek41": ("dsv41_family", ("ORIGINAL_REPO", "GSQ_REPO")),
             "hy4-flash": ("hy4_gguf", ("REPO",)),
             "qwen4-35b-a3b": ("qwen4_family", ("HF_REPO", "GGUF_REPO", "KQ_REPO", "MTP_REPO"))}
menu = {}
for key, spec in ALLEN.items():
    entry = {}
    for feld in ("title", "by", "about", "name", "tag", "arch"):
        wert = spec.get(feld)
        if isinstance(wert, str):
            entry[feld] = wert
    hf = []
    quell = spec.get("hf")
    if isinstance(quell, str):
        hf.append(quell.split("{")[0].rstrip("/"))
    modul = REPO_ATTR.get(key)
    if modul:
        packet = getattr(setup, modul[0], None)
        for attr in modul[1]:
            repo = getattr(packet, attr, None) if packet else None
            if isinstance(repo, str) and repo:
                url = "https://huggingface.co/" + repo.strip("/")
                if url not in hf:
                    hf.append(url)
    entry["hf"] = hf
    fit = FIT_MODULES.get(key)
    def groesse(bauspec, bauname):
        baugroesse = bauspec.get("download_gb")
        if baugroesse is None and fit is not None:
            baudaten = (getattr(fit, "BUILDS", {}) or {}).get(bauname) or {}
            baugroesse = baudaten.get("file_gb") or baudaten.get("footprint_gb")
        if baugroesse is None:
            vorlage = spec.get("file") or ""
            name = vorlage.replace("{q}", bauname).replace("{i}", "1")
            for schluessel, wert in (spec.get("sha256") or {}).items():
                if isinstance(wert, (tuple, list)) and schluessel == name:
                    gesamt = float(wert[0])
                    mm = spec.get("mmproj")
                    if mm and isinstance((spec.get("sha256") or {}).get(mm), (tuple, list)):
                        gesamt += float(spec["sha256"][mm][0])
                    baugroesse = gesamt / 1e9
                    break
        return baugroesse
    bauten = []
    for bauname, bauspec in (spec.get("models") or {}).items():
        if isinstance(bauspec, dict):
            eintrag = {"size": str(bauname), "about": str(bauspec.get("about") or ""),
                       "ram_gb": bauspec.get("ram_gb"), "format": str(bauspec.get("format") or ""),
                       "weg": "strata"}
            gb = groesse(bauspec, bauname)
            if gb is not None:
                eintrag["download_gb"] = gb
            eintrag["geber"] = geber(bauname, bauspec.get("credit"), eintrag["format"], "strata")
            bauten.append(eintrag)
    for bauname, bauspec in (spec.get("legacy_models") or {}).items():
        if isinstance(bauspec, dict):
            weg = WEG_LEGACY.get(key, "alt")
            format = str(bauspec.get("format") or "gguf")
            bauten.append({"size": str(bauname), "about": str(bauspec.get("about") or ""),
                           "ram_gb": bauspec.get("ram_gb"),
                           "format": format, "weg": weg,
                           "geber": geber(bauname, bauspec.get("credit"), format, weg)})
    if not bauten:  # the GGUF families: their sizes stand in setup.MODELS with a "families" tuple
        for modellname, modspec in setup.MODELS.items():
            famen = modspec.get("families", ("qwen", "swift"))   # same rule as setup.py itself
            if key in famen:
                bauten.append({"size": str(modellname), "about": str(modspec.get("about") or ""),
                               "download_gb": modspec.get("download_gb"),
                               "ram_gb": modspec.get("ram_gb"), "format": "gguf", "weg": "strata",
                               "geber": geber(modellname, modspec.get("credit"), "gguf", "strata")})
    if key == "hy4-flash":   # AngelSlim's GGUF builds carry no credit field
        for b in bauten:
            if not b.get("geber"):
                b["geber"] = "AngelSlim (GGUF)"
    entry["bauten"] = bauten
    menu[key] = entry
print(json.dumps({"ok": True, "menu": menu}))
"""


def models_menu(timeout: int = 60) -> dict[str, Any]:
    """Das Installationsmenü der installierten Control-Fassung: Familien, Baugrößen, RAM-Plan.
    Readend; `setup.py` wird nur importiert, kein setup-Lauf."""
    control = _worker_folder({})
    if not (Path(control) / "setup.py").is_file():
        return {"fehler": "no control setup.py"}
    python = Path(control) / "python"
    Interpreter = sys.executable
    if python.is_dir():
        for candidate in sorted(python.glob("bin/python3*")):
            Interpreter = str(candidate)
            break
    try:
        proc = subprocess.run([Interpreter, "-c", _MENU_AUSWERTUNG], cwd=control,
                              capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"fehler": f"{type(exc).__name__}: {exc}"}
    for line in reversed((proc.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line).get("menu") or {}
            except ValueError:
                break
    return {"fehler": "menu read empty"}


def _install_records() -> dict[str, dict[str, Any]]:
    """Die Installationsdatensätze: Modellname -> Dateiinhalt (install/strata-<name>.json)."""
    records: dict[str, dict[str, Any]] = {}
    if not INSTALL_FOLDER.is_dir():
        return records
    for p in sorted(INSTALL_FOLDER.glob("strata-*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name = str(data.get("model_name") or p.name[len("strata-"):-len(".json")])
        data["_datei"] = p.name[len("strata-"):-len(".json")]
        records[name] = data
    return records


def _pfade_aus_args(args: list[str]) -> list[str]:
    """Jede absolute Datei oder Ordner, die in den Startargumenten genannt wird (Modelldateien,
    Packs, Vision-Scheibe, Zieher, tokenizer)."""
    pfade = []
    for token in args:
        token = str(token)
        if token.startswith("/") and len(token) > 1 and not token.startswith("-"):
            pfade.append(token)
    return pfade


def models_installed() -> list[dict[str, Any]]:
    """Was installiert ist: der Installordner mit Modellname, Baugrößen-Pfad und Dateigrößen.
    Der `id` ist der Name der Installationsdatei — mit ihr fragt `models inspect` nach.
    Laufzeit-Erzeugnisse (der Expert-Cache im Ordner cache/) zählen nicht als fehlend: Strata
    schreibt sie beim Dienen selbst neu. `alle_pfade` und `fehlende_pfade` behalten auch die
    fehlenden Referenzen, während `pfade` nur die vorhandenen Dateien und Ordner enthält."""
    out = []
    for name, data in sorted(_install_records().items()):
        # Engine und Arbeitsordner sind keine Modelldateien. Alle übrigen Pfadfelder gehören
        # zur Installation, auch user_args und die Modellteile von vision.
        ausnahmen = {str(data.get("exe") or ""), str(data.get("cwd") or "")}
        vision = data.get("vision")
        if isinstance(vision, dict):
            ausnahmen.add(str(vision.get("exe") or ""))
        pfade = list(dict.fromkeys(p for p in _pfad_stellen(data) if p and p not in ausnahmen))
        groessen, gesamt, fehlt, laufzeit = {}, 0, 0, 0
        fehlende_pfade = []
        for pfad in pfade:
            p = Path(pfad)
            try:
                if p.is_dir():
                    groeße = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
                elif p.is_file():
                    groeße = p.stat().st_size
                else:
                    if p.parent.name == "cache":
                        laufzeit += 1
                    else:
                        fehlt += 1
                        fehlende_pfade.append(pfad)
                    continue
            except OSError:
                fehlt += 1
                fehlende_pfade.append(pfad)
                continue
            groessen[pfad] = groeße
            gesamt += groeße
        datei = p.name[len("strata-"):-len(".json")]
        out.append({"modellname": name, "id": str(data.get("_datei") or datei),
                    "arch": str(data.get("arch") or ""),
                    "pfade": sorted(groessen), "groessen": groessen, "gesamt_bytes": gesamt,
                    "alle_pfade": pfade, "fehlende_pfade": sorted(fehlende_pfade),
                    "fehlend": fehlt, "laufzeit_cache": laufzeit})
    return out


def _dienende_modellnamen() -> set[str]:
    """Die Modellnamen, die gerade dienen (Launch-Auskunft des Terminals oder eigener Worker)."""
    namen = set()
    for lauf in run_info():
        name = str(lauf.get("name") or lauf.get("model_name") or "").strip()
        if name:
            namen.add(name)
    return namen


def models_inspect(name: str, timeout: int = 180) -> dict[str, Any]:
    """Stratas eigene Gesundheitsauskunft zu einem installierten Modell: Komponenten,
    Grunde fur fehlendes und ob es mit dieser Fassung laeuft (`execution_compatibility`).
    Readend; das Terminal inspected nur."""
    cmd = strata_command() + ["models", "inspect", name, "--output", "json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"fehler": f"{type(exc).__name__}: {exc}"}
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {"fehler": "inspect output empty"}


def _launch_configs_fuer_den_model(model_pfade: set[str], name: str) -> list[str]:
    """Die Launch-Config-Dateien, die genau diesem Modell gelten: sie nennen eine seiner Dateien
    und tragen keinen anderen Modellnamen. Eine Config mit einem fremden Modellnamen bleibt
    stehen, auch wenn sie dieselbe geteilte Datei (Vision, Zieher) nennt."""
    out: list[str] = []
    if not RUN_FOLDER.is_dir():
        return out
    model_namen = {Path(p).name for p in model_pfade if p}
    if not model_namen:
        return out
    for p in sorted(RUN_FOLDER.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        genutzte = set(_pfade_aus_args(list(data.get("args") or [])))
        genutzte.update(_pfade_aus_args(list(data.get("args_written") or [])))
        if not model_namen & {Path(x).name for x in genutzte}:
            continue
        model_name = str(data.get("model_name") or "")
        if model_name and model_name != name:
            continue
        out.append(str(p))
    return out


def model_loeschen(name: str, *, bestaetigt: bool = False) -> dict[str, Any]:
    """Was das Löschen eines Modells wäre oder ist.

    Geplant sind: die Dateien und Ordner aus den Startargumenten (nur die, die kein anderer
    Installationsdatensatz mehr braucht), die Installationsdatei, das Protokoll, das Startskript
    daneben und die Launch-Config-Dateien, die genau dieses Modell starten. Engine-Bestandteile
    unter components/ bleiben immer stehen, weil sie mehreren Modellen dienen. Ein Modell, das
    gerade dient, wird abgelehnt.
    """
    records = _install_records()
    record = records.get(name)
    if record is None:
        return {"fehler": f"Model not installed: {name}"}
    if name in _dienende_modellnamen():
        return {"fehler": f"Model is serving now - stop it first: {name}"}
    andere_pfade: set[str] = set()
    for andere_name, andere in records.items():
        if andere_name == name:
            continue
        andere_pfade.update(_pfade_aus_args(list(andere.get("args") or [])))
        andere_pfade.update(_pfade_aus_args(list(andere.get("args_written") or [])))
    model_pfade = [p for p in dict.fromkeys(_pfade_aus_args(list(record.get("args") or []))
                                           + [str(record.get("tokenizer") or "")]) if p]
    eigene_configs = _launch_configs_fuer_den_model(set(model_pfade), name)
    komponenten = str(HOME / ".local/share/strata/components")
    pfade: list[dict[str, Any]] = []
    gesamt = 0
    for pfad in model_pfade:
        p = Path(pfad)
        if not p.exists():
            continue
        if str(p).startswith(komponenten):
            continue                                   # geteilte Engine bleibt immer stehen
        if str(p) in andere_pfade or any(str(p) in andere for andere in andere_pfade):
            pfade.append({"pfad": str(p), "bytes": 0, "bleibt": "shared"})
            continue
        try:
            größe = (sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
                     if p.is_dir() else p.stat().st_size)
        except OSError:
            continue
        pfade.append({"pfad": str(p), "bytes": größe})
        gesamt += größe
    datei = str(record.get("_datei") or name)
    zusatz = [INSTALL_FOLDER / f"strata-{datei}.json", INSTALL_FOLDER / f"strata-{datei}.log",
              INSTALL_FOLDER / f"run-{datei}.sh"]
    plan = {"modellname": name, "pfade": pfade, "gesamt_bytes": gesamt,
            "configs": eigene_configs,
            "zusatz": [str(p) for p in zusatz if p.exists()]}
    if not bestaetigt:
        return {"bestaetigung": plan}
    protokoll = []
    for eintrag in pfade:
        p = Path(eintrag["pfad"])
        try:
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
            done = Path(str(p) + ".done")
            if done.is_file():
                done.unlink()
            protokoll.append({"pfad": str(p), "erg": "removed"})
        except OSError as exc:
            protokoll.append({"pfad": str(p), "erg": f"works not: {exc}"})
    for p in zusatz:
        try:
            if p.exists():
                p.unlink()
                protokoll.append({"pfad": str(p), "erg": "removed"})
        except OSError as exc:
            protokoll.append({"pfad": str(p), "erg": f"works not: {exc}"})
    for p in eigene_configs:
        try:
            Path(p).unlink()
            protokoll.append({"pfad": p, "erg": "removed"})
        except OSError as exc:
            protokoll.append({"pfad": p, "erg": f"works not: {exc}"})
    return {"geloescht": name, "protokoll": protokoll, "gesamt_bytes": gesamt}


# --------------------------------------------------------------------------- model folders

#: Folders the user chose on the models page („Model folders“). Strata on a fresh PC does not
#: always know where the model files stand — often an external disk — so the tuner keeps its own
#: list (settings file, survives restarts) and reads model files from those folders.
#: Nothing here moves, installs or deletes files: the scan only reads names and sizes.

EINSTELLUNGEN = HOME / ".config/strata-tuner/einstellungen.json"

#: Die NemoChonk-Pakete sind eine Datei (`.strata`) plus ein Tokenizer-Ordner — ohne sie wäre das
#: Modell, aus dem der Server gerade dient, für die Modellseite unsichtbar (25.12.2026: die Seite
#: nannte „Ultra“ nicht installiert, obwohl die Datei im gewählten Modellordner liegt).
MODELL_ENDUNGEN = (".gguf", ".safetensors", ".strata")
#: folders we never walk into (caches, VCS, hidden)
_GEHE_TIEFER = ("cache", ".cache", ".git", ".svn", "__pycache__", "node_modules", ".venv", "venv")


def einstellungen_lesen() -> dict[str, Any]:
    """Die Helfer-Einstellungen (Modellordner und dergleichen) — {} bei fehlender oder falscher Datei."""
    try:
        daten = json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def einstellungen_schreiben(werte: dict[str, Any]) -> dict[str, Any]:
    try:
        EINSTELLUNGEN.parent.mkdir(parents=True, exist_ok=True)
        EINSTELLUNGEN.write_text(json.dumps(werte, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
        return werte
    except OSError as exc:
        return {"fehler": f"settings write refused: {exc}"}


def modell_ordner_lesen() -> list[str]:
    """The folders the user chose (list of paths; may be empty)."""
    ordner = einstellungen_lesen().get("modell_ordner")
    return [str(p) for p in ordner if str(p).strip()] if isinstance(ordner, list) else []


def modell_ordner_setzen(ordner: list[str]) -> list[str]:
    """Save the folder list; paths that no longer exist disappear right away."""
    sauber = list(dict.fromkeys(p for p in (str(x) for x in ordner)
                               if p and Path(p).is_dir()))
    werte = einstellungen_lesen()
    werte["modell_ordner"] = sauber
    if "fehler" in einstellungen_schreiben(werte):
        return []
    return sauber


def such_ordner() -> list[Path]:
    """Die Ordner, in denen der Helfer Modelldateien sucht: Stratas eigener Standardordner
    (`~/.strata/models`, dort landen Modelle ohne eigene Angabe) und die zusätzlich gewählten
    Modellordner. Ordner, die es nicht (mehr) gibt, fallen weg."""
    wurzeln = [HOME / ".strata" / "models"]
    wurzeln += [Path(p) for p in modell_ordner_lesen()]
    return [p for p in dict.fromkeys(wurzeln) if p.is_dir()]


#: Mountpunkte, die die Pfadsuche nie betritt (Sondermüll, Live-Systeme, Netze).
_SUCH_AUS = ("/run", "/dev", "/proc", "/sys", "/snap", "/boot", "/tmp", "/var", "/usr",
               "/etc", "/lib", "/lib64", "/opt", "/srv")
#: Dateisysteme, über die man nicht herlaufen lässt: Netze können hängen.
_NETZ_FS = ("nfs", "nfs4", "cifs", "smb3", "smb2", "smbfs", "sshfs", "9p", "davfs",
            "webdav", "fuse", "fuse.sshfs")


def laufwerks_wurzeln() -> list[Path]:
    """Die Mountpunkte echter Speichergeräte: `findmnt` nennt sie samt Gerät. Pfade, die von
    einem anderen System stammen, findet man nur, wenn man die Laufwerke mit durchsucht —
    das Laufwerk heißt auf jedem System anders. Unter Windows decken die gewählten Ordner
    und das Home alles ab; dort gibt es findmnt nicht."""
    if os.name == "nt":
        return []
    try:
        ruf = subprocess.run(["findmnt", "-rn", "-o", "TARGET,SOURCE,FSTYPE"],
                             capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    return _mount_ziele(ruf.stdout)


def _mount_ziele(text: str) -> list[Path]:
    """Welche Mountpunkte die Pfadsuche betritt: nur echte Geräte, keine Netze, keine
    Sondermüll-Ordner, nie die Wurzel selbst."""
    funde: list[Path] = []
    for zeile in text.splitlines():
        teile = zeile.split()
        if len(teile) < 3:
            continue
        ziel, quelle, datei_typ = teile[0], teile[1], teile[-1]
        if not quelle.startswith("/dev/") or datei_typ in _NETZ_FS:
            continue
        if ziel == "/" or any(ziel == ordner or ziel.startswith(ordner + "/")
                              for ordner in _SUCH_AUS):
            continue
        p = Path(ziel)
        if p.is_dir():
            funde.append(p)
    return funde


def pfad_such_wurzeln() -> list[Path]:
    """Die Wurzeln, in denen die Pfadberichtigung verschwundene Dateien sucht: gewählte
    Modellordner, Stratas eigener Ordner, das Home und die Mountpunkte echter Laufwerke.
    Damit findet ein Modell auch dann sein Zuhause, wenn das Laufwerk auf diesem System
    einen anderen Namen trägt oder das Home umgezogen ist."""
    wurzeln = such_ordner() + [HOME] + laufwerks_wurzeln()
    return [p for p in dict.fromkeys(wurzeln) if p.is_dir()]


def datei_suchen(name: str, ordner: list[Path], *, tiefe: int = 4,
                 zeitbudget: float = 10.0, höchstens: int = 40000) -> list[str]:
    """Den Ort eines Dateinamens in den gesuchten Ordnern: alle Fundorte, flachste zuerst.
    Unterordner kommen mit; versteckte Ordner und die Laufzeitordner (`_GEHE_TIEFER`) bleiben
    draußen. Die Suche bricht nach Zeitbudget oder Besuchen ab und gibt zurück, was sie fand —
    ein Laufwerk wird nie zu Ende gegangen."""
    suchname = str(name).casefold()
    funde: list[tuple[int, str]] = []
    horizont = time.time() + zeitbudget
    gesichtet = 0
    for basis in ordner:
        grund = len(str(basis).rstrip(os.sep).split(os.sep))
        for wurzel, anteile, dateien in os.walk(basis):
            tiefe_hier = len(str(wurzel).rstrip(os.sep).split(os.sep)) - grund
            if tiefe_hier >= tiefe:
                anteile[:] = []
            else:
                anteile[:] = [d for d in anteile
                              if not d.startswith(".") and d not in _GEHE_TIEFER]
            gesichtet += len(dateien) + len(anteile)
            for datei in dateien:
                if datei.casefold() == suchname:
                    funde.append((tiefe_hier, os.path.join(wurzel, datei)))
            if gesichtet >= höchstens or time.time() > horizont:
                break
    funde.sort(key=lambda e: (e[0], e[1]))
    return [pfad for _, pfad in funde]


def _pfad_teile(wert: str) -> list[str]:
    """Die Pfadbestandteile ohne Laufwerks- oder Mountprefix, für beide Schreibweisen."""
    return [teil.casefold() for teil in re.split(r"[/\\]+", str(wert).strip()) if teil]


def pfad_index(ordner: list[Path], *, tiefe: int = 6,
               zeitbudget: float = 30.0, höchstens: int = 200000) -> list[dict[str, Any]]:
    """Index aller Dateien und Ordner in den Suchwurzeln, flachste zuerst nicht nötig.

    Der Index wird einmal pro Prüfung gebaut. Versteckte und Laufzeitordner bleiben draußen;
    Zeit- und Besuchslimits gelten je Suchwurzel, damit keine Wurzel die andere verdrängt.
    Die Einträge entstehen mit reinen Pfadzeichenketten: 267.896 Einträge (Stand 28.12.2026 auf
    diesem Rechner) dürfen nicht an Objekt- und Relativpfad-Rechnungen hängen.
    """
    eintraege: list[dict[str, Any]] = []
    trenzeiger = os.sep.join
    for basis in ordner:
        grundpfad = str(basis).rstrip(os.sep) or os.sep
        if not os.path.isdir(grundpfad):
            continue
        horizont = time.time() + zeitbudget
        gesichtet = 0
        tiefe_grund = grundpfad.count(os.sep)
        laenge_grund = len(grundpfad) + 1
        for wurzel, anteile, dateien in os.walk(grundpfad):
            if gesichtet >= höchstens or time.time() > horizont:
                break
            tiefe_hier = wurzel.count(os.sep) - tiefe_grund
            anteile[:] = [name for name in anteile
                          if not name.startswith(".") and name.casefold() not in _GEHE_TIEFER]
            if tiefe_hier >= tiefe:
                anteile[:] = []
            gesichtet += len(dateien) + len(anteile)
            weg = wurzel[laenge_grund:]
            anteile_rel = weg.split(os.sep) if weg else []
            for name in dateien:
                eintraege.append({"pfad": trenzeiger((wurzel, name)),
                                  "relativ": anteile_rel + [name],
                                  "ordner": False, "tiefe": tiefe_hier})
            if tiefe_hier < tiefe:
                for name in anteile:
                    eintraege.append({"pfad": trenzeiger((wurzel, name)),
                                      "relativ": anteile_rel + [name],
                                      "ordner": True, "tiefe": tiefe_hier + 1})
            if gesichtet >= höchstens or time.time() > horizont:
                break
        if gesichtet >= höchstens or time.time() > horizont:
            break
    return eintraege


def pfad_name_index(index: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Der Index nach Dateinamen: die Suche braucht nur die Einträge mit dem gleichen Namen.

    Ohne diesen Schlüssel vergleicht `pfad_suchen` jeden Eintrag gegen jeden gesuchten Pfad —
    auf diesem Rechner 267.896 Vergleiche pro Pfad. Der Namensschlüssel kostet einmal den
    Durchlauf und macht jede Suche danach zu einem Wörterbuchzugriff.
    """
    nach_name: dict[str, list[dict[str, Any]]] = {}
    for eintrag in index:
        relativ = eintrag.get("relativ") or ()
        name = str(relativ[-1] if relativ else eintrag["pfad"]).casefold()
        nach_name.setdefault(name, []).append(eintrag)
    return nach_name


def pfad_suchen(pfad: str, ordner: list[Path], *,
                index: list[dict[str, Any]] | None = None, tiefe: int = 6,
                zeitbudget: float = 30.0, höchstens: int = 200000,
                name_index: dict[str, list[dict[str, Any]]] | None = None) -> list[dict[str, Any]]:
    """Alle plausible Orte für einen alten Datei- oder Ordnerpfad.

    Der Dateiname muss stimmen. Zusätzlich zählt die gemeinsame relative Pfad-Endung, damit
    `/media/.../packs/iq3_s` und `/mnt/.../models/packs/iq3_s` zusammenpassen. Bei gleichem
    Score bleibt die Auswahl offen, statt einen zufälligen Ort zu erfinden.
    """
    alt = _pfad_teile(pfad)
    if not alt:
        return []
    if index is None:
        index = pfad_index(ordner, tiefe=tiefe, zeitbudget=zeitbudget, höchstens=höchstens)
    if name_index is None:
        name_index = pfad_name_index(index)
    treffer: list[dict[str, Any]] = []
    gesehen: set[str] = set()
    for eintrag in name_index.get(alt[-1], ()):
        relativ = [str(teil).casefold() for teil in eintrag.get("relativ") or ()]
        if not relativ or relativ[-1] != alt[-1] or str(eintrag["pfad"]) in gesehen:
            continue
        gemeinsam = 0
        for zahl in range(min(len(alt), len(relativ)), 0, -1):
            if alt[-zahl:] == relativ[-zahl:]:
                gemeinsam = zahl
                break
        if not gemeinsam:
            continue
        gesehen.add(str(eintrag["pfad"]))
        treffer.append({**eintrag, "score": gemeinsam})
    treffer.sort(key=lambda e: (-e["score"], e["tiefe"], e["pfad"].casefold(), e["pfad"]))
    return treffer


def _suchfunde(pfad: str, memo: dict[str, Any], wurzeln: list[Path]) -> list[dict[str, Any]]:
    """Suchtreffer mit einem gemeinsam genutzten Index für alle Pfade eines Checks."""
    schluessel = "pfad:" + str(pfad)
    if schluessel not in memo:
        if "_pfad_index" not in memo:
            memo["_pfad_index"] = pfad_index(wurzeln)
            memo["_pfad_name"] = pfad_name_index(memo["_pfad_index"])
        memo[schluessel] = pfad_suchen(pfad, wurzeln, index=memo["_pfad_index"],
                                       name_index=memo["_pfad_name"])
    return memo[schluessel]


def _pfad_suchfelder(pfad: str, memo: dict[str, Any], wurzeln: list[Path]) -> dict[str, Any]:
    """Anzeigbare Treffer; nur ein eindeutiger bester Fund darf umgeschrieben werden."""
    treffer = _suchfunde(pfad, memo, wurzeln)
    eindeutig = bool(treffer) and (len(treffer) == 1 or treffer[0]["score"] > treffer[1]["score"])
    return {"gefunden": str(treffer[0]["pfad"]) if eindeutig else "",
            "kandidaten": [str(e["pfad"]) for e in treffer], "eindeutig": eindeutig}


def _suchfund(pfad: str, memo: dict[str, Any], wurzeln: list[Path]) -> str:
    """Nur ein eindeutiger Fund wird für die automatische Pfadberichtigung zurückgegeben."""
    return str(_pfad_suchfelder(pfad, memo, wurzeln).get("gefunden") or "")


def _tabelle_familie_zu_modell(modell_name: str) -> str:
    """Die Tabellenfamilie zu einem Modellnamen: die längste Familie, die in ihm steckt
    (`qwen4-35b-a3b-ukisai-gsq-rco-iq3_s` → `qwen4-35b-a3b`). Leeres Wort, wenn die Tabelle
    keine Familie in dem Namen erkennt."""
    text = str(modell_name or "").lower()
    if not text:
        return ""
    for familie in tabelle.familien():
        if familie.lower() in text:
            return familie
    return ""


def _datei_pruefumme(pfad: str) -> str:
    """Die sha256 einer Kandidatendatei: zuerst aus dem .done-Marker daneben (Strata schreibt
    sie beim Download), sonst selbst gerechnet — aber nur bei Neben-Dateien bis 2 GiB,
    große Scherben bleiben ungelesen (wie in tabelle.py)."""
    marke = tabelle.marker_pruefumme(Path(str(pfad)))
    if marke:
        return marke.lower()
    p = Path(str(pfad))
    if not p.is_file() or p.stat().st_size > 2 * 1024 * 1024 * 1024:
        return ""
    anfang = hashlib.sha256()
    try:
        with p.open("rb") as quell:
            for brocken in iter(lambda: quell.read(1024 * 1024), b""):
                anfang.update(brocken)
    except OSError:
        return ""
    return anfang.hexdigest()


def _summen_auswahl(modell_name: str, alt: str, kandidaten: list[str]) -> str:
    """Mehrere Suchkandidaten mit gleichem Pfad-Score, die die Datei-Tabelle entscheidet:
    die Familie des Modells verspricht für diesen Dateinamen bestimmte sha256 — die Kandidatin,
    deren Prüfumme (Marker oder eigene Rechnung) genau dazu passt, gewinnt. Ein einziger
    Treffer entscheidet; mehrere Kandidaten mit derselben Prüfumme sind dasselbe Bild und
    dürfen genommen werden (Qwen3.6 und Qwen4 teilen sich ihr mmproj); verschiedene
    Prüfummen bleiben offen. (29.12.2026, Benutzer: für
    solche Fälle sind die Modellkataloge mit den Checksummen gedacht — das mmproj von
    Qwen3.6 und das von Qwen4 heißen beide `mmproj-BF16.gguf`.)"""
    familie = _tabelle_familie_zu_modell(modell_name)
    if not familie:
        return ""
    name = str(alt).rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    soll = tabelle.soll_pruefummen(familie, name)
    if soll:
        summen = {k: _datei_pruefumme(str(k)) for k in kandidaten}
        treffer = [k for k in kandidaten if summen[k] in soll]
        if len(treffer) == 1:
            return str(treffer[0])
        # mehrere Kandidaten, aber dieselbe Prüfumme (Qwen3.6 und Qwen4 teilen sich ihr
        # mmproj-BF16 in der Tabelle): inhaltsgleich, die erste darf es sein
        if len(treffer) > 1 and len({summen[k] for k in treffer}) == 1 and "" not in map(summen.get, treffer):
            return str(treffer[0])
    # ohne entschiedene Prüfumme entscheidet die Bau-Heimat: die Tabelle weiß, welcher
    # Bau zu diesem Modell gehört — Kandidaten aus dem Ordner eines andern Baus fallen
    # raus (29.12.2026, Benutzer: das Expert-Profil des Standardbaus gehört in den
    # ista-daslab-Ordner, nicht in den ukisai-Ordner)
    heimat_familie, maker = _tabelle_bau_heimat(modell_name)
    if not maker:
        return ""
    wort = (f"/{maker}-{heimat_familie.lower()}/" if maker != heimat_familie.lower()
            else f"/{heimat_familie.lower()}/")
    treffer = [str(k) for k in kandidaten if wort in str(k).lower()]
    if len(treffer) == 1:
        return treffer[0]
    return ""


def _tabelle_bau_heimat(modell_name: str) -> tuple[str, str]:
    """Familie und Hersteller-Ordnerwort des Baus, den der Modellname nennt: die Tabelle
    sucht den längsten Baunamen, der im Modellnamen steht, und ihr Hersteller gibt das
    Ordnerwort (29.12.2026, Benutzer: an der Tabelle ist abzulesen, welcher Bau wo gehört).
    Strata-eigne Packs bleiben ohne Herstellerwort — ihr Ordner ist der Familienname."""
    familie = _tabelle_familie_zu_modell(modell_name)
    if not familie:
        return "", ""
    daten = tabelle.laden(familie)
    if not daten:
        return familie, ""
    text = re.sub(r"[^a-z0-9]+", "-", str(modell_name or "").lower()).strip("-")
    kurz_gewaehlt, slug_gewaehlt = "", ""
    for slug, bauten in (daten.get("hersteller") or {}).items():
        for bau in (bauten or {}):
            kurz = re.sub(r"[^a-z0-9]+", "-", str(bau).lower()).strip("-")
            if len(kurz) >= 6 and re.search(rf"(^|-){re.escape(kurz)}(-|$)",
                                            text) and len(kurz) > len(kurz_gewaehlt):
                kurz_gewaehlt, slug_gewaehlt = kurz, str(slug)
    if not kurz_gewaehlt:
        return familie, ""
    return familie, familie if "strata" in slug_gewaehlt else _maker_slug(slug_gewaehlt)


def _dateien_eines_modells(name: str) -> list[Path]:
    """Die Dateien eines Modells, deren Pfade man berichtigen kann: die Lauf-Configs und die
    Installationsdatensätze, jede genau einmal."""
    dateien: list[Path] = []
    for k in configs():
        if str(k.get("modell") or "") != str(name):
            continue
        pfad = str(k.get("pfad") or "")
        if pfad:
            p = Path(pfad)
            if p.is_file() and p not in dateien:
                dateien.append(p)
    for modellname, datensatz in _install_records().items():
        if str(modellname) != str(name) or not datensatz.get("_datei"):
            continue
        p = INSTALL_FOLDER / f"strata-{datensatz['_datei']}.json"
        if p.is_file() and p not in dateien:
            dateien.append(p)
    return dateien


#: Flags whose value is a file the engine WRITES while serving — never a required input. The
#: tuner must not count them as missing (29.12.2026, user: the running model was reported as
#: "1 path missing" because the engine only writes the expert profile there while serving).
SCHREIBT_FLAGS: tuple[str, ...] = ("--expert-profile-save",)


def _pfad_stellen(data: dict[str, Any]) -> list[str]:
    """Jeder Pfad-Wert, den eine Config-Datei nennt: die Werte der Argument-Listen (args und
    user_args), das Tokenizer-Feld und die Felder des Bildprogramms — der Reihe nach, jedes
    nur einmal. Werte von Schreib-Flags (SCHREIBT_FLAGS) bleiben draußen: die Engine legt sie
    beim Dienen selbst an, sind also nie eine fehlende Eingabe."""
    werte: list[str] = []
    for schüssel in ("args", "user_args"):
        folgen = data.get(schüssel) or []
        for lauf, token in enumerate(folgen):
            text = str(token)
            if lauf and str(folgen[lauf - 1]) in SCHREIBT_FLAGS:
                continue                        # Wert eines Schreib-Flags: die Engine schreibt ihn
            if ("/" in text or "\\" in text) and not text.startswith("--") and text not in werte:
                werte.append(text)
    for schüssel in ("tokenizer", "exe", "cwd", "model", "pack", "mtp", "qwen4_mtp",
                     "draft_model", "nemochonk_dmtp5", "nemochonk_vision"):
        text = data.get(schüssel)
        if isinstance(text, str) and ("/" in text or "\\" in text) and text not in werte:
            werte.append(text)
    vision = data.get("vision")
    if isinstance(vision, dict):
        for schüssel in ("exe", "mmproj", "model"):
            text = str(vision.get(schüssel) or "")
            if text and text not in werte:
                werte.append(text)
    return werte


def pfad_wiederherstellung(name: str, *, suche: dict[str, Any] | None = None,
                           wurzeln: list[Path] | None = None) -> list[dict[str, Any]]:
    """Der Plan zur Pfadberichtigung: in welcher Datei ein Pfad fehlt, wohin er zeigte, und wo
    dieselbe Datei oder derselbe Ordner wirklich liegt. Die Suche vergleicht auch relative
    Pfad-Endungen; mehrdeutige Treffer bleiben ohne automatische Umschreibung."""
    memo = {} if suche is None else suche
    orten = pfad_such_wurzeln() if wurzeln is None else wurzeln
    plan: list[dict[str, Any]] = []
    for p in _dateien_eines_modells(name):
        data = _load(p)
        if not data:
            continue
        for wert in _pfad_stellen(data):
            if Path(wert).exists():
                continue
            felder = _pfad_suchfelder(wert, memo, orten)
            neu = str(felder.get("gefunden") or "")
            if not neu and felder.get("kandidaten"):
                # Gleichnamige Kandidaten mit gleichem Pfad-Score (zwei mmproj-BF16.gguf):
                # die Pruefumme der Tabelle entscheidet, nicht der Zufall.
                neu = _summen_auswahl(name, wert, [str(k) for k in felder["kandidaten"]])
            if neu and neu != wert:
                plan.append({"datei": str(p), "alt": wert, "neu": neu,
                             "art": "ordner" if Path(neu).is_dir() else "datei",
                             "kandidaten": felder.get("kandidaten") or []})
    return plan


def _wege_ersetzen(data: dict[str, Any], tausche: dict[str, str]) -> list[str]:
    """Ersetzt in args, user_args, tokenizer und vision genau die genannten alten Pfade;
    meldet jeden ersetzten Pfad."""
    geändert: list[str] = []
    for schüssel in ("args", "user_args"):
        listing = data.get(schüssel)
        if not isinstance(listing, list):
            continue
        for i, token in enumerate(listing):
            neu = tausche.get(str(token))
            if neu:
                listing[i] = neu
                geändert.append(str(token))
    for schüssel in ("tokenizer", "exe", "cwd", "model", "pack", "mtp", "qwen4_mtp",
                     "draft_model", "nemochonk_dmtp5", "nemochonk_vision"):
        alt = data.get(schüssel)
        if not isinstance(alt, str):
            continue
        neu = tausche.get(alt)
        if neu:
            data[schüssel] = neu
            geändert.append(alt)
    vision = data.get("vision")
    if isinstance(vision, dict):
        for schüssel in ("exe", "mmproj", "model"):
            alt = str(vision.get(schüssel) or "")
            neu = tausche.get(alt)
            if neu:
                vision[schüssel] = neu
                geändert.append(alt)
    return list(dict.fromkeys(geändert))


def _config_bau_ordner(data: dict[str, Any]) -> str:
    """Der Bauordner einer Config: der Ordner der ersten vorhandenen Modelldatei
    (.gguf) — dorthin gehört Beiwerk, das nur dieser Bau braucht (29.12.2026, Benutzer)."""
    for wert in _pfad_werte(data):
        if str(wert).lower().endswith(".gguf") and Path(str(wert)).is_file():
            return str(Path(str(wert)).parent)
    return ""


def _tabelle_fuehrt_datei(modell_name: str, dateiname: str) -> bool:
    """Führt die Tabelle den Namen als Modell- oder Gemeinschaftsdatei seiner Familie?
    Solche Dateien bleiben nach der geteilten Regel an ihrem Ort (die Config folgt ihnen);
    nur echtes Beiwerk zieht zum Bau (29.12.2026, Benutzer)."""
    familie = _tabelle_familie_zu_modell(modell_name)
    if not familie:
        return False
    daten = tabelle.laden(familie)
    if not daten:
        return False
    nied = str(dateiname).lower()
    for satz in (daten.get("gemeinsam") or []):
        if nied == str(satz.get("name") or "").lower().rsplit("/", 1)[-1]:
            return True
    for bauten in (daten.get("hersteller") or {}).values():
        for bau in (bauten or {}).values():
            for satz in ((bau or {}).get("dateien") or []):
                if nied == str(satz.get("name") or "").lower().rsplit("/", 1)[-1]:
                    return True
    return False


def _seiten_leg(quelle: Path, bau_ordner: str) -> str:
    """Beiwerk in den Bauordner legen: harter Link auf derselben Platte, sonst Kopie bis
    1.2 GB (29.12.2026, Benutzer: „wenn Files bis 1,2 GB doppelt sein müssen, kopiere die
    halt in den andern Ordner — oder leg eine Verknüpfung dahin an"). Größere Dateien
    bleiben geteilt stehen; nichts wird überschrieben. Gibt den gelegten Ort zurück."""
    try:
        ziel = Path(bau_ordner) / quelle.name
        if quelle == ziel or ziel.exists() or not quelle.is_file():
            return ""
        try:
            os.link(str(quelle), str(ziel))
            return str(ziel)
        except OSError:
            if quelle.stat().st_size > 1_200_000_000:
                return ""
            shutil.copy2(str(quelle), str(ziel))
            return str(ziel)
    except OSError:
        return ""


def pfad_anwenden(name: str, *, suche: dict[str, Any] | None = None) -> dict[str, Any]:
    """Schreibt die verschwundenen Pfade der Modeldateien auf die Orte, an denen die Dateien
    wirklich liegen — wie der Plan sie zeigt. Jede Datei behält ihre alte Fassung im
    Sicherungsordner `Backup`; eine Startdatei mit einem verschwundenen Pfad, für den nirgends
    ein Gegenstück
    zu finden ist, bleibt unberührt (dafür ist der Download da)."""
    plan = pfad_wiederherstellung(name, suche=suche)
    gruppen: dict[str, list[dict[str, Any]]] = {}
    for eintrag in plan:
        gruppen.setdefault(eintrag["datei"], []).append(eintrag)
    geaendert: list[dict[str, Any]] = []
    for pfad, einträge in gruppen.items():
        p = Path(pfad)
        data = _load(p)
        if not data:
            continue
        # Beiwerk, das nicht in der Tabelle steht, bekommt seine eigne Datei im Bauordner
        # (Link oder Kopie bis 1.2 GB) — die Config zeigt nicht mehr auf eine geteilte
        # Datei, die ein andrer Ordner mitbewirbt (29.12.2026, Benutzer)
        heimat = _config_bau_ordner(data)
        if heimat:
            for eintrag in einträge:
                if eintrag.get("art") != "datei" or _tabelle_fuehrt_datei(
                        name, Path(str(eintrag["neu"])).name):
                    continue
                gelegt = _seiten_leg(Path(str(eintrag["neu"])), heimat)
                if gelegt:
                    eintrag["neu"] = gelegt
        tausche = {e["alt"]: e["neu"] for e in einträge}
        stellen = _wege_ersetzen(data, tausche)
        if not stellen:
            continue
        data["_pfad"] = str(p)
        write_config(data)
        geaendert.append({"datei": str(p), "stellen": stellen,
                          "paar": {e["alt"]: e["neu"] for e in einträge}})
    return {"ok": True, "geaendert": sum(len(d["stellen"]) for d in geaendert),
            "dateien": geaendert}


def _pfad_werte(daten: Any) -> list[str]:
    """Alle absoluten Pfad-Werte in einer JSON-Struktur (die Referenzen der Paket-Metadaten)."""
    out: list[str] = []
    if isinstance(daten, dict):
        for wert in daten.values():
            out += _pfad_werte(wert)
    elif isinstance(daten, list):
        for wert in daten:
            out += _pfad_werte(wert)
    elif isinstance(daten, str) and (daten.startswith("/")
                                     or re.match(r"^[A-Za-z]:[\\/]", daten)):
        out.append(daten)
    return out


def _pack_ordner_aus_datei(pfad: Path) -> list[str]:
    """Die Paket-Ordner einer einzelnen Config-Datei: das --pack-Argument und das pack-Feld."""
    data = _load(pfad)
    out: list[str] = []
    for schüssel in ("args", "user_args"):
        folgen = data.get(schüssel) or []
        for lauf, token in enumerate(folgen):
            if str(token) == "--pack" and lauf + 1 < len(folgen):
                out.append(str(folgen[lauf + 1]))
    if isinstance(data.get("pack"), str) and data.get("pack"):
        out.append(str(data["pack"]))
    return out


def _pack_ordner(name: str) -> list[str]:
    """Die Paket-Ordner, die die Configs eines Modells nennen: das --pack-Argument und das
    pack-Feld. Die Ordner enthalten die Metadaten, die auf Modell- und Paketdateien zeigen."""
    out: list[str] = []
    for p in _dateien_eines_modells(name):
        out += _pack_ordner_aus_datei(p)
    return list(dict.fromkeys(out))


def _pack_ausstaende_ordner(ordner: str) -> list[str]:
    """Fehlende Referenzen eines einzelnen Paketordners: Pfade, die seine Metadaten-Dateien
    zeigen und die dieser Rechner nicht hat."""
    basis = Path(ordner)
    if not basis.is_dir():
        return []
    fehlt: list[str] = []
    for json_datei in sorted(basis.glob("*.json")):
        try:
            daten = json.loads(json_datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for wert in _pfad_werte(daten):
            if not Path(wert).exists() and wert not in fehlt:
                fehlt.append(wert)
    return fehlt


def alle_pack_ordner() -> dict[str, dict[str, list[str]]]:
    """Die fremden Paket-Referenzen aller Modelle in einem Durchgang:
    {Modellname: {Paketordner: fehlende Referenzen}}. Jede Config-Datei und jeder
    Paketordner wird genau einmal gelesen — die Seite darf nicht je Modell die ganze
    Config-Liste von vorn lesen (20 Sekunden für zehn Modelle waren das, 27.12.2026)."""
    packje: dict[str, list[str]] = {}
    for k in configs():
        modell = str(k.get("modell") or "")
        pfad = str(k.get("pfad") or "")
        if modell and pfad and Path(pfad).is_file():
            packje.setdefault(modell, []).extend(_pack_ordner_aus_datei(Path(pfad)))
    for modellname, datensatz in _install_records().items():
        if datensatz.get("_datei"):
            p = INSTALL_FOLDER / f"strata-{datensatz['_datei']}.json"
            if p.is_file():
                packje.setdefault(str(modellname), []).extend(_pack_ordner_aus_datei(p))
    geprüfte: dict[str, list[str]] = {}
    out: dict[str, dict[str, list[str]]] = {}
    for modell, ordner in packje.items():
        stand: dict[str, list[str]] = {}
        for ordner in dict.fromkeys(ordner):
            if ordner not in geprüfte:
                geprüfte[ordner] = _pack_ausstaende_ordner(ordner)
            if geprüfte[ordner]:
                stand[ordner] = geprüfte[ordner]
        if stand:
            out[modell] = stand
    return out


def pack_ausstaende(name: str) -> dict[str, list[str]]:
    """Was die Paket-Metadaten eines Modells referenzieren, aber dieser Rechner nicht hat:
    {Paketordner: fehlende Referenzen}. Ein so gebauter Lauf ist von einem anderen System
    oder aus einem umgezogenen Ordner gekommen — lesend, keine Änderung."""
    stand: dict[str, list[str]] = {}
    for ordner in _pack_ordner(name):
        fehlt = _pack_ausstaende_ordner(ordner)
        if fehlt:
            stand[ordner] = fehlt
    return stand


def pack_pfade_heilen(name: str) -> dict[str, dict[str, str]]:
    """Die toten Referenzen der Paket-Metadaten auf die Orte umschreiben, an denen die Dateien
    wirklich liegen — JSON lesen, den Pfad-String ersetzen, zurückschreiben, und nur wenn das
    Ergebnis noch gültiges JSON ist. Kein Download, kein Strata-Lauf: der Pfad ist ein Zeiger,
    und der Inhalts-Digest in .strata-prepared.json bleibt gültig (die Datei ist nur umgezogen).
    Die neue Stelle kommt erst aus den eigenen Configs des Modells (billig, kein Plattensuch-
    lauf); erst wenn keine Config die Datei nennt, sucht der Teure. Gibt {Paketordner: {alt:
    neu}} zurück — nur Referenzen, deren Datei wirklich gefunden wurde; der Rest bleibt stehen
    und wird als echte Lücke gemeldet (29.12.2026, Benutzer: diese Helferin lädt nie)."""
    # Billige Quelle: die eigenen Configs des Modells nennen seine Dateien an ihren wahren Orten.
    karte: dict[str, list[str]] = {}
    for p in _dateien_eines_modells(name):
        data = _load(p)
        if not data:
            continue
        for wert in _pfad_werte(data):
            if Path(str(wert)).is_file():
                karte.setdefault(Path(str(wert)).name, []).append(str(wert))
    bau_ordner = str(Path(_modell_ordner(name))) if _modell_ordner(name) else ""
    umbau: dict[str, dict[str, str]] = {}
    memo: dict[str, Any] = {}
    orten = pfad_such_wurzeln()
    for ordner, fehlen in pack_ausstaende(name).items():
        basis = Path(str(ordner))
        if not basis.is_dir():
            continue
        for alt in fehlen:
            alt = str(alt)
            kandidaten = karte.get(Path(alt).name) or []
            neu = ""
            if len(kandidaten) == 1:
                neu = kandidaten[0]
            elif len(kandidaten) > 1:
                # gleicher Name in mehreren Ordnern: der Bauordner dieses Modells gewinnt
                im_bau = [k for k in kandidaten if str(Path(k).parent) == bau_ordner]
                if len(im_bau) == 1:
                    neu = im_bau[0]
            if not neu:
                # keine Config nennt die Datei — die teure Plattensuche, nur dieser Fall
                felder = _pfad_suchfelder(alt, memo, orten)
                neu = str(felder.get("gefunden") or "")
                if not neu and felder.get("kandidaten"):
                    neu = _summen_auswahl(name, alt, [str(k) for k in felder["kandidaten"]])
            if not neu or neu == alt or not Path(str(neu)).is_file():
                continue                        # echte Lücke: stehen lassen, melden, nie laden
            alt_q = json.dumps(alt)
            neu_q = json.dumps(str(neu))
            for json_datei in sorted(basis.glob("*.json")):
                try:
                    text = json_datei.read_text(encoding="utf-8")
                except (OSError, ValueError):
                    continue
                if alt_q not in text:
                    continue
                neu_text = text.replace(alt_q, neu_q)
                try:
                    json.loads(neu_text)        # Fangnetz: kaputtes JSON nie zurückschreiben
                except ValueError:
                    continue
                try:
                    json_datei.write_text(neu_text, encoding="utf-8")
                except OSError:
                    continue
            umbau.setdefault(str(ordner), {})[alt] = str(neu)
    return umbau


def _modell_ordner(name: str) -> str:
    """Der Ordner, in dem die GGUF-Dateien eines Modells liegen (woher das Paket stammt):
    der Ordner der ersten vorhandenen GGUF-Datei aus seinen Configs."""
    for p in _dateien_eines_modells(name):
        data = _load(p)
        for token in (data.get("args") or []) + (data.get("user_args") or []):
            text = str(token)
            if text.lower().endswith(".gguf") and Path(text).is_file():
                return str(Path(text).parent)
    return ""


def pack_neubau(ordner: str, gguf_ordner: str, familie: str = "", modell: str = "",
                timeout: int = 4 * 3600) -> tuple[int, str]:
    """Das Paket neu bauen, damit es die Pfade dieses Rechners kennt: `strata install …
    --gguf-dir <Modellordner> --prepare-pack <Paketordner>` — nur das Paket, kein Modell-
    Download, keine Config-Änderung. Gibt (Rückgabezahl, letzte Zeilen) zurück."""
    befehl = strata_command() + ["install", "--gguf-dir", str(gguf_ordner),
                                 "--prepare-pack", str(ordner)]
    if familie:
        befehl += ["--family", familie]
    if modell:
        befehl += ["--model", modell]
    befehl += ["--yes"]
    try:
        ruf = subprocess.run(befehl, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)
    zeilen = [z.strip() for z in (ruf.stdout or "").splitlines() if z.strip()]
    return ruf.returncode, " · ".join(zeilen[-4:])


def _gemeinsam_pfad(name: str, modell: str) -> str:
    """Der Pfad, unter dem Strata eine Datei dieses Baus selbst hält: die Tabelle nennt den
    HF-Pfad mit Ordner (`UD-Q8_K_XL/Qwen4-…`), Strata hält die GGUF-Dateien eines Baus aber
    flach in seinem Familienordner — `qwen4_family.GGUF_FILES` nennt reine Dateinamen und
    `install_qwen4_gguf` setzt sie unter `<models-dir>/<familie>` (aus dem installierten
    Paket gelesen, 31.12.2026, statische Quelltextprüfung). Darum fällt der Ordner weg, der
    genau dem Baunamen entspricht; andere Ordner (`tokenizer/`, `mtp-patch/` …) bleiben."""
    ordner, _, rest = str(name).replace("\\", "/").rpartition("/")
    if ordner and ordner.lower() == str(modell).lower():
        return rest
    return str(name)


def gemeinsame_dateien(familie: str, modell: str, ziel_ordner: str,
                       such_ordner: list[str]) -> list[dict[str, Any]]:
    """Dateien, die ein andrer Bau derselben Familie bytegleich hat, vor dem Setup-Lauf in den
    Zielordner legen — geteilte Scherben, die ngram-Hälfte, mmproj-Vision-Dateien
    (29.12.2026, Benutzer: wenn das zweite Shard schon da ist, nicht neu herunterladen,
    rüberkopieren; bei Qwen-Modellen und mmproj-Dateien kommt das oft vor).
    Die Tabelle entscheidet mit ihren Prüfummen: als Quelle gilt nur eine Datei, deren
    .done-Marker dieselbe sha256 nennt. Gleiche Festplatte: Hardlink, sonst Kopie — die bei
    freier Platte bleibt; ohne Platz und ohne Link wird nichts gelegt, dann lädt setup.
    Gibt die gelegten Dateien zurück (Name, Ort, Grund, Bytes)."""
    daten = tabelle.laden(familie)
    zield = Path(str(ziel_ordner))
    if not daten or not zield.is_dir():
        return []
    soll = list(tabelle.setup_dateien(daten, modell))
    if familie != "nemochonk":
        # The generic setup shares main/shard/mmproj/MTP rows, but not tokenizer rows.
        soll += [satz for satz in (daten.get("gemeinsam") or [])
                 if str(satz.get("art") or "") in ("scherb", "haupt", "mmproj", "mtp")]
    gesucht: dict[str, dict[str, Any]] = {}
    for satz in soll:
        name = str(satz.get("name") or "").replace("\\", "/")
        sha = str(satz.get("sha256") or "")
        if not name or not sha or name.lower().endswith(".safetensors"):
            continue
        if (zield / _gemeinsam_pfad(name, modell)).is_file():
            continue
        gesucht[name.lower()] = {"name": name, "sha": sha, "bytes": int(satz.get("bytes") or 0)}
    if not gesucht:
        return []
    funde: dict[str, Path] = {}                       # Prüfumme -> Fundort
    for grund in such_ordner:
        try:
            for marke in Path(str(grund)).rglob("*.done"):
                quelle = Path(str(marke)[:-len(".done")])
                if not quelle.is_file() or quelle.parent == zield:
                    continue
                summe = tabelle.marker_pruefumme(quelle)
                if summe:
                    funde.setdefault(summe, quelle)
        except OSError:
            continue
    gelegt: list[dict[str, Any]] = []
    for satz in gesucht.values():
        quelle = funde.get(satz["sha"])
        if quelle is None:
            continue
        ziel = zield / _gemeinsam_pfad(satz["name"], modell)
        try:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(quelle, ziel)
                grund = "hard link"
            except OSError:
                if satz["bytes"] and shutil.disk_usage(zield).free < satz["bytes"]:
                    continue
                shutil.copyfile(quelle, ziel)
                grund = "copy"
        except OSError:
            continue
        marke = Path(str(ziel) + ".done")
        quell_marke = Path(str(quelle) + ".done")
        try:
            if quell_marke.is_file():
                shutil.copyfile(quell_marke, marke)
            else:
                marke.write_text(f"sha256 {satz['sha']}", encoding="utf-8")
        except OSError:
            pass
        gelegt.append({"name": satz["name"], "von": str(quelle), "nach": str(ziel),
                       "bytes": satz["bytes"], "weg": grund})
    return gelegt


def setup_ordner_einrichten(familie: str, modell: str, gguf_ordner: str,
                            timeout: int = 4 * 3600) -> tuple[int, str]:
    """Das volle Setup aus den Dateien des Ordners: prüft das Modell (Größe und SHA-256) und
    baut sein Paket neu — nichts wird nachgeladen, solange die Dateien heil sind. `--no-start`
    hält einen dienenden Server an; der Tuner startet über die Knöpfe der Seite."""
    befehl = strata_command() + ["install", "--family", str(familie), "--model", str(modell),
                                 "--gguf-dir", str(gguf_ordner), "--yes", "--no-start"]
    try:
        ruf = subprocess.run(befehl, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)
    zeilen = [z.strip() for z in (ruf.stdout or "").splitlines() if z.strip()]
    return ruf.returncode, " · ".join(zeilen[-4:])


def pfad_pruefung(name: str) -> dict[str, Any]:
    """Der lesende Pfadstand eines installierten Modells: fehlende Pin-Pfade und Paketordner,
    deren Metadaten dieser Rechner nicht kennt. Die teure Suche nach den echten Orten bleibt
    dem Reparaturlauf überlassen — diese Auskunft kostet nur `stat`-Aufrufe und zwei JSONs.
    Laufzeit-Erzeugnisse (der Expert-Cache im Ordner cache/) zählen nicht als fehlend —
    Strata schreibt sie beim Dienen selbst neu, genau wie `models_installed` das hält."""
    fehlend: list[str] = []
    for p in _dateien_eines_modells(name):
        data = _load(p)
        if not data:
            continue
        for wert in _pfad_stellen(data):
            if Path(wert).exists() or Path(wert).parent.name == "cache":
                continue
            if wert not in fehlend:
                fehlend.append(wert)
    return {"fehlend": fehlend, "packs": pack_ausstaende(name)}


# ------------------------------------------------------------------ falsche Hauptdatei (0.1.60)

#: Eine Config kann auf eine Hauptdatei zeigen, die zwar vorhanden, aber die falsche ist: der
#: Repair der gewöhnlichen Pfadberichtigung sieht sie nicht, weil ihr Pfad existiert (er stellt
#: nur tote Pfade um). Der Modellkatalog mit seinen Checksummen ist aber die Richtschnur für die
#: Zuordnung — weichen Größe oder Prüfumme von der Soll-Liste des Baus ab, zeigt die Config auf
#: eine Datei eines andern Modells (29.12.2026, Benutzer: die Ornith-Config zeigte auf die
#: Qwen3.6-Datei, obwohl der Katalog Ornith Q6_K vorgibt). Diese Prüfstufe vergleicht die
#: Hauptdatei gegen den Katalog und stellt sie um oder meldet die Lücke — nie ein Download.

def _haupt_dateien(name: str, familie: str, modell: str) -> tuple[list[tuple[str, str]], list[dict]]:
    """Die Hauptdateien (.gguf, die die Configs nennen) mit ihrer Config-Datei, und die
    Soll-Hauptdateien des Baus aus der Tabelle. Leere Bilder, wenn die Tabelle den Bau nicht führt."""
    soll = [satz for satz in tabelle.bau_dateien(tabelle.laden(familie), modell)
            if str(satz.get("art") or "") == "haupt"]
    if not soll:
        return [], []
    ist: list[tuple[str, str]] = []
    for p in _dateien_eines_modells(name):
        data = _load(p)
        if not data:
            continue
        for wert in _pfad_stellen(data):
            text = str(wert)
            if text.lower().endswith(".gguf") and _echt_datei(Path(text).name):
                ist.append((text, str(p)))
    return list(dict.fromkeys(ist)), soll


def _haupt_satz_passt(pfad: str, soll: list[dict]) -> bool:
    """Paßt eine vorhandene Hauptdatei zu einem der Soll-Sätze: gleiche Größe, und wenn ein
    Marker eine Prüfumme nennt, passende Prüfumme. Große Dateien werden nie gehasht — Größe und
    Marker genügen (29.12.2026, Benutzer: die Katalog-Prüfummen entscheiden über die Zuordnung)."""
    try:
        groesse = Path(str(pfad)).stat().st_size
    except OSError:
        return False
    marke = tabelle.marker_pruefumme(Path(str(pfad)))
    for satz in soll:
        soll_groesse = int(satz.get("bytes") or 0)
        if soll_groesse and groesse != soll_groesse:
            continue
        soll_summe = str(satz.get("sha256") or "").lower()
        if soll_summe and marke and marke != soll_summe:
            continue
        return True
    return False


def haupt_datei_abweichung(name: str, familie: str, modell: str) -> list[str]:
    """Die Hauptdateien, auf die die Configs zeigen und die NICHT zur Soll-Liste des Baus passen
    (andere Größe oder abweichende Marker-Prüfumme) — lesend, ohne Suche. Eine Datei, die auf ein
    andres Modell zeigt, fällt hier auf, obwohl sie vorhanden ist."""
    ist, soll = _haupt_dateien(name, familie, modell)
    return [pfad for pfad, _ in ist if Path(pfad).exists() and not _haupt_satz_passt(pfad, soll)]


def haupt_datei_abweichung_detail(name: str, familie: str, modell: str) -> list[dict]:
    """Wie `haupt_datei_abweichung`, aber mit Config-Datei und Soll-Angaben für die Anzeige:
    welche Config auf welche fremde Datei zeigt und welche Katalogdatei stattdessen erwartet
    würde. Lesend, ohne Suche und ohne Hash — große Dateien werden nie gehasht."""
    ist, soll = _haupt_dateien(name, familie, modell)
    out: list[dict] = []
    for pfad, datei in ist:
        if not Path(pfad).exists() or _haupt_satz_passt(pfad, soll):
            continue
        out.append({"pfad": pfad, "datei": datei,
                    "soll": [str(s.get("name") or "").rsplit("/", 1)[-1] for s in soll],
                    "hf": next((str(s.get("hf") or "") for s in soll if s.get("hf")), ""),
                    "bytes": sum(int(s.get("bytes") or 0) for s in soll)})
    return out



def haupt_datei_umschreibung(name: str, familie: str, modell: str, *,
                             orten: list[Path] | None = None) -> tuple[list[dict], list[dict]]:
    """Eine vorhandene, aber falsche Hauptdatei: in den Modellordnern nach der echten Katalogdatei
    suchen (Name + Größe + Prüfumme) und die Config auf sie umstellen; fehlt sie überall, als
    Lücke melden. Gibt (Umschreibungen, Lücken) zurück — kein Download."""
    ist, soll = _haupt_dateien(name, familie, modell)
    falsch = [(pfad, datei) for pfad, datei in ist
              if Path(pfad).exists() and not _haupt_satz_passt(pfad, soll)]
    if not falsch:
        return [], []
    orten = pfad_such_wurzeln() if orten is None else orten
    tausche: list[dict] = []
    luecken: list[dict] = []
    for pfad, datei in falsch:
        neu = ""
        for satz in soll:
            gesuch = str(satz.get("name") or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
            if not gesuch:
                continue
            for fund in datei_suchen(gesuch, orten):
                if str(fund) == pfad or not _haupt_satz_passt(str(fund), [satz]):
                    continue
                neu = str(fund)
                break
            if neu:
                break
        if neu:
            tausche.append({"datei": datei, "alt": pfad, "neu": neu})
        else:
            luecken.append({"pfad": pfad, "datei": datei,
                            "soll": [str(s.get("name") or "") for s in soll],
                            "hf": next((str(s.get("hf") or "") for s in soll if s.get("hf")), "")})
    return tausche, luecken


def haupt_datei_anwenden(tausche: list[dict]) -> int:
    """Schreibt die Umschreibungen der falschen Hauptdatei in die Configs (jede Datei behält ihre
    Vorher-Kopie im Sicherungsordner). Gibt die Zahl der geänderten Stellen zurück."""
    gruppen: dict[str, dict[str, str]] = {}
    for eintrag in tausche:
        gruppen.setdefault(str(eintrag["datei"]), {})[str(eintrag["alt"])] = str(eintrag["neu"])
    geaendert = 0
    for datei, taus in gruppen.items():
        p = Path(datei)
        data = _load(p)
        if not data:
            continue
        stellen = _wege_ersetzen(data, taus)
        if not stellen:
            continue
        data["_pfad"] = str(p)
        write_config(data)
        geaendert += len(stellen)
    return geaendert


def ordner_dialog() -> str:
    """Open the desktop's folder-choose window; the start point is the last choice or the home
    folder. Returns the chosen path, or "" when the user clicked past it."""
    letzter = (modell_ordner_lesen() or [""])[0]
    start = letzter if Path(letzter).is_dir() else str(HOME)
    fallue: list[list[str]] = []
    if os.name == "nt":
        fallue.append(["powershell", "-NoProfile", "-Command",
                       "$f=New-Object -ComObject Shell.Application;"
                       "$o=$f.BrowseForFolder(0,'Model folder',0);"
                       "if($o){$o.SelfFolder.Path}else{''}"])
    else:
        for paket in ("zenity", "kdialog"):
            weg = shutil.which(paket)
            if not weg:
                continue
            if paket == "zenity":
                fallue.append([weg, "--file-selection", "--directory", f"--title=Model folder",
                               f"--filename={start}/"])
            else:
                fallue.append([weg, "--separate", "--existingdir", "--getexistingdirectory", start])
        fallue.append(["osascript", "-e",
                       'POSIX path of (choose folder with prompt "Model folder")'])
    for befehl in fallue:
        try:
            proc = subprocess.run(befehl, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.SubprocessError):
            continue                                        # this one is not there, try the next
        pfad = (proc.stdout or "").strip()
        if proc.returncode == 0 and pfad and Path(pfad).is_dir():
            return pfad
        if proc.returncode in (1, 125):                     # the window itself: a cancel is no fault
            return ""
    return ""


def _ordner_durchgang(basis: Path, tiefe: int, zeitgrenze: float, besuche: list[int]) -> list[Path]:
    """Files and folders of one root, walked `tiefe` levels down; hidden and cache folders stay
    out; the walk stops at the file cap (4000) or after 25 seconds."""
    dateien: list[Path] = []

    def sammlung(ordner: Path, rest: int) -> None:
        besuche[0] += 1
        try:
            eintraege = sorted(ordner.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for eintrag in eintraege:
            if eintrag.name.startswith("."):
                continue
            if eintrag.is_dir():
                if rest > 0 and eintrag.name.lower() not in _GEHE_TIEFER:
                    sammlung(eintrag, rest - 1)
            else:
                dateien.append(eintrag)

    sammlung(basis, tiefe)
    return dateien


#: Die Einstands-Auskunft je Ordner: `strata models import … --plan` liest den Kopf der
#: GGUF-Datei und nennt verlässlich die Baugröße, die die Dateien sind — der bloße Dateiname
#: ist unzuverlässig, weil Feinabnahmen (UkisAI) denselben Namen ohne ihren eigenen Namen
#: tragen können.
IMPORT_PLAN: dict[str, tuple[float, dict]] = {}
IMPORT_PLAN_ALT = 900


def models_import_plan(ordner: str, timeout: int = 60) -> dict:
    """Was Strata aus den Dateien eines Ordners einrichten würde — die Wahrheit aus dem
    Dateiinneren, nicht aus dem Namen. Die Antwort nennt `candidate_selection` mit
    `family` und `model`; leer, wenn Strata nicht antwortet."""
    jetzt = time.time()
    alt = IMPORT_PLAN.get(str(ordner))
    if alt and jetzt - alt[0] < IMPORT_PLAN_ALT:
        return alt[1]
    out: dict[str, Any] = {}
    if not Path(ordner).is_dir():
        IMPORT_PLAN[str(ordner)] = (jetzt, out)
        return out
    befehl = strata_command() + ["models", "import", str(ordner), "--plan", "--output", "json"]
    try:
        ruf = subprocess.run(befehl, capture_output=True, text=True, timeout=timeout)
        if ruf.returncode == 0 and ruf.stdout.strip():
            gelesene = json.loads(ruf.stdout)
            out = dict(gelesene.get("plan") or {}) if isinstance(gelesene, dict) else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        out = {}
    IMPORT_PLAN[str(ordner)] = (jetzt, out)
    return out


def _stamm_datei(name: str) -> str:
    """The name of one model file without extension, shard number and its quant part — used to
    put shards, mmproj and MTP sidecars of one model under a single label."""
    stamm = name
    for end in MODELL_ENDUNGEN + (".mmproj", ".bin", ".model", ".strata.done"):
        if stamm.lower().endswith(end):
            stamm = stamm[: -len(end)]
            break
    stamm = re.sub(r"[-_.]?0*\d{4,5}-of-\d{4,5}$", "", stamm, flags=re.IGNORECASE)
    stamm = re.sub(r"^(mmproj[-_.]|[a-z0-9_.-]*mmproj[-_.])", "", stamm, flags=re.IGNORECASE)
    return stamm


def _fond_ist_katalogmodell(ordner: str, familie: str, modell: str,
                            geladen: dict[str, dict] | None = None) -> bool:
    """Nur was der Katalog führt, ist ein Strata-Modell — der Katalog ist die Autorität
    (30.12.2026, Benutzer: ComfyUI-Modelle wie Qwen-Image/flux liegen zufällig im selben
    Modellordner und dürfen nicht als Strata-Bau erkannt werden). Der Fond-Scanner ordnet Dateien
    allein nach Größe und Wortteilen zu; das erwischt auch artfremde Dateien. Der Katalog
    entscheidet: kennt er den Bau nicht, oder hält der Ordner nicht die dort erwartete
    Hauptdatei, ist der Fund kein Strata-Bau — er bleibt „unbekannt" und wird nie zum Setup
    angeboten. Was als Strata-Modell erkannt werden soll, muss im Katalog stehen."""
    if not familie or not modell:
        return False
    daten = (geladen if geladen is not None else {}).get(familie)
    if daten is None:
        daten = tabelle.laden(familie)
        if geladen is not None:
            geladen[familie] = daten
    bericht = tabelle.ordner_pruefen(daten, modell, ordner)
    if not bericht:
        return False                       # der Katalog kennt den Bau nicht: kein Strata-Modell
    return not any(str(f.get("art") or "") == "haupt" for f in (bericht.get("fehlt") or []))


def model_funde(ordner_list: list[str], menue: dict[str, Any]) -> dict[str, Any]:
    """What model files stand in the chosen folders: every GGUF/safetensors file, grouped to one
    find per folder and name stem. The chosen folder is searched two levels down (a model root
    that nests its model folders, `models/models/<name>/`); the folder above (and its parent) one
    level down as well, whenever those hold folders of their own — that reads whole model roots
    with MTP subfolders and single-model folders alike.
    A find that matches a menu build carries `familie` and `modell`: `strata install …
    --gguf-dir` sets it up from the files that are already there."""
    baumarkt = []         # (family_key, build size) over the whole menu
    for schluessel, spec in menue.items():
        titelworte = [wort for wort in re.split(r"[^a-z0-9]+",
                                                str(spec.get("title") or "").lower()) if len(wort) >= 3]
        for bau in spec.get("bauten") or []:
            baugroesse = str(bau.get("size") or "")
            if len(baugroesse) >= 3:
                baumarkt.append((str(schluessel), baugroesse, titelworte))
    baumarkt.sort(key=lambda e: -len(e[1]))              # the longest size wins first
    funde: dict[str, dict[str, Any]] = {}
    ordner_uebersprungen = 0
    gesichtet = 0
    for ordner in ordner_list:
        # roots: the folder two levels down (nested model roots); the parent and grandparent one
        # level down when they hold folders themselves (MTP side folders, the „cross and quer"
        # model root)
        roots: list[tuple[Path, int]] = [(Path(ordner), 2)]
        hoeher = Path(ordner).parent
        for _ in range(2):
            if hoeher.is_dir():
                try:
                    eigene = next((p for p in hoeher.iterdir()
                                   if p.is_dir() and not p.name.startswith(".")
                                   and p.name.lower() not in _GEHE_TIEFER), None)
                except OSError:
                    eigene = None
                if eigene is not None:
                    roots.append((hoeher, 1))
            hoeher = hoeher.parent
        zeitgrenze = time.time() + 25.0
        besuche = [0]
        gesehen: set[str] = set()
        for basis, tiefe in roots:
            for datei in _ordner_durchgang(basis, tiefe, zeitgrenze, besuche):
                gesichtet += 1
                pfad = str(datei)
                if pfad in gesehen:
                    continue
                gesehen.add(pfad)
                name = datei.name
                if not name.lower().endswith(MODELL_ENDUNGEN):
                    continue
                try:
                    groesse = datei.stat().st_size
                except OSError:
                    continue
                if groesse < 1_000_000:                   # flag files, notes, broken stubs
                    continue
                # match on the name without extension: an extension ".gguf" is no build size;
                # mmproj, MTP/PLE drafter and side files are never a family's main build
                stamm = _stamm_datei(name).lower()
                nebenhuelleiche = any(w in stamm for w in
                                      ("mmproj", "mtp", "dflash", "dspark", "ple-gguf"))
                familie = modell = ""
                if not nebenhuelleiche:
                    bestung = None                        # best (family, size) seen so far
                    for schluessel, baugroesse, titelworte in baumarkt:
                        rand = re.escape(baugroesse.lower())
                        if not re.search(rf"(^|[^a-z0-9]){rand}([^a-z0-9]|$)", stamm):
                            continue
                        trefferpunkte = sum(1 for wort in titelworte
                                            if re.search(rf"(^|[^a-z0-9]){re.escape(wort)}([^a-z0-9]|$)",
                                                         stamm))
                        if bestung is None or trefferpunkte > bestung[0]:
                            bestung = (trefferpunkte, schluessel, baugroesse)
                        elif trefferpunkte == bestung[0] and len(schluessel) < len(bestung[1]):
                            bestung = (trefferpunkte, schluessel, baugroesse)
                    if bestung:
                        familie, modell = bestung[1], bestung[2]
                tipp = _tabelle_hinweis(name, menue)
                schluessel = f"{datei.parent}|{_stamm_datei(name)}"
                fund = funde.setdefault(schluessel, {
                    "stamm": _stamm_datei(name), "ordner": str(datei.parent),
                    "dateien": [], "bytes": 0, "familie": "", "modell": "",
                    "mmproj": False, "seiten": False, "tabelle": {}})
                fund["dateien"].append(name)
                fund["bytes"] += groesse
                if familie and not fund["familie"]:
                    fund["familie"], fund["modell"] = familie, modell
                if tipp and (not fund["tabelle"]
                             or (fund["tabelle"].get("seiten") and not tipp.get("seiten"))):
                    fund["tabelle"] = tipp
                nied = name.lower()
                if "mmproj" in nied:
                    fund["mmproj"] = True
                if "mtp" in nied or "dflash" in nied or "dspark" in nied:
                    fund["seiten"] = True
        if besuche[0] >= 4000:
            ordner_uebersprungen += 1
    out = sorted(funde.values(), key=lambda f: (str(f["ordner"]), str(f["stamm"])))
    for fund in out:
        fund["dateien"] = sorted(dict.fromkeys(fund["dateien"]))
    # Strata selbst weiß aus dem Dateiinneren, welche Baugröße ein Ordner ist: Feinabnahmen
    # (UkisAI) publizieren ihre Dateien gern mit dem nackten Namen des Grundmodells — der
    # Name allein setzt den Fund sonst auf die falsche Zeile der Liste. Die Korrektur gilt,
    # wenn Stratas candidate-Angabe zu genau diesem Fund gehört: dieselbe Familie, und die
    # Baugröße endet auf das, was der Name nahe legte (UkisAI-GSQ-… auf GSQ-…).
    je_ordner: dict[str, dict] = {}
    for fund in out:
        if fund["ordner"] not in je_ordner:
            plan = models_import_plan(fund["ordner"])
            waehler = plan.get("candidate_selection") or {}
            je_ordner[fund["ordner"]] = waehler if isinstance(waehler, dict) else {}
        waehler = je_ordner[fund["ordner"]]
        wahl, wahlfamilie = str(waehler.get("model") or ""), str(waehler.get("family") or "")
        if not wahl or not wahlfamilie or wahl == fund["modell"]:
            continue
        if fund["familie"] and fund["familie"] != wahlfamilie:
            continue
        grund = str(fund["modell"] or "")
        if grund and wahl.lower().endswith("-" + grund.lower()):
            fund["familie"], fund["modell"] = wahlfamilie, wahl
    # Nur was der Katalog führt, gilt als Strata-Bau: ein Fundordner, der die erwartete
    # Hauptdatei des Baus nicht hält (oder den der Katalog gar nicht kennt), ist artfremd —
    # ComfyUI-Modelle im selben Ordner bleiben so „unbekannt" statt als Bau angeboten (30.12.2026).
    # Stratas Import-Plan bestätigt den Bau aus dem Dateiinneren (Feinabnahmen heißen oft anders
    # als der Katalog); wer so bestätigt wurde, bleibt gelten.
    geladen: dict[str, dict] = {}
    for fund in out:
        if not fund["familie"]:
            continue
        ordner = str(fund["ordner"])
        waehler = je_ordner.get(ordner) or {}
        if (str(waehler.get("family") or "") == str(fund["familie"])
                and str(waehler.get("model") or "") == str(fund["modell"])):
            continue                       # Strata bestätigt den Bau aus dem Dateiinneren
        if not _fond_ist_katalogmodell(ordner, str(fund["familie"]), str(fund["modell"]), geladen):
            fund["familie"] = fund["modell"] = ""
    return {"funde": out, "uebersprungen": ordner_uebersprungen, "gesichtet": gesichtet}


# ------------------------------------------------------------------ model folder layout (0.1.33)

#: a folder is only worth sorting when it holds more than one model group or one group lies
#: split over several folders (28.12.2026, user: `strata models import` then answers
#: "the folder holds more than one model"). Clean folders stay where they are.
def _tabelle_hinweis(name: str, menue: dict[str, Any]) -> dict[str, str]:
    """Was die Datei-Tabelle (katalog/) über genau diesen Dateinamen weiß: Familie, Bau und
    Hersteller-Schlüssel. Leeres Bild, wenn die Tabelle den Namen nicht kennt oder die Familie
    nicht im Menü steht — die Tabelle entscheidet über dem Namensraten (28.12.2026, Benutzer:
    die Layout-Karte soll Familien nicht raten)."""
    tipp = tabelle.zuordnung([name])
    familie = str(tipp.get("familie") or "")
    if not familie or familie not in menue:
        return {}
    geber = str(tipp.get("geber") or "")
    if geber == "unbekannt":
        geber = ""
    return {"familie": familie, "modell": str(tipp.get("modell") or ""),
            "geber": geber, "seiten": str(tipp.get("seiten") or "")}


def _tabelle_maker(fonds: list[dict[str, Any]], menue: dict[str, Any]) -> str:
    """Der Hersteller-Präfix aus der Tabelle, wenn das Menü zu dem Bau keinen Geber nennt:
    der Hersteller-Schlüssel der Tabelle ist ihr slug aus dem Menü-Geber, über ihn findet sich
    der Geber zurück — `strata-pack` bleibt ohne Präfix (Strata ist die Engine, 28.12.2026)."""
    schluessel = next(((f.get("tabelle") or {}).get("geber") or "" for f in fonds
                       if (f.get("tabelle") or {}).get("geber")), "")
    if not schluessel or "strata" in schluessel:
        return ""
    for spec in menue.values():
        for bau in spec.get("bauten") or []:
            geber = str(bau.get("geber") or "")
            if geber and re.sub(r"[^a-z0-9]+", "-", geber.lower()).strip("-") == schluessel:
                return _maker_slug(geber)
    return ""


def _maker_slug(geber: str) -> str:
    """Der Ordnername des Herausgebers: klein, mit Bindestrich (Benutzer, 28.12.2026:
    `unsloth-qwen4-35b-a3b`, `ista-daslab-qwen4-35b-a3b`, `ukisai-qwen4-35b-a3b`).
    Strata-eigene Packs bleiben ohne Präfix — Strata ist die Engine, nicht der Hersteller
    (Benutzer, 28.12.2026: „Nemo-Chonk ist doch schon die Familie. Man muss doch kein
    Strata davor.“), also einfach `nemochonk` statt `strata-nemochonk`."""
    text = str(geber or "")
    for marker, slug in (("ISTA-DASLab", "ista-daslab"), ("GSQ-RCO", "ista-daslab"),
                         ("UkisAI", "ukisai"), ("Unsloth", "unsloth"),
                         ("Kujirachan", "kujirachan"), ("Meta", "meta"),
                         ("Strata", ""), ("AtomicChat", "atomicchat"),
                         ("AngelSlim", "angelslim"), ("Abiray", "abiray"),
                         ("SC117", "sc117"), ("community", "community")):
        if marker.lower() in text.lower():
            return slug
    woerter = re.split(r"[^a-z0-9]+", text.lower())
    return (woerter[0] if woerter and woerter[0] else "")[:24]


def _scherb_stamm(name: str) -> str:
    """Der Name einer Modelldatei ohne Erweiterung und ohne Scherbennummer — die Klammer,
    die Teil 1 und Teil 2 desselben Modells über alle Ordner hinweg zusammenhält."""
    stamm = _stamm_datei(name)
    stamm = re.sub(r"[-_.]?0*\d{4,5}-of-\d{4,5}$", "", stamm, flags=re.IGNORECASE)
    return stamm.lower()


def _echt_datei(name: str) -> bool:
    """Ist die Datei eine echte Modellgruppe (und kein mmproj/MTP-/PLE-/Expert-Profil-Beiwerk)?"""
    nied = str(name).lower()
    if nied.endswith(".strata") and "vision" in nied:
        return False    # Stratae eigene Leserin-Scheibe neben dem Pack (control models.py:
                        # "this is a picture reader shard, not a model") — kein eigener Bau
    return not any(w in nied for w in ("mmproj", "mtp", "dflash", "dspark",
                                       "ple-gguf", "expert-profile", "tokenizer"))


def _prepared_ansicht(name: str, menue: dict[str, Any]) -> bool:
    """Ist die Datei Strata eigene geschnittene Ansicht (`trunk40-<bau>.gguf`, 28.12.2026,
    control models `_is_prepared_view`)? Sie gehört zum Modell ihres Baus und wird nicht als
    eigene Gruppe gezählt — sonst bleibt ein Ordner mit nur ihr als Fehlerbild stehen."""
    nied = str(name).lower()
    if nied == "trunk40.gguf":
        return True
    return any(nied == f"trunk40-{str(bau.get('size') or '').lower()}.gguf"
               for spec in menue.values() for bau in (spec.get("bauten") or []))


def _ist_sicht(fonds: list[dict[str, Any]], menue: dict[str, Any]) -> bool:
    """Ist die Gruppe ganz aus geschnittenen Ansichten aufgebaut (keine eigene Modellgruppe)?"""
    return all(_prepared_ansicht(next((n for n in (f["dateien"] or []) if _echt_datei(n)), ""),
                                 menue)
               for f in fonds)


def _tabelle_gemeinsam(familie: str, dateipfad: str) -> bool:
    """Fuehrt die Tabelle den Dateinamen als gemeinsam ueber alle Bauten der Familie
    (`gemeinsam`-Liste)? Dann gehoert das Beiwerk in den Familienordner — dorthin lädt es
    auch Stratae eigener Download (29.12.2026, Benutzer: dasselbe Vision-File für mehrere
    Modelle soll nicht hin und her moven)."""
    such = str(dateipfad).rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    daten = tabelle.laden(familie) if familie else {}
    return any(str(satz.get("name") or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower() == such
               for satz in (daten.get("gemeinsam") or []))


def _beeiwerk_ziel_ordner(aux_pfad: str, familie: str,
                          familien_ordner: dict[str, str],
                          zuege: list[dict[str, Any]] | None = None) -> tuple[str | None, list[str]]:
    """Wohin ein Beiwerk (Datei oder Ordner) zieht: neben das Modell, das in einer Config auf
    es zeigt (28.12.2026: `mtp-rt-blk40` der ukisai Config), sonst der Familienordner. Kein
    Ziel, wenn beides fehlt. Dazu die Modellnamen aller verweisenden Configs (leere Liste,
    wenn keine verweist) — nach dem Umzug muß genau diese Config auf den neuen Ort geheilt
    werden. Zieht das Modell in diesem Plan um, gilt sein Zielordner — nicht der alte Ort.

    Ein Beiwerk, das sich mehrere Modelle teilen, bleibt im Familienordner (29.12.2026,
    Benutzer): Stratae eigener Download legt das gemeinsame mmproj dorthin, und die Engine
    liest es ohnehin am festgeschriebenen Pfad. Auch die Tabelle entscheidet: fuehrt sie den
    Dateinamen in der `gemeinsam`-Liste der Familie, gehört er zu allen Bauten der Familie."""
    try:
        configs = list(RUN_FOLDER.glob("*.json")) + list(INSTALL_FOLDER.glob("*.json"))
    except OSError:
        configs = []
    verweise: dict[str, str] = {}
    for cfg in configs:
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue

        def wege(d: Any) -> list[str]:
            if isinstance(d, dict):
                return [w for v in d.values() for w in wege(v)]
            if isinstance(d, list):
                return [w for v in d for w in wege(v)]
            return [str(d)] if isinstance(d, str) else []
        alle_wege = wege(data)
        if aux_pfad not in alle_wege:
            continue
        modell = str(data.get("model_name") or cfg.stem.removeprefix("strata-"))
        for weg in alle_wege:
            if weg.endswith((".gguf", ".strata")) and Path(weg).is_file() and weg != aux_pfad:
                verweise.setdefault(modell, weg)
                break
    ordner = str(Path(aux_pfad).parent)
    name = Path(ordner).name.lower()
    if familie and name.endswith("-" + str(familie).lower()) \
            and name != str(familie).lower():
        # es steht schon in einem Hersteller-Familienordner seiner Familie: es bleibt
        # stehen — sonst zöge ein Lauf es in den Ordner eines andern Herstellers und
        # der nächste Lauf zurück (das eigentliche Pingpong; 29.12.2026, Benutzer: der
        # Expert-Profil und die mmproj-Markierung zogen in den UkisAI-Ordner, weil die
        # Familienkarte nur den letzten ziehenden Bau nennt). Ein schlichter
        # Familienordner ohne Herstellerwort ist der alte Mischordner: er wird sortiert.
        return ordner, []
    if not verweise:
        return familien_ordner.get(familie), []
    if len(verweise) > 1 or _tabelle_gemeinsam(familie, aux_pfad):
        return familien_ordner.get(familie), sorted(verweise)
    modell, weg = next(iter(verweise.items()))
    ziel = next((str(z["nach"]) for z in (zuege or [])
                 if str(Path(str(z["nach"])).name).lower()
                 == str(Path(weg).name).lower()
                 and Path(str(z["von"])) == Path(weg)), "")
    if ziel:      # the model moves in this plan: the sidecar follows its target
        return str(Path(ziel).parent), [modell]
    return str(Path(weg).parent), [modell]


def _sidecar_bau_ordner(datei: Path, grund: Path, menue: dict[str, Any],
                        zuege: list[dict[str, Any]]) -> Path | None:
    """Der Bau-Ordner, zu dem ein DMTP5- oder Vision-Shard gehört: der Ordner des Packs,
    dessen Kern-Stamm (Name ohne Shard-Endung, ohne Bau-Namen aus dem Menü) mit dem des
    Shards übereinstimmt (29.12.2026, Benutzer: die Shard-Dateien gehören neben den Pack,
    dorthin, wo Strata sie mit `companion_of` liest). Nichts, wenn unter dem Ordner des
    Shards kein passender Pack steht — auch nicht der Pack, der in diesem Plan aus dem
    Shard-Ordner selbst fortzieht: dessen Ziel ist schon das richtige."""
    nied = str(datei.name).lower()
    if not nied.endswith(".strata") or not ("dmtp5" in nied or "vision" in nied):
        return None
    kern = re.sub(r"[-_.](dmtp5|vision)$", "", _stamm_datei(str(datei.name)).lower())
    if not kern:
        return None
    kandidat: list[Path] = [Path(str(z["nach"])) for z in zuege
                            if Path(str(z["von"])).parent == grund
                            and _nemochonk_ncx_datei(str(z["nach"]))]
    try:
        for kind in grund.iterdir():
            if kind.is_dir():
                kandidat += [p for p in kind.glob("*.strata")
                             if p.is_file() and _nemochonk_ncx_datei(p.name)]
                kandidat += [p for p in kind.glob("*.gguf")
                             if p.is_file() and _nemochonk_ncx_datei(p.name)]
    except OSError:
        return None
    baute = [str(bau.get("size") or "") for spec in menue.values()
             for bau in (spec.get("bauten") or []) if str(bau.get("size") or "")]
    for pack in kandidat:
        stamm = _stamm_datei(str(pack.name)).lower()
        # The catalog knows the local CHiPS and GSQ-RCO names even when a menu
        # fixture does not list every build.  Prefer that exact build suffix.
        tipp = tabelle.zuordnung([pack.name])
        bau_namen = [str(tipp.get("modell") or "")] + baute
        for b in sorted((b for b in bau_namen if b), key=len, reverse=True):
            if stamm.endswith("-" + b.lower()):
                stamm = stamm[: -len(b) - 1]
                break
        # CHiPS inserts its local marker before Ultra/Compact; GSQ-RCO inserts
        # Preview before the build.  The shared shard has neither marker.  Strip
        # the complete local suffix as well when the menu has no plain Ultra/Compact row.
        stamm = re.sub(r"-chips-abliterated-(ultra|compact)$", "", stamm)
        stamm = stamm.replace("-chips-abliterated", "")
        if stamm.endswith("-preview"):
            stamm = stamm[:-len("-preview")]
        if stamm and stamm == kern:
            return pack.parent
    return None


def _dateien_gleich(a: Path, b: Path) -> bool:
    """Identische Dateien: gleiche Größe, gleicher Kopf- und Schwanzstück-Hash. Ein kompletter
    Hash wäre bei 40-GB-Dateien zu langsam; die Prüfstücke gegen Betrug sind hier nicht nötig —
    es geht um doppelte Kopien desselben Downloads."""
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        with a.open("rb") as fa, b.open("rb") as fb:
            if hashlib.sha256(fa.read(4_000_000)).hexdigest() != \
                    hashlib.sha256(fb.read(4_000_000)).hexdigest():
                return False
            size = a.stat().st_size
            if size > 8_000_000:
                fa.seek(-4_000_000, os.SEEK_END)
                fb.seek(-4_000_000, os.SEEK_END)
                if hashlib.sha256(fa.read(4_000_000)).hexdigest() != \
                        hashlib.sha256(fb.read(4_000_000)).hexdigest():
                    return False
        return True
    except OSError:
        return False


def layout_plan(ordner_list: list[str], menue: dict[str, Any],
                dienende: list[str] | None = None) -> dict[str, Any]:
    """Der Plan, gemischte Modellordner zu sortieren: jede Modellgruppe zieht in ihren
    eigenen Ordner `<maker>-<family>/<build>/` (28.12.2026, Benutzer). Scherben derselben
    Datei werden ordnerübergreifend zusammengeführt; doppelte Kopien bleiben als eine stehen.

    Der Plan ändert nichts; `layout_ausfuehren` verschiebt und die bestehende Pfadheilung
    stellt die Configs auf die neuen Orte. Familien, die gerade dienen, bleiben stehen.
    Ein Ordner, der nur eine Modellgruppe beherbermt, gilt als sauber und bleibt ruhen.
    Eine Familie gilt nur als passend, wenn mindestens ein Titelwort des Menüs im Namen
    steht — sonst schreibt ein Bildmodell bald seine Datei in einen Modellordner."""
    dienende = [str(n) for n in (dienende or [])]
    titel_wort = {str(schluessel): [wort for wort in
                                    re.split(r"[^a-z0-9]+", str(spec.get("title") or "").lower())
                                    if len(wort) >= 3]
                  for schluessel, spec in menue.items()}
    geber_fuer = {(str(schluessel), str(bau.get("size") or "")): str(bau.get("geber") or "")
                  for schluessel, spec in menue.items()
                  for bau in (spec.get("bauten") or [])}
    funde = model_funde(ordner_list, menue)["funde"]

    # 1. Gruppen über alle Ordner: (familie, bau, scherb-stamm) -> Liste der Funde; dazu die
    #     Ordner, die mehrere echte Modellgruppen beherbergen (der kranke Zustand). Strata
    #     eigene geschnittene Ansicht (`prepared/trunk40-…`) zählt nicht als eigene Gruppe.
    je_stamm_ordner: dict[str, set[str]] = {}
    for fund in funde:
        stamm = next((_scherb_stamm(n) for n in (fund["dateien"] or [])
                      if _echt_datei(n) and not _prepared_ansicht(n, menue)), "")
        if stamm:
            je_stamm_ordner.setdefault(str(fund["ordner"]), set()).add(stamm)
    gemischt = {ort for ort, staemme in je_stamm_ordner.items() if len(staemme) > 1}

    laufende_pfade: set[str] = set()
    for lauf in run_info():
        daten = {}
        try:
            daten = json.loads(Path(str(lauf.get("config") or "")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

        def wege(d: Any) -> list[str]:
            if isinstance(d, dict):
                return [w for v in d.values() for w in wege(v)]
            if isinstance(d, list):
                return [w for v in d for w in wege(v)]
            return [str(d)] if isinstance(d, str) else []
        laufende_pfade.update(w for w in wege(daten) if w.startswith("/"))

    gruppen: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for fund in funde:
        familie, modell = str(fund["familie"] or ""), str(fund["modell"] or "")
        tipp = fund.get("tabelle") or {}
        if tipp.get("familie") and (tipp.get("familie") != familie or tipp.get("modell")):
            # the table names this exact file: family AND build decide over the name guess
            # (28.12.2026, Happ 4 — a bare `model-00001-of-00003.gguf` finds its family;
            # 29.12.2026, user: the build too — the `Swift-…` shard of the UkisAI build
            # stood in the standard build's folder and got that build's folder name)
            familie, modell = str(tipp["familie"]), str(tipp.get("modell") or modell)
        name = next((n for n in (fund["dateien"] or []) if _echt_datei(n)), "")
        stamm = _scherb_stamm(name) if name else ""
        if not (familie and modell and stamm):
            continue
        woerter = titel_wort.get(familie) or []
        titel_treffer = any(re.search(rf"(^|[^a-z0-9]){re.escape(wort)}([^a-z0-9]|$)", stamm)
                            for wort in woerter)
        if not titel_treffer and not tipp.get("familie"):
            # ohne Titelwort entscheidet der längste Bauname aus dem Menü, der ganz im
            # Dateinamen steht: `UkisAI-GSQ-RCO-IQ3_S` ist redend, ein bloßes `Q4_K_M` nicht.
            # Gleich lange Baunamen gewinnt die Familie, die auch im Pfad steht.
            nied = str(name).lower()
            ort_nied = str(fund["ordner"]).lower()
            treffer = max(((str(bau.get("size") or ""), str(schluessel), str(bau.get("size") or ""))
                           for schluessel, spec in menue.items()
                           for bau in (spec.get("bauten") or [])
                           if str(bau.get("size") or "").lower() in nied),
                          key=lambda t: (str(t[1]).lower() in ort_nied, len(t[0]),
                                         str(t[1]) == familie),
                          default=("", "", ""))
            if len(treffer[0]) >= 10 and treffer[1]:
                familie, modell = treffer[1], treffer[2]   # the build name names the maker
            elif len(modell) < 12:
                continue                                   # the match was only the size
        gruppen.setdefault((familie, modell, stamm), []).append(fund)

    zuege: list[dict[str, Any]] = []
    dubletten: list[dict[str, Any]] = []
    ordner_neu: list[str] = []
    uebersprungen: list[dict[str, str]] = []
    betroffen: set[str] = set()
    familien_ordner: dict[str, str] = {}
    je_bau: dict[tuple[str, str], set[str]] = {}
    for (familie, modell, stamm), fonds in gruppen.items():
        if _ist_sicht(fonds, menue):                   # Strata's own view: not a build of its own
            continue
        je_bau.setdefault((familie, modell), set()).add(stamm)
    # the plain family folders that already stand under the chosen roots win: one model,
    # one folder (user 28.12.2026: `nemochonk` stays, `strata-nemochonk` merges into it).
    # A family that has real maker folders keeps them: the plain name only wins when the
    # prefixed folders are old Strata leftovers (Strata itself is no maker, 28.12.2026).
    familien_exact: dict[str, str] = {}
    maker_kuerzel = {m for m in (_maker_slug(str(g)) for g in geber_fuer.values()) if m}
    for gewaehlt in ordner_list:
        try:
            kinder = sorted(Path(str(gewaehlt)).iterdir())
        except OSError:
            continue
        for kind in kinder:
            if not kind.is_dir() or str(kind) in gemischt:
                continue
            for f in menue:
                if kind.name.lower() == str(f).lower() and not any(
                        k.name.lower() == f"{m}-{str(f).lower()}"
                        for k in kinder for m in maker_kuerzel):
                    familien_exact.setdefault(str(f), str(kind))
    #: the folders the start files of a build really read: a build that already stands in
    #: them is home and the reorganize plan leaves it alone, instead of dragging it into a
    #: maker folder (01.01.2027, user: the update had put the view into the family folder
    #: and the plan wanted to move it back into the old one)
    lese_ordner: dict[str, set[str]] = {}
    for name in {f"{familie}-{modell.lower()}" for familie, modell, _ in gruppen}:
        pfade: set[str] = set()
        for cfg in _dateien_eines_modells(name):
            try:
                daten = read_config(cfg)
            except (OSError, ValueError):
                continue
            for wert in _pfad_stellen(daten):
                if Path(wert).is_file():
                    pfade.add(str(Path(wert).parent))
        lese_ordner[name] = pfade

    for (familie, modell, stamm), fonds in sorted(gruppen.items()):
        if any(name == familie or name.startswith(familie + "-") for name in dienende):
            uebersprungen.append({"ordner": fonds[0]["ordner"], "grund": "model is serving",
                                  "familie": familie})
            continue
        maker = _maker_slug(geber_fuer.get((familie, modell), ""))
        if not maker:
            maker = _tabelle_maker(fonds, menue)   # the table knows the maker of these files
        ist_sicht = _ist_sicht(fonds, menue)
        ort = {str(f["ordner"]) for f in fonds}
        lese = lese_ordner.get(f"{familie}-{modell.lower()}") or set()
        plain_zu_hause = any(Path(o).name.lower() == str(familie).lower() for o in ort)
        if plain_zu_hause and lese and ort <= lese:
            # only the plain family folder is home: a config path in a maker folder
            # must not disable the planned cleanup
            continue
        alt = familien_exact.get(str(familie))
        # a group that stands outside the plain family folder of its family is not clean:
        # `strata-nemochonk` merges back into `nemochonk` (28.12.2026)
        verschleppt = bool(alt) and any(Path(o) != Path(alt)
                                        and Path(alt) not in Path(o).parents for o in ort)
        if not ist_sicht and not verschleppt and not (ort & gemischt or len(ort) > 1):
            continue                                   # the folder is already clean
        grund = None
        for gewaehlt in ordner_list:
            pfad = Path(str(gewaehlt))
            if any(Path(o) == pfad or pfad in Path(o).parents for o in ort):
                grund = pfad
                break
        if grund is None:
            grund = Path(sorted(ort)[0]).parent
        familie_ordner = (Path(alt) if alt else
                          grund / f"{maker}-{familie}" if maker else grund / familie)
        bau_ordner = modell.lower()
        if len(je_bau.get((familie, modell)) or ()) > 1:
            kurz = re.sub(rf"^{re.escape(familie.lower())}[-_.]", "", stamm)
            if kurz and kurz != modell.lower():
                # nur ein anderer Stamm macht einen eignen Ordner noetig: der kurze
                # Stamm ist nach dem Familienabschnitt oft schon der Baumename selbst —
                # ihn anzuhaengen ergaende `gsq-rco-iq3_s-gsq-rco-iq3_s` (29.12.2026,
                # Benutzer: Unterordner in Unterordner)
                bau_ordner = f"{modell.lower()}-{kurz}"
        ziel = familie_ordner / bau_ordner
        strich = len(zuege)
        gemerkt: dict[str, str] = {}
        for fund in sorted(fonds, key=lambda f: (len(Path(str(f["ordner"])).parents),
                                                 str(f["ordner"]))):
            for name in fund["dateien"] or []:
                quelle = Path(str(fund["ordner"])) / str(name)
                if not quelle.is_file():
                    continue
                if str(quelle) in laufende_pfade:      # the serving model keeps its places
                    uebersprungen.append({"ordner": str(quelle.parent),
                                          "grund": "model is serving", "familie": familie})
                    continue
                schluessel = str(name).lower()
                # Strata's own view goes to the plain build folder, not to a folder of its own
                zield = (familie_ordner / modell.lower() if _prepared_ansicht(name, menue)
                         else ziel) / str(name)
                if quelle == zield:                    # already in the right place
                    gemerkt.setdefault(schluessel, str(quelle))
                    continue
                if Path(zield).is_file():              # a file already stands at the target
                    wenn = Path(zield)
                    if _dateien_gleich(wenn, quelle):
                        dubletten.append({"pfad": str(quelle), "behalten": str(wenn)})
                    else:
                        uebersprungen.append({"ordner": str(quelle.parent),
                                              "grund": "a copy with other content stands at the target",
                                              "familie": familie})
                    continue
                if schluessel in gemerkt:              # a copy seen before: one stays
                    wenn = Path(gemerkt[schluessel])
                    if _dateien_gleich(wenn, quelle):
                        dubletten.append({"pfad": str(quelle), "behalten": str(wenn)})
                    else:
                        uebersprungen.append({"ordner": str(quelle.parent),
                                              "grund": "a copy with other content stands here",
                                              "familie": familie})
                    continue
                gemerkt[schluessel] = str(quelle)
                zuege.append({"von": str(quelle), "nach": str(zield),
                              "bytes": quelle.stat().st_size})
                # die Markierungen der Datei ziehen mit (29.12.2026, Benutzer: nach dem
                # Umzug darf keine Prüfsummen-Markierung allein zurückstehen — die
                # geteilten Dateien lesen sie): steht am Ziel schon eine gleiche, geht
                # die überflüssige mit
                for ende in (".done", ".prepared.json", ".log"):
                    marke = Path(str(quelle) + ende)
                    if not marke.is_file():
                        continue
                    marke_ziel = Path(str(zield) + ende)
                    if marke_ziel.is_file():
                        dubletten.append({"pfad": str(marke), "behalten": str(marke_ziel)})
                    else:
                        zuege.append({"von": str(marke), "nach": str(marke_ziel),
                                      "bytes": marke.stat().st_size})
        if len(zuege) > strich:                       # only a group that really moves
            ordner_neu.append(str(ziel))              # makes a new folder and a new config path
            familien_ordner.setdefault(familie, str(familie_ordner))
            betroffen.add(f"{familie}-{modell.lower()}")

    # the family folders that already stand under the chosen roots are destinations too:
    # a side file in an old mixed folder belongs into the family folder even when that
    # family's own groups did not move (28.12.2026: nemochonk/tokenizer). The plain
    # family name wins over a maker-prefixed folder.
    for gewaehlt in ordner_list:
        grund = Path(str(gewaehlt))
        try:
            kinder = sorted(grund.iterdir())
        except OSError:
            continue
        for genau in (True, False):        # plain family name first, prefixed only as fallback
            for kind in kinder:
                name = kind.name.lower()
                if not kind.is_dir() or str(kind) in gemischt:
                    continue
                for f in menue:
                    if (name == str(f).lower() if genau
                            else name.endswith("-" + str(f).lower())):
                        if genau and any(k.name.lower() == f"{m}-{str(f).lower()}"
                                         for k in kinder for m in maker_kuerzel):
                            continue       # real maker folders keep the lead
                        familien_ordner.setdefault(str(f), str(kind))

    # 2. Hilfsdateien: was in einem aufgelösten Ordner übrig bleibt (mmproj, MTP,
    #     Expert-Profil, Tokenizer-Beiwerk) und zu keiner Modellgruppe gehört, zieht in den
    #     Familienordner daneben; was zu keiner sortierten Familie paßt, bleibt stehen.
    hilfs: list[dict[str, str]] = []
    bewegt = {str(Path(z["von"])) for z in zuege}
    # folders the plan empties (model groups moved out, duplicates dropped): their side
    # files sort through to the family folder even when the folder carries its name
    quellen = {str(Path(str(z["von"])).parent) for z in zuege} | \
              {str(Path(str(d.get("pfad") or "")).parent) for d in dubletten}
    muster = ("mmproj", "expert-profile", "dflash", "dspark", "tokenizer")
    aux_ordner = set(gemischt) | {str(Path(str(z["von"])).parent) for z in zuege}
    for gewaehlt in ordner_list:        # alte Mischordner mit Familiennamen mitnehmen: sie
        grund = Path(str(gewaehlt))    # haben nach dem Umzug oft nur noch Beiwerk
        if not grund.is_dir():
            continue
        for wurzel, _, _ in os.walk(grund):
            if len(Path(wurzel).parents) - len(grund.parents) > 2:
                continue
            name = Path(wurzel).name.lower()
            if any(name == str(f).lower() or name.endswith("-" + str(f).lower()) for f in menue):
                aux_ordner.add(str(Path(wurzel)))
    for ort in sorted(aux_ordner):
        pfad = Path(ort)
        if not pfad.is_dir():
            continue
        familie = max((f for f in familien_ordner if f in ort.lower()), key=len, default="")
        if not familie:
            familie = max((str(f) for f in menue
                           if pfad.name.lower() == str(f).lower()
                           or pfad.name.lower().endswith("-" + str(f).lower())), default="")
        plain = familien_exact.get(str(familie)) if familie else ""
        # an old maker-prefixed folder beside the plain family folder of the same family
        # merges into it: one model, one folder (user 28.12.2026: Strata is the engine,
        # not a maker — `strata-nemochonk` goes back into `nemochonk`)
        zusammen = bool(plain) and plain != ort and pfad.name.lower().endswith(
            "-" + str(familie).lower())
        # a family folder (plain name, or maker slug + family) that is not mixed and not
        # emptied by this plan holds its side files where they stand; an old mixed folder
        # keeps being sorted through. One way does the folder still through: sidecars that
        # belong to a build folder below (DMTP5/Vision shards, tokenizer) must down next
        # to their pack — that is where Strata reads them (29.12.2026, user).
        if ort not in gemischt and ort not in quellen and not zusammen:
            maker_kuerzel = {_maker_slug(str(g)) for g in geber_fuer.values() if str(g)}
            if any(pfad.name.lower() == (f"{m}-{str(f).lower()}" if m else str(f).lower())
                   for m in maker_kuerzel | {""} for f in menue):
                try:
                    unten = [kind for kind in pfad.iterdir() if kind.is_dir()]
                except OSError:
                    unten = []
                if not any(any(f.is_file() and f.name.lower().endswith((".strata", ".gguf"))
                               for f in kind.iterdir()) for kind in unten):
                    continue
        try:
            dateien = sorted(pfad.iterdir())
        except OSError:
            continue
        for datei in dateien:
            if (not datei.is_file() and not datei.is_dir()) or str(datei) in bewegt:
                continue
            if datei.is_dir():                      # empty leftovers (build folders that
                try:                                # moved out) stay: the drop step
                    next(datei.iterdir())           # removes them anyway
                except StopIteration:
                    continue
            herkunft = next((str(Path(str(z["von"])).parent) for z in zuege
                             if str(Path(str(z["von"])).parent) == str(datei)
                             and Path(str(z["nach"])).parent.name == datei.name), "")
            if herkunft:
                # the build folder itself already stands at its target (its model files
                # moved there in this plan): only its leftovers follow, one by one —
                # moving the folder whole would nest it (28.12.2026: sq-10/sq-10)
                ziel_ordner = str(Path(next(str(z["nach"]) for z in zuege
                                            if str(Path(str(z["von"])).parent) == str(datei)
                                            and Path(str(z["nach"])).parent.name == datei.name)).parent)
                for teil in sorted(datei.iterdir()):
                    fall = str(Path(ziel_ordner) / teil.name)
                    if str(teil) in bewegt or str(teil) in laufende_pfade \
                            or Path(fall).exists():
                        continue
                    hilfs.append({"von": str(teil), "nach": fall})
                continue
            nied = datei.name.lower()
            if datei.is_dir() and datei.name.lower() == "tokenizer":
                continue        # tokenizer never move: they are copied beside the pack
                                # below (user 29.12.2026: no re-download, no loss for the
                                # other builds of the family)
            seiten = (any(w in nied for w in muster)
                      or re.search(r"(^|[-_.\s])mtp([-_.\s]|\d|$)", nied)
                      or (nied.endswith(".strata")
                          and ("dmtp5" in nied or "vision" in nied)))
            if not zusammen and not seiten:
                continue
            if str(datei) in laufende_pfade:         # the serving model keeps its places
                continue
            ziel_familie = (familie
                            or str(_tabelle_hinweis(datei.name, menue).get("familie") or ""))
            ziel_ordner, verweiser = _beeiwerk_ziel_ordner(str(datei), ziel_familie,
                                                           familien_ordner, zuege)
            bau = _sidecar_bau_ordner(datei, pfad, menue, zuege)
            if bau is not None:
                # DMTP5/Vision-Shard: neben seinen Pack, in den Bau-Ordner darunter —
                # aber der Verweiser bleibt: genau die Config muß auf den neuen Ort
                # geheilt werden (29.12.2026: --vision zeigte auf den alten Pfad)
                ziel_ordner = str(bau)
            if zusammen and bau is None:          # everything in the old folder goes up
                ziel_ordner = plain
            if ziel_ordner is None:
                if ziel_familie:             # only report when a family was actually named
                    uebersprungen.append({"ordner": ort, "grund": "no sorted family folder",
                                          "familie": ziel_familie})
                continue
            if verweiser:            # every config that shows this sidecar must be healed
                betroffen.update(verweiser)
            ziel_pfad = str(Path(ziel_ordner) / datei.name)
            if ziel_pfad == str(datei):              # already next to its model
                continue
            if Path(ziel_pfad).exists():             # something already stands at the target
                wenn = Path(ziel_pfad)
                if datei.is_file() and wenn.is_file() and _dateien_gleich(wenn, datei):
                    # a byte-identical copy already stands there: one file is enough, the
                    # plan names the duplicate instead of reporting a path error
                    # (01.01.2027, user: `expert-profile-40x256.bin` stood identically
                    # in the target folder and was reported as a path error)
                    dubletten.append({"pfad": str(datei), "behalten": str(wenn)})
                else:
                    uebersprungen.append({"ordner": ort, "grund": "a file or folder stands at the target",
                                          "familie": ziel_familie})
                continue
            vorher = next((h for h in hilfs if h["nach"] == ziel_pfad), None)
            if vorher:                               # the same name stands in two folders
                if datei.is_file() and Path(vorher["von"]).is_file() \
                        and _dateien_gleich(Path(vorher["von"]), datei):
                    dubletten.append({"pfad": str(datei), "behalten": vorher["von"]})
                continue
            hilfs.append({"von": str(datei), "nach": ziel_pfad})

    # 3. Tokenizer-Ordner: nie verschoben, kopiert (Benutzer 29.12.2026: neben dem Pack
    #    liest Strata sie (`tokenizer_dir_of`); eine Kopie spart den erneuten Download und
    #    die andern Bauten derselben Familie verlieren ihren Ordner nicht. Jeder Bau-Ordner
    #    mit einem .strata-Pack ohne eigenen Tokenizer bekommt den vollständigen Ordner —
    #    die Quelle bleibt familieneigen: ein Nemochonk-Tokenizer wandert nie zu Inkling.
    kopien: list[dict[str, str]] = []
    for familie, grund in sorted(familien_ordner.items()):
        grund_pfad = Path(grund)
        quellen = [grund_pfad / "tokenizer"] + [
            Path(str(z["von"])).parent / "tokenizer" for z in zuege
            if Path(str(z["nach"])).parent.parent == grund_pfad]
        quelle_tok = next((k for k in quellen if k.is_dir() and any(k.iterdir())), None)
        if quelle_tok is None:
            continue
        pack_ordner: set[Path] = set()
        try:
            kinder = [k for k in sorted(grund_pfad.iterdir()) if k.is_dir()]
        except OSError:
            kinder = []
        for kind in kinder:
            try:
                dateien = [f for f in kind.iterdir() if f.is_file()]
            except OSError:
                continue
            if any(_nemochonk_ncx_datei(f.name) for f in dateien):
                pack_ordner.add(kind)
        for z in zuege:      # the build folders this family's groups move into
            nach = Path(str(z["nach"]))
            if nach.parent.parent == grund_pfad and _nemochonk_ncx_datei(nach.name):
                pack_ordner.add(nach.parent)
        for ordner in sorted(pack_ordner):
            ziel = ordner / "tokenizer"
            if ziel.exists() or quelle_tok == ziel:
                continue
            kopien.append({"von": str(quelle_tok), "nach": str(ziel)})

    # 4. Ordner, die nach dem Umzug leer sind: was nicht zieht und keine Markierung ist,
    #     bleibt zurück; nur Ordner, deren ganzer Inhalt wandert oder fällt, werden getilgt.
    quellen_ordner = ({str(Path(z["von"]).parent) for z in zuege} |
                      {str(Path(str(d.get("pfad") or "")).parent) for d in dubletten} |
                      {str(Path(str(h["von"])).parent) for h in hilfs})
    weg = {str(Path(str(z["von"]))) for z in zuege} | \
          {str(Path(str(d.get("pfad") or ""))) for d in dubletten} | \
          {str(Path(str(h["von"]))) for h in hilfs}
    leer: list[str] = []
    for ort in sorted(quellen_ordner):
        pfad = Path(ort)
        if not pfad.is_dir():
            continue
        try:
            rest = [p for p in pfad.iterdir()
                    if str(p) not in weg
                    and not p.name.lower().endswith((".done", ".prepared.json", ".log"))
                    and not (p.is_dir() and not any(p.iterdir()))
                    and not (p.is_dir() and all(    # a build folder whose own contents all
                        str(x) in weg               # move out counts as gone, not as rest
                        or x.name.lower().endswith((".done", ".prepared.json", ".log"))
                        or (x.is_dir() and not any(x.iterdir())) for x in p.iterdir()))]
        except OSError:
            continue
        if not rest:
            leer.append(ort)
    # Ordner, die nur noch aus getilgten Ordnern bestehen (Strata's `prepared/` Gerüst), fallen —
    # aber nie über die gewählten Wurzelordner hinaus.
    grund_ordner = {str(Path(str(g)).resolve()) for g in ordner_list}
    for ort in list(leer):
        vater = str(Path(ort).parent)
        if vater in quellen_ordner or vater in leer or vater in grund_ordner:
            continue
        if not any(Path(vater) != Path(g) and str(Path(vater)).startswith(g + "/")
                   for g in grund_ordner):
            continue
        try:
            if leer and all(str(p) in leer for p in Path(vater).iterdir()):
                leer.append(vater)
        except OSError:
            pass

    # 5. Ordner, die kein Modell und keine Datei mehr haben (auch schon vor dem Plan leer),
    #    fallen; nie der gewählte Wurzelordner selbst, nie ein Ziel, nie über zwei Ebenen —
    #    und nur, wenn der Name nach einem Modellordner aussieht (Familienname aus dem Menü).
    #    Leere Platzhalter wie `llama-kv-cache` oder `tmp` bleiben stehen.
    ziele = {str(Path(z["nach"]).parent) for z in zuege} | {str(Path(h["nach"]).parent) for h in hilfs}
    for gewaehlt in ordner_list:
        grund = Path(str(gewaehlt))
        if not grund.is_dir():
            continue
        for wurzel, _, _ in os.walk(grund):
            pfad = Path(wurzel)
            if pfad == grund or len(pfad.parents) - len(grund.parents) > 2 or str(pfad) in ziele:
                continue
            if not any(pfad.name.lower() == str(f).lower()
                       or pfad.name.lower().endswith("-" + str(f).lower())
                       for f in menue):
                continue
            try:
                if not any(p.is_file() for p in pfad.rglob("*")):
                    leer.append(str(pfad))
            except OSError:
                pass

    return {"zuege": zuege, "hilfsdateien": hilfs, "kopien": kopien, "dubletten": dubletten,
            "ordner_neu": ordner_neu, "leere_ordner": leer, "uebersprungen": uebersprungen,
            "modelle": sorted(betroffen), "gesichtet": len(funde)}


def layout_ausfuehren(plan: dict[str, Any]) -> dict[str, Any]:
    """Der Umzug: verschieben, doppelte Kopien tilgen, leere Ordner räumen, danach die Pfade
    der Configs heilen. Jede Config behält ihre Vorher-Kopie; gestartet wird nie automatisch."""
    protokoll: list[str] = []
    verschoben = 0
    fehlgeschlagen = 0                            # only a move that did not work counts
    for zug in plan.get("zuege") or []:
        quelle, ziel = Path(str(zug["von"])), Path(str(zug["nach"]))
        if not quelle.is_file() or quelle == ziel:
            continue
        ziel.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(quelle, ziel)
        except OSError:
            try:
                shutil.move(str(quelle), str(ziel))
            except OSError as exc:
                protokoll.append(f"{quelle.name}: {exc}")
                fehlgeschlagen += 1
                continue
        verschoben += 1
        for marke in (".done", ".prepared.json"):
            alt = Path(str(quelle) + marke)
            if alt.is_file():
                try:
                    os.replace(alt, Path(str(ziel) + marke))
                except OSError:
                    pass
    for zug in plan.get("hilfsdateien") or []:
        quelle, ziel = Path(str(zug["von"])), Path(str(zug["nach"]))
        if (quelle.is_file() or quelle.is_dir()) and quelle != ziel:
            if quelle.is_dir() and ziel.is_dir():
                # the target folder already stands (its model files moved first): the
                # leftovers merge into it instead of nesting (28.12.2026: sq-10/sq-10)
                for teil in sorted(quelle.iterdir()):
                    fall = Path(ziel) / teil.name
                    if fall.exists():
                        continue
                    try:
                        os.replace(teil, fall)
                        verschoben += 1
                    except OSError:
                        try:
                            shutil.move(str(teil), str(fall))
                            verschoben += 1
                        except OSError as exc:
                            protokoll.append(f"{teil.name}: {exc}")
                            fehlgeschlagen += 1
                continue
            ziel.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(quelle, ziel)
                verschoben += 1
            except OSError:
                try:
                    shutil.move(str(quelle), str(ziel))
                    verschoben += 1
                except OSError as exc:
                    protokoll.append(f"{quelle.name}: {exc}")
                    fehlgeschlagen += 1
            for marke in (".done", ".prepared.json"):
                alt = Path(str(quelle) + marke)          # the shard marker follows the shard
                if alt.is_file():
                    try:
                        os.replace(alt, Path(str(ziel) + marke))
                    except OSError:
                        pass
    kopiert = 0
    for zug in plan.get("kopien") or []:                 # tokenizer: copied, not moved
        quelle, ziel = Path(str(zug["von"])), Path(str(zug["nach"]))
        if quelle.is_dir() and not ziel.exists():
            try:
                shutil.copytree(str(quelle), str(ziel))
                kopiert += 1
            except OSError as exc:
                protokoll.append(f"{ziel.name}: {exc}")
                fehlgeschlagen += 1
    ziel_von_vorher = {str(Path(str(z["von"]))): str(z["nach"]) for z in plan.get("zuege") or []}
    for dublette in plan.get("dubletten") or []:
        pfad = Path(str(dublette.get("pfad") or ""))
        behalten = Path(str(dublette.get("behalten") or ""))
        behalten = Path(ziel_von_vorher.get(str(behalten), str(behalten)))
        if pfad.is_file() and behalten.is_file() and _dateien_gleich(pfad, behalten):
            try:
                pfad.unlink()
                protokoll.append(f"{pfad.name}: duplicate copy removed")
            except OSError:
                pass
    for ort in sorted(plan.get("leere_ordner") or [],
                      key=lambda o: -len(Path(str(o)).parents)):   # tiefste zuerst
        pfad = Path(str(ort))
        try:
            if pfad.is_dir() and all(
                    p.name.lower().endswith((".done", ".prepared.json", ".log"))
                    or not p.is_file() for p in pfad.iterdir()):
                for marke in list(pfad.iterdir()):
                    marke.unlink()
                pfad.rmdir()
                protokoll.append(f"{ort}: folder removed")
        except OSError:
            pass
    geheilt = 0
    # Ein Suchvorrat fur den ganzen Lauf: der Index uber die Modell-Laufwerke ist das Teure,
    # und dieselben toten Pfade kehren in mehreren Startdateien wieder.
    such_vorrat: dict[str, Any] = {}
    for name in plan.get("modelle") or []:
        try:
            if pfad_wiederherstellung(name, suche=such_vorrat):
                geheilt += int(pfad_anwenden(name).get("geaendert") or 0)
        except (OSError, ValueError):
            pass
    return {"ok": not fehlgeschlagen, "verschoben": verschoben, "kopiert": kopiert,
            "geaenderte_pfade": geheilt, "meldungen": protokoll}
