#!/usr/bin/env python3
"""Prueft tabelle.abgleich gegen einen Kunstordner: eine Pflichtscherbe fehlt, ein
Tempo-Beiwerk fehlt (wird angeboten), die Pruefumme eines mmproj weicht vom Marker
ab (wird gemeldet), und die echte Tabelle der qwen4-Familie fuegt sich ein. Baut
alles in einem eigenen Vorgabeordner — das echte Haus wird nicht angefasst.

Since 30.12.2026 the states are checked one by one: a shard the cut view replaces
(`not_needed`), a checksum Strata's own Control data expects, the ancestry of a
`*.prepared.json`, another row of the family (all three: `variant`, no download offer),
a checksum nothing knows (the only state that may offer a repair, and it names the size),
a size that differs without a marker (`size_note`), the `as_of` date every family table
now carries, and the refresh that writes only after it was confirmed.

Auftakt: python3 check_tabelle.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import tabelle

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


DATEN = {"familie": "testfamilie", "titel": "Test Familie", "hersteller": {"unsloth": {
    "UD-Q8_K_XL": {"hf": "unsloth/x", "dateien": [
        {"name": "UD-Q8_K_XL/a.gguf", "art": "scherb", "bytes": 10, "sha256": "a" * 64,
         "hf": "unsloth/x"},
        {"name": "UD-Q8_K_XL/b.gguf", "art": "scherb", "bytes": 10, "sha256": "b" * 64,
         "hf": "unsloth/x"},
        {"name": "mmproj.gguf", "art": "mmproj", "bytes": 5, "sha256": "c" * 64,
         "hf": "unsloth/x"},
        {"name": "mtp-x.gguf", "art": "mtp", "bytes": 5, "sha256": "d" * 64,
         "hf": "unsloth/x"},
    ]}}}}


def main() -> int:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "UD-Q8_K_XL").mkdir()
        (grund / "UD-Q8_K_XL" / "a.gguf").write_bytes(b"x")
        (grund / "UD-Q8_K_XL" / "a.gguf.done").write_text("sha256 " + "a" * 64 + "\n")
        (grund / "mmproj.gguf").write_bytes(b"x")
        (grund / "mmproj.gguf.done").write_text("sha256 " + "f" * 64 + "\n")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)])
        if [s["name"] for s in bericht["fehlt"]] != ["b.gguf"]:
            fund(f"Pflicht fehlt: {bericht['fehlt']}")
        if [s["name"] for s in bericht["angebote"]] != ["mtp-x.gguf"] \
                or not bericht["angebote"][0]["tempo"]:
            fund(f"Tempo-Angebot: {bericht['angebote']}")
        if [s["name"] for s in bericht["pruefsummen"]] != ["mmproj.gguf"]:
            fund(f"Pruefumme: {bericht['pruefsummen']}")
        summe = bericht["pruefsummen"][0]
        if summe["soll"] != "c" * 64 or summe["ist"] != "f" * 64:
            fund(f"Pruefumme gemischt: {summe}")
        leer = tabelle.abgleich(DATEN, "Ganz-Anders", [str(grund)])
        if leer:
            fund(f"Baue ohne Tabellenbild: {leer}")

    # die geschnittene Ansicht: steht `trunk40-<Bau>.gguf` im Ordner, sind die Scherben
    # ersetzt — die Tabelle fordert kein Gigabyte mehr nach (29.12.2026, UkisAI-Fund)
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)])
        if bericht["fehlt"]:
            fund(f"Ansicht ohne Scherben-Forderung: {bericht['fehlt']}")
        if [s["name"] for s in bericht["angebote"]] != ["mmproj.gguf", "mtp-x.gguf"]:
            fund(f"Ansicht ohne Beiwerk-Angebote: {bericht['angebote']}")
        # ohne Ansicht bleiben die Scherben Pflicht
    with tempfile.TemporaryDirectory() as haus2:
        grund2 = Path(haus2)
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund2)])
        if sorted(s["name"] for s in bericht["fehlt"]) != ["a.gguf", "b.gguf"]:
            fund(f"ohne Ansicht: {bericht['fehlt']}")

    # der Ordner-Vorcheck für setup aus eigener Hand: Größe und Marker zählen
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x" * 10)           # richtige Größe, Marker passt
        (grund / "a.gguf.done").write_text("sha256 " + "a" * 64 + "\n")
        (grund / "mmproj.gguf").write_bytes(b"x" * 999)     # falsche Größe
        (grund / "mtp-x.gguf").write_bytes(b"x" * 5)        # Größe passt, Marker weicht ab
        (grund / "mtp-x.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        bericht = tabelle.ordner_pruefen(DATEN, "UD-Q8_K_XL", str(grund))
        if [s["name"] for s in bericht["fehlt"]] != ["b.gguf"]:
            fund(f"Ordner fehlt: {bericht['fehlt']}")
        if bericht["fehlt"][0]["hf"] != "unsloth/x":
            fund(f"Ordner fehlt ohne HF-Ordner: {bericht['fehlt']}")
        if [(s["name"], s["grund"]) for s in bericht["abweichungen"]] != \
                [("mmproj.gguf", "groesse"), ("mtp-x.gguf", "pruefumme")]:
            fund(f"Ordner Abweichungen: {bericht['abweichungen']}")
        if bericht["da"] != 3 or bericht["ganz"] != 4:   # da zählt: a, mmproj, mtp-x
            fund(f"Ordner Zählung: da={bericht['da']} ganz={bericht['ganz']}")

    # der Familien-Index: die Tabelle nennt Familie, Bau und Hersteller zu einem Dateinamen
    index = tabelle.zeiger()
    if "qwen4-35b-a3b-gsq-rco-iq3_s-00001-of-00002.gguf" not in index:
        fund("der Index kennt die qwen4-Scherbe nicht")
    bild = tabelle.zuordnung(["qwen4-35b-a3b-gsq-rco-iq3_s-00001-of-00002.gguf"])
    if (bild.get("familie"), bild.get("modell"), bild.get("geber")) != \
            ("qwen4-35b-a3b", "GSQ-RCO-IQ3_S", "gsq-rco-ista-daslab"):
        fund(f"Zuordnung der Scherbe: {bild}")
    if tabelle.zuordnung(["qwen4-35b-a3b-gsq-rco-iq3_s-00001-of-00002.gguf",
                          "inkling-2-mini-sq-10.strata"]):
        fund("zwei Familien werden entschieden")
    seite = tabelle.zuordnung(["mmproj-muse-glimmer-1.5-30b-bf16.gguf"])
    if (seite.get("familie"), seite.get("modell"), seite.get("seiten")) != \
            ("glimmer", "", "seiten"):
        fund(f"Beiwerk-Zuordnung: {seite}")
    if tabelle.zuordnung(["irgendein-datei-name.gguf"]):
        fund("eine fremde Datei wird einer Familie zugeschrieben")

    # die echte Tabelle: qwen4 kennt UD-Q8_K_XL mit den zwei Scherben
    daten = tabelle.laden("qwen4-35b-a3b")
    if not daten:
        fund("die qwen4-Tabelle fehlt")
    else:
        soll = tabelle.bau_dateien(daten, "UD-Q8_K_XL")
        scherben = [s for s in soll if s["art"] == "scherb"]
        if len(scherben) != 2:
            fund(f"UD-Q8_K_XL Scherben in der Tabelle: {len(scherben)}")
        if not all(s["sha256"] for s in soll):
            fund("eine Tabellen-Datei ohne Pruefumme")
    # 30.12.2026 — the states. The real case first: the model runs from the cut view
    # `trunk40-UD-Q8_K_XL.gguf`, a shard sits on the disk with the checksum of an older
    # upstream revision (unsloth re-uploaded it on 28.12.2026, 1069 MB larger), and the
    # card called that file broken and offered 41.65 GB for a file the model never opens.
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "UD-Q8_K_XL").mkdir()
        (grund / "UD-Q8_K_XL" / "a.gguf").write_bytes(b"x")
        (grund / "UD-Q8_K_XL" / "a.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x")
        (grund / "trunk40-UD-Q8_K_XL.gguf.prepared.json").write_text(
            json.dumps({"tool": "qwen4_split_gguf", "source": {"sha256": "9" * 64,
                                                               "size": 1}}))
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)])
        if bericht["pruefsummen"]:
            fund(f"the view offers a repair: {bericht['pruefsummen']}")
        if sorted(s["name"] for s in bericht["not_needed"]) != ["a.gguf", "b.gguf"]:
            fund(f"not_needed: {bericht['not_needed']}")
        if not bericht["ansicht"]:
            fund("the view is not reported")
        if not any(s.get("grund") == "pruefumme" for s in bericht["not_needed"]):
            fund(f"the deviating shard is not marked: {bericht['not_needed']}")

    # a checksum Strata's own Control data expects: a known variant, never a download
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x")
        (grund / "a.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        (grund / "b.gguf").write_bytes(b"x")
        (grund / "b.gguf.done").write_text("sha256 " + "b" * 64 + "\n")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)],
                                   control={"a.gguf": [{"bytes": 1, "sha256": "9" * 64}]})
        if bericht["pruefsummen"]:
            fund(f"a known variant offers a repair: {bericht['pruefsummen']}")
        if [(s["name"], s["known"]) for s in bericht["variant"]] != [("a.gguf", "control")]:
            fund(f"variant (control): {bericht['variant']}")
        # 31.12.2026 — the entry names the newer revision's size and the folder the disk
        # file stands in: the check page offers it as an update, not as a repair
        satz = bericht["variant"][0]
        if not satz.get("update") or satz.get("ordner") != str(grund):
            fund(f"variant ohne Update-Ort: {satz}")
        if satz.get("soll_bytes") != 10 or satz.get("ist_bytes") != 1:
            fund(f"variant Größen: {satz}")

    # the ancestry of the cut view: `*.prepared.json` names this checksum as its source
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "mmproj.gguf").write_bytes(b"x")
        (grund / "mmproj.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x")
        (grund / "trunk40-UD-Q8_K_XL.gguf.prepared.json").write_text(
            json.dumps({"source": {"sha256": "9" * 64}}))
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)], control={})
        if [(s["name"], s["known"]) for s in bericht["variant"]] != [("mmproj.gguf", "prepared")]:
            fund(f"variant (prepared): {bericht['variant']}")

    # another row of this family carries the checksum: `table` (two makers, one file name)
    multi = json.loads(json.dumps(DATEN))
    multi["hersteller"]["atomic"] = {"UD-Q8_K_XL": {"hf": "atomic/x", "dateien": [
        {"name": "UD-Q8_K_XL/a.gguf", "art": "scherb", "bytes": 10, "sha256": "9" * 64}]}}
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "UD-Q8_K_XL").mkdir()
        (grund / "UD-Q8_K_XL" / "a.gguf").write_bytes(b"x")
        (grund / "UD-Q8_K_XL" / "a.gguf.done").write_text("sha256 " + "9" * 64 + "\n")
        (grund / "UD-Q8_K_XL" / "b.gguf").write_bytes(b"x")
        (grund / "UD-Q8_K_XL" / "b.gguf.done").write_text("sha256 " + "b" * 64 + "\n")
        bericht = tabelle.abgleich(multi, "UD-Q8_K_XL", [str(grund)], control={})
        if bericht["pruefsummen"]:
            fund(f"a checksum the family knows offers a repair: {bericht['pruefsummen']}")
        if [(s["name"], s["known"]) for s in bericht["variant"]] != [("a.gguf", "table")]:
            fund(f"variant (table): {bericht['variant']}")

    # nothing knows it: the only checksum state that may offer a repair
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x")
        (grund / "a.gguf.done").write_text("sha256 " + "e" * 64 + "\n")
        (grund / "b.gguf").write_bytes(b"x")
        (grund / "b.gguf.done").write_text("sha256 " + "b" * 64 + "\n")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)], control={})
        if [s["name"] for s in bericht["pruefsummen"]] != ["a.gguf"]:
            fund(f"unknown checksum: {bericht['pruefsummen']}")
        if not bericht["pruefsummen"][0].get("soll_bytes"):
            fund(f"the repair offer names no size: {bericht['pruefsummen']}")

    # a size that differs without a marker to decide: a line, never a download
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x" * 4)        # table says 10 bytes, no marker
        (grund / "b.gguf").write_bytes(b"x" * 10)
        (grund / "b.gguf.done").write_text("sha256 " + "b" * 64 + "\n")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)], control={})
        if [s["name"] for s in bericht["size_note"]] != ["a.gguf"]:
            fund(f"size_note: {bericht['size_note']}")
        if bericht["pruefsummen"]:
            fund(f"a size difference alone offers a repair: {bericht['pruefsummen']}")

    # the table says how fresh it is
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x" * 10)
        (grund / "a.gguf.done").write_text("sha256 " + "a" * 64 + "\n")
        (grund / "b.gguf").write_bytes(b"x" * 10)
        (grund / "b.gguf.done").write_text("sha256 " + "b" * 64 + "\n")
        (grund / "mmproj.gguf").write_bytes(b"x" * 5)
        (grund / "mmproj.gguf.done").write_text("sha256 " + "c" * 64 + "\n")
        (grund / "mtp-x.gguf").write_bytes(b"x" * 5)
        (grund / "mtp-x.gguf.done").write_text("sha256 " + "d" * 64 + "\n")
        bericht = tabelle.abgleich(dict(DATEN, as_of="2026-12-29"), "UD-Q8_K_XL",
                                   [str(grund)], control={})
        if bericht["as_of"] != "2026-12-29":
            fund(f"as_of: {bericht['as_of']!r}")
        if any(bericht[k] for k in ("fehlt", "pruefsummen", "size_note", "not_needed", "variant")):
            fund(f"equal files are reported: {bericht}")

    # the refresh: Hugging Face's list read by hand, nothing written without a confirm
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "testfamilie").mkdir()
        pfad = grund / "testfamilie" / "testfamilie.json"
        pfad.write_text(json.dumps(DATEN, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        echt_grund, echt_tree = tabelle.GRUND, tabelle.hf_tree
        tabelle.GRUND = grund
        tabelle.hf_tree = lambda repo, folder="", **kw: {
            "a.gguf": {"bytes": 12, "sha256": "d" * 64},
            "b.gguf": {"bytes": 10, "sha256": "b" * 64}}
        try:
            plan = tabelle.refresh("testfamilie")
            if sorted((c["name"], c["field"]) for c in plan["changed"]) != \
                    [("UD-Q8_K_XL/a.gguf", "bytes"), ("UD-Q8_K_XL/a.gguf", "sha256")]:
                fund(f"refresh plan: {plan['changed']}")
            if plan["same"] != 2 or len(plan["unknown"]) != 2:
                fund(f"refresh counts: {plan}")
            if json.loads(pfad.read_text(encoding="utf-8")) != DATEN:
                fund("the refresh wrote without being confirmed")
            done = tabelle.refresh("testfamilie", apply=True)
            daten_neu = json.loads(pfad.read_text(encoding="utf-8"))
            if not done.get("written"):
                fund(f"the confirmed refresh did not write: {done}")
            if daten_neu["hersteller"]["unsloth"]["UD-Q8_K_XL"]["dateien"][0]["bytes"] != 12:
                fund("the confirmed refresh left the old size")
            if not daten_neu.get("as_of"):
                fund("the confirmed refresh did not date the table")
        finally:
            tabelle.GRUND, tabelle.hf_tree = echt_grund, echt_tree

    # the Ordner-Vorcheck for setup knows the view as well: a folder that holds only the
    # cut view must not look like a missing main file (that is what decides `--gguf-dir`)
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "trunk40-UD-Q8_K_XL.gguf").write_bytes(b"x")
        stand = tabelle.ordner_pruefen(DATEN, "UD-Q8_K_XL", str(grund))
        if [s["name"] for s in stand["fehlt"] if s["art"] in ("haupt", "scherb")]:
            fund(f"the view still misses a main file: {stand['fehlt']}")
        if sorted(s["name"] for s in stand["not_needed"]) != ["a.gguf", "b.gguf"]:
            fund(f"ordner not_needed: {stand['not_needed']}")

    # the real table: every family says how fresh it is
    for familie in tabelle.familien():
        if not tabelle.laden(familie).get("as_of"):
            fund(f"{familie}: the table says no as_of")

    # a file the Config never reads: a deviation is a line, not a download (30.12.2026)
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        (grund / "a.gguf").write_bytes(b"x")
        (grund / "a.gguf.done").write_text("sha256 " + "e" * 64 + "\n")
        (grund / "b.gguf").write_bytes(b"x")
        (grund / "b.gguf.done").write_text("sha256 " + "b" * 64 + "\n")
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)], control={},
                                   read={"b.gguf"})
        if bericht["pruefsummen"]:
            fund(f"a file the Config does not read offers a repair: {bericht['pruefsummen']}")
        if [(s["name"], s["why"]) for s in bericht["not_needed"]] != [("a.gguf", "not_read")]:
            fund(f"not_read: {bericht['not_needed']}")
        # the same file, this time named by the Config: the repair offer comes back
        bericht = tabelle.abgleich(DATEN, "UD-Q8_K_XL", [str(grund)], control={},
                                   read={"a.gguf", "b.gguf"})
        if [s["name"] for s in bericht["pruefsummen"]] != ["a.gguf"]:
            fund(f"a read file lost its repair offer: {bericht['pruefsummen']}")

    print(f"Fehler: {FEHLER}")
    return FEHLER


if __name__ == "__main__":
    raise SystemExit(main())
