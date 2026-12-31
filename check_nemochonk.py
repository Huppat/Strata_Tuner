#!/usr/bin/env python3
"""Prueft das NemoChonk-Modell: Pack-Regression und die Regeln der Familie.

Zwei Stuecke: die Pack-Regression (`.strata`-Pack, Argumente, Config schreiben, Sweep, Anwenden,
Shard-Suche) und die Familie selbst (Familie und Engine-Pfad der Config, welche Schalter diese
Familie angehen, was davon uebernehmbar ist — das prueft sonst kein Stueck).

Kein Modellstart, kein Messlauf, nichts geschrieben ausser in Tempordnern.

Aufruf: python3 check_nemochonk.py
"""
from __future__ import annotations

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)
import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
import auto_tune
import catalog
import strata_io
import sweep
import tuner
import usage
import glob
CONTROL_ROOT = Path.home() / ".local/share/strata/components/control"
def control_fassung() -> Path:
    """Die Control-Fassung, die Strata gerade nutzt (active.json), sonst die neueste auf der Platte.

    Eine fest eingetragene Fassung wäre mit jedem Strata-Update weg — dann laeuft der Test einfach
    nicht mehr, statt etwas zu pruefen (24.12.2026: der Test suchte 0.1.90, installiert war 0.1.94)."""
    zeiger = CONTROL_ROOT / "active.json"
    if zeiger.is_file():
        try:
            ordner = str(json.loads(zeiger.read_text(encoding="utf-8")).get("folder") or "")
        except (OSError, ValueError):
            ordner = ""
    else:
        ordner = ""
    if (CONTROL_ROOT / ordner / "serve" / "nemochonk_kind.py").is_file():
        return CONTROL_ROOT / ordner
    candidates = sorted((p.name for p in CONTROL_ROOT.iterdir()
                         if (p / "serve" / "nemochonk_kind.py").is_file()),
                        key=lambda name: tuple(int(x) for x in re.findall(r"\d+", name)),
                        reverse=True)
    return CONTROL_ROOT / candidates[0] if candidates else CONTROL_ROOT
CONTROL = control_fassung()
REAL_CONFIG = Path.home() / ".local/state/strata/launch/mistral-5-nano-ultra-200k-2.json"
def _config(folder: Path) -> Path:
    """Eine Abschrift der echten Config, oder eine kleine Pack-Config als Fallback."""
    if REAL_CONFIG.is_file():
        target = folder / "pack.json"
        shutil.copy2(REAL_CONFIG, target)
        return target
    model = folder / "NemoChonk-Nano-95B-A7B-Ultra.strata"
    shard = folder / "NemoChonk-Nano-95B-A7B-DMTP5.strata"
    shard.touch()
    data = {
        "exe": "component:strata-nemochonk", "arch": "nemochonk", "family": "nemochonk",
        "model_name": "nemochonk-ultra", "model": str(model),
        "args": ["--model", str(model), "--ctx", "32768", "--kv", "q8_0", "--elastic"],
        "user_args": ["--cpu-threads", "4"],
        "args_written": ["--model", str(model), "--ctx", "32768", "--kv", "q8_0", "--elastic"],
        "drafting": "off", "port": 8080,
    }
    target = folder / "pack.json"
    target.write_text(__import__("json").dumps(data), encoding="utf-8")
    return target
def _engine_args(data: dict):
    """Die echte Control-Implementierung lesen, aber keinen Prozess starten."""
    if not (CONTROL / "serve" / "nemochonk_kind.py").is_file():
        raise RuntimeError(f"Control-Fassung fehlt: {CONTROL}")
    sys.path.insert(0, str(CONTROL))
    from serve import nemochonk_kind
    return nemochonk_kind.engine_args(data, announce=False)
def _option(name: str):
    return next(o for o in catalog.ALL_ITEMS_OPTS if o.name == name and "nemochonk" in o.families)
def pack_test() -> list[str]:
    findings: list[str] = []
    with tempfile.TemporaryDirectory() as temporary:
        path = _config(Path(temporary))
        original = strata_io.read_config(path)
        if not strata_io.is_nemochonk_pack(original):
            return ["Test-Config wird nicht als NemoChonk-Pack erkannt"]
        environment = usage.Environment(family="nemochonk", model_family="nemochonk",
                                        konfig=original, args=strata_io.arguments(original))
        for name in ("--elastic", "--mtp-depth", "--cpu-threads"):
            if usage.check(_option(name), environment).applicable:
                findings.append(f"{name} ist für ncx-Pack fälschlich erlaubt")
        for name in ("--ctx", "--kv", "--prefix-cache", "--vram-gib", "--ram-gib", "--vision", "--vision-mode"):
            if not usage.check(_option(name), environment).applicable:
                findings.append(f"{name} ist für ncx-Pack fälschlich abgelehnt")

        offered = auto_tune.catalog_options(original)
        names = {item.options_id for item in offered}
        for name in ("elastic", "mtp_depth", "cpu_threads"):
            if name in names:
                findings.append(f"Auto-Tuning bietet wirkungsloses {name} an")
        for name in ("vision", "vram_gib", "ram_gib"):
            if name in names:
                findings.append(f"Auto-Tuning bietet den No-op-Kandidaten {name} an")
        context = auto_tune.context_option(original)
        if context is None or not any(change.name == "--ctx" and change.value == 32768
                                      for variant in context.candidates() for change in variant):
            findings.append("Auto-Tuning bietet --ctx 32768 nicht an")
        without_old_key = copy.deepcopy(original)
        without_old_key.pop("drafting", None)
        without_old_key.pop("mtp", None)
        if "spekulation" not in {item.options_id for item in auto_tune.extra_option(without_old_key)}:
            findings.append("Pack ohne alten drafting-Schlüssel bietet keine Spekulation an")
        live = next((item for item in offered if item.options_id == "reasoning_effort"), None)
        if live is None:
            findings.append("Auto-Tuning verliert die Live-Option reasoning_effort")
        else:
            if any(change.action != "settings" for variant in live.candidates() for change in variant):
                findings.append("Live-Kandidat hat keine settings-Aktion")
            extra = sweep.request_extra(live.candidates()[0], original)
            if "reasoning_effort" not in extra:
                findings.append("Live-Kandidat erreicht nicht die Messanfrage")

        # Apply schreibt nur in die Kopie; new_start=False verhindert jeden Neustart.
        answer = tuner.apply(str(path), [
            {"name": "--kv", "klasse": "engine", "wert": "q4_0"},
            {"name": "drafting", "klasse": "engine", "wert": "mtp"},
            {"name": "--vision", "klasse": "engine", "wert": str(Path(temporary) / "vision.strata")},
        ], new_start=False)
        written = strata_io.read_config(path)
        if written.get("nemochonk_dmtp5") != strata_io.nemo_dmtp5_path(original):
            findings.append("drafting=mtp schreibt nicht den DMTP5-Shard-Schlüssel")
        if "--dmtp5" in written.get("user_args", []):
            findings.append("Ein alter --dmtp5-Flag überstimmt den Shard-Schlüssel")
        if written.get("user_args", []) and written["user_args"][-1] == "--vision":
            findings.append("--vision wurde als Boolean ohne Pfad geschrieben")
        kv_result = next((entry for entry in answer["protokoll"]
                          if entry["name"] == "--kv"), {})
        if "refused" in str(kv_result.get("erg", "")):
            findings.append("Apply lehnt --kv für ein Pack ab, obwohl Control es parsed")

        manual = copy.deepcopy(original)
        manual["user_args"] = [*(manual.get("user_args") or []), "--max-ckpts", "12",
                               "--conversation-cache-mib", "4096",
                               "--conversation-cache-slots", "12",
                               "--conversation-cache-min-tokens", "1024"]
        manual_args = _engine_args(manual)
        for flag, value in (("--max-ckpts", "12"), ("--conversation-cache-mib", "4096"),
                            ("--conversation-cache-slots", "12"),
                            ("--conversation-cache-min-tokens", "1024")):
            if flag not in manual_args or manual_args[manual_args.index(flag) + 1] != value:
                findings.append(f"Control verliert manuelles ncx-Flag {flag} {value}")
        strata_io.normalize_nemochonk_pack(manual)
        if any(flag not in manual.get("user_args", []) for flag in
               ("--max-ckpts", "--conversation-cache-mib", "--conversation-cache-slots",
                "--conversation-cache-min-tokens")):
            findings.append("ncx-Normalisierung entfernt gültige manuelle Cache-Flags")

        args = _engine_args(written)
        ignored = (strata_io.NEMO_GGUF_ONLY_FLAGS | strata_io.NEMO_OTHER_PACK_FLAGS) - \
            strata_io.pack_engine_flags(written)
        unsupported = [flag for flag in ignored if flag in args]
        if unsupported:
            findings.append(f"engine_args enthält Flags eines anderen ABI: {unsupported}")
        if "--kv" not in args or args[args.index("--kv") + 1] != "q4_0":
            findings.append("engine_args verliert das zulässige --kv q4_0")
        if "--dmtp5" not in args:
            findings.append("engine_args enthält nach drafting=mtp kein --dmtp5")
        if "--vision" in args:
            index = args.index("--vision")
            if index + 1 >= len(args) or args[index + 1].startswith("--"):
                findings.append("engine_args enthält --vision ohne Pfad")

        # off muss den Shard und das Flag wieder entfernen.
        strata_io.set_draft(written, "off")
        strata_io.write_config(written, backup=False)
        off_args = _engine_args(strata_io.read_config(path))
        if "--dmtp5" in off_args or written.get("nemochonk_dmtp5"):
            findings.append("drafting=off entfernt DMTP5 nicht")

        # Die drei Ziele des Starts müssen getrennt bleiben: Server-Schlüssel, Engine-env und argv.
        routing = strata_io.read_config(path)
        routing["env"] = {}

        class Reporter:
            def _sage(self, message):
                pass

        sweep.Run._changes_on(Reporter(), routing, [
            sweep.Change("effort_position", "server", "start", ""),
            sweep.Change("STRATA_TUNER_TEST", "engine", "1", "environment"),
            sweep.Change("--ctx", "engine", 32768, ""),
            sweep.Change("drafting", "server", "mtp", ""),
        ])
        if routing.get("effort_position") != "start":
            findings.append("Server-Variable effort_position wurde nicht oben in der Config geschrieben")
        if (routing.get("env") or {}).get("STRATA_TUNER_TEST") != "1":
            findings.append("Engine-Umgebungsvariable fehlt in cfg[env]")
        if "effort_position" in routing.get("user_args", []) or "STRATA_TUNER_TEST" in routing.get("user_args", []):
            findings.append("Server- oder env-Variable wurde fälschlich in user_args geschrieben")
        if "--ctx" not in routing.get("user_args", []):
            findings.append("Engine-Flag --ctx fehlt in user_args")
        routed_args = _engine_args(routing)
        if "--ctx" not in routed_args or routed_args[routed_args.index("--ctx") + 1] != "32768":
            findings.append("--ctx 32768 fehlt im tatsächlichen Engine-argv")
        if "effort_position" in routed_args or "STRATA_TUNER_TEST" in routed_args:
            findings.append("Server- oder env-Variable steht im Engine-argv")
        if "--dmtp5" not in routed_args:
            findings.append("Server-Schlüssel drafting wurde nicht auf --dmtp5 abgebildet")

        # Metal hat einen eigenen Pack-ABI: --spec-pack ist gültig, ncx-Flags nicht.
        metal = copy.deepcopy(original)
        metal["backend"] = "metal"
        metal["exe"] = "component:strata-nemochonk-metal"
        shard = strata_io.nemo_dmtp5_path(original)
        model = strata_io._raw_model_path(original)
        metal["args"] = ["--model", model, "--ctx", "32768", "--dmtp5", shard,
                         "--vision", str(Path(temporary) / "vision.strata"), "--kv", "q8_0"]
        metal["user_args"] = ["--spec-pack", shard, "--cpu-threads", "4",
                              "--max-ckpts", "12", "--conversation-cache-mib", "4096",
                              "--conversation-cache-slots", "12",
                              "--conversation-cache-min-tokens", "1024"]
        metal["args_written"] = list(metal["args"])
        metal["args_derived"] = list(metal["args"])
        metal["nemochonk_dmtp5"] = shard
        strata_io.normalize_nemochonk_pack(metal)
        for key in ("args", "user_args", "args_written", "args_derived"):
            listing = metal.get(key) or []
            if any(token in listing for token in ("--dmtp5", "--kv", "--cpu-threads", "--max-ckpts",
                                                   "--conversation-cache-mib", "--conversation-cache-slots",
                                                   "--conversation-cache-min-tokens")):
                findings.append(f"Metal-Normalisierung lässt unwirksames Flag in {key}")
            if key != "user_args" and "--vision" not in listing:
                findings.append(f"Metal-Normalisierung entfernt das gemeinsam zulässige --vision in {key}")
        metal_args = _engine_args(metal)
        if "--spec-pack" not in metal_args:
            findings.append("Metal engine_args verliert den gültigen --spec-pack-Flag")
        # Control's Metal ABI also accepts --vision/--vision-mode; only the
        # ncx/legacy flags must not leak into that start.
        if any(token in metal_args for token in ("--dmtp5", "--kv", "--cpu-threads", "--max-ckpts",
                                                  "--conversation-cache-mib", "--conversation-cache-slots",
                                                  "--conversation-cache-min-tokens")):
            findings.append("Metal engine_args enthält Flags eines anderen Pack-ABI")
        strata_io.set_draft(metal, "off")
        for key in ("args", "user_args", "args_written", "args_derived"):
            listing = metal.get(key) or []
            if any(token in listing for token in ("--dmtp5", "--spec-pack")):
                findings.append(f"drafting=off lässt DMTP5-Flag in {key}")

        # Auf CUDA ist --spec-pack dagegen ein fremder Metal-Flag und wird bereinigt.
        cuda = copy.deepcopy(original)
        cuda["args"] = [*cuda.get("args", []), "--spec-pack", shard]
        cuda["user_args"] = []
        strata_io.normalize_nemochonk_pack(cuda)
        if "--spec-pack" in cuda.get("args", []):
            findings.append("CUDA-Normalisierung behält den Metal-Flag --spec-pack")

        # Ein unveränderter Flag in den generierten args ist für Control kein manueller Schalter.
        stale = copy.deepcopy(original)
        stale.pop("nemochonk_dmtp5", None)
        stale["drafting"] = "auto"
        stale.pop("mtp", None)       # drafting auto und mtp False zusammen gibt es nicht:
                                     # set_draft hält beide immer gleich (29.12.2026)
        stale["args"] = ["--model", model, "--dmtp5", shard]
        stale["args_written"] = list(stale["args"])
        stale["user_args"] = []
        if strata_io.nemo_drafting_mode(stale) != "auto":
            findings.append("Veraltetes Basis-args-Flag wird fälschlich als aktives Drafting angezeigt")
        stale["args"] = ["--model", model, "--dmtp5", str(Path(temporary) / "other.strata")]
        if strata_io.nemo_drafting_mode(stale) != "mtp":
            findings.append("Manuell geändertes DMTP5-Flag wird nicht als mtp erkannt")

        # GGUF ist eine andere Engine und muss unverändert bleiben.
        gguf = copy.deepcopy(original)
        gguf["args"] = ["--model", str(Path(temporary) / "model.gguf"), "--ctx", "32768", "--kv", "q8_0"]
        gguf["user_args"] = []
        gguf["args_written"] = list(gguf["args"])
        gguf.pop("nemochonk_dmtp5", None)
        if strata_io.is_nemochonk_pack(gguf):
            findings.append("GGUF wird fälschlich als Pack erkannt")
        strata_io.normalize_nemochonk_pack(gguf)
        if "--kv" not in gguf["args"]:
            findings.append("GGUF-Flag --kv wurde entfernt")
        strata_io.set_draft(gguf, "mtp")
        if gguf.get("drafting") != "mtp" or gguf.get("nemochonk_dmtp5"):
            findings.append("GGUF drafting wurde auf den Pack-Schlüssel umgeleitet")
    return findings
def suche_test() -> list[str]:
    """Die Shard-Suche (29.12.2026, Benutzer): im Pack-Ordner so tief wie Ordner da sind,
    als Übergang die Familien-Ebene eine darüber — aber nicht in den Nachbar-Bau."""
    funde: list[str] = []
    with tempfile.TemporaryDirectory() as haus:
        grund = Path(haus) / "models"
        for name in (f"{grund}/nemochonk/ultra", f"{grund}/nemochonk/compact",
                     f"{grund}/nemochonk/ultra/vertieft"):
            Path(name).mkdir(parents=True)
        pack = f"{grund}/nemochonk/ultra/NemoChonk-Nano-95B-A7B-Ultra.strata"
        Path(pack).touch()
        cfg = {"model": pack, "args": ["--model", pack]}

        def leer() -> None:
            for alt in list(Path(grund / "nemochonk").glob("*.strata")) + \
                    list(Path(grund / "nemochonk/ultra").glob("*.strata")) + \
                    list(Path(grund / "nemochonk/ultra/vertieft").glob("*.strata")) + \
                    list(Path(grund / "nemochonk/compact").glob("*.strata")):
                alt.unlink()

        # 1. Shard eine Ebene über dem Pack (noch nicht umgezogen): gefunden
        shard = grund / "nemochonk" / strata_io.NEMO_DMTP5_NAME
        shard.touch()
        if strata_io.nemo_dmtp5_path(cfg) != str(shard):
            funde.append("Shard auf der Familien-Ebene wird nicht gefunden")
        # 2. exakter Name vor einem andern dmtp5-Namen
        grund.joinpath("nemochonk/anderes-dmtp5.strata").touch()
        if strata_io.nemo_dmtp5_path(cfg) != str(shard):
            funde.append("der exakte Shard-Name gewinnt nicht")
        # 3. nach dem Umzug: Shard neben dem Pack, und ein Tieferer Fund im Pack-Ordner
        leer()
        tief = grund / "nemochonk/ultra/vertieft/NemoChonk-Nano-95B-A7B-DMTP5.strata"
        tief.touch()
        if strata_io.nemo_dmtp5_path(cfg) != str(tief):
            funde.append("der Shard im Unterordner des Packs wird nicht gefunden")
        # 4. der Nachbar-Bau wird nicht gegriffen: nur eigene Ebene, nicht tiefer
        leer()
        (grund / "nemochonk/compact/NemoChonk-Nano-95B-A7B-DMTP5.strata").touch()
        if strata_io.nemo_dmtp5_path(cfg):
            funde.append("die Suche greift in den Bau-Ordner eines andern Baus")
    return funde
def pack_regression() -> int:
    try:
        findings = pack_test() + suche_test()
    except Exception as exc:  # noqa: BLE001 - ein Testbericht, kein stiller Abbruch
        print(f"Pack-Test nicht ausführbar: {type(exc).__name__}: {exc}")
        return 1
    for finding in findings:
        print(f"  {finding}")
    print(f"Pack-Regression: {len(findings)} Funde")
    return 1 if findings else 0
FAMILY = "nemochonk"
SWITCH = ("--ctx", "drafting", "--mtp-depth", "--kv", "--elastic", "--prefix-cache",
            "--vram-gib", "--ram-gib", "--cpu-threads", "--vision", "--vision-mode")
PACK_SWITCH = ("--ctx", "--kv", "drafting", "--prefix-cache", "--vram-gib", "--ram-gib", "--vision", "--vision-mode",
               "--max-ckpts", "--conversation-cache-mib", "--conversation-cache-slots",
               "--conversation-cache-min-tokens")
PACK_METAL_SWITCH = ("--ctx", "drafting", "--vision", "--vision-mode",
                     "--kv-resident", "--kv-grow", "--no-kv-grow")
PACK_UNSUPPORTED = ("--mtp-depth", "--elastic", "--cpu-threads")
PACK_METAL_UNSUPPORTED = PACK_UNSUPPORTED + (
    "--kv", "--prefix-cache", "--vram-gib", "--vram-gib1", "--ram-gib",
    "--cpu-experts", "--peer-auto", "--peer-pool", "--peer-device",
    "--max-ckpts", "--conversation-cache-mib", "--conversation-cache-slots",
    "--conversation-cache-min-tokens",
)
SAMPLING = ("sampling.temperature", "sampling.top_p", "sampling.top_k", "sampling.min_p")
def the_config() -> str:
    """Die echte Start-Config dieses Modells, falls sie auf der Platte liegt."""
    match_list = [p for p in glob.glob(str(strata_io.RUN_FOLDER / "*.json")) if FAMILY in p or "nano" in p]
    return match_list[0] if match_list else ""
def environment_form(path: str) -> usage.Environment | None:
    data = strata_io.read_config(path)
    info = strata_io.engine_info(data)
    return usage.Environment(family=info["familie"], backend=info["backend"], cards=1,
                              engine_path=info["pfad"], engine_version=info["version"],
                              vision_program=info["vision_programm"],
                              flags_of_engine=strata_io.flags_of_engine(info["pfad"]),
                              args=info["args"], env=info["env"], konfig=data)
def prüffamilie() -> list[str]:
    """Familie, Engine-Pfad und Flag-Kenntnis an der echten Config."""
    finding = []
    path = the_config()
    if not path:
        return [f"keine Start-Config fuer {FAMILY} gefunden]"]
    u = environment_form(path)
    if u.family != FAMILY:
        finding.append(f"die Config heisst Familie {u.family}, erwartet {FAMILY}")
    if not u.engine_path:
        # Diese Form braucht eine eigene Engine (strata_control/shape_engine.py: „{model} needs its
        # own engine, which is not installed or does not fit this PC“). Fehlt sie auf diesem
        # Rechner, ist an dieser Config nichts zu lesen: keine Flag-Kenntnis, keine Engine-Fassung.
        finding.append("die Engine dieser Form fehlt auf diesem Rechner — `strata components "
                        "engines` zeigt sie nicht; ohne sie ist die Flag-Kenntnis leer")
    elif "nemochonk" not in u.engine_path:
        finding.append(f"die Engine heisst {u.engine_path}, erwartet eine zu nemochonk")
    if strata_io.is_nemochonk_pack(u.konfig) and strata_io.is_nemochonk_metal(u.konfig):
        expected_flags = ("--ctx", "--spec-pack")
    elif strata_io.is_nemochonk_pack(u.konfig):
        expected_flags = ("--ctx", "--prefix-cache", "--vram-gib")
    else:
        expected_flags = ("--ctx", "--mtp", "--kv")
    for flag in expected_flags:
        if u.flags_of_engine and flag not in u.flags_of_engine:
            finding.append(f"{flag} fehlt in der Flag-Kenntnis")
    return finding
def prüfschalter() -> list[str]:
    """Die allgemein gueltigen Schalter hoeren zu dieser Familie und sind uebernehmbar."""
    finding = []
    path = the_config()
    u = environment_form(path) if path else usage.Environment(family=FAMILY, backend="cuda")
    pack = strata_io.is_nemochonk_pack(u.konfig)
    metal = pack and strata_io.is_nemochonk_metal(u.konfig)
    expected = PACK_METAL_SWITCH if metal else (PACK_SWITCH if pack else SWITCH)
    for name in expected:
        hits = [o for o in catalog.ALL_ITEMS_OPTS if o.name == name and FAMILY in o.families]
        if not hits:
            finding.append(f"{name}: keine Option zu {FAMILY}")
            continue
        verdict = usage.check(hits[0], u)
        if not verdict.applicable:
            finding.append(f"{name}: {verdict.reason}")
    if pack:
        unsupported = PACK_METAL_UNSUPPORTED if metal else PACK_UNSUPPORTED
        for name in unsupported:
            hits = [o for o in catalog.ALL_ITEMS_OPTS if o.name == name and FAMILY in o.families]
            if hits and usage.check(hits[0], u).applicable:
                finding.append(f"{name}: für ncx-Pack fälschlich uebernehmbar")
    return finding
def prüfsampling() -> list[str]:
    """Die Werte ohne Neustart hoeren zu dieser Familie und sind uebernehmbar. Die Grenzen holt
    der Server (serve/runconfig.py), sie gelten also fuer jede Familie gleich."""
    finding = []
    for name in SAMPLING:
        hits = [o for o in catalog.ALL_ITEMS_OPTS if o.name == name and FAMILY in o.families]
        if not hits:
            finding.append(f"{name}: nicht fuer {FAMILY} eingetragen")
        elif not hits[0].can_apply:
            finding.append(f"{name}: nicht uebernehmbar")
    return finding
def prüforbner() -> list[str]:
    """Der Neustart nimmt den Server der Control-Fassung, die diese Familie kennt.

    Die aeltere Config zeigt auf eine Fassung ohne das Familien-Modul. Dann startet der Tuner das
    normale Strata statt der eigenen Engine — unabhaengig davon, welche Version installiert ist."""
    finding = []
    for path in sorted(glob.glob(str(strata_io.RUN_FOLDER / "mistral-5-nano-ultra-*.json"))):
        data = strata_io.read_config(path)
        if _family_of_config(data) != FAMILY:
            continue
        folder = strata_io._worker_folder(data)
        if not (Path(folder) / "serve" / "nemochonk_kind.py").is_file():
            finding.append(f"{Path(path).name}: der Arbeiter nimmt {folder}, ohne das Familien-Modul")
            continue
        command = worker_command(path, 8080)
        if not command or str(Path(folder) / "serve" / "server.py") not in command:
            finding.append(f"{Path(path).name}: der Startbefehl nennt den Server nicht")
    return finding
def _family_of_config(data: dict) -> str:
    return strata_io._family(str(data.get("exe") or ""), str(data.get("model") or ""), data)
def worker_command(path: str, port: int) -> str:
    """Den Startbefehl des Arbeiters, ohne ihn auszufuehren."""
    return " ".join(strata_io.Worker(path, port)._argv())
def familien_regeln() -> int:
    findings = []
    if the_config():
        findings += prüffamilie()
    else:
        print(f"(keine Start-Config fuer {FAMILY} auf der Platte — Familie und Engine nicht geprueft)")
    findings += prüfschalter() + prüfsampling() + prüforbner()
    print(f"Schalter: {len(SWITCH)}, sampling: {len(SAMPLING)}")
    print(f"Funde: {len(findings)}")
    for hit in findings:
        print(f"  {hit}")
    return len(findings)


def main() -> int:
    # Die Stuecke setzen globale Pfade auf Tempordner; das echte Haus bleibt danach erhalten.
    komponenten_vorher = strata_io.KOMPONENTEN
    terminal_vorher = strata_io.TERMINAL_ROOT
    for lauf in (pack_regression, familien_regeln):
        lauf()
    strata_io.KOMPONENTEN = komponenten_vorher
    strata_io.TERMINAL_ROOT = terminal_vorher
    print("Fehler: " + str(FEHLER))
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
