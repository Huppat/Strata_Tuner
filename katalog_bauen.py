#!/usr/bin/env python3
"""Baut die Datei-Tabelle: katalog/<Oberfamilie>/<Familie>.json.

Eine Datei pro installierbarer Familie aus Stratas Menü. Drin steht je
Hersteller und Bau (Quantisierung) die Liste der Dateien, die zu dem Bau
gehören: genauer Name, Größe, sha256 und das HF-Repo, wo sie herkommt.
Checksummenregel: was Strata selbst weiß (die .done-Marker in den
Modellordnern), entscheidet; sonst gilt der Lfs-Oid von HuggingFace. Die
Tabelle enthält nur Informationsdaten, keine Plattenpfade.

Aufruf: python3 katalog_bauen.py                 (alle Familien)
        python3 katalog_bauen.py qwen4-35b-a3b   (nur diese Familie)
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

import strata_io

#: Ordner der Tabelle im Tuner-Repo
GRUND = Path(__file__).resolve().parent / "katalog"

#: Die Oberfamilie je Menüfamilie — Qwen-Varianten bleiben getrennt von Qwen4.
OBER = {"qwen": "qwen", "qwen36": "qwen", "qwen4-35b-a3b": "qwen", "nvfp4": "qwen",
        "coder": "qwen", "gyro": "qwen", "unsloth": "qwen", "swift": "qwen",
        "deepseek41": "deepseek", "glimmer": "glimmer", "hy4-flash": "hy4",
        "inkling-2-mini": "inkling", "ling-3.2-air": "ling", "nemochonk": "mistral",
        "ornith": "ornith"}

#: Dateien mit diesen Endungen gehören zu einem Modell (oder sind Beiwerk dazu)
ENDUNGEN = (".gguf", ".safetensors", ".pack", ".strata", ".bin", ".json", ".model", ".txt")

#: Repo-Kram, der nie zu einem Bau gehört
AUSNAHMEN = ("config.json", "generation_config.json", "tokenizer_config.json",
             "special_tokens_map.json", "preprocessor_config.json",
             "processor_config.json", "chat_template.jinja", "vocab.json", "merges.txt",
             "model.safetensors.index.json", "README.md", ".gitattributes", "index.html",
             "LICENSE", "NOTICE", "LICENSE.md", "configuration.json", "sha256sums.txt",
             "checksumsha256.txt")


def slug(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def hf_holen(repo: str, rev: str) -> list[dict[str, Any]]:
    """Die Dateiliste eines HF-Repos, seitenvollständig über die Cursor-Links."""
    url = f"https://huggingface.co/api/models/{repo}/tree/{rev}?recursive=true"
    out: list[dict[str, Any]] = []
    while url:
        anfrage = urllib.request.Request(url, headers={"user-agent": "strata-tuner/0.1"})
        with urllib.request.urlopen(anfrage, timeout=90) as antwort:
            out += json.loads(antwort.read().decode("utf-8"))
            link = antwort.headers.get("link") or ""
        url = ""
        for teil in link.split(","):
            if 'rel="next"' in teil:
                url = teil[teil.find("<") + 1:teil.find(">")]
    return out


def art(name: str) -> str:
    """Die Art der Datei — damit repair/install weiß, was gemeint ist."""
    nied = name.lower()
    if "mmproj" in nied:
        return "mmproj"
    if re.search(r"(^|[-_.\s])mtp([-_.\s]|\d|$)", nied):
        return "mtp"
    if "dflash" in nied or "dspark" in nied:
        return "draft"
    if "ple-gguf" in nied or ".safetensors" in nied:
        return "draft"
    if "tokenizer" in nied:
        return "tokenizer"
    if "expert-profile" in nied or "expert_profile" in nied:
        return "expert-profil"
    if re.search(r"-\d{5}-of-\d{5}", nied):
        return "scherb"
    if nied.endswith((".pack", ".strata", ".gguf")):
        return "haupt"
    return "beiwerk"


def done_vorrat() -> dict[str, str]:
    """Die sha256, die Strata selbst gemerkt hat: aus den .done-Markern der Modellordner."""
    merken: dict[str, str] = {}
    try:
        ordner = strata_io.such_ordner()
    except Exception:  # noqa: BLE001
        return {}
    for grund in ordner:
        try:
            for pfad in Path(str(grund)).rglob("*.done"):
                text = pfad.read_text(encoding="utf-8", errors="replace")
                fund = re.search(r"sha256[: ]+([0-9a-f]{64})", text)
                if fund:
                    name = re.sub(r"\.done$", "", pfad.name, flags=re.I)
                    merken.setdefault(name.lower(), fund.group(1))
        except OSError:
            continue
    return merken


def familie_bauen(spec: dict[str, Any], done: dict[str, str]) -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON: Hersteller → Bau → Dateien."""
    bauten = {str(b.get("size") or ""): str(b.get("geber") or "")
              for b in (spec.get("bauten") or []) if b.get("size")}
    groessen = sorted((b for b in bauten if len(b) >= 4), key=len, reverse=True)
    ergebnis: dict[str, Any] = {"titel": str(spec.get("title") or ""), "hersteller": {},
                                "gemeinsam": []}
    for url in [str(u) for u in (spec.get("hf") or [])]:
        m = re.match(r"https://huggingface\.co/([^/]+)/([^/]+)(?:/resolve/([0-9a-f]{40}))?", url)
        if not m:
            continue
        repo, rev = f"{m.group(1)}/{m.group(2)}", m.group(3) or "main"
        try:
            baum = hf_holen(repo, rev)
        except Exception as exc:  # noqa: BLE001
            print(f"  {repo}: {exc}")
            continue
        for eintrag in baum:
            if eintrag.get("type") != "file":
                continue
            name = str(eintrag.get("path") or "")          # Pfad im Repo, kann Ordner tragen
            nied = name.lower()
            if not nied.endswith(ENDUNGEN) or nied.rsplit("/", 1)[-1] in AUSNAHMEN:
                continue
            stamm = re.sub(r"\.(gguf|safetensors|pack|strata|bin|json|model|txt)$",
                           "", nied.rsplit("/", 1)[-1])
            groesse = next((g for g in groessen
                            if re.search(rf"(^|[^a-z0-9]){re.escape(g.lower())}([^a-z0-9]|$)",
                                         stamm)), "")
            oid = str(((eintrag.get("lfs") or {}).get("oid")) or "")
            sha = done.get(nied) or oid
            satz = {"name": name, "art": art(name), "bytes": int(eintrag.get("size") or 0),
                    "sha256": sha, "hf": repo}
            if not groesse:
                ergebnis["gemeinsam"].append(satz)
                continue
            her = slug(bauten.get(groesse) or "unbekannt")
            bau = ergebnis["hersteller"].setdefault(her, {}).setdefault(groesse, {"hf": repo,
                                                                                  "dateien": []})
            bau["dateien"].append(satz)
    for her in ergebnis["hersteller"].values():
        for bau in her.values():
            bau["dateien"].sort(key=lambda s: s["name"])
    ergebnis["gemeinsam"].sort(key=lambda s: s["name"])
    return ergebnis


def main() -> int:
    menue = strata_io.models_menu()
    wahl = set(sys.argv[1:])
    done = done_vorrat()
    gebaut = 0
    for familie in sorted(menue):
        if wahl and familie not in wahl:
            continue
        inhalt = familie_bauen(menue[familie], done)
        inhalt = {"familie": familie, **inhalt}
        pfad = GRUND / OBER.get(familie, slug(familie)) / f"{slug(familie)}.json"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(json.dumps(inhalt, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
        stuecke = sum(len(b["dateien"]) for her in inhalt["hersteller"].values()
                      for b in her.values())
        print(f"{pfad.relative_to(GRUND)}: {stuecke} Dateien, "
              f"{len(inhalt['gemeinsam'])} gemeinsam")
        gebaut += 1
    print(f"Familien gebaut: {gebaut}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
