#!/usr/bin/env python3
"""Vergleicht die Datei-Tabelle (katalog/) mit der Platte: welche Dateien eines Baus
fehlen, welche optionalen (MTP, Draft, mmproj) fehlen und als Download angeboten
werden, und wo die Prüfumme des .done-Markers von der Tabelle abweicht. Die Tabelle
entscheidet den Soll-Zustand; die Prüfumme kommt aus dem Marker neben der Datei —
ohne die Datei selbst zu lesen (40-GB-Scherben bleiben unangefasst).

Every file gets one state (30.12.2026, after a real false positive: unsloth re-uploaded
the Q8_K_XL shard on 28.12.2026, 1069 MB larger, and the card called the older file
broken and offered 41.65 GB — see the states in abgleich):
  • equal      — size and marker agree with the table: nothing is said
  • not_needed — a cut view (`trunk40-<Build>.gguf`) stands in for the shards
  • variant    — the checksum is one the tools know (Strata Control's build data, the
                 view's own `*.prepared.json`, another row of this family): an older
                 revision, not a defect, and never a download offer; the entry carries
                 `update` and `ordner` — the table knows the newer file, and an explicit
                 action (never the repair button) offers it as an update
  • size_note  — the size differs from the table and no marker decides: information only
  • pruefsummen — matches nothing known: the only checksum state that offers a repair

Aufruf: python3 check_tabelle.py   (Prüfung gegen einen Kunstordner)
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

#: Ordner der Tabelle im Tuner-Repo
GRUND = Path(__file__).resolve().parent / "katalog"

#: Arten, ohne die das Modell nicht startet: übrige sind optional
PLICHT = ("haupt", "scherb")

#: Arten, die dem Modell Tempo bringen — fehlende werden prominent angeboten
TEMPO = ("mtp", "draft")


def familien_datei(familie: str) -> Path | None:
    """Der Pfad der Familien-JSON in der Tabelle; keiner, wenn die Familie fehlt.
    Der Dateiname folgt dem Ordner-Namensschema (Punkte werden zu Bindestrichen)."""
    treffer = sorted(GRUND.glob(f"*/{familie}.json"))
    if not treffer:
        # the file name follows the folder naming: dots and runs of symbols become dashes
        sauber = re.sub(r"[^a-z0-9]+", "-", str(familie).lower()).strip("-")
        treffer = sorted(GRUND.glob(f"*/{sauber}.json"))
    return treffer[0] if treffer else None


def laden_frei(pfad: Path) -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON direkt am Pfad; leer bei jedem Fehler."""
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def laden(familie: str) -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON; leer, wenn es die Familie nicht gibt."""
    pfad = familien_datei(familie)
    return laden_frei(pfad) if pfad is not None else {}


#: index of the whole table: lower file name -> its table entries (built once per run)
_ZEIGER: dict[str, list[dict[str, str]]] | None = None


def zeiger() -> dict[str, list[dict[str, str]]]:
    """Jeder Dateiname der Tabelle, klein, mit seinen Einträgen (Familie, Bau, Hersteller,
    Art). Der Index wird einmal gebaut und für den Lauf gemerkt."""
    global _ZEIGER
    if _ZEIGER is not None:
        return _ZEIGER
    index: dict[str, list[dict[str, str]]] = {}
    for pfad in sorted(GRUND.glob("*/*.json")):
        daten = laden_frei(pfad)
        familie = str(daten.get("familie") or pfad.stem)
        reihen = [(None, "", satz) for satz in (daten.get("gemeinsam") or [])]
        for hersteller, baue in (daten.get("hersteller") or {}).items():
            for bau, info in (baue or {}).items():
                reihen += [(hersteller, bau, satz) for satz in info.get("dateien") or []]
        for hersteller, bau, satz in reihen:
            raw = str(satz.get("name") or "").replace("\\", "/").lower().removeprefix("./")
            if not raw:
                continue
            # Keep the repository-relative path as well as the historical basename key.
            # ``tokenizer/params.json`` and an original model's ``params.json`` are different
            # files; indexing only the basename makes the tokenizer row disappear or become
            # ambiguous.  Existing callers that pass a basename keep working unchanged.
            for name in {raw, raw.rsplit("/", 1)[-1]}:
                index.setdefault(name, []).append({
                    "familie": familie, "modell": str(bau or ""),
                    "geber": str(hersteller or ""), "art": str(satz.get("art") or "")
                })
    _ZEIGER = index
    return index


def familien() -> list[str]:
    """Jeder Familienname, den die Tabelle führt (längster zuerst — die Suche im Modellnamen
    soll die feinste passende Familie zuerst treffen)."""
    out: list[str] = []
    for pfad in sorted(GRUND.glob("*/*.json")):
        daten = laden_frei(pfad)
        name = str(daten.get("familie") or pfad.stem)
        if name and name not in out:
            out.append(name)
    return sorted(out, key=lambda n: (-len(n), n))


def family_pruefummen(daten: dict[str, Any], dateiname: str) -> set[str]:
    """The sha256 values this Family-Table carries for exactly this File-Name — from the
    shared Rows and from all Bauten. Leeres Bild, if the Table does not lead that Name
    there with a Prüfumme. Works on the Family-dict already in hand (the Checkers use a
    fake Family); `soll_pruefummen` is the same by Family-name."""
    such = str(dateiname).rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    out: set[str] = set()
    reihen = [daten.get("gemeinsam") or []]
    for baue in (daten.get("hersteller") or {}).values():
        for info in (baue or {}).values():
            reihen.append(info.get("dateien") or [])
    for reihe in reihen:
        for satz in reihe:
            name = str(satz.get("name") or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
            summe = str(satz.get("sha256") or "").lower()
            if name == such and re.fullmatch(r"[0-9a-f]{64}", summe or ""):
                out.add(summe)
    return out


def soll_pruefummen(familie: str, dateiname: str) -> set[str]:
    """Die sha256, die die Tabelle für genau diesen Dateinamen in dieser Familie verspricht —
    aus der gemeinsamen Tabelle und aus allen Bauten. Leeres Bild, wenn the Table den
    Name dort not with a Prüfumme leads."""
    return family_pruefummen(laden(familie), dateiname)


def zuordnung(dateinamen: list[str]) -> dict[str, str]:
    """Was die Tabelle über die Dateinamen einer Modellgruppe weiß: familie, modell und
    geber — leer, wenn die Tabelle die Namen nicht kennt oder sie nicht eindeutig zu einer
    Familie gehören. Beiwerk-Arten (mmproj, draft, beiwerk) nennen nur die Familie, nie den
    Bau, und `seiten` sagt, dass nur Beiwerk die Familie nannte (28.12.2026: die Layout-Karte
    soll Familien nicht mehr aus Namen raten)."""
    haupt: list[dict[str, str]] = []
    seiten: list[dict[str, str]] = []
    for name in dateinamen:
        for satz in zeiger().get(str(name).lower(), ()):
            (haupt if satz["art"] in PLICHT else seiten).append(satz)
    treffer = haupt or seiten
    if not treffer:
        return {}
    familien = {str(s["familie"]) for s in treffer}
    if len(familien) > 1:
        return {}                                    # two families: nothing is decided
    modelle = {str(s["modell"]) for s in haupt}
    geber = {str(s["geber"]) for s in treffer if s["geber"] != "unbekannt"}
    return {"familie": next(iter(familien)),
            "modell": next(iter(modelle)) if len(modelle) == 1 else "",
            "geber": next(iter(geber)) if len(geber) == 1 else "",
            "seiten": "" if haupt else "seiten"}


def bau_dateien(daten: dict[str, Any], modell: str) -> list[dict[str, Any]]:
    """Die Soll-Liste eines Baus: die Dateien aller Hersteller mit dieser Größe.

    `gemeinsam` ist keine Herstellerzeile und wird deshalb nicht stillschweigend zu jedem
    Bau addiert.  `setup_dateien` ergänzt sie nur für die Familie, deren Setup sie wirklich
    gelesen; andere Familien behalten ihre bisherige Liste.
    """
    out: list[dict[str, Any]] = []
    for baue in (daten.get("hersteller") or {}).values():
        info = baue.get(str(modell)) or {}
        out += list(info.get("dateien") or [])
    return out


def setup_dateien(daten: dict[str, Any], modell: str) -> list[dict[str, Any]]:
    """Die Dateien, die ein Setup für diesen Bau erwartet.

    NemoChonk's official packs and its five GSQ-RCO GGUFs read the shared DMTP5/Vision
    sidecars and the files below ``tokenizer/`` beside the main file.  The original
    BF16-MXFP4 folder already carries its own params.json and tekken.json and must not
    receive that pack layout.  Other families keep `bau_dateien` unchanged.
    """
    out = list(bau_dateien(daten, modell))
    familie = str(daten.get("familie") or "")
    ncx = modell in {
        "Ultra", "Compact", "CHiPS-Ultra", "CHiPS-Compact",
        "GSQ-RCO-IQ3_S", "GSQ-RCO-IQ3_XXS", "GSQ-RCO-IQ2_S",
        "GSQ-RCO-IQ2_XS", "GSQ-RCO-IQ2_XXS",
    }
    if familie == "nemochonk" and ncx:
        out += [satz for satz in (daten.get("gemeinsam") or [])
                if str(satz.get("art") or "") in ("draft", "mmproj", "tokenizer")]
    return out


def marker_pruefumme(pfad: Path) -> str:
    """The sha256 aus the .done-Marker beside the Datei; leer without Marker or Fund."""
    marke = Path(str(pfad) + ".done")
    if not marke.is_file():
        return ""
    try:
        text = marke.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    fund = re.search(r"sha256[: ]+([0-9a-f]{64})", text)
    return fund.group(1) if fund else ""


#: where Strata keeps its own build data; every installed Control package contributes
CONTROL_ROOT = Path.home() / ".local/share/strata/components/control"

#: index of the checksums Strata's own Control package expects (built once per run)
_CONTROL: dict[str, list[dict[str, Any]]] | None = None


def _control_walk(node: Any, out: dict[str, list[dict[str, Any]]], key: str = "") -> None:
    """One Control JSON: every file name it names with a size and a sha256. Two shapes
    occur on the Platte: `shard1_name`/`shard1_bytes`/`shard1_sha256` beside each other
    (qwen4-builds.json), and a file name as the key of `{"bytes": …, "sha256": …}`
    (hy4-sources.json)."""
    if isinstance(node, dict):
        for name, val in node.items():
            if not str(name).endswith("_name") or not isinstance(val, str) or not val:
                continue
            stem = str(name)[:-5]
            sha = str(node.get(stem + "_sha256") or "").lower()
            if re.fullmatch(r"[0-9a-f]{64}", sha):
                out.setdefault(str(val).rsplit("/", 1)[-1].lower(), []).append(
                    {"bytes": int(node.get(stem + "_bytes") or 0), "sha256": sha})
        sha = str(node.get("sha256") or "").lower()
        if re.fullmatch(r"[0-9a-f]{64}", sha) and re.search(
                r"\.(gguf|bin|safetensors)$", str(key)):
            out.setdefault(str(key).rsplit("/", 1)[-1].lower(), []).append(
                {"bytes": int(node.get("bytes") or 0), "sha256": sha})
        for name, val in node.items():
            _control_walk(val, out, str(name))
    elif isinstance(node, list):
        for val in node:
            _control_walk(val, out, key)


def control_variants(root: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """What Strata's own Control package expects per file name: bytes and sha256, read
    from every installed `components/control/<version>/data/*.json`. Leer without an
    installed package; gemerkt per Lauf, unless the Caller names another root (the
    Checkers use a fake one).

    These values are evidence that a File is a known Variant, never that it is current:
    measured 30.12.2026 on this Machine (Control 0.1.98 and 0.1.99 installed) — 44 file
    names both tables know, 12 of them disagree with the Tuner table, and Control is the
    older one (its UD-Q8_K_XL shard is 40,530,169,952 bytes where Hugging Face publishes
    41,651,081,312 today)."""
    global _CONTROL
    if root is None and _CONTROL is not None:
        return _CONTROL
    out: dict[str, list[dict[str, Any]]] = {}
    wurzel = Path(root) if root is not None else CONTROL_ROOT
    try:
        versions = sorted(p for p in wurzel.glob("*") if p.is_dir())
    except OSError:
        versions = []
    for pfad in versions:
        for datei in sorted(pfad.glob("data/*.json")):
            _control_walk(laden_frei(datei), out)
    if root is None:
        _CONTROL = out
    return out


def prepared_sources(ordner: list[str]) -> dict[str, str]:
    """Which sha256 a cut view in these folders was cut from: the `*.prepared.json`
    beside the view names its source (`source.sha256`). Maps that sha256 to the view's
    file name; leer without a cut view here. Measured 30.12.2026 on this machine:
    `trunk40-UD-Q8_K_XL.gguf.prepared.json` names source.sha256 `30782cc4…`, which is
    exactly the sha256 the shard's own `.done` marker carries — so the shard on the disk
    is the ancestor of what runs, not a broken copy."""
    out: dict[str, str] = {}
    for grund in ordner:
        try:
            for pfad in Path(grund).rglob("*.prepared.json"):
                if not pfad.is_file():
                    continue
                daten = laden_frei(pfad)
                source = daten.get("source") or {}
                sha = str(source.get("sha256") or "").lower()
                if re.fullmatch(r"[0-9a-f]{64}", sha):
                    out.setdefault(sha, str(pfad.name)[:-len(".prepared.json")])
        except OSError:
            continue
    return out


def variant_reason(name: str, ist_summe: str, *,
                   control: dict[str, list[dict[str, Any]]] | None = None,
                   sources: dict[str, str] | None = None,
                   family_shas: set[str] | None = None) -> str:
    """Why a checksum that is not the table's is still a known variant: `control`
    (Strata's own build data expects it), `prepared` (a view in this folder was cut
    from that file), `table` (another row of this family carries it). Leer when nothing
    knows it — only that state may call a checksum deviation a defect and offer a
    repair."""
    if not ist_summe:
        return ""
    if control is None:
        control = control_variants()
    if any(str(v.get("sha256") or "") == ist_summe for v in control.get(name.lower(), ())):
        return "control"
    if sources and ist_summe in sources:
        return "prepared"
    if family_shas and ist_summe in family_shas:
        return "table"
    return ""


def _ansicht_present(vorhanden: dict[str, Path], modell: str) -> bool:
    """Does a cut view of this build stand in this folder? `trunk40-<Build>.gguf` or
    `trunk40.gguf` (control models `_is_prepared_view`). Whoever cut the view may clear
    the shards away (29.12.2026, user: the UkisAI model runs on trunk40, the shards are
    gone from the disk, and the table still demanded 57 GB back)."""
    return ("trunk40.gguf" in vorhanden
            or f"trunk40-{str(modell).lower()}.gguf" in vorhanden)


def ordner_pruefen(daten: dict[str, Any], modell: str, ordner: str) -> dict[str, Any]:
    """The Vorcheck for setup aus eigenem Ordner: wie the Files of the Ordner stand to the
    Soll-Liste of the Build — da, fehlend, abweichend (Größe and Prüfumme from the
    Marker, without the File to be read). Leeres Bild, when the Table nothing knows about
    the Build. A cut view replaces the shards here as well (30.12.2026: without it a
    folder that holds only the view counts as "no main file", and setup downloads a
    build that is already there)."""
    soll = setup_dateien(daten, modell)
    if not soll:
        return {}
    vorhanden: dict[str, Path] = {}
    try:
        for pfad in Path(ordner).rglob("*"):
            if pfad.is_file() and not pfad.name.startswith("."):
                vorhanden.setdefault(pfad.name.lower(), pfad)
    except OSError:
        return {}
    ansicht = _ansicht_present(vorhanden, modell)
    control = control_variants()
    sources = prepared_sources([str(ordner)])
    da, fehlt, abweichungen, not_needed, variant = 0, [], [], [], []
    for satz in soll:
        name = str(satz.get("name") or "").rsplit("/", 1)[-1]
        art = str(satz.get("art") or "")
        ort = vorhanden.get(name.lower())
        if ort is None:
            if ansicht and art in PLICHT:
                not_needed.append({"name": name, "art": art, "grund": "fehlt"})
                continue
            fehlt.append({"name": name, "art": art, "hf": str(satz.get("hf") or ""),
                          "remote_name": str(satz.get("remote_name") or "")})
            continue
        da += 1
        groesse = int(satz.get("bytes") or 0)
        if groesse:
            try:
                if ort.stat().st_size != groesse:
                    abweichungen.append({"name": name, "grund": "groesse"})
                    continue
            except OSError:
                continue
        soll_summe = str(satz.get("sha256") or "")
        ist_summe = marker_pruefumme(ort)
        if soll_summe and ist_summe and soll_summe != ist_summe:
            if ansicht and art in PLICHT:
                not_needed.append({"name": name, "art": art, "grund": "pruefumme"})
                continue
            why = variant_reason(name, ist_summe, control=control, sources=sources,
                                 family_shas=family_pruefummen(daten, name))
            if why:
                variant.append({"name": name, "art": art, "known": why,
                                "soll": soll_summe, "ist": ist_summe})
            else:
                abweichungen.append({"name": name, "grund": "pruefumme"})
    return {"da": da, "ganz": len(soll), "fehlt": fehlt, "abweichungen": abweichungen,
            "not_needed": not_needed, "variant": variant, "ansicht": ansicht}


def abgleich(daten: dict[str, Any], modell: str, ordner: list[str], *,
             control: dict[str, list[dict[str, Any]]] | None = None,
             read: set[str] | None = None) -> dict[str, Any]:
    """Soll (Tabelle) against Ist (Ordnerinhalt): which required Files are gone, which
    optional ones are gone and offered, and which File on the Platte is not the File the
    Table expects. The search finds Files by Name (the folder part of the HF-Pfad is
    irrelevant); leeres Result, when the Table knows nothing about the Build.

    Every File gets one state (see the module docstring): `fehlt`, `angebote`,
    `not_needed`, `variant`, `size_note`, `pruefsummen`. Only `fehlt`, `angebote` and
    `pruefsummen` may lead to a download; the card shows the size a repair would pull.
    A `variant` entry is never a repair reason — an update of its own offers it instead,
    with the table's size and the folder the disk file stands in (`update`, `ordner`).
    `control` names the known variants per File name (Strata Control's build data): the
    Checkers pass a fake one, without it the installed Packages are read. `read` names
    the files the Config actually refers to (lower names); a checksum deviation of a
    file no Config reads is information too — `None` means "not known", and then the
    deviation stays a repair reason as before.
    A checksum that differs is a defect only when nothing knows it: measured 30.12.2026
    on this machine, the UD-Q8_K_XL shard carries `30782cc4…` where the table says
    `2a199b17…` because unsloth re-uploaded that shard on 28.12.2026 (1069 MB larger),
    the model reads the cut view instead of the shards, and the card offered 41.65 GB."""
    soll = setup_dateien(daten, modell)
    if not soll:
        return {}
    vorhanden: dict[str, Path] = {}
    for grund in ordner:
        try:
            for pfad in Path(grund).rglob("*"):
                if pfad.is_file() and not pfad.name.startswith("."):
                    vorhanden.setdefault(pfad.name.lower(), pfad)
        except OSError:
            continue
    ansicht = _ansicht_present(vorhanden, modell)
    if control is None:
        control = control_variants()
    sources = prepared_sources(ordner)
    fehlt: list[dict[str, Any]] = []
    angebote: list[dict[str, Any]] = []
    not_needed: list[dict[str, Any]] = []
    variant: list[dict[str, Any]] = []
    size_note: list[dict[str, Any]] = []
    pruefsummen: list[dict[str, Any]] = []
    for satz in soll:
        name = str(satz.get("name") or "").rsplit("/", 1)[-1]
        if not name:
            continue
        art = str(satz.get("art") or "")
        ort = vorhanden.get(name.lower())
        if ort is None:
            if ansicht and art in PLICHT:
                not_needed.append({"name": name, "art": art, "grund": "fehlt",
                                   "why": "view", "bytes": int(satz.get("bytes") or 0)})
                continue
            satz_str = {"name": name, "art": art, "bytes": int(satz.get("bytes") or 0),
                        "hf": str(satz.get("hf") or ""), "tempo": art in TEMPO,
                        "remote_name": str(satz.get("remote_name") or "")}
            (fehlt if art in PLICHT else angebote).append(satz_str)
            continue
        soll_bytes = int(satz.get("bytes") or 0)
        try:
            ist_bytes = int(ort.stat().st_size)
        except OSError:
            ist_bytes = 0
        soll_summe = str(satz.get("sha256") or "").lower()
        ist_summe = marker_pruefumme(ort)
        if soll_summe and ist_summe and soll_summe == ist_summe:
            # the table's own file; only the size can still speak (a stale marker)
            if soll_bytes and ist_bytes and soll_bytes != ist_bytes:
                size_note.append({"name": name, "art": art, "soll_bytes": soll_bytes,
                                  "ist_bytes": ist_bytes})
            continue
        if soll_summe and ist_summe and soll_summe != ist_summe:
            if ansicht and art in PLICHT:
                not_needed.append({"name": name, "art": art, "grund": "pruefumme",
                                   "why": "view"})
                continue
            if read is not None and name.lower() not in read:
                # the Config never opens this file: a deviation is worth a line, and a
                # download would pull a file that changes nothing (30.12.2026)
                not_needed.append({"name": name, "art": art, "grund": "pruefumme",
                                   "why": "not_read"})
                continue
            why = variant_reason(name, ist_summe, control=control, sources=sources,
                                 family_shas=family_pruefummen(daten, name))
            if why:
                # by definition the table knows the newer revision here (that is why the
                # marker differs); `ordner` names where the disk file stands, so the
                # update action can target the model's own folder (31.12.2026)
                variant.append({"name": name, "art": art, "soll": soll_summe,
                                "ist": ist_summe, "known": why,
                                "soll_bytes": soll_bytes, "ist_bytes": ist_bytes,
                                "view": sources.get(ist_summe, ""),
                                "update": True, "ordner": str(ort.parent)})
            else:
                pruefsummen.append({"name": name, "art": art, "soll": soll_summe,
                                    "ist": ist_summe, "soll_bytes": soll_bytes,
                                    "ist_bytes": ist_bytes})
            continue
        if soll_bytes and ist_bytes and soll_bytes != ist_bytes:
            # no marker to decide: a different size is worth a line, never a download
            size_note.append({"name": name, "art": art, "soll_bytes": soll_bytes,
                              "ist_bytes": ist_bytes})
    return {"fehlt": fehlt, "angebote": angebote, "pruefsummen": pruefsummen,
            "not_needed": not_needed, "variant": variant, "size_note": size_note,
            "ansicht": ansicht, "soll": len(soll),
            "as_of": str(daten.get("as_of") or "")}


#: the one place the table may go online: Hugging Face's own file list (a few KB per
#: folder — sizes and LFS checksums, never model data). Only an explicit action reads it.
HF_TREE = "https://huggingface.co/api/models/{repo}/tree/main/{folder}"


def hf_tree(repo: str, folder: str = "", *, timeout: int = 30) -> dict[str, dict[str, Any]]:
    """The file list Hugging Face publishes for one repo folder: lower file name -> size
    and LFS sha256. A few KB; leer on every network or parse error, so a broken
    connection never looks like a changed table."""
    url = HF_TREE.format(repo=repo, folder=folder.rstrip("/"))
    try:
        with urllib.request.urlopen(url, timeout=timeout) as answer:
            rows = json.loads(answer.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in rows if isinstance(rows, list) else []:
        path = str(row.get("path") or "").rsplit("/", 1)[-1].lower()
        if not path:
            continue
        lfs = row.get("lfs") or {}
        out[path] = {"bytes": int(row.get("size") or 0),
                     "sha256": str(lfs.get("oid") or "").lower()}
    return out


def refresh(familie: str, *, apply: bool = False) -> dict[str, Any]:
    """How current one family of the table is: compare its sizes and checksums with what
    Hugging Face publishes today, and with `apply=True` write the new values into the
    family file and set `as_of` to today. The check itself never calls this — going
    online is an explicit action (30.12.2026: unsloth re-uploaded the UD-Q8_K_XL shard
    on 28.12.2026, 1069 MB larger, and only a fresh read says which revision the table
    should hold).

    Returns `{"familie", "as_of", "as_of_new", "changed": […], "same": n, "unknown": […]}`;
    leer when the family is not in the table or nothing could be read."""
    pfad = familien_datei(familie)
    if pfad is None:
        return {}
    daten = laden_frei(pfad)
    if not daten:
        return {}
    #: rows of this family that name a repo: (repo, folder) -> the rows to compare
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    reihen = [(None, daten.get("gemeinsam") or [])]
    for baue in (daten.get("hersteller") or {}).values():
        for info in (baue or {}).values():
            reihen.append((str(info.get("hf") or ""), info.get("dateien") or []))
    for default, reihe in reihen:
        for satz in reihe:
            repo = str(satz.get("hf") or default or "")
            if not repo:
                continue
            full = str(satz.get("name") or "").replace("\\", "/")
            folder = full.rsplit("/", 1)[0] if "/" in full else ""
            groups.setdefault((repo, folder), []).append(satz)
    if not groups:
        return {"familie": familie, "as_of": str(daten.get("as_of") or ""),
                "as_of_new": str(daten.get("as_of") or ""), "changed": [], "same": 0,
                "unknown": []}
    #: read every repo folder once; the same lists decide the diff and the write
    online_by_group: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for (repo, folder), rows in groups.items():
        online_by_group[(repo, folder)] = hf_tree(repo, folder)
    changed: list[dict[str, Any]] = []
    unknown: list[str] = []
    same = 0
    for (repo, folder), rows in groups.items():
        online = online_by_group[(repo, folder)]
        if not online:
            unknown.extend(str(s.get("name") or "") for s in rows)
            continue
        for satz in rows:
            remote = str(satz.get("remote_name") or satz.get("name") or "")
            name = remote.replace("\\", "/").rsplit("/", 1)[-1].lower()
            ist = online.get(name)
            if ist is None:
                unknown.append(str(satz.get("name") or ""))
                continue
            for field in ("bytes", "sha256"):
                want = str(ist.get(field) or "")
                was = str(satz.get(field) or "")
                if not want:
                    continue
                if want == was:
                    same += 1
                else:
                    changed.append({"name": str(satz.get("name") or ""), "field": field,
                                    "was": was, "now": want})
    today = time.strftime("%Y-%m-%d")
    out = {"familie": familie, "as_of": str(daten.get("as_of") or ""), "as_of_new": today,
           "changed": changed, "same": same, "unknown": unknown}
    if not apply or not changed:
        return out
    #: apply: only the named fields of the named rows change; everything else stays byte-
    #: identical, the file is rewritten in its own style (indent 1, sorted keys)
    for (repo, folder), rows in groups.items():
        online = online_by_group[(repo, folder)]
        for satz in rows:
            remote = str(satz.get("remote_name") or satz.get("name") or "")
            name = remote.replace("\\", "/").rsplit("/", 1)[-1].lower()
            ist = online.get(name)
            if ist is None:
                continue
            if ist.get("bytes"):
                satz["bytes"] = int(ist["bytes"])
            if ist.get("sha256"):
                satz["sha256"] = str(ist["sha256"])
    daten["as_of"] = today
    try:
        pfad.write_text(json.dumps(daten, indent=1, sort_keys=True,
                                   ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        out["written"] = False
    else:
        out["written"] = True
    return out
