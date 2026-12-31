#!/usr/bin/env python3
"""Prueft gemeinsame_dateien: was ein andrer Bau bytegleich hat, wird vor dem Setup in den
Zielordner gelegt statt heruntergeladen (29.12.2026, Benutzer: das zweite Shard ist bei
mehreren Bauten dasselbe — rüberkopieren statt neu laden; gilt auch fuer mmproj-Dateien).

Der Pruefer legt einen Fundordner mit einer Datei und ihrem .done-Marker an und laesst
gegen die echte Familien-JSON qwen4-35b-a3b antreten: die ngram-Haelfte der Familie muss
als Hardlink oder Kopie im Zielordner stehen — mit abweichender Pruefumme aber nicht.

Auftakt: python3 check_gemeinsame_dateien.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import strata_io
import tabelle

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    daten = tabelle.laden("qwen4-35b-a3b")
    satz = next((s for s in daten.get("gemeinsam") or []
                 if str(s.get("name") or "").endswith("ngram/Qwen4-35B-A3B-ngram-BF16.gguf")
                 or str(s.get("name") or "") == "ngram/Qwen4-35B-A3B-ngram-BF16.gguf"), None)
    if not satz or not str(satz.get("sha256") or ""):
        fund("Familien-JSON fuehrt die ngram-Haelfte nicht mit Pruefumme")
        print(f"Fehler: {FEHLER}")
        return FEHLER
    summe = str(satz["sha256"])
    name = str(satz["name"])

    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        quelle = grund / "andrer-bau"
        (quelle / "ngram").mkdir(parents=True)
        (quelle / "ngram" / "Qwen4-35B-A3B-ngram-BF16.gguf").write_bytes(b"x" * 1000)
        (quelle / "ngram" / "Qwen4-35B-A3B-ngram-BF16.gguf.done").write_text(
            f"sha256 {summe}", encoding="utf-8")
        ziel = grund / "ziel"
        ziel.mkdir()

        gelegt = strata_io.gemeinsame_dateien("qwen4-35b-a3b", "GSQ-RCO-IQ3_S",
                                              str(ziel), [str(quelle)])
        gefunden = [e for e in gelegt if e["name"].endswith("ngram-BF16.gguf")]
        if not gefunden:
            fund(f"die geteilte Haelfte wird nicht gelegt: {gelegt}")
        elif not (ziel / name).is_file():
            fund("die gelegte Datei steht nicht im Zielordner")
        elif tabelle.marker_pruefumme(ziel / name) != summe:
            fund("der Marker der gelegten Datei nennt die falsche Pruefumme")

        # schon im Ziel: nichts wird doppelt gelegt
        gelegt = strata_io.gemeinsame_dateien("qwen4-35b-a3b", "GSQ-RCO-IQ3_S",
                                              str(ziel), [str(quelle)])
        if any(e["name"].endswith("ngram-BF16.gguf") for e in gelegt):
            fund("die Datei wird erneut gelegt, obwohl sie im Ziel steht")

        # der Ordner, der genau dem Baunamen entspricht, entfaellt: Strata haelt die
        # Shard-Dateien flach in seinem Familienordner (31.12.2026)
        scherb = grund / "fund-bau"
        scherb.mkdir()
        zeile = next((s for s in daten.get("gemeinsam") or []
                      if str(s.get("name") or "").startswith("UD-Q6_K/")
                      and str(s.get("name") or "").endswith("00002-of-00002.gguf")
                      and str(s.get("art")) == "scherb"), None)
        if not zeile:
            fund("die Familien-JSON fuehrt die geteilte UD-Q6_K-Scherbe nicht")
        else:
            (scherb / "Qwen4-35B-A3B-UD-Q6_K-00002-of-00002.gguf").write_bytes(b"z" * 512)
            (scherb / "Qwen4-35B-A3B-UD-Q6_K-00002-of-00002.gguf.done").write_text(
                f"sha256 {zeile['sha256']}", encoding="utf-8")
            gelegt = strata_io.gemeinsame_dateien("qwen4-35b-a3b", "UD-Q6_K",
                                                  str(ziel), [str(scherb)])
            nach = [e for e in gelegt
                    if e["nach"].endswith("UD-Q6_K-00002-of-00002.gguf")]
            if not nach:
                fund(f"die geteilte Scherbe wird nicht gelegt: {gelegt}")
            elif Path(nach[0]["nach"]).parent != ziel:
                fund(f"die Scherbe liegt nicht flach im Zielordner: {nach[0]['nach']}")

        # abweichende Pruefumme im Marker: die Datei gilt nicht als gleich
        falsch = grund / "falsch"
        (falsch / "ngram").mkdir(parents=True)
        (falsch / "ngram" / "Qwen4-35B-A3B-ngram-BF16.gguf").write_bytes(b"y" * 1000)
        (falsch / "ngram" / "Qwen4-35B-A3B-ngram-BF16.gguf.done").write_text(
            f"sha256 {'0' * 64}", encoding="utf-8")
        ziel2 = grund / "ziel2"
        ziel2.mkdir()
        gelegt = strata_io.gemeinsame_dateien("qwen4-35b-a3b", "GSQ-RCO-IQ3_S",
                                              str(ziel2), [str(falsch)])
        if any(e["name"].endswith("ngram-BF16.gguf") for e in gelegt):
            fund("eine Datei mit andrer Pruefumme wird als gleich genommen")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
