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
DATEN = WURZEL / "data"
KONTROL_ROOT = Path.home() / ".local/share/strata/components/control"


def aktive_fassung() -> tuple[str, Path] | None:
    """Die Fassung, die Strata gerade benutzt (active.json), sonst die neueste auf der Platte."""
    if not KONTROL_ROOT.is_dir():
        return None
    zeiger = KONTROL_ROOT / "active.json"
    if zeiger.is_file():
        try:
            ordner = str(json.loads(zeiger.read_text(encoding="utf-8")).get("folder") or "")
        except (OSError, ValueError):
            ordner = ""
        pfad = KONTROL_ROOT / ordner
        if (pfad / "strata_control" / "tune_knobs.py").is_file():
            return ordner, pfad
    kandidaten = [p.name for p in KONTROL_ROOT.iterdir()
                 if (p / "strata_control" / "tune_knobs.py").is_file()]
    for name in sorted(kandidaten, reverse=True):
        return name, KONTROL_ROOT / name
    return None


def optionen_aus_fassung(pfad: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Die Optionstabelle einer Fassung, als Wörter und die bekannten Rechner-Bedingungen dazu."""
    sys.path.insert(0, str(pfad))
    try:
        knobs = importlib.import_module("strata_control.tune_knobs")
    except ImportError as exc:
        raise SystemExit(f"die Optionstabelle in {pfad} ist nicht zu lesen: {exc}")
    eintraege = []
    for arm in knobs.ARMS:
        eintraege.append({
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
    bedingungen = [n for n in dir(knobs) if n.startswith("COND")]
    names = sorted({str(getattr(knobs, n, "")) for n in bedingungen if getattr(knobs, n)})
    return eintraege, names


def umgebungswerte(eintrag: dict[str, Any]) -> dict[str, Any]:
    """Die Umgebungs-Variablen einer Option aus der Hebeltabelle.

    Neu ausgelesene Tabellen schreiben das Feld `environment`, Tabellen vor der englischen
    Umbenennung schrieben `umgebung`. Gelesen werden beide Namen, damit eine gespeicherte Tabelle
    einer älteren Fassung weiter funktioniert. (22.12.2026: `auto_tune` las nur `environment`, die
    Tabelle auf der Platte schrieb `umgebung` — die Umgebungs-Änderung einer Option ging still
    verloren und der Kandidat lief ohne seine Änderung mit.)
    """
    return eintrag.get("environment") or eintrag.get("umgebung") or {}


def schreiben(fassung: str, eintraege: list[dict[str, Any]], bedingungen: list[str]) -> Path:
    DATEN.mkdir(parents=True, exist_ok=True)
    pfad = DATEN / f"optionen-{fassung}.json"
    pfad.write_text(json.dumps({"fassung": fassung, "bedingungen": bedingungen, "optionen": eintraege},
                               indent=1, ensure_ascii=False), encoding="utf-8")
    return pfad


def fassungs_Schlüssel(name: str) -> tuple[int, ...]:
    """Zahlen aus einem Fassungsnamen, damit „0.1.87“ vor „0.1.9“ steht."""
    return tuple(int(z) for z in re.findall(r"\d+", str(name)))


def tabellen_auf_der_platte() -> list[tuple[str, Path]]:
    """Alle ausgelesenen Tabellen, die neueste Fassung zuerst."""
    funde = [(p.stem[len("optionen-"):], p) for p in DATEN.glob("optionen-*.json")
             if p.stem.startswith("optionen-")]
    return sorted(funde, key=lambda e: fassungs_Schlüssel(e[0]), reverse=True)


def tabelle_fuer(fassung: str) -> dict[str, Any]:
    """Die Hebeltabelle zu einer Fassung — die genaue, sonst die neueste vorhandene.

    Ein neues Control-Paket darf die Auto-Liste nicht leer machen: die meisten Hebel sind
    durchgängig gültig, und eine frische Tabelle wird mit `optionen_extract.py` ohnehin ausgelesen.
    Ist die gebrauchte Tabelle eine andere Fassung, meldet das Feld `tabelle_unpassend` das — die
    Seite weist darauf hin. So geschehen am 21.12.2026: Strata stellte um 00:17 Uhr auf 0.1.87 um,
    die Tabelle stammte von 0.1.85, und die Auto-Liste zeigte nur noch zwei Optionen."""
    for name, pfad in tabellen_auf_der_platte():
        if name != fassung:
            continue
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        daten.setdefault("fassung", name)
        daten["tabelle_unpassend"] = False
        return daten
    for name, pfad in tabellen_auf_der_platte():
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        daten.setdefault("fassung", name)
        daten["tabelle_unpassend"] = True
        return daten
    return {"fassung": "", "optionen": [], "tabelle_unpassend": False}


def laden() -> dict[str, Any]:
    """Die Optionstabelle für die laufende Fassung; fehlt sie, die neueste vorhandene — mit dem
    Vermerk `tabelle_unpassend`. Ohne jede Tabelle: leere Liste."""
    fund = aktive_fassung()
    return tabelle_fuer(fund[0] if fund else "")


def main() -> int:
    fund = aktive_fassung()
    if fund is None:
        print("kein installiertes Control-Paket mit tune_knobs.py gefunden")
        return 1
    fassung, pfad = fund
    eintraege, bedingungen = optionen_aus_fassung(pfad)
    ziel = schreiben(fassung, eintraege, bedingungen)
    print(f"Fassung {fassung}: {len(eintraege)} Optionen nach {ziel.relative_to(WURZEL)}")
    for eintrag in eintraege:
        flags = " ".join(f"{k} {v}".strip() for k, v in eintrag["flags"].items()) or \
            " ".join(f"{k}={v}" for k, v in umgebungswerte(eintrag).items())
        print(f" {eintrag['id']:22s} {eintrag['antwort']:12s} {','.join(eintrag['familien']):11s} "
              f"{flags}")
    return 0


if __name__ == "__main__":
    main()
