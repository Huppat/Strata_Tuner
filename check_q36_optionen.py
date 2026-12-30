#!/usr/bin/env python3
"""Prueft die Optionsseite des q36-Zweigs: nur was sein Parse-Block annimmt, keine Doppelzeilen.

Der q36-Zweig (src/qwen35/q36_engine.cu) faengt in der allgemeinen Engine fuer die GGUF-
Architektur `qwen35moe` an. Er hat einen eigenen, schmalen Parse-Block und verwirft fremde
Schalter beim Start selbst („ignoring … not an option of this engine"). Die 0.1.70-Seite zeigte
ihm trotzdem 117 Optionen, darunter MoE-Schalter der allgemeinen Engine, und dieselben Namen
zweimal (ein `--mtp` mit Pfad, eines mit Zahl).

Geprueft wird: die Inventur-Reihe je Engine, die Schalter- und Variaten-Menge je Laufbahn, die
Seite selbst (ohne MoE- Zeilen, mit den q36-eigenen, ohne Doppeleintrag), dazu die Grenzen und
die K / V-Rechnung des Kontexts.

Es wird nichts gestartet und nichts echt gelesen: Configs und das GGUF liegen als Dateien im
Tempordner.

Aufruf: python3 check_q36_optionen.py
"""
from __future__ import annotations

import json
import os
import struct
import sys
import tempfile
from pathlib import Path

os.environ["STRATA_TUNER_PRUEFUNG"] = "1"          # die Pruefung darf nichts starten

import catalog
import strata_io
import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def gguf_schreiben(pfad: Path, arch: str = "qwen35moe") -> None:
    """Ein GGUF mit den Schluesseln des q36-Zweigs, als waeren es die einer Ornith-Datei."""
    def text(wort: str) -> bytes:
        return struct.pack("<Q", len(wort.encode())) + wort.encode()

    paare = [(text(f"{arch}.block_count"), struct.pack("<I", 4) + struct.pack("<i", 41)),
             (text(f"{arch}.attention.head_count_kv"), struct.pack("<I", 4) + struct.pack("<i", 2)),
             (text(f"{arch}.attention.key_length"), struct.pack("<I", 4) + struct.pack("<i", 256)),
             (text(f"{arch}.full_attention_interval"), struct.pack("<I", 4) + struct.pack("<i", 4)),
             (text(f"{arch}.nextn_predict_layers"), struct.pack("<I", 4) + struct.pack("<i", 1)),
             (text(f"{arch}.context_length"), struct.pack("<I", 4) + struct.pack("<i", 262144))]
    with open(pfad, "wb") as datei:
        datei.write(b"GGUF" + struct.pack("<I", 3))
        datei.write(struct.pack("<Q", 3))                    # drei Tensors, sechs Paare
        datei.write(struct.pack("<Q", len(paare)))
        for schluessel, wert in paare:
            datei.write(schluessel + wert)


def q36_config(model: str) -> dict:
    return {"arch": "qwen35moe", "exe": "component:strata-engine",
            "model_name": "ornith-1.5-35b-a3b-q6_k", "port": 8123,
            "args": ["--native", model, "--prefill", "auto", "--mtp", "2", "--kv", "q4_0",
                     "--max-context", "40960", "--resident-experts", "--pcie-mode", "lru"],
            "user_args": ["--max-context", "40960"]}


def hauptlauf(ordner: Path) -> None:
    # 1. Die Inventur-Reihe folgt der Engine, nicht allen Reihen zusammen.
    if strata_io.inventur_reihe("~/.local/share/strata/components/engine/0.1.97-linux-x86_64-"
                                "cuda-cuda13/strata".replace("~", str(Path.home()))) != "qwen":
        fund("inventur_reihe: die allgemeine Engine bekommt nicht ihre eigene Reihe")
    form = "/home/x/.local/share/strata/components/shapes/inkling2/engine/0.1.83/strata-inkling"
    if strata_io.inventur_reihe(form) not in ("inkling2", ""):
        fund(f"inventur_reihe: die Form-Engine bekommt keine eigene Reihe ({form})")
    allgemeine = strata_io.inventur_flags("qwen")
    q36 = strata_io.inventur_flags("q36")
    if "--resident-experts" not in allgemeine:
        fund("die qwen-Reihe nennt --resident-experts nicht")
    if "--resident-experts" in q36 or "--chunk" not in q36:
        fund(f"die q36-Reihe ist nicht die schmale Liste ({len(q36)} Schalter)")

    # 2. Der q36-Lauf nimmt die q36-Schalter, kein MoE; eine andere Laufbahn umgekehrt.
    model = str(ordner / "Ornith-1.5-35B-Q6_K.gguf")
    gguf_schreiben(ordner / "Ornith-1.5-35B-Q6_K.gguf")
    lauf = q36_config(model)
    annimmt = strata_io.akzeptierte_flags(lauf)
    if "--chunk" not in annimmt or "--hybrid-rows" not in annimmt:
        fund("akzeptierte_flags: die q36-eigenen Schalter fehlen")
    for fremd in ("--resident-experts", "--pcie-mode", "--kv", "--pool-tasks"):
        if fremd in annimmt:
            fund(f"akzeptierte_flags: der q36-Lauf nimmt {fremd}")
    if strata_io.akzeptierte_umgebung(lauf) and "STRATA_KVA" in strata_io.akzeptierte_umgebung(lauf):
        fund("akzeptierte_umgebung: der q36-Lauf kennt eine Varilate der allgemeinen Engine")
    if "STRATA_Q36_CHUNK" not in strata_io.akzeptierte_umgebung(lauf):
        fund("akzeptierte_umgebung: STRATA_Q36_CHUNK fehlt in der q36-Liste")

    # 3. Familie: die Architektur entscheidet, nicht der Modellname.
    if strata_io.model_family(lauf) != "qwen36":
        fund(f"model_family: qwen35moe heißt {strata_io.model_family(lauf)!r}, nicht qwen36")
    if not catalog.family_fits(catalog.QWEN3, "qwen", "qwen36"):
        fund("family_fits: eine qwen-Reihe gilt nicht fuer den q36-Zweig")
    if catalog.family_fits(catalog.QWEN36, "qwen", "qwen3"):
        fund("family_fits: eine q36-Reihe gilt auch fuer Qwen3.8 flash-next")

    # 4. Die Seite: keine MoE-Zeile, keine Doppelzeile, die q36-eigenen Zeilen mit ihren Grenzen.
    datei = ordner / "ornith-q36.json"
    datei.write_text(json.dumps(lauf), encoding="utf-8")
    seite = tuner.options_for(str(datei))
    anwendbar = [zeile for zeile in seite["optionen"] if zeile["urteil"].get("anwendbar")]
    namen = [zeile["opt"]["name"] for zeile in anwendbar]
    for fremd in ("--resident-experts", "--pcie-mode", "--kv", "--pool-tasks", "--mmap-experts",
                  "--prompt-cache", "--conversation-cache-mib", "--vram-reserve-mib", "--seed",
                  "STRATA_KVA", "STRATA_IO_PREFETCH"):
        if fremd in namen:
            fund(f"die q36-Seite zeigt {fremd}, das der Zweig nicht annimmt")
    for doppel in sorted({name for name in namen if namen.count(name) > 1}):
        fund(f"die q36-Seite zeigt {doppel} zweimal")
    zeilen = {zeile["opt"]["name"]: zeile["opt"] for zeile in anwendbar}
    if "--chunk" not in zeilen or "--hybrid-rows" not in zeilen or "--expert-slots" not in zeilen:
        fund(f"die q36-Seite zeigt die eigenen Schalter nicht: {sorted(zeilen)[:8]}")
    if zeilen.get("--mtp", {}).get("max") != 7:
        fund(f"die q36-Seite zeigt --mtp mit der Wertegrenze {zeilen.get('--mtp', {}).get('max')}")
    if (zeilen.get("--max-context", {}).get("min"), zeilen.get("--max-context", {}).get("max")) \
            != (256, 262144):
        fund(f"die q36-Kontextzeile hat die Grenzen {zeilen.get('--max-context', {}).get('min')}"
             f"/{zeilen.get('--max-context', {}).get('max')}")

    # 5. Grenzen des Zweigs: Chunk ueber 4096, ein mtp ueber 7, ein Kontext unter 256.
    grenzen = q36_config(model)
    grenzen["args"] += ["--chunk", "8192", "--mtp", "12"]
    grenzen["user_args"] = ["--chunk", "8192", "--mtp", "12"]
    grunddatei = ordner / "ornith-grenzen.json"
    grunddatei.write_text(json.dumps(grenzen), encoding="utf-8")
    meldungen = [p["text"] for p in strata_io.start_check(str(grunddatei))["prüfung"]
                 if p["punkt"] == "regeln"]
    if not any("chunk" in text for text in meldungen):
        fund(f"die Startpruefung nennt die Chunk-Grenze nicht: {meldungen}")
    if not any("--mtp" in text for text in meldungen):
        fund(f"die Startpruefung nennt die mtp-Grenze nicht: {meldungen}")

    # 6. der Kontext: die K / V-Rechnung aus den GGUF-Schluesseln des Modells.
    maß = strata_io.q36_kontext_speicher(lauf)
    if not maß:
        fund("die K / V-Rechnung bekommt kein Modell")
    else:
        if maß["je_zelle"] != 50176 or maß["schichten"] != 11 or maß["trainiert"] != 262144:
            fund(f"die K / V-Rechnung stimmt nicht: {maß}")
    probe = q36_config(model)
    probe["args"] = [x if x != "40960" else "300000" for x in probe["args"]]
    probdatei = ordner / "ornith-300k.json"
    probdatei.write_text(json.dumps(probe), encoding="utf-8")
    texts = [p["text"] for p in strata_io.start_check(str(probdatei))["prüfung"]
             if p["punkt"] == "speicher"]
    if not any("FP32" in text for text in texts):
        fund(f"die Seite nennt den K / V-Bedarf nicht: {texts}")
    if not any("trained" in text for text in texts):
        fund(f"die Seite nennt das trainierte Fenster nicht: {texts}")

    # 7. ein fremder Lauf bleibt bei seinen Reihen: flash-next nimmt die MoE-Schalter weiter.
    dicht = {"arch": "qwen3nextn", "exe": "component:strata-engine",
             "model_name": "qwen3.8-flash-next-iq3_s", "port": 8124,
             "args": ["--pack", "/x/iq3_s", "--max-context", "204800", "--kv", "int8"]}
    if strata_io.model_family(dicht) == "qwen36":
        fund("model_family: flash-next laeuft als q36")
    if not catalog.family_fits(catalog.QWEN36, "qwen", strata_io.model_family(dicht)):
        pass
    else:
        fund("family_fits: eine q36-Reihe gilt fuer flash-next")


def main() -> int:
    with tempfile.TemporaryDirectory() as leere:
        hauptlauf(Path(leere))
    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
