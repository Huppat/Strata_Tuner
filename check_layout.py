#!/usr/bin/env python3
"""Prueft layout_plan und layout_ausfuehren gegen einen gemischten Modellordner: mehrere
Familienbaue in einem Ordner, eine Scherbe auch in einem zweiten Ordner, doppelte Kopien,
mmproj und Expert-Profil als Beibwerk. Erwartet: jeder Bau zieht in `<maker>-<family>/<bau>/`,
die Kopien fallen weg, das Beibwerk in den Familienordner, der leere Zweitordner wird getilgt;
eine dienende Familie bleibt stehen. Baut alles in einem eigenen Vorgabeordner — das echte
Haus wird nicht angefasst.

Auftakt: python3 check_layout.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


MENUE = {"inkling-2-mini": {"title": "Inkling 2 Mini",
                            "bauten": [{"size": "UD-Q8_K_XL", "geber": "Unsloth"}]},
         "nemochonk": {"title": "Mistral 5 Nano NemoChonk-Nano-95B-A7B",
                       "bauten": [{"size": "Ultra", "geber": "Strata pack"},
                                  {"size": "Compact", "geber": "Strata pack"}]},
         "qwen4-35b-a3b": {
    "title": "Qwen4 35B A3B",
    "bauten": [{"size": "UD-Q8_K_XL", "geber": "Unsloth"},
               {"size": "UD-Q6_K_XL", "geber": "Unsloth"},
               {"size": "UkisAI-GSQ-RCO-IQ3_S", "geber": "UkisAI (Swift fine-tune)"},
               {"size": "GSQ-RCO-IQ3_S", "geber": "GSQ-RCO · ISTA-DASLab"},
               {"size": "UD-Q4_K_XL", "geber": "GSQ-RCO · ISTA-DASLab"}]},
    "ornith-122b": {"title": "Ornith 122B", "bauten": [{"size": "Q4_K_M", "geber": "Strata"}]}}


def relativ(pfad: str, grund: Path) -> str:
    try:
        return str(Path(str(pfad)).relative_to(grund))
    except ValueError:
        return str(pfad)


def main() -> int:
    # Strata-Auskunft nicht brauchen: der Plan soll ohne Helfer-Subprozess prüfen
    strata_io.models_import_plan = lambda ordner, timeout=60: {}
    strata_io.IMPORT_PLAN.clear()
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        gemischt = grund / "qwen4-35b-a3b"
        zweit = grund / "models" / "qwen4-35b-a3b"
        gemischt.mkdir(parents=True)
        zweit.mkdir(parents=True)
        for ordner, namen in (
                (gemischt, ["Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf",
                            "Qwen4-35B-A3B-UD-Q8_K_XL-00002-of-00002.gguf",
                            "Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf",
                            "trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf",
                            "Qwen-Image-2.1-Q4_K_M.gguf",
                            "NemoChonk-Nano-95B-A7B-DMTP5.gguf",
                            "Inkling-2-Mini-UD-Q4_K_M.gguf",     # the menu does not name this
                                                                  # build: the table does
                            "mmproj-BF16.gguf", "expert-profile-40x256.bin"]),
                (zweit, ["Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf",
                         "trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf"])):
            for name in namen:
                (ordner / name).write_bytes(b"x" * 2_000_000)
        (zweit / "Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf.done").write_text("x")
        (zweit / "mtp-rt-blk40").mkdir()            # Beiwerk-Ordner: zieht mit, Ordner fällt
        (zweit / "mtp-rt-blk40" / "dense.bin").write_bytes(b"x" * 1000)
        vorbereitet = gemischt / "prepared" / "UD-Q8_K_XL"
        vorbereitet.mkdir(parents=True)
        (vorbereitet / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x" * 2_000_000)
        (grund / "llama-kv-cache").mkdir()
        (grund / "tmp").mkdir()
        (grund / "ornith-122b").mkdir()          # leer, aber Familienname: fällt
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x" * 2_000_000)   # ambiguous name:
        (grund / "Qwen-Image-2.1").mkdir()       # two families share this build name
        (grund / "strata-inkling-2-mini").mkdir()          # old maker folder (old rule) …
        (grund / "strata-inkling-2-mini" / "Inkling-2-Mini-SQ-10.strata").write_bytes(
            b"x" * 2_000_000)                              # … merges into the plain folder
        (grund / "strata-inkling-2-mini" / "ud-q8_k_xl").mkdir()   # build folder inside it:
        (grund / "strata-inkling-2-mini" / "ud-q8_k_xl" / "Inkling-2-Mini-UD-Q8_K_XL.gguf"
         ).write_bytes(b"x" * 2_000_000)                   # file moves first, the folder
        (grund / "strata-inkling-2-mini" / "ud-q8_k_xl" / "Inkling-2-Mini-UD-Q8_K_XL.gguf.done"
         ).write_text("x")                                 # must never nest on the way
        (grund / "inkling-2-mini").mkdir()                 # the plain family folder wins
        (grund / "inkling-2-mini" / "tokenizer.json").write_bytes(b"x" * 1000)
        (grund / "Qwen-Image-2.1" / "text_encoder").mkdir()
        # 29.12.2026 (user): the pack already stands in its build folder, the shards and
        # the tokenizer one level above — Strata reads all of them only beside the pack
        # (`companion_of`, `tokenizer_dir_of`): the shards must follow down, the tokenizer
        # is copied (never moved), so nothing has to be downloaded again.
        ncx = grund / "nemochonk"
        (ncx / "ultra").mkdir(parents=True)
        (ncx / "ultra" / "NemoChonk-Nano-95B-A7B-Ultra.strata").write_bytes(b"x" * 2_000_000)
        (ncx / "NemoChonk-Nano-95B-A7B-DMTP5.strata").write_bytes(b"x" * 2_000_000)
        (ncx / "NemoChonk-Nano-95B-A7B-DMTP5.strata.done").write_text("x")
        (ncx / "NemoChonk-Nano-95B-A7B-Vision.strata").write_bytes(b"x" * 2_000_000)
        (ncx / "tokenizer").mkdir()
        (ncx / "tokenizer" / "tokenizer.json").write_bytes(b"x" * 1000)
        (ncx / "tokenizer" / "tekken.json").write_bytes(b"x" * 1000)

        # 1. dienende Familie: kein Zug für sie, Grund in uebersprungen
        plan = strata_io.layout_plan([str(grund), str(gemischt)], MENUE,
                                     dienende=["qwen4-35b-a3b-ud-q8_k_xl"])
        if any("qwen4-35b-a3b/ud-q8_k_xl" in z["nach"] for z in plan["zuege"]):
            fund("die dienende Familie wurde umgezogen")
        if not any(e["grund"] == "model is serving" for e in plan["uebersprungen"]):
            fund("die dienende Familie fehlt in uebersprungen")

        # 2. der Plan ohne Dienste: jeder Bau in seinen Maker-Ordner
        plan = strata_io.layout_plan([str(grund), str(gemischt)], MENUE)
        zuege = {relativ(z["von"], grund): relativ(z["nach"], grund) for z in plan["zuege"]}
        soll = {
            "qwen4-35b-a3b/Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf":
                "unsloth-qwen4-35b-a3b/ud-q8_k_xl/Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf",
            "qwen4-35b-a3b/Qwen4-35B-A3B-UD-Q8_K_XL-00002-of-00002.gguf":
                "unsloth-qwen4-35b-a3b/ud-q8_k_xl/Qwen4-35B-A3B-UD-Q8_K_XL-00002-of-00002.gguf",
            "qwen4-35b-a3b/Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf":
                "unsloth-qwen4-35b-a3b/ud-q6_k_xl/Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf",
            "qwen4-35b-a3b/trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf":
                "ukisai-qwen4-35b-a3b/ukisai-gsq-rco-iq3_s/trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf",
            # the table names this build although the menu does not know it; the plain
            # family folder of the same family keeps the lead (one model, one folder)
            "qwen4-35b-a3b/Inkling-2-Mini-UD-Q4_K_M.gguf":
                "inkling-2-mini/ud-q4_k_m/Inkling-2-Mini-UD-Q4_K_M.gguf",
            # the root view wins, the prepared twin copy drops out
            "trunk40-UD-Q8_K_XL.gguf":
                "unsloth-qwen4-35b-a3b/ud-q8_k_xl/trunk40-UD-Q8_K_XL.gguf",
        }
        for von, nach in soll.items():
            if zuege.get(von) != nach:
                fund(f"Zug {von}: {zuege.get(von)} erwartet {nach}")
        if len(plan["dubletten"]) != 3:
            fund(f"Dubletten: {len(plan['dubletten'])}, erwartet 3")
        hilfs = {relativ(h["von"], grund): relativ(h["nach"], grund)
                 for h in plan["hilfsdateien"]}
        if "qwen4-35b-a3b/mmproj-BF16.gguf" not in hilfs:
            fund(f"mmproj zieht nicht in den Familienordner: {hilfs}")
        if not any(v.endswith("expert-profile-40x256.bin") for v in hilfs):
            fund(f"Expert-Profil zieht nicht mit: {hilfs}")
        if hilfs.get("inkling-2-mini/tokenizer.json") is not None:
            fund(f"Tokenizer zieht aus dem eigenen Familienordner um: {hilfs}")
        if zuege.get("strata-inkling-2-mini/Inkling-2-Mini-SQ-10.strata") != \
                "inkling-2-mini/sq-10/Inkling-2-Mini-SQ-10.strata":
            # the table names the pack (family inkling-2-mini, build SQ-10): it joins the
            # plain family folder as its own build folder, like on the live disk
            fund(f"der Maker-Altordner wird nicht zusammengef\u00fchrt: {zuege}")
        if zuege.get("strata-inkling-2-mini/ud-q8_k_xl/Inkling-2-Mini-UD-Q8_K_XL.gguf") != \
                "inkling-2-mini/ud-q8_k_xl/Inkling-2-Mini-UD-Q8_K_XL.gguf":
            fund(f"der Zug aus dem Bauordner fehlt: {zuege}")
        if any(v.endswith("/ud-q8_k_xl") for v in hilfs.values()):
            fund(f"der Bauordner wird als Ganzes geschoben: {hilfs}")
        if any("Qwen-Image" in z for z in zuege):
            fund(f"das Bildmodell wird in einen Familienordner geschoben: {zuege}")
        if any("DMTP5" in z for z in zuege) or any(
                "DMTP5" in h for h in hilfs if not h.startswith("nemochonk/")):
            fund(f"die DMTP5-Datei wird bewegt, obwohl sie kein Menübau ist: {zuege} {hilfs}")
        # the nemochonk shards follow their pack down into the build folder, the tokenizer
        # is copied there — never moved (29.12.2026, user: where Strata reads them)
        if hilfs.get("nemochonk/NemoChonk-Nano-95B-A7B-DMTP5.strata") != \
                "nemochonk/ultra/NemoChonk-Nano-95B-A7B-DMTP5.strata":
            fund(f"der DMTP5-Shard zieht nicht neben den Pack: {hilfs}")
        if hilfs.get("nemochonk/NemoChonk-Nano-95B-A7B-Vision.strata") != \
                "nemochonk/ultra/NemoChonk-Nano-95B-A7B-Vision.strata":
            fund(f"der Vision-Shard zieht nicht neben den Pack: {hilfs}")
        kopien = {relativ(k["von"], grund): relativ(k["nach"], grund)
                  for k in plan.get("kopien") or []}
        if kopien.get("nemochonk/tokenizer") != "nemochonk/ultra/tokenizer":
            fund(f"der Tokenizer-Ordner wird nicht kopiert: {kopien}")
        if any("inkling" in v or "inkling" in n for v, n in kopien.items()):
            fund(f"der Nemochonk-Tokenizer wandert zu einer andern Familie: {kopien}")
        if any(v.startswith("nemochonk/tokenizer") for v in hilfs.values()):
            fund(f"der Tokenizer-Ordner wird verschoben, nicht kopiert: {hilfs}")

        # 3. Umzug ausfuehren: Dateien an den Zielorten, Kopie und Zweitordner weg
        bericht = strata_io.layout_ausfuehren(plan)
        if (bericht.get("verschoben") or 0) < len(soll):
            fund(f"verschoben: {bericht.get('verschoben')}")
        for nach in soll.values():
            if not (grund / nach).is_file():
                fund(f"Ziel fehlt: {nach}")
        if (zweit / "Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf").exists():
            fund("die doppelte Kopie steht noch")
        if zweit.exists():
            fund(f"der Zweitordner ist nicht getilgt: {list(zweit.iterdir())}")
        if (grund / "strata-inkling-2-mini").exists():
            fund(f"der Maker-Altordner ist nicht getilgt: "
                 f"{list((grund / 'strata-inkling-2-mini').iterdir())}")
        if not (grund / "inkling-2-mini" / "tokenizer.json").is_file():
            fund("das Tokenizer-Beiwerk fehlt im eigenen Familienordner")
        # nemochonk: shards and marker beside the pack, tokenizer copied there, original
        # still standing (never moved), and the family folder itself keeps its place
        if not (ncx / "ultra" / "NemoChonk-Nano-95B-A7B-DMTP5.strata").is_file():
            fund("der DMTP5-Shard liegt nicht neben dem Pack")
        if not (ncx / "ultra" / "NemoChonk-Nano-95B-A7B-DMTP5.strata.done").is_file():
            fund("die .done-Marke folgt dem Shard nicht")
        if not (ncx / "ultra" / "NemoChonk-Nano-95B-A7B-Vision.strata").is_file():
            fund("der Vision-Shard liegt nicht neben dem Pack")
        if not (ncx / "ultra" / "tokenizer" / "tokenizer.json").is_file():
            fund("der kopierte Tokenizer-Ordner fehlt im Bauordner")
        if not (ncx / "tokenizer" / "tokenizer.json").is_file():
            fund("der ursprüngliche Tokenizer-Ordner ist verschwunden")
        if (ncx / "NemoChonk-Nano-95B-A7B-DMTP5.strata").exists():
            fund("der alte DMTP5-Shard steht noch auf der Familien-Ebene")
        if (bericht.get("kopiert") or 0) < 1:
            fund(f"kopiert: {bericht.get('kopiert')}")
        if not (grund / "inkling-2-mini" / "sq-10" / "Inkling-2-Mini-SQ-10.strata").is_file():
            fund("die SQ-10-Datei zog nicht in den alten Familienordner")
        if not (grund / "inkling-2-mini" / "ud-q4_k_m"
                / "Inkling-2-Mini-UD-Q4_K_M.gguf").is_file():
            fund("der Tabellen-Bau zog nicht in seinen Familienordner")
        if not (grund / "inkling-2-mini" / "ud-q8_k_xl" / "Inkling-2-Mini-UD-Q8_K_XL.gguf"
                ).is_file():
            fund("die UD-Q8-Datei zog nicht in den Familienordner")
        if (grund / "inkling-2-mini" / "ud-q8_k_xl" / "ud-q8_k_xl").exists():
            fund("der Bauordner wurde verschachtelt")
        if not (grund / "unsloth-qwen4-35b-a3b" / "mtp-rt-blk40" / "dense.bin").is_file():
            fund("der Beiwerk-Ordner mtp-rt-blk40 zog nicht mit")
        if not (grund / "unsloth-qwen4-35b-a3b" / "mmproj-BF16.gguf").is_file():
            fund("mmproj nicht im Familienordner")
        if not (grund / "unsloth-qwen4-35b-a3b" / "ud-q8_k_xl" / "trunk40-UD-Q8_K_XL.gguf").is_file():
            fund("die vorbereitete Kopie zog nicht in den Bauordner")
        if vorbereitet.exists():
            fund(f"das prepared-Gerüst ist nicht getilgt: {list(vorbereitet.iterdir())}")
        if (gemischt / "prepared").exists():
            fund("der prepared-Ordner selbst ist nicht getilgt")
        if not (grund / "llama-kv-cache").is_dir() or not (grund / "tmp").is_dir() \
                or not (grund / "Qwen-Image-2.1" / "text_encoder").is_dir():
            fund(f"leere Platzhalterordner wurden getilgt: {sorted(p.name for p in grund.iterdir())}")
        if (grund / "ornith-122b").exists():
            fund("der leere Familienordner wurde nicht getilgt")

        # 4. derselbe Stand noch einmal geprüft: jetzt sauber, keine Züge mehr
        plan = strata_io.layout_plan([str(grund)], MENUE)
        if plan["zuege"]:
            fund(f"sortierter Ordner wird erneut umgezogen: {plan['zuege']}")

    # 5. (29.12.2026, Benutzer: dasselbe Vision-File für mehrere Modelle) zwei Configs
    # zeigen auf dasselbe mmproj im Mischordner: es zieht in den Familienordner — nie in
    # einen Bau-Ordner — und beide verweisenden Configs werden geheilt.
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        gemischt = grund / "qwen4-35b-a3b"
        gemischt.mkdir(parents=True)
        for name in ("Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf",
                     "Qwen4-35B-A3B-UD-Q8_K_XL-00002-of-00002.gguf",
                     "Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf",
                     "trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf",
                     "mmproj-BF16.gguf"):
            (gemischt / name).write_bytes(b"x" * 2_000_000)
        launch = Path(haus) / "launch"
        install = Path(haus) / "install"
        launch.mkdir()
        install.mkdir()
        mm = str(gemischt / "mmproj-BF16.gguf")
        (launch / "ukisai-gsq-rco-iq3_s-256k.json").write_text(json.dumps({
            "model_name": "qwen4-35b-a3b-ukisai-gsq-rco-iq3_s",
            "model": str(gemischt / "trunk40-UkisAI-GSQ-RCO-IQ3_S.gguf"),
            "vision": {"exe": str(Path(haus) / "strata-vision"), "mmproj": mm}},
            ensure_ascii=False), encoding="utf-8")
        (install / "strata-qwen4-35b-a3b-ud-q8_k_xl.json").write_text(json.dumps({
            "model_name": "qwen4-35b-a3b-ud-q8_k_xl",
            "model": str(gemischt / "Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf"),
            "vision": {"exe": str(Path(haus) / "strata-vision"), "mmproj": mm}},
            ensure_ascii=False), encoding="utf-8")
        alt_run, alt_inst = strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER
        strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = launch, install
        try:
            plan = strata_io.layout_plan([str(grund)], MENUE)
            hilfs = {relativ(h["von"], grund): relativ(h["nach"], grund)
                     for h in plan.get("hilfsdateien") or []}
            if hilfs.get("qwen4-35b-a3b/mmproj-BF16.gguf") != \
                    "unsloth-qwen4-35b-a3b/mmproj-BF16.gguf":
                fund(f"das gemeinsame mmproj zieht nicht in den Familienordner: {hilfs}")
            if any("mmproj" in str(z["nach"]) for z in plan["zuege"]):
                fund("das mmproj wurde in einen Bau-Ordner gezogen")
            modelle = set(plan.get("modelle") or [])
            if not {"qwen4-35b-a3b-ukisai-gsq-rco-iq3_s",
                    "qwen4-35b-a3b-ud-q8_k_xl"} <= modelle:
                fund(f"nicht alle verweisenden Configs werden geheilt: {modelle}")
            # 5a. die Tabelle entscheidet auch bei nur einem Verweiser: ihr gemeinsam-
            # Eintrag hält das mmproj im Familienordner, der Bau-Ordner bleibt verschont
            (install / "strata-qwen4-35b-a3b-ud-q8_k_xl.json").unlink()
            plan = strata_io.layout_plan([str(grund)], MENUE)
            hilfs = {relativ(h["von"], grund): relativ(h["nach"], grund)
                     for h in plan.get("hilfsdateien") or []}
            if hilfs.get("qwen4-35b-a3b/mmproj-BF16.gguf") != \
                    "unsloth-qwen4-35b-a3b/mmproj-BF16.gguf":
                fund(f"die Tabelle hält das mmproj nicht im Familienordner: {hilfs}")
        finally:
            strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = alt_run, alt_inst

    # 6. das geteilte mmproj steht schon in einem Familienordner: es bleibt stehen —
    # egal in welchem Familienordner dieser Familie es steht (29.12.2026: das eigentliche
    # Pingpong, sonst zöge es erst in den Ordner des andern Herstellers und zurück)
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        familie = grund / "ista-daslab-qwen4-35b-a3b"
        (familie / "gsq-rco-iq3_s").mkdir(parents=True)
        (familie / "gsq-rco-iq3_s" / "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf"
         ).write_bytes(b"x" * 2_000_000)
        (familie / "gsq-rco-iq3_s" / "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00002-of-00002.gguf"
         ).write_bytes(b"x" * 2_000_000)
        (familie / "mmproj-BF16.gguf").write_bytes(b"x" * 2_000_000)
        (grund / "unsloth-qwen4-35b-a3b" / "ud-q8_k_xl").mkdir(parents=True)
        for zahl in ("00001", "00002"):
            (grund / "unsloth-qwen4-35b-a3b" / "ud-q8_k_xl"
             / f"Qwen4-35B-A3B-UD-Q8_K_XL-{zahl}-of-00002.gguf").write_bytes(b"x" * 2_000_000)
        launch = Path(haus) / "launch"
        install = Path(haus) / "install"
        launch.mkdir()
        install.mkdir()
        mm = str(familie / "mmproj-BF16.gguf")
        (launch / "ukisai-gsq-rco-iq3_s-256k.json").write_text(json.dumps({
            "model_name": "qwen4-35b-a3b-ukisai-gsq-rco-iq3_s",
            "model": str(familie / "gsq-rco-iq3_s"
                         / "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf"),
            "vision": {"exe": str(Path(haus) / "strata-vision"), "mmproj": mm}},
            ensure_ascii=False), encoding="utf-8")
        (install / "strata-qwen4-35b-a3b-ud-q8_k_xl.json").write_text(json.dumps({
            "model_name": "qwen4-35b-a3b-ud-q8_k_xl",
            "model": str(grund / "unsloth-qwen4-35b-a3b" / "ud-q8_k_xl"
                         / "Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf"),
            "vision": {"exe": str(Path(haus) / "strata-vision"), "mmproj": mm}},
            ensure_ascii=False), encoding="utf-8")
        alt_run, alt_inst = strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER
        strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = launch, install
        try:
            plan = strata_io.layout_plan([str(grund)], MENUE)
            if any("mmproj" in str(h["von"]) for h in plan.get("hilfsdateien") or []):
                fund(f"das geteilte mmproj zieht aus dem Familienordner: "
                     f"{plan['hilfsdateien']}")
        finally:
            strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = alt_run, alt_inst

    # 7. (29.12.2026, Benutzer: Unterordner in Unterordner) Mischordner mit Standardbau,
    # seiner Ansicht und der Kopie der geteilten Hälfte: der Scherbenstamm ist nach dem
    # Familienabschnitt schon der Bauname — er darf nie zum Ordner `gsq-rco-iq3_s-
    # gsq-rco-iq3_s` verdoppelt werden
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        gemischt = grund / "qwen4-35b-a3b"
        gemischt.mkdir(parents=True)
        for name in ("Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf",
                     "GSQ-RCO-IQ3_S-00001-of-00002.gguf",
                     "trunk40-GSQ-RCO-IQ3_S.gguf",
                     "Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf"):
            (gemischt / name).write_bytes(b"x" * 2_000_000)
        unsloth = grund / "unsloth-qwen4-35b-a3b" / "ud-q6_k_xl"
        unsloth.mkdir(parents=True)
        for zahl in ("00001", "00002"):
            (unsloth / f"Qwen4-35B-A3B-UD-Q6_K_XL-{zahl}-of-00002.gguf"
             ).write_bytes(b"x" * 2_000_000)
        plan = strata_io.layout_plan([str(grund)], MENUE)
        zuege = [str(z["nach"]) for z in plan["zuege"]]
        if any("gsq-rco-iq3_s-gsq-rco-iq3_s" in z for z in zuege):
            fund(f"der Bauordner wird verdoppelt: {zuege}")
        if not any(z.endswith("gsq-rco-iq3_s/Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf")
                   for z in zuege):
            fund(f"die Standardscherbe zieht nicht in den Bauordner: {zuege}")

    # 8. (29.12.2026, Benutzer: verirrte Swift-Scherbe) Die UkisAI-Scherbe steht im
    # Bauordner des Standardbaus: die Tabelle nennt die Datei genau — sie darf nicht
    # den Bauordner des Standardbaus bekommen, sie zieht in den eignen UkisAI-Ordner.
    # Ihre .done-Markierung zieht mit, und das Beiwerk im Familienordner daneben
    # (Expert-Profil, mmproj mit Markierung) bleibt stehen — es darf nicht in den
    # UkisAI-Ordner gezogen werden, die Familienkarte nennt nur den letzten Bau
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        familie_ordner = grund / "ista-daslab-qwen4-35b-a3b"
        standard = familie_ordner / "gsq-rco-iq3_s"
        standard.mkdir(parents=True)
        for name in ("Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf",
                     "Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf"):
            (standard / name).write_bytes(b"x" * 2_000_000)
            (Path(str(standard / name) + ".done")).write_text(
                "sha256 0000\n", encoding="utf-8")
        (familie_ordner / "expert-profile-40x256.bin").write_bytes(b"x" * 2_000_000)
        (familie_ordner / "mmproj-BF16.gguf").write_bytes(b"x" * 2_000_000)
        (Path(str(familie_ordner / "mmproj-BF16.gguf") + ".done")).write_text(
            "sha256 0000\n", encoding="utf-8")
        plan = strata_io.layout_plan([str(grund)], MENUE)
        zuege = {str(z["von"]): str(z["nach"]) for z in plan["zuege"]}
        swift = str(standard / "Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf")
        wenn = zuege.get(swift, "")
        if "ukisai-qwen4-35b-a3b/ukisai-gsq-rco-iq3_s/" not in wenn:
            fund(f"die Swift-Scherbe zieht nicht in den UkisAI-Ordner: {wenn!r}")
        if any("gsq-rco-iq3_s-swift" in str(z["nach"]) for z in plan["zuege"]):
            fund(f"die Swift-Scherbe bekommt einen Ordner des Standardbaus: {list(zuege.values())}")
        marke = swift + ".done"
        if "ukisai-gsq-rco-iq3_s/Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf.done" \
                not in zuege.get(marke, ""):
            fund(f"die Markierung der Swift-Scherbe zieht nicht mit: {zuege.get(marke)!r}")
        for ort in (str(familie_ordner / "expert-profile-40x256.bin"),
                    str(familie_ordner / "mmproj-BF16.gguf"),
                    str(familie_ordner / "mmproj-BF16.gguf.done")):
            if ort in zuege or any(h["von"] == ort for h in plan["hilfsdateien"]):
                fund(f"das Beiwerk im Familienordner wird gezogen: {ort}")

    # 9. (01.01.2027) A build whose start file already reads it in the plain family
    # folder stays there.  The other build in the same mixed folder still moves, so this
    # checks the new exception without hiding the rest of the reorganize plan.
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        familie_ordner = grund / "qwen4-35b-a3b"
        familie_ordner.mkdir(parents=True)
        (grund / "unsloth-qwen4-35b-a3b" / "ud-q8_k_xl").mkdir(parents=True)
        namen = ("Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf",
                 "Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf")
        for name in namen:
            (familie_ordner / name).write_bytes(b"x" * 2_000_000)
        config = Path(haus) / "strata-qwen4-35b-a3b-ud-q8_k_xl.json"
        config.write_text(json.dumps({
            "model_name": "qwen4-35b-a3b-ud-q8_k_xl",
            "model": str(familie_ordner / namen[0])}), encoding="utf-8")
        original = strata_io._dateien_eines_modells
        strata_io._dateien_eines_modells = lambda name: [config] if name == \
            "qwen4-35b-a3b-ud-q8_k_xl" else []
        try:
            plan = strata_io.layout_plan([str(grund)], MENUE)
        finally:
            strata_io._dateien_eines_modells = original
        bewegte_namen = {Path(str(z["von"])).name for z in plan["zuege"]}
        if namen[0] in bewegte_namen:
            fund("der im Startfile gelesene Bau wird aus dem Familienordner gezogen")
        if namen[1] not in bewegte_namen:
            fund("der andere Bau im Mischordner wird nicht umgezogen")

    # 10. (01.01.2027) A byte-identical sidecar at the target is a duplicate, not a
    # path error.  The config makes the sidecar follow the moving build's target folder.
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        familie_ordner = grund / "qwen4-35b-a3b"
        ziel_ordner = grund / "unsloth-qwen4-35b-a3b" / "ud-q8_k_xl"
        familie_ordner.mkdir(parents=True)
        ziel_ordner.mkdir(parents=True)
        namen = ("Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf",
                 "Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf")
        for name in namen:
            (familie_ordner / name).write_bytes(b"x" * 2_000_000)
        quelle = familie_ordner / "expert-profile-40x256.bin"
        ziel = ziel_ordner / quelle.name
        quelle.write_bytes(b"same-profile")
        ziel.write_bytes(b"same-profile")
        install = Path(haus) / "install"
        launch = Path(haus) / "launch"
        install.mkdir()
        launch.mkdir()
        (install / "strata-qwen4-35b-a3b-ud-q8_k_xl.json").write_text(json.dumps({
            "model_name": "qwen4-35b-a3b-ud-q8_k_xl",
            "model": str(familie_ordner / namen[0]),
            "args": ["--expert-profile", str(quelle)]}), encoding="utf-8")
        alt_run, alt_inst = strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER
        original = strata_io._dateien_eines_modells
        strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = launch, install
        # Keep the home-rule input empty here: this test exercises sidecar handling,
        # while the preceding section tests the home rule itself.
        strata_io._dateien_eines_modells = lambda name: []
        try:
            plan = strata_io.layout_plan([str(grund)], MENUE)
        finally:
            strata_io.RUN_FOLDER, strata_io.INSTALL_FOLDER = alt_run, alt_inst
            strata_io._dateien_eines_modells = original
        if not any(d.get("pfad") == str(quelle) and d.get("behalten") == str(ziel)
                   for d in plan["dubletten"]):
            fund(f"die identische Beilage fehlt in den Dubletten: {plan['dubletten']}")
        if any(e.get("grund") == "a file or folder stands at the target"
               for e in plan["uebersprungen"]):
            fund(f"die identische Beilage wird als Pfadfehler gemeldet: {plan['uebersprungen']}")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
