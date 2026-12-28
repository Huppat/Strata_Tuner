#!/usr/bin/env python3
"""Regressionstest für NemoChonk-.strata-Packs — ohne Engine- oder Modellstart.

Geprüft wird an einer Config-Kopie:
  - ncx akzeptiert nur PACK_ENGINE_FLAGS, GGUF-Flags werden abgelehnt und nicht automatisch gemessen;
  - drafting=mtp schreibt nemochonk_dmtp5 und erzeugt --dmtp5 FILE; off entfernt beides;
  - --vision bleibt bei Packs ein Pfad und kein Boolean-Schalter;
  - write_config entfernt alte GGUF-only-Flags aus den Engine-Argumenten;
  - ein GGUF-Modell behält seine Flags und die alte drafting-Behandlung.

Aufruf: python3 check_nemochonk_pack.py
"""
from __future__ import annotations

import copy
import json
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
                   if (p / "serve" / "nemochonk_kind.py").is_file()), reverse=True)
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
        "user_args": ["--max-ckpts", "12", "--cpu-threads", "4"],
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
        for name in ("--kv", "--elastic", "--mtp-depth", "--max-ckpts", "--cpu-threads"):
            if usage.check(_option(name), environment).applicable:
                findings.append(f"{name} ist für ncx-Pack fälschlich erlaubt")
        for name in ("--ctx", "--prefix-cache", "--vram-gib", "--ram-gib", "--vision", "--vision-mode"):
            if not usage.check(_option(name), environment).applicable:
                findings.append(f"{name} ist für ncx-Pack fälschlich abgelehnt")

        offered = auto_tune.catalog_options(original)
        names = {item.options_id for item in offered}
        for name in ("kv", "elastic", "mtp_depth", "max_ckpts", "cpu_threads"):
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
        if any(entry["name"] == "--kv" and "refused" in str(entry.get("erg", ""))
               for entry in answer["protokoll"]):
            pass
        else:
            findings.append("Apply lehnt --kv für ein Pack nicht ab")

        args = _engine_args(written)
        unsupported = [flag for flag in strata_io.NEMO_GGUF_ONLY_FLAGS if flag in args]
        if unsupported:
            findings.append(f"engine_args enthält GGUF-only-Flags: {unsupported}")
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
        metal["user_args"] = ["--spec-pack", shard, "--cpu-threads", "4"]
        metal["args_written"] = list(metal["args"])
        metal["args_derived"] = list(metal["args"])
        metal["nemochonk_dmtp5"] = shard
        strata_io.normalize_nemochonk_pack(metal)
        for key in ("args", "user_args", "args_written", "args_derived"):
            listing = metal.get(key) or []
            if any(token in listing for token in ("--dmtp5", "--vision", "--kv", "--cpu-threads")):
                findings.append(f"Metal-Normalisierung lässt unwirksames Flag in {key}")
        metal_args = _engine_args(metal)
        if "--spec-pack" not in metal_args:
            findings.append("Metal engine_args verliert den gültigen --spec-pack-Flag")
        if any(token in metal_args for token in ("--dmtp5", "--vision", "--kv", "--cpu-threads")):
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


def main() -> int:
    try:
        findings = pack_test() + suche_test()
    except Exception as exc:  # noqa: BLE001 - ein Testbericht, kein stiller Abbruch
        print(f"Pack-Test nicht ausführbar: {type(exc).__name__}: {exc}")
        return 1
    for finding in findings:
        print(f"  {finding}")
    print(f"Pack-Regression: {len(findings)} Funde")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
