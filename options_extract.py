#!/usr/bin/env python3
"""Die gemessenen Tempo-Optionen des mitgelieferten Tuners holen und als JSON ablegen.

Der mitgelieferte Tuner (`strata tune auto`) kennt in `strata_control/tune_knobs.py` eine Tabelle
mit den Knöpfen, die Strata **selbst gemessen** hat: was für welche Modellfamilie, welches Backend
und welche Rechnerbedingung etwas bringt, und was es beantwort (exact / placement / nonrepeatable /
quality). Diese Tabelle ist die einzige bekannte Quelle für die Frage, welche der 124 Tempo-Optionen
unseres Kataloges überhaupt einen gemessenen Tempo-Effekt haben.

Gelesen wird die **installierte Fassung** (nicht der Quelltext-Checkout), weil die Maschine die ist,
die misst. Liegt eine neue Fassung auf der Platte, wird die Datei mit neuem Namen neu geschrieben;
ein alter Stand bleibt erhalten und wird nie überschrieben.

Nichts wird gestartet, nichts gemessen, nichts an Strata verändert.
"""
from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any

WURZEL = Path(__file__).resolve().parent
DATA = WURZEL / "data"
CONTROL_ROOT = Path.home() / ".local/share/strata/components/control"

#: The tuner's own policy for one option. Upstream's measured table decides which families an
#: option touches, but the user asked (29.12.2026) to raise the KV-cache for every Qwen model,
#: so `kv_resident_64k` is widened to all Qwen families in every extracted table. Upstream 0.1.99
#: narrowed it to `flash-next`; the tuner keeps its own decision (see check_nach_install.py case 2).
QWEN_FAMILIES = {"coder", "flash-next", "gyro", "nvfp4", "qwen", "qwen36", "qwen4-35b-a3b",
                 "swift", "unsloth"}


def active_version() -> tuple[str, Path] | None:
    """Die Fassung, die Strata gerade benutzt (active.json), sonst die neueste auf der Platte."""
    if not CONTROL_ROOT.is_dir():
        return None
    zeiger = CONTROL_ROOT / "active.json"
    if zeiger.is_file():
        try:
            folder = str(json.loads(zeiger.read_text(encoding="utf-8")).get("folder") or "")
        except (OSError, ValueError):
            folder = ""
        path = CONTROL_ROOT / folder
        if (path / "strata_control" / "tune_knobs.py").is_file():
            return folder, path
    candidates = [p.name for p in CONTROL_ROOT.iterdir()
                 if (p / "strata_control" / "tune_knobs.py").is_file()]
    for name in sorted(candidates, key=lambda name: tuple(int(x) for x in
                                                         re.findall(r"\d+", name)),
                       reverse=True):
        return name, CONTROL_ROOT / name
    return None


def options_off_version(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Die Optionstabelle einer Fassung, als Wörter und die bekannten Rechner-Bedingungen dazu."""
    sys.path.insert(0, str(path))
    try:
        knobs = importlib.import_module("strata_control.tune_knobs")
    except ImportError as exc:
        raise SystemExit(f"die Optionstabelle in {path} ist nicht zu lesen: {exc}")
    entries = []
    for arm in knobs.ARMS:
        entries.append({
            "id": arm.id,
            "etikett": arm.label,
            "flags": {k: v for k, v in (arm.set_args or {}).items()},
            "environment": {k: v for k, v in (arm.env or {}).items()},
            "familien": list(arm.families),
            "backends": list(arm.backends),
            "antwort": arm.answer,
            "bedingungen": list(arm.needs),
            "klassen": list(arm.classes),
            "speicher_mib": getattr(arm, "ram_delta_mib", 0),
            "nur_grundlich": bool(getattr(arm, "deep_only", False)),
            "messgroesse": getattr(arm, "metric", ""),
            "dynamic": {k: v for k, v in (arm.dynamic or {}).items()},
            "vorgaben": list(getattr(arm, "goals", ()) or ()),
        })
    conditions = [n for n in dir(knobs) if n.startswith("COND")]
    names = sorted({str(getattr(knobs, n, "")) for n in conditions if getattr(knobs, n)})
    return entries, names


def qwen_policy(entries: list[dict[str, Any]]) -> None:
    """The tuner's own KV-cache policy, applied to every extracted table (see QWEN_FAMILIES).

    `kv_resident_64k` is widened to all Qwen families regardless of what upstream's measured
    table says for that one option; every other option is left exactly as upstream measured it."""
    for entry in entries:
        if entry.get("id") == "kv_resident_64k":
            entry["familien"] = sorted(set(entry.get("familien") or ()) | QWEN_FAMILIES)


def umgebungswerte(entry: dict[str, Any]) -> dict[str, Any]:
    """Die Umgebungs-Variablen einer Option aus der Hebeltabelle.

    Neu ausgelesene Tabellen schreiben das Feld `environment`, Tabellen vor der englischen
    Umbenennung schrieben `umgebung`. Gelesen werden beide Namen, damit eine gespeicherte Tabelle
    einer älteren Fassung weiter funktioniert. (22.12.2026: `auto_tune` las nur `environment`, die
    Tabelle auf der Platte schrieb `umgebung` — die Umgebungs-Änderung einer Option ging still
    verloren und der Kandidat lief ohne seine Änderung mit.)
    """
    return entry.get("environment") or entry.get("umgebung") or {}


def write(version: str, entries: list[dict[str, Any]], conditions: list[str]) -> Path:
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / f"optionen-{version}.json"
    path.write_text(json.dumps({"fassung": version, "bedingungen": conditions, "optionen": entries},
                               indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def version_key(name: str) -> tuple[int, ...]:
    """Zahlen aus einem Fassungsnamen, damit „0.1.87“ vor „0.1.9“ steht."""
    return tuple(int(z) for z in re.findall(r"\d+", str(name)))


def tables_on_the_disk() -> list[tuple[str, Path]]:
    """Alle ausgelesenen Tabellen, die neueste Fassung zuerst."""
    findings = [(p.stem[len("optionen-"):], p) for p in DATA.glob("optionen-*.json")
             if p.stem.startswith("optionen-")]
    return sorted(findings, key=lambda e: version_key(e[0]), reverse=True)


def table_for(version: str) -> dict[str, Any]:
    """Die Hebeltabelle zu einer Fassung — die genaue, sonst die neueste vorhandene.

    Ein neues Control-Paket darf die Auto-Liste nicht leer machen: die meisten Hebel sind
    durchgängig gültig, und eine frische Tabelle wird mit `options_extract.py` ohnehin ausgelesen.
    Ist die gebrauchte Tabelle eine andere Fassung, meldet das Feld `tabelle_unpassend` das — die
    Seite weist darauf hin. So geschehen am 21.12.2026: Strata stellte um 00:17 Uhr auf 0.1.87 um,
    die Tabelle stammte von 0.1.85, und die Auto-Liste zeigte nur noch zwei Optionen."""
    for name, path in tables_on_the_disk():
        if name != version:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        data.setdefault("fassung", name)
        data["tabelle_unpassend"] = False
        return data
    for name, path in tables_on_the_disk():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        data.setdefault("fassung", name)
        data["tabelle_unpassend"] = True
        return data
    return {"fassung": "", "optionen": [], "tabelle_unpassend": False}


def load() -> dict[str, Any]:
    """Die Optionstabelle für die laufende Fassung; fehlt sie, die neueste vorhandene — mit dem
    Vermerk `tabelle_unpassend`. Ohne jede Tabelle: leere Liste."""
    hit = active_version()
    return table_for(hit[0] if hit else "")


def main() -> int:
    hit = active_version()
    if hit is None:
        print("kein installiertes Control-Paket mit tune_knobs.py gefunden")
        return 1
    version, path = hit
    entries, conditions = options_off_version(path)
    qwen_policy(entries)
    target = write(version, entries, conditions)
    print(f"Fassung {version}: {len(entries)} Optionen nach {target.relative_to(WURZEL)}")
    for entry in entries:
        flags = " ".join(f"{k} {v}".strip() for k, v in entry["flags"].items()) or \
            " ".join(f"{k}={v}" for k, v in umgebungswerte(entry).items())
        print(f" {entry['id']:22s} {entry['antwort']:12s} {','.join(entry['familien']):11s} "
              f"{flags}")
    return 0


if __name__ == "__main__":
    main()
