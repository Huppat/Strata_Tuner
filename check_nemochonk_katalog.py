#!/usr/bin/env python3
"""NemoChonk-Katalog, Setup-Liste und Layout mit Kunstordnern pruefen.

Keine Engine, kein Server, keine Messlaeufe und keine echten Modelldateien:
Die JSON-Tabelle wird gelesen, die Layout-Planung nur mit temporären Dateien
und einem gestubbten Import-Plan ausgefuehrt.

Aufruf: python3 check_nemochonk_katalog.py
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path
from unittest.mock import patch

import strata_io
import tabelle

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


GSQ = ("GSQ-RCO-IQ3_S", "GSQ-RCO-IQ3_XXS", "GSQ-RCO-IQ2_S",
       "GSQ-RCO-IQ2_XS", "GSQ-RCO-IQ2_XXS")
NCX = ("Ultra", "Compact", "CHiPS-Ultra", "CHiPS-Compact") + GSQ
TOKENIZER = {
    "chat_template.jinja", "config.json", "generation_config.json", "params.json",
    "preprocessor_config.json", "tekken.json", "tokenizer.json", "tokenizer_config.json",
}


def katalog_test() -> None:
    daten = tabelle.laden("nemochonk")
    if not daten:
        fund("NemoChonk-Familien-JSON fehlt")
        return

    def rows(bau: str) -> list[dict]:
        return tabelle.bau_dateien(daten, bau)

    expected_main = {
        "Ultra": "NemoChonk-Nano-95B-A7B-Ultra.strata",
        "Compact": "NemoChonk-Nano-95B-A7B-Compact.strata",
        "CHiPS-Ultra": "NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Ultra.strata",
        "CHiPS-Compact": "NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Compact.strata",
    }
    for bau in GSQ:
        expected_main[bau] = f"NemoChonk-Nano-95B-A7B-Preview-{bau}.gguf"
    for bau, name in expected_main.items():
        main = [s for s in rows(bau) if s.get("art") == "haupt"]
        if len(main) != 1 or main[0].get("name") != name:
            fund(f"{bau}: Hauptdatei fehlt oder ist falsch: {main}")
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", str(main[0].get("sha256") or "")):
            fund(f"{bau}: keine gepinnte SHA-256")
        tipp = tabelle.zuordnung([name])
        if tipp.get("familie") != "nemochonk" or tipp.get("modell") != bau:
            fund(f"{bau}: Katalog-Zuordnung falsch: {tipp}")

    chips = {s.get("name"): s for s in rows("CHiPS-Ultra") if s.get("art") == "haupt"}
    chips_name = "NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Ultra.strata"
    if chips.get(chips_name, {}).get("remote_name") != "NemoChonk-Nano-95B-A7B-Ultra.strata":
        fund("CHiPS-Ultra: remote_name fehlt oder ist falsch")

    gemeinsam = {str(s.get("name") or ""): s for s in daten.get("gemeinsam") or []}
    if gemeinsam.get("NemoChonk-Nano-95B-A7B-DMTP5.strata", {}).get("art") != "draft":
        fund("DMTP5 ist nicht als draft markiert")
    if gemeinsam.get("NemoChonk-Nano-95B-A7B-Vision.strata", {}).get("art") != "mmproj":
        fund("Vision ist nicht als mmproj markiert")
    for basis in TOKENIZER:
        satz = gemeinsam.get(f"tokenizer/{basis}", {})
        if satz.get("art") != "tokenizer" or not re.fullmatch(
                r"[0-9a-f]{64}", str(satz.get("sha256") or "")):
            fund(f"tokenizer/{basis}: Art oder SHA-256 falsch")
    if any("tokenizer-serve" in str(s.get("name") or "") for s in daten.get("gemeinsam") or []):
        fund("tokenizer-serve gehoert nicht in den Download-Katalog")

    original = [s for s in rows("BF16-MXFP4") if str(s.get("name") or "").endswith(".safetensors")]
    if len(original) != 4 or any(s.get("art") != "scherb" for s in original):
        fund(f"Original-Safetensors: {original}")
    gsq_rows = [s for s in rows("GSQ-RCO-IQ3_S")
                if "ISTA-DASLab/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-GGUF" == s.get("hf")]
    if len(gsq_rows) != 1 or gsq_rows[0].get("art") != "haupt":
        fund("GSQ-RCO-Repository wurde mit Beigaben importiert")

    # bau_dateien bleibt die reine Herstellerliste; setup_dateien ergaenzt nur
    # die gemeinsamen ncx-Beibwerkdateien und nicht den Originalordner.
    if any(s.get("art") in ("draft", "mmproj", "tokenizer") for s in rows("Ultra")):
        fund("bau_dateien enthaelt unerwartet gemeinsamDateien")
    for bau in NCX:
        soll = tabelle.setup_dateien(daten, bau)
        names = [str(s.get("name") or "") for s in soll]
        if len(names) != len(set(names)):
            fund(f"{bau}: doppelte Setup-Zeilen")
        for name in ("NemoChonk-Nano-95B-A7B-DMTP5.strata",
                     "NemoChonk-Nano-95B-A7B-Vision.strata"):
            if name not in names:
                fund(f"{bau}: gemeinsamer Sidecar fehlt in setup_dateien")
        if {f"tokenizer/{b}" for b in TOKENIZER} - set(names):
            fund(f"{bau}: Tokenizer unvollstaendig in setup_dateien")
    original_names = {str(s.get("name") or "") for s in tabelle.setup_dateien(daten, "BF16-MXFP4")}
    if any(name.startswith("tokenizer/") for name in original_names):
        fund("Original-Safetensors bekommt faelschlich den Pack-Tokenizer")

    sidecar_tipp = tabelle.zuordnung(["NemoChonk-Nano-95B-A7B-DMTP5.strata"])
    if sidecar_tipp.get("familie") != "nemochonk" or sidecar_tipp.get("seiten") != "seiten":
        fund(f"Sidecar-Zuordnung falsch: {sidecar_tipp}")
    for name in ("tokenizer/chat_template.jinja", "tokenizer/params.json"):
        tipp = tabelle.zuordnung([name])
        if tipp.get("familie") != "nemochonk" or tipp.get("seiten") != "seiten":
            fund(f"Tokenizer-Zuordnung für {name} falsch: {tipp}")

    # CHiPS muss beim Download den remote Namen statt des lokalen Namens nennen.
    with tempfile.TemporaryDirectory() as temporary:
        bericht = tabelle.abgleich(daten, "CHiPS-Ultra", [temporary], control={})
        main = next((s for s in bericht.get("fehlt") or [] if s.get("art") == "haupt"), {})
        if main.get("remote_name") != "NemoChonk-Nano-95B-A7B-Ultra.strata":
            fund(f"CHiPS-Fehlmeldung verlor remote_name: {main}")


MENUE = {
    "nemochonk": {
        "title": "Mistral 5 Nano NemoChonk-Nano-95B-A7B",
        "bauten": [
            {"size": "Ultra", "geber": "Strata pack"},
            {"size": "Compact", "geber": "Strata pack"},
            {"size": "CHiPS-Ultra", "geber": "Kujirachan CHiPS-Abliterated"},
            {"size": "CHiPS-Compact", "geber": "Kujirachan CHiPS-Abliterated"},
            *({"size": bau, "geber": "ISTA-DASLab GSQ-RCO"} for bau in GSQ),
            {"size": "BF16-MXFP4", "geber": "community-own-files"},
        ],
    },
    "qwen4-35b-a3b": {
        "title": "Qwen4 35B A3B",
        "bauten": [{"size": "UD-Q8_K_XL", "geber": "Unsloth"}],
    },
}


def relativ(pfad: str, grund: Path) -> str:
    try:
        return str(Path(pfad).relative_to(grund))
    except ValueError:
        return pfad


def layout_test(dateiname: str, ziel_prefix: str) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        grund = Path(temporary) / "models"
        misch = grund / "nemochonk"
        misch.mkdir(parents=True)
        (misch / dateiname).write_bytes(b"x" * 2_000_000)
        # Ein zweiter Modellstamm macht den Ordner absichtlich gemischt; sonst
        # bleibt ein sauberer Einzelordner nach layout_plan unveraendert.
        (misch / "Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf").write_bytes(b"x" * 2_000_000)
        (misch / "NemoChonk-Nano-95B-A7B-DMTP5.strata").write_bytes(b"x" * 2_000_000)
        (misch / "NemoChonk-Nano-95B-A7B-Vision.strata").write_bytes(b"x" * 2_000_000)
        (misch / "tokenizer").mkdir()
        (misch / "tokenizer" / "tokenizer.json").write_bytes(b"x" * 1000)
        with patch.object(strata_io, "models_import_plan", return_value={}), \
                patch.object(strata_io, "run_info", return_value=[]):
            plan = strata_io.layout_plan([str(grund)], MENUE)
        zuege = {relativ(str(z["von"]), grund): relativ(str(z["nach"]), grund)
                 for z in plan.get("zuege") or []}
        hilfs = {relativ(str(h["von"]), grund): relativ(str(h["nach"]), grund)
                 for h in plan.get("hilfsdateien") or []}
        kopien = {relativ(str(k["von"]), grund): relativ(str(k["nach"]), grund)
                  for k in plan.get("kopien") or []}
        if zuege.get(f"nemochonk/{dateiname}") != f"{ziel_prefix}/{dateiname}":
            fund(f"{dateiname}: Hauptdatei zog nicht in {ziel_prefix}: {zuege}")
        for sidecar in ("NemoChonk-Nano-95B-A7B-DMTP5.strata",
                        "NemoChonk-Nano-95B-A7B-Vision.strata"):
            if hilfs.get(f"nemochonk/{sidecar}") != f"{ziel_prefix}/{sidecar}":
                fund(f"{dateiname}: {sidecar} liegt nicht neben dem Hauptmodell: {hilfs}")
        if kopien.get("nemochonk/tokenizer") != f"{ziel_prefix}/tokenizer":
            fund(f"{dateiname}: Tokenizer wurde nicht neben das ncx-Modell kopiert: {kopien}")
        if any("tokenizer-serve" in str(wert) for werte in (zuege, hilfs, kopien) for wert in werte.values()):
            fund(f"{dateiname}: tokenizer-serve wurde vom Layout erzeugt")


def original_layout_test() -> None:
    """Die vier Original-Scherben bleiben eine Gruppe; kein ncx-Beiwerk wird dazu gemischt."""
    with tempfile.TemporaryDirectory() as temporary:
        grund = Path(temporary) / "models"
        misch = grund / "nemochonk"
        misch.mkdir(parents=True)
        namen = [f"consolidated-{i:05d}-of-00004.safetensors" for i in range(1, 5)]
        for name in namen:
            (misch / name).write_bytes(b"x" * 2_000_000)
        for name in ("consolidated.safetensors.index.json", "params.json", "tekken.json"):
            (misch / name).write_bytes(b"x" * 1000)
        (misch / "Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf").write_bytes(b"x" * 2_000_000)
        (misch / "NemoChonk-Nano-95B-A7B-DMTP5.strata").write_bytes(b"x" * 2_000_000)
        (misch / "NemoChonk-Nano-95B-A7B-Vision.strata").write_bytes(b"x" * 2_000_000)
        (misch / "tokenizer").mkdir()
        (misch / "tokenizer" / "tokenizer.json").write_bytes(b"x" * 1000)
        with patch.object(strata_io, "models_import_plan", return_value={}), \
                patch.object(strata_io, "run_info", return_value=[]):
            plan = strata_io.layout_plan([str(grund)], MENUE)
        zuege = {relativ(str(z["von"]), grund): relativ(str(z["nach"]), grund)
                 for z in plan.get("zuege") or []}
        kopien = plan.get("kopien") or []
        ziele = {zuege.get(f"nemochonk/{name}") for name in namen}
        if ziele != {"community-nemochonk/bf16-mxfp4/" + name for name in namen}:
            fund(f"BF16-MXFP4: Scherben sind nicht gemeinsam in einem Bau-Ordner: {zuege}")
        if kopien:
            fund(f"BF16-MXFP4: ein ncx-Tokenizer wurde fälschlich kopiert: {kopien}")
        for sidecar in ("NemoChonk-Nano-95B-A7B-DMTP5.strata",
                        "NemoChonk-Nano-95B-A7B-Vision.strata"):
            ziel = next((str(h["nach"]) for h in plan.get("hilfsdateien") or []
                         if Path(str(h["von"])).name == sidecar), "")
            if ziel and "/bf16-mxfp4/" in ziel:
                fund(f"BF16-MXFP4: gemeinsamer Sidecar liegt im Original-Bau-Ordner: {ziel}")


def chips_only_sidecar_test() -> None:
    """Auch ohne einen separaten offiziellen Ultra-Bau findet der CHiPS-Pack seinen Shard."""
    with tempfile.TemporaryDirectory() as temporary:
        grund = Path(temporary) / "models"
        ziel_ordner = grund / "kujirachan-nemochonk" / "chips-ultra"
        ziel_ordner.mkdir(parents=True)
        pack = ziel_ordner / "NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Ultra.strata"
        pack.write_bytes(b"x")
        sidecar = grund / "NemoChonk-Nano-95B-A7B-DMTP5.strata"
        sidecar.write_bytes(b"x")
        menue = {"nemochonk": {"bauten": [
            {"size": "CHiPS-Ultra", "geber": "Kujirachan CHiPS-Abliterated"},
        ]}}
        zuege = [{"von": str(sidecar), "nach": str(pack)}]
        gefunden = strata_io._sidecar_bau_ordner(sidecar, grund, menue, zuege)
        if gefunden != ziel_ordner:
            fund(f"CHiPS-Sidecar ohne offiziellen Bau: {gefunden} statt {ziel_ordner}")


def main() -> int:
    katalog_test()
    ncx_faelle = {
        "Ultra": ("NemoChonk-Nano-95B-A7B-Ultra.strata", "nemochonk/ultra"),
        "Compact": ("NemoChonk-Nano-95B-A7B-Compact.strata", "nemochonk/compact"),
        "CHiPS-Ultra": ("NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Ultra.strata",
                        "kujirachan-nemochonk/chips-ultra"),
        "CHiPS-Compact": ("NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Compact.strata",
                          "kujirachan-nemochonk/chips-compact"),
    }
    for bau in GSQ:
        ncx_faelle[bau] = (f"NemoChonk-Nano-95B-A7B-Preview-{bau}.gguf",
                           f"ista-daslab-nemochonk/{bau.lower()}")
    for dateiname, ziel_prefix in ncx_faelle.values():
        layout_test(dateiname, ziel_prefix)
    original_layout_test()
    chips_only_sidecar_test()
    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
