#!/usr/bin/env python3
"""Prüft, was der Ordner-Scan der Modellseite findet: auch die NemoChonk-Pakete als eine
Datei (`.strata`) plus Tokenizer-Ordner.

Der Fehler vom 25.12.2026: der Scan kannte nur `.gguf` und `.safetensors`. Das Modell, aus dem
der Server gerade diente (`--model …/nemochonk/NemoChonk-Nano-95B-A7B-Ultra.strata`), stand auf
der Modellseite als „not installed“, obwohl der gewählte Modellordner ihn im Unterordner
`models/nemochonk/` enthielt.

Geprüft wird in Tempordnern: die `.strata`-Datei wird gefunden und ihrer Familie und Baugröße
zugeordnet, die `.strata.done`-Markierung und die Tokenizer-Dateien werden nicht als eigenes
Modell gezählt, und ein `.gguf`-Paar bleibt, wie es war. Kein Start, kein Schreiben außer im
Tempordner.

Aufruf: python3 check_model_funde.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import strata_io

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def menue() -> dict:
    """Die Form des Menüs, wie `models_menu` es liefert: Familie mit Titel und Baugrößen."""
    return {"nemochonk": {"title": "Mistral 5 Nano NemoChonk-Nano-95B-A7B",
                          "bauten": [{"size": "Ultra"}, {"size": "Compact"}]},
            "qwen": {"title": "Qwen 3.8 Flash Next", "bauten": [{"size": "IQ3_S"}]}}


def main() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        ordner = Path(temporary) / "modelle"
        pakete = ordner / "nemochonk"
        pakete.mkdir(parents=True)
        (pakete / "NemoChonk-Nano-95B-A7B-Ultra.strata").write_bytes(b"x" * 4_000_000)
        (pakete / "NemoChonk-Nano-95B-A7B-Ultra.strata.done").write_text("ok", encoding="utf-8")
        token = pakete / "tokenizer"
        token.mkdir()
        (token / "tokenizer.model").write_bytes(b"y" * 2_000_000)
        gguf = ordner / "IQ3_S"
        gguf.mkdir()
        (gguf / "Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf").write_bytes(b"z" * 3_000_000)
        (gguf / "Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf").write_bytes(b"z" * 3_000_000)
        # Ein Modell-Ordner, der seine Modell-Ordner selbst noch einmal verschachtelt
        # (models/models/<name>/), wird zwei Level tief gelesen.
        tief = ordner / "models" / "qwen4-35b-a3b"
        tief.mkdir(parents=True)
        (tief / "Qwen-Flash-IQ3_S-00001-of-00002.gguf").write_bytes(b"w" * 3_000_000)

        stand = strata_io.model_funde([str(ordner)], menue())
        funde = stand.get("funde") or []
        nach_stamm = {str(f.get("stamm")): f for f in funde}

        ultra = nach_stamm.get("NemoChonk-Nano-95B-A7B-Ultra")
        if ultra is None:
            fund(f"die .strata-Datei wird nicht gefunden: {[f.get('stamm') for f in funde]}")
        else:
            if ultra.get("familie") != "nemochonk" or ultra.get("modell") != "Ultra":
                fund(f"die .strata-Datei wird nicht ihrer Baugröße zugeordnet: "
                     f"{ultra.get('familie')!r}/{ultra.get('modell')!r}")
            if ultra.get("bytes") != 4_000_000:
                fund(f"die .strata-Datei zählt nicht nur sich selbst: {ultra.get('bytes')}")
            if ultra.get("dateien") != ["NemoChonk-Nano-95B-A7B-Ultra.strata"]:
                fund(f"Markierung oder Tokenizer werden mitgezählt: {ultra.get('dateien')}")

        # Die Markierung und der Tokenizer-Ordner dürfen kein eigenes Modell sein.
        for stamm in nach_stamm:
            if "done" in stamm or stamm.startswith("tokenizer"):
                fund(f"eine Markierung oder Tokenizer-Datei wird als Modell gezählt: {stamm}")

        # Ein verschachtelter Modell-Ordner (zwei Level unter dem gewählten Ordner) wird gelesen.
        nested = nach_stamm.get("Qwen-Flash-IQ3_S")
        if nested is None:
            fund(f"der verschachtelte Modell-Ordner wird nicht gefunden: "
                 f"{[f.get('stamm') for f in funde]}")
        elif nested.get("familie") != "qwen" or nested.get("modell") != "IQ3_S":
            fund(f"der verschachtelte Modell-Ordner wird falsch zugeordnet: "
                 f"{nested.get('familie')!r}/{nested.get('modell')!r}")

        # Ein GGUF-Paar bleibt eine Datei-Gruppe mit zwei Shards.
        shards = nach_stamm.get("Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S")
        if shards is None:
            fund("das GGUF-Paar wird nicht gefunden")
        else:
            if shards.get("familie") != "qwen" or shards.get("modell") != "IQ3_S":
                fund(f"das GGUF-Paar wird falsch zugeordnet: "
                     f"{shards.get('familie')!r}/{shards.get('modell')!r}")
            if len(shards.get("dateien") or []) != 2:
                fund(f"das GGUF-Paar zählt nicht zwei Shards: {shards.get('dateien')}")

        # Ein Feinabnahme-Ordner: die Datei heißt mit dem nackten Grundmodell-Namen, aber
        # Strata sagt per import-Plan, dass sie die Feinabnahme ist — die Zuordnung folgt.
        plan_ant = strata_io.models_import_plan
        try:
            strata_io.models_import_plan = lambda ordner, timeout=60: {}
            stand = strata_io.model_funde([str(ordner)], menue())
            for f in stand.get("funde") or []:
                if f.get("stamm") == "Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S" and f.get("modell") != "IQ3_S":
                    fund(f"ohne import-Auskunft verrutscht die Zuordnung: {f.get('modell')!r}")

            def feinabnahme(ordner, timeout=60):
                return {"candidate_selection": {"family": "qwen", "model": "UkisAI-IQ3_S"}}
            strata_io.models_import_plan = feinabnahme
            fein = {"qwen": {"title": "Qwen 3.8 Flash Next",
                             "bauten": [{"size": "IQ3_S"}, {"size": "UkisAI-IQ3_S"}]}}
            stand = strata_io.model_funde([str(ordner)], fein)
            korrigiert = next((f for f in stand.get("funde") or []
                               if f.get("stamm") == "Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S"), None)
            if korrigiert is None or korrigiert.get("modell") != "UkisAI-IQ3_S":
                fund(f"die import-Auskunft korrigiert die Zeile nicht: "
                     f"{(korrigiert or {}).get('modell')!r}")
        finally:
            strata_io.models_import_plan = plan_ant

    # Stationäre Regel (Benutzer, 28.12.2026: Setup stoppt bei fehlender Shard, ohne
    # Download an zu bieten): die Modellseite muss nach einem abgebrochenen Setup-Lauf
    # einen Download anbieten — mit Ordner-Information im Bericht und ohne Fundordner.
    models_js = (Path(__file__).resolve().parent / "ui" / "models.js").read_text(encoding="utf-8")
    models_html = (Path(__file__).resolve().parent / "ui" / "models.html").read_text(encoding="utf-8")
    tuner = (Path(__file__).resolve().parent / "tuner.py").read_text(encoding="utf-8")
    if "ui.install.missing" not in models_js or "download: true" not in models_js:
        fund("die Modellseite fragt nach fehlenden Teilen nicht per Popup")
    if "download-frage" not in models_html:
        fund("das Frage-Popup der Modellseite fehlt")
    if '"pausiert", "gguf_dir"' not in tuner:
        fund("der Install-Bericht nennt den Fundordner nicht")
    if "trotz_download" not in tuner:
        fund("der Helfer kann den Fundordner beim Download nicht umgehen")

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
