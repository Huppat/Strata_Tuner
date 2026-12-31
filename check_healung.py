#!/usr/bin/env python3
"""Prueft die Pfadheilung: was `heal_paths` aus toten, veralteten und falschen Verweisungen macht.

Beide Stuecke gehoeren zusammen: das eine prueft die Heilung ganzer Paketordner (engine, control,
Terminal, shapes) und die Bau-Endung, das andere die Grundregeln — lebendige Pfade bleiben stehen,
tote finden das installierte Paket, ein Pfad unterhalb der Komponenten bleibt, wo er ist.

Geprüft wird in Tempordnern und mit den eigenen Komponentenordnern; geschrieben wird nichts im
echten Haus.

Aufruf: python3 check_healung.py
"""
from __future__ import annotations

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)
import json
import tempfile
from pathlib import Path
import strata_io
def probe(name: str, wert: str, *, soll_lebendig: bool) -> None:
    """Eine Config mit einem einzigen Verweis; heilen; das Ergebnis prüfen."""
    with tempfile.TemporaryDirectory() as ordner:
        daten = {"_pfad": str(Path(ordner) / "probe.json"), "cwd": wert}
        geändert = strata_io.heal_paths(daten)
        nach = daten["cwd"]
        if not geändert and soll_lebendig:
            return                                   # unverändert, wie es sein muß
        if not geändert:
            fund(f"{name}: {wert} wurde nicht umgeschrieben")
            return
        if not Path(nach.split("components/")[0].rstrip("/") or "/").exists():
            fund(f"{name}: der neue Pfad paßt nicht ins Haus: {nach}")
        if nach == wert:
            fund(f"{name}: Meldung ohne Änderung: {geändert}")
        if soll_lebendig:
            fund(f"{name}: lebendiger Pfad geändert: {wert} → {nach}")
def heilungsregeln_am_haus() -> int:
    haus = strata_io.KOMPONENTEN
    control = haus / "control"
    engine = haus / "engine"

    # 1. Ein totes Paket muheilos gefunden werden: control zeigt auf eine Undotation.
    probe("control", str(control / "9.9.9-control"), soll_lebendig=False)
    if control.is_dir():
        aktiv = json.loads((control / "active.json").read_text(encoding="utf-8"))
        # Die fertige active-Datei darf nicht noch einmal umgeschrieben werden.
        probe("control-aktiv", str(control / str(aktiv.get("folder") or "?")), soll_lebendig=True)

    # 2. Eine Bau-Endung muss erhalten bleiben: Engine mit falscher Zahl, richtiger Ende.
    if engine.is_dir():
        vorhanden = [p.name for p in engine.iterdir() if p.is_dir()]
        ende = next((n.split("-", 1)[1] for n in vorhanden if "-" in n), "")
        if ende:
            daten = {"_pfad": "probe", "exe": str(engine / f"0.0.1-{ende}" / "strata")}
            geändert = strata_io.heal_paths(daten)
            if not geändert:
                fund(f"engine-Endung {ende}: nicht umgeschrieben")
            elif ende not in daten["exe"] or "0.0.1" in daten["exe"]:
                fund(f"engine-Endung: {daten['exe']} — Ende oder Zahl unversehrt")
            if not Path(daten["exe"]).parent.is_dir():
                fund(f"engine-Endung: der neue Ordner existiert nicht: {daten['exe']}")

    # 3. Ein Modellpfad unterhalb der Komponenten bleibt, wo er ist.
    daten = {"_pfad": "probe", "tokenizer": str(haus / "gibt-es-nicht" / "tokenizer")}
    if strata_io.heal_paths(daten):
        fund("Modellpfad unter components wurde umgeschrieben")

    # 4. Das Bildprogramm einer Modellform: ein Pfad auf einen nicht mehr vorhandenen Bau dieser
    # Form muss auf den nächsten Bau derselben Form gehen (25.12.2026: eine q4_lite-Config hielt
    # an shapes/q4_lite/engine/0.1.89-…/strata-vision fest, während 0.1.93 schon da war). Der
    # Prüfer tut so, als läge das Paket im eigenen Komponentenordner — ein temporärer Baum mit
    # demselben Muster, weil die Heilung nur Pfade unter „components/“ ansieht.
    eigene = strata_io.KOMPONENTEN
    with tempfile.TemporaryDirectory() as bauteile:
        try:
            haus = Path(bauteile) / "components"
            strata_io.KOMPONENTEN = haus
            form = haus / "shapes" / "q4_lite" / "engine"
            bau = form / "0.1.93-linux-x86_64-cuda-cuda13"
            bau.mkdir(parents=True)
            (bau / "strata-vision").write_text("#", encoding="utf-8")
            tot = form / "0.1.89-linux-x86_64-cuda-cuda13" / "strata-vision"
            daten = {"_pfad": "probe", "cwd": str(form / "0.1.89-linux-x86_64-cuda-cuda13"),
                     "vision": {"exe": str(tot), "mmproj": "/sonst/wo"}}
            geändert = strata_io.heal_paths(daten)
            nach = str(daten["vision"]["exe"])
            if not geändert:
                fund("Bildprogramm einer Modellform wurde nicht geheilt")
            elif not Path(nach).is_file():
                fund(f"das Bildprogramm zeigt auf keine Datei: {nach}")
            elif "0.1.89" in nach:
                fund(f"das Bildprogramm bleibt auf dem toten Bau: {nach}")
            if "0.1.89" in str(daten["cwd"]):
                fund(f"das Startverzeichnis bleibt auf dem toten Bau: {daten['cwd']}")
            if str(daten["vision"]["mmproj"]) != "/sonst/wo":
                fund("ein Modellpfad im Bildprogramm wurde verschoben")
        finally:
            strata_io.KOMPONENTEN = eigene

    # 5. Eine Flag, die mit zwei verschiedenen Werten an zwei Stellen steht, bleibt einmal stehen:
    # die Gruppe in args fällt, der Wert in user_args gewinnt — dieselbe Reihenfolge wie
    # strata_control/user_args.py (merge) vor dem Start.
    daten = {"_pfad": "probe", "args": ["--kv", "q4_0", "--kv-resident", "16384"],
             "user_args": ["--kv-resident", "32768"]}
    vorher = strata_io.arguments(daten)["--kv-resident"]
    gemeldet = strata_io.heal_dopplungen(daten)
    if not gemeldet:
        fund("eine Flag mit zwei Werten wurde nicht aufgeräumt")
    if daten["args"] != ["--kv", "q4_0"]:
        fund(f"die Flag steht noch in args: {daten['args']}")
    if strata_io.arguments(daten)["--kv-resident"] != vorher:
        fund(f"der Gewinnwert hat sich geändert: {vorher}")
    if not any("16384" in m and "32768" in m for m in gemeldet):
        fund(f"die Meldung nennt nicht beide Werte: {gemeldet}")

    # 6. Derselbe Wert an beiden Stellen ist nichts zu übernehmen: die Datei bleibt, wie sie ist.
    gleich = {"_pfad": "probe", "args": ["--kv", "q4_0", "--spec", "2"],
              "user_args": ["--spec", "2"]}
    if strata_io.heal_dopplungen(gleich) or gleich["args"] != ["--kv", "q4_0", "--spec", "2"]:
        fund(f"eine gleiche Flag an beiden Stellen wurde trotzdem umgeschrieben: {gleich}")

    print(f"Fehler: {FEHLER}")
    return FEHLER
def heile(wert: str) -> tuple[str, list[str]]:
    daten = {"_pfad": "probe", "feld": wert}
    geändert = strata_io.heal_paths(daten)
    return daten["feld"], geändert
def erwarte(name: str, wert: str, soll: str) -> None:
    nach, geändert = heile(wert)
    if nach != soll:
        fund(f"{name}: {wert} → {nach}, erwartet {soll}")
    if bool(geändert) != (nach != wert):
        fund(f"{name}: Meldung und Änderung passen nicht zusammen: {geändert}")
def heilungsregeln() -> int:
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus)
        komponenten = grund / "components"
        terminal = grund / "share" / "strata" / "terminal"
        strata_io.KOMPONENTEN = komponenten
        strata_io.TERMINAL_ROOT = terminal
        alt = komponenten / "engine" / "0.1.73-linux-x86_64-cuda-cuda13"
        neu = komponenten / "engine" / "0.1.93-linux-x86_64-cuda-cuda13"
        for ordner in (alt, neu):
            ordner.mkdir(parents=True)
            (ordner / "strata").write_text("x", encoding="utf-8")
            (ordner / "strata-vision").write_text("x", encoding="utf-8")
        (alt / "nur-alt.bin").write_text("x", encoding="utf-8")

        uralt = komponenten / "engine" / "0.0.1-linux-x86_64-cuda-cuda13"
        uralt.mkdir(parents=True)

        # 1. Veraltete Engine mit lebendigem Ordner: beide Dateien wandern nach vorn.
        erwarte("engine-alt", str(alt / "strata"), str(neu / "strata"))
        erwarte("vision-alt", str(alt / "strata-vision"), str(neu / "strata-vision"))

        # 2. Die Datei fehlt in der neuen Fassung: der lebendige alte Pfad bleibt.
        erwarte("engine-nur-alt", str(alt / "nur-alt.bin"), str(alt / "nur-alt.bin"))

        # 3. Die neueste Fassung bleibt unberührt.
        erwarte("engine-neu", str(neu / "strata"), str(neu / "strata"))

        # 4. Der tote Ordner geht weiter auf das neueste Paket (alte Regel, unverändert).
        erwarte("engine-tot", str(uralt / "strata"), str(neu / "strata"))

        # 5. control folgt der active.json, auch wenn der alte Ordner noch lebt.
        control = komponenten / "control"
        (control / "0.1.90-control").mkdir(parents=True)
        (control / "0.1.93-control").mkdir(parents=True)
        (control / "0.1.93-control" / "serve").mkdir()
        (control / "0.1.93-control" / "serve" / "server.py").write_text("x", encoding="utf-8")
        (control / "active.json").write_text(json.dumps({"folder": "0.1.93-control"}),
                                             encoding="utf-8")
        erwarte("control-alt", str(control / "0.1.90-control" / "serve" / "server.py"),
                str(control / "0.1.93-control" / "serve" / "server.py"))

        # 6. Das Terminal folgt dem current-Verweis — mit Dateiprüfung wie bei den Paketen.
        (terminal / "0.1.75.2" / "data").mkdir(parents=True)
        (terminal / "0.1.75.2" / "data" / "expert-profile.bin").write_text("x", encoding="utf-8")
        (terminal / "0.1.99.0").mkdir()
        (terminal / "current").symlink_to(terminal / "0.1.99.0")
        erwarte("terminal-alt-ohne-datei", str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"),
                str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"))
        (terminal / "0.1.99.0" / "data").mkdir()
        (terminal / "0.1.99.0" / "data" / "expert-profile.bin").write_text("x", encoding="utf-8")
        erwarte("terminal-alt", str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"),
                str(terminal / "0.1.99.0" / "data" / "expert-profile.bin"))
        (terminal / "current").unlink()
        (terminal / "current").symlink_to(terminal / "0.1.75.2")
        erwarte("terminal-aktuell", str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"),
                str(terminal / "0.1.75.2" / "data" / "expert-profile.bin"))

        # 7. Ein Modellpfad, der nirgends ein Paket ist, bleibt wo er steht.
        erwarte("modellpfad", str(grund / "models" / "x.gguf"), str(grund / "models" / "x.gguf"))

        # 8. Das Startskript (run-*.sh) heilt mit: eine Shellzeile mit control/0.1.62 muß auf
        # den jetzigen Steuerungsordner stehen (27.12.2026: „hat er wieder die Versionen in
        # den Configs nicht angepasst").
        skript = grund / "run-qwen36.sh"
        skript.write_text(
            "#!/bin/sh\ncd \"/home/hubi/.local/share/strata/components/control/0.1.90\"\n"
            "exec \"/home/hubi/.local/share/strata/components/control/0.1.90/python/bin/python3\" "
            "\"/home/hubi/.local/share/strata/components/control/0.1.90/serve/server.py\" --open\n",
            encoding="utf-8")
        skript.chmod(0o755)
        meld = strata_io.heal_skript(skript)
        nach = skript.read_text(encoding="utf-8")
        if "control/0.1.90" in nach or not meld:
            fund(f"startskript: die alte Fassung bleibt oder es fehlt die Meldung: {meld}")
        if "control/0.1.93-control/serve/server.py" not in nach:
            fund(f"startskript: server.py wandert nicht mit: {nach}")
        if oct(skript.stat().st_mode)[-3:] != "755":
            fund("startskript: die Rechte fehlen nach der Heilung")
        # Ein Skript ohne alte Fassung bleibt unangetastet.
        zeit = skript.stat().st_mtime_ns
        if strata_io.heal_skript(skript) or skript.stat().st_mtime_ns != zeit:
            fund("startskript: eine unveränderte Datei wurde neu geschrieben")

        # 9. heal_grenzen: --kv-resident zwischen 1 und 20479 steht unter der Engine-Grenze
        # und muß auf das bewährte 32768 rücken (29.12.2026, Benutzer: KV-Cache hochsetzen) —
        # in args, user_args und beiden Schnappschüssen.
        daten = {"args": ["--kv-resident", "4096", "--max-context", "131072"],
                 "user_args": ["--kv-resident", "16384"],
                 "args_written": ["--kv-resident", "4096"]}
        meld = strata_io.heal_grenzen(daten)
        if " ".join(daten["args"]) != "--kv-resident 32768 --max-context 131072":
            fund(f"heal_grenzen: args: {daten['args']}")
        if daten["user_args"] != ["--kv-resident", "32768"] or \
                daten["args_written"] != ["--kv-resident", "32768"]:
            fund(f"heal_grenzen: user_args/Schnappschuß: {daten['user_args']} {daten['args_written']}")
        if not meld:
            fund("heal_grenzen: Meldung fehlt")
        # 0 ist erlaubt, ein Wert ab 20480 auch: die Datei bleibt, wie sie ist.
        for erlaubt in (["--kv-resident", "0"], ["--kv-resident", "32768"]):
            daten = {"args": list(erlaubt)}
            if strata_io.heal_grenzen(daten) or daten["args"] != erlaubt:
                fund(f"heal_grenzen: {erlaubt} wurde angerührt")

        # 10. heal_chunk_kontext: die Zahlengrenzen des q36-Zweigs (src/qwen35/q36_engine.cu:3794
        # und :3795). Ein Chunk über 4096 und ein --mtp über 7 brechen den Start mit Exit-Code 2 —
        # die Heilung rückt in args, user_args und beiden Schnappschüssen auf den erlaubten Wert.
        # Eine Regel für ein Vielfaches des Chunks gibt es nicht: die Quelle nennt sie nicht, und
        # ein Kontext, der nicht aufs Chunk-Maß paßt, läuft beim Start durch (2.1.2027).
        q36 = {"arch": "qwen35moe",
               "args": ["--max-context", "45012", "--chunk", "8192", "--mtp", "12"],
               "user_args": ["--chunk", "8192", "--mtp", "12"],
               "args_written": ["--chunk", "8192", "--mtp", "12"]}
        meld = strata_io.heal_chunk_kontext(q36)
        if " ".join(q36["args"]) != "--max-context 45012 --chunk 4096 --mtp 7":
            fund(f"heal_chunk_kontext: args: {q36['args']}")
        if q36["user_args"] != ["--chunk", "4096", "--mtp", "7"] or \
                q36["args_written"] != ["--chunk", "4096", "--mtp", "7"]:
            fund(f"heal_chunk_kontext: user_args/Schnappschuß: {q36['user_args']} "
                 f"{q36['args_written']}")
        if not meld:
            fund("heal_chunk_kontext: Meldung fehlt")
        # Ein Kontext, der nicht zum Chunk paßt, bleibt stehen: 45012 zur 4096 sind erlaubt.
        for unveraendert in (["--max-context", "45012", "--chunk", "4096"],   # kein Vielfaches
                             ["--max-context", "45012", "--chunk", "0"],      # Chunk 0 = auto
                             ["--max-context", "4096", "--chunk", "2048"],    # Chunk über dem Kontext
                             ["--max-context", "45012"],                      # kein Chunk
                             ["--mtp", "7"]):                                 # 7 sind erlaubt
            daten = {"arch": "qwen35moe", "args": list(unveraendert)}
            if strata_io.heal_chunk_kontext(daten) or daten["args"] != unveraendert:
                fund(f"heal_chunk_kontext: {unveraendert} wurde angerührt")
        # Eine andere Engine bleibt unangetastet: die Grenze gilt nur im q36-Zweig (qwen35moe).
        daten = {"args": ["--max-context", "45012", "--chunk", "8192"]}
        if strata_io.heal_chunk_kontext(daten) or daten["args"] != ["--max-context", "45012", "--chunk", "8192"]:
            fund(f"heal_chunk_kontext: fremde Engine wurde angerührt: {daten['args']}")

        # 11. heal_foreign_flags: the q4exp compile names a narrower flag set (control 0.1.99
        # qwen4_family.py: ENGINE_FILE_FLAGS hands it --native, --ple-gguf, --mtp, --vision,
        # --loop-*). A Q4 start that still carries a general Qwen switch gets that group
        # dropped in every Arg-List; a flag outside the general Qwen catalogue stays (the
        # --help might simply not list it), a foreign start stays untouched, and without a
        # known flag set nothing is changed.
        kenn_bef = strata_io.akzeptierte_flags
        strata_io.akzeptierte_flags = lambda data: frozenset(
            {"--native", "--ple-gguf", "--mtp", "--vision", "--loop-adapter",
             "--loop-passes", "--loop-coda", "--max-context", "--serve", "--port"})
        q4 = {"arch": "qwen4exp_q4_lite", "exe": "component:strata-q4-lite",
              "args": ["--native", "/tmp/m.gguf", "--max-context", "32768",
                       "--pcie-mode", "balanced", "--expert-profile-save-every", "10"],
              "user_args": ["--pcie-mode", "balanced"]}
        meld = strata_io.heal_foreign_flags(q4)
        if " ".join(q4["args"]) != "--native /tmp/m.gguf --max-context 32768":
            fund(f"heal_foreign_flags: args: {q4['args']}")
        if q4["user_args"] != []:
            fund(f"heal_foreign_flags: user_args: {q4['user_args']}")
        if not meld:
            fund("heal_foreign_flags: Meldung fehlt")
        q4b = {"arch": "qwen4exp_q4_lite", "exe": "component:strata-q4-lite",
               "args": ["--native", "/tmp/m.gguf", "--custom-flag", "x"]}
        if strata_io.heal_foreign_flags(q4b) or \
                q4b["args"] != ["--native", "/tmp/m.gguf", "--custom-flag", "x"]:
            fund("heal_foreign_flags: unknown flag was touched")
        qwen = {"exe": "component:strata-engine", "args": ["--pcie-mode", "balanced"]}
        if strata_io.heal_foreign_flags(qwen) or \
                qwen["args"] != ["--pcie-mode", "balanced"]:
            fund("heal_foreign_flags: fremde Engine was touched")
        strata_io.akzeptierte_flags = kenn_bef

    print(f"Fehler: {FEHLER}")
    return FEHLER


def main() -> int:
    # Die Stuecke setzen globale Pfade auf Tempordner; das echte Haus bleibt danach erhalten.
    komponenten_vorher = strata_io.KOMPONENTEN
    terminal_vorher = strata_io.TERMINAL_ROOT
    for lauf in (heilungsregeln_am_haus, heilungsregeln):
        lauf()
    strata_io.KOMPONENTEN = komponenten_vorher
    strata_io.TERMINAL_ROOT = terminal_vorher
    print("Fehler: " + str(FEHLER))
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
