#!/usr/bin/env python3
"""Reine Regression fuer die NemoChonk-Optionen; keine Engine oder kein Serverstart.

Alle Configs werden im Speicher gebaut. Die pruefenden Aufrufe lesen nur Katalog,
Sprachdatei und die vorhandenen Python-Module; geschrieben wird nur in einem
Tempoerdner der Pruefung (start_check braucht eine Datei auf dem Leib).
Aufruf: python3 check_nemochonk_options.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
#: the probes must not signal a running model (strata_io._prozess_sperren, 3704)
os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

from unittest.mock import patch

import auto_tune
import catalog
import language
import strata_io
import usage


# Control 0.1.99: nemochonk_fit.ENGINE_FLAGS / PACK_ENGINE_FLAGS /
# METAL_ENGINE_FLAGS and the usage line in serve/nemochonk_kind.py.
NCX_ONLY = (
    "--dmtp5", "--vision", "--vision-mode", "--peer-auto", "--peer-pool",
    "--vram-gib", "--vram-gib1", "--ram-gib", "--cpu-experts", "--prefix-cache",
    "--kv-resident", "--kv-grow", "--no-kv-grow", "--max-ckpts",
    "--conversation-cache-mib", "--conversation-cache-slots", "--conversation-cache-min-tokens",
)
LEGACY_ONLY = (
    "--chunk", "--promote", "--elastic", "--kv-init", "--lookup", "--mtp",
    "--mtp-depth", "--mtp-dir", "--mtp-gguf", "--mmproj", "--expert-profile",
    "--vram-reserve-gb", "--vram-experts-gb", "--cpu-threads", "--gpus",
    "--gpu-ids", "--peer-direct", "--pool-workers", "--overlap",
    "--cuda-graph", "--mtp-adaptive", "--mtp-sample",
)
SHARED_LINUX = ("--ctx", "--kv", "--peer-device")
METAL_SHARED = ("--vision", "--vision-mode", "--kv-resident", "--kv-grow", "--no-kv-grow")
METAL_ONLY = ("--spec-pack", "--no-vision", "--eos", "--metallib")
CONFIG_KEYS = (
    "parallel", "nemochonk_tier", "nemochonk_vision_device",
    "ui_resource_profile", "vram_reserve_mib", "STRATA_RAM_KEEP_GIB",
)
REQUIRED = NCX_ONLY + LEGACY_ONLY + SHARED_LINUX


def option(name: str, class_name: str = "engine") -> catalog.Opt:
    """Die tatsächlich für NemoChonk ausgewählte Katalogzeile lesen."""
    found = catalog.option_for(name, class_name, family="nemochonk", model_family="nemochonk")
    if found is None:
        raise AssertionError(f"fehlende NemoChonk-Katalogoption: {class_name}:{name}")
    return found


def config(model: str, *, cards: int = 1) -> dict:
    """Eine kleine Start-Config ohne echte Modelldatei oder Engine-Pfad."""
    return {
        "family": "nemochonk",
        "arch": "nemochonk",
        "exe": "component:strata-nemochonk",
        "model": model,
        "model_name": "nemochonk-test",
        "args": ["--model", model, "--ctx", "32768"],
        "user_args": [],
        "gpus": ",".join(str(i) for i in range(cards)) if cards > 1 else "",
    }


def environment(data: dict, *, backend: str = "cuda", cards: int = 1) -> usage.Environment:
    return usage.Environment(
        family="nemochonk", model_family="nemochonk", backend=backend, cards=cards,
        args=strata_io.arguments(data), konfig=data,
    )


def expect(findings: list[str], condition: bool, message: str) -> None:
    if not condition:
        findings.append(message)


def catalog_and_locale_test() -> list[str]:
    findings: list[str] = []
    texts = language.lexicon()
    for name in REQUIRED:
        try:
            opt = option(name)
        except AssertionError as exc:
            findings.append(str(exc))
            continue
        for field in ("deutsch", "result", "origin"):
            key = getattr(opt, field)
            expect(findings, key in texts, f"{name}: Sprachschlüssel fehlt: {key}")
        if opt.result_long:
            expect(findings, opt.result_long in texts,
                   f"{name}: Langtext-Schlüssel fehlt: {opt.result_long}")
    for name in CONFIG_KEYS:
        class_name = "engine" if name.isupper() else "server"
        try:
            opt = option(name, class_name)
        except AssertionError as exc:
            findings.append(str(exc))
            continue
        for field in ("deutsch", "result", "origin"):
            key = getattr(opt, field)
            expect(findings, key in texts, f"{name}: Sprachschlüssel fehlt: {key}")

    nemo_names = {o.name for o in catalog.ALL_ITEMS_OPTS if "nemochonk" in o.families}
    for name, default in (("--max-ckpts", "12"),
                          ("--conversation-cache-mib", "auto (0 = off)"),
                          ("--conversation-cache-slots", "12"),
                          ("--conversation-cache-min-tokens", "1024")):
        expect(findings, name in nemo_names, f"manual ncx-Flag fehlt im Katalog: {name}")
        expect(findings, option(name).default == default and option(name).typ == "int",
               f"{name}: Parser-Standard oder Integer-Typ fehlt")
    expect(findings, not (set(METAL_ONLY) & nemo_names),
           f"reine Metal-Optionen stehen im Linux-Katalog: {set(METAL_ONLY) & nemo_names}")
    expect(findings, option("--gpu-ids").typ == "text",
           "--gpu-ids muss eine CSV-Zeichenkette statt einer Argumentliste schreiben")
    expect(findings, option("--peer-auto").typ == "bool",
           "ncx_main.cu liest --peer-auto ohne Wert als Schalter")
    for name in ("--elastic", "--overlap", "--cuda-graph"):
        expect(findings, option(name).typ == "enum" and option(name).values == ("0", "1"),
               f"{name}: Control erwartet die Wertform 0|1")
    # Die offiziellen GSQ-RCO-Dateien müssen denselben ncx-Zweig wie .strata nutzen.
    official = "/models/" + next(iter(strata_io.NEMOCHONK_GSQRCO_FILES))
    expect(findings, strata_io.is_nemochonk_pack(config(official)),
           "offizielle GSQ-RCO-GGUF wird nicht als ncx erkannt")
    expect(findings, not strata_io.is_nemochonk_pack(config(
           "/models/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_S.safetensors")),
           "Ein GSQ-RCO-Name ohne .gguf darf nicht als ncx erkannt werden")
    for name in ("NemoChonk-Nano-95B-A7B-DMTP5.strata",
                 "NemoChonk-Nano-95B-A7B-Vision.strata",
                 "mtp-community.strata", "mmproj-community.strata"):
        expect(findings, not strata_io.is_nemochonk_pack(config("/models/" + name)),
               f"Begleiter {name} wird fälschlich als Hauptpack erkannt")
    return findings


def abi_constants_test() -> list[str]:
    findings: list[str] = []
    expected_pack = {
        "--model", "--ctx", "--kv", "--vision", "--vision-mode", "--dmtp5",
        "--peer-device", "--peer-auto", "--peer-pool", "--vram-gib", "--vram-gib1",
        "--ram-gib", "--cpu-experts", "--prefix-cache", "--kv-resident",
        "--kv-grow", "--no-kv-grow",
    }
    expected_metal = {
        "--model", "--ctx", "--eos", "--metallib", "--spec-pack",
        "--vision", "--vision-mode", "--no-vision", "--kv-resident",
        "--kv-grow", "--no-kv-grow",
    }
    expect(findings, strata_io.PACK_ENGINE_FLAGS == expected_pack,
           f"PACK_ENGINE_FLAGS weicht von Control ab: {strata_io.PACK_ENGINE_FLAGS ^ expected_pack}")
    expect(findings, strata_io.METAL_PACK_ENGINE_FLAGS == expected_metal,
           f"METAL_PACK_ENGINE_FLAGS weicht von Control ab: {strata_io.METAL_PACK_ENGINE_FLAGS ^ expected_metal}")
    manual = {
        "--max-ckpts", "--conversation-cache-mib", "--conversation-cache-slots",
        "--conversation-cache-min-tokens", "--parallel", "--batch",
    }
    expect(findings, strata_io.NCX_USER_ARGS_FLAGS == manual,
           f"manuelle ncx-Flags weichen vom Parser ab: {strata_io.NCX_USER_ARGS_FLAGS ^ manual}")
    data = config("/models/model.strata")
    expect(findings, strata_io.pack_engine_flags(data, "cuda") == expected_pack | manual,
           "pack_engine_flags verliert die manuellen ncx-user_args")
    expect(findings, strata_io.pack_engine_flags(data, "metal") == expected_metal,
           "pack_engine_flags vermischt Metal und ncx")
    return findings


def abi_test() -> list[str]:
    findings: list[str] = []
    ncx = config("/models/model.strata", cards=2)
    legacy = config("/models/community.gguf", cards=2)
    legacy["args"].extend(["--mtp", "1"])
    ncx_env = environment(ncx, backend="hip", cards=2)
    legacy_env = environment(legacy, backend="cuda", cards=2)

    for name in NCX_ONLY:
        verdict = usage.check(option(name), legacy_env)
        expect(findings, not verdict.applicable and verdict.reason == "apply.condition.nemo_ncx",
               f"{name}: Wrong-ABI-Urteil fehlt oder ist nicht eindeutig: {verdict.reason}")
        verdict = usage.check(option(name), ncx_env)
        expect(findings, verdict.applicable,
               f"{name}: richtiger ncx-ABI wird abgelehnt: {verdict.text()}")

    for name in LEGACY_ONLY:
        verdict = usage.check(option(name), ncx_env)
        expect(findings, not verdict.applicable and verdict.reason == "apply.condition.nemo_legacy",
               f"{name}: Wrong-ABI-Urteil fehlt oder ist nicht eindeutig: {verdict.reason}")
        verdict = usage.check(option(name), legacy_env)
        expect(findings, verdict.applicable,
               f"{name}: richtiger Legacy-ABI wird abgelehnt: {verdict.text()}")

    for name in SHARED_LINUX:
        for label, env in (("ncx", ncx_env), ("legacy", legacy_env)):
            verdict = usage.check(option(name), env)
            expect(findings, verdict.applicable,
                   f"{name}: gemeinsamer Linux-Flag wird auf {label} abgelehnt: {verdict.text()}")

    # Metal is only a compatibility path here.  Shared Vision/KV flags remain valid;
    # everything exclusive to either Linux ABI is rejected.
    metal_env = environment(ncx, backend="metal", cards=2)
    for name in NCX_ONLY:
        verdict = usage.check(option(name), metal_env)
        if name in METAL_SHARED:
            expect(findings, verdict.applicable,
                   f"{name}: gemeinsamer Metal/ncx-Flag wird abgelehnt: {verdict.text()}")
        else:
            expect(findings, not verdict.applicable and verdict.reason == "apply.condition.nemo_ncx",
                   f"{name}: nur-ncx-Flag wird auf Metal nicht eindeutig abgelehnt: {verdict.reason}")
    for name in LEGACY_ONLY:
        verdict = usage.check(option(name), metal_env)
        expect(findings, not verdict.applicable and verdict.reason == "apply.condition.nemo_legacy",
               f"{name}: Legacy-Flag wird auf Metal nicht eindeutig abgelehnt: {verdict.reason}")
    expect(findings, usage.check(option("--ctx"), metal_env).applicable,
           "--ctx muss auch im Metal-Kompatibilitätspfad gelten")
    expect(findings, not usage.check(option("--kv"), metal_env).applicable,
           "--kv gehört nicht zur Metal-Pack-ABI")
    expect(findings, not usage.check(option("--peer-device"), metal_env).applicable,
           "--peer-device gehört nicht zur Metal-Pack-ABI")
    return findings


def config_keys_test() -> list[str]:
    findings: list[str] = []
    ncx = environment(config("/models/model.strata"), backend="cuda")
    legacy = environment(config("/models/community.gguf"), backend="cuda")
    metal = environment(config("/models/model.strata"), backend="metal")
    sycl = environment(config("/models/model.strata"), backend="sycl")

    for name in ("nemochonk_tier", "nemochonk_vision_device", "ui_resource_profile", "vram_reserve_mib"):
        expect(findings, usage.check(option(name, "server"), ncx).applicable,
               f"{name}: ncx-Linux-Schlüssel wird abgelehnt")
    expect(findings, usage.check(option("STRATA_RAM_KEEP_GIB"), ncx, action="environment").applicable,
           "STRATA_RAM_KEEP_GIB: ncx-Umgebungsvariable wird abgelehnt")
    # Control 0.1.100 reads the key on the CUDA path as well (serve/nemochonk_kind.py:601-634);
    # 0.1.99 had PARALLEL_CHOICES (1,) and only used the SYCL branch.
    expect(findings, usage.check(option("parallel", "server"), ncx).applicable,
           "parallel wird auf CUDA nicht angeboten (Control 0.1.100)")
    expect(findings, usage.check(option("parallel", "server"), sycl).applicable,
           "parallel fehlt auf SYCL")
    expect(findings, not usage.check(option("parallel", "server"),
                                     environment(config("/models/model.strata"),
                                                 backend="hip")).applicable,
           "parallel wird auf HIP angeboten")
    expect(findings, not usage.check(option("parallel", "server"), metal).applicable,
           "parallel wird auf Metal angeboten")
    still = config("/models/model.strata")
    still["user_args"] = ["--no-kv-grow"]
    expect(findings, not usage.check(option("parallel", "server"),
                                     environment(still, backend="cuda")).applicable,
           "parallel wird mit wachsendem KV nicht gesperrt")

    for name in ("nemochonk_tier", "vram_reserve_mib"):
        expect(findings, usage.check(option(name, "server"), legacy).applicable,
               f"{name}: Legacy-Linux-Schlüssel wird abgelehnt")
    for name in ("nemochonk_vision_device", "ui_resource_profile"):
        verdict = usage.check(option(name, "server"), legacy)
        expect(findings, not verdict.applicable and verdict.reason == "apply.condition.nemo_ncx",
               f"{name}: Legacy-ABI wird nicht abgelehnt: {verdict.reason}")
    verdict = usage.check(option("STRATA_RAM_KEEP_GIB"), legacy, action="environment")
    expect(findings, not verdict.applicable and verdict.reason == "apply.condition.nemo_ncx",
           "STRATA_RAM_KEEP_GIB wird fälschlich auf Legacy erlaubt")

    for name in ("nemochonk_tier", "vram_reserve_mib"):
        expect(findings, not usage.check(option(name, "server"), metal).applicable,
               f"{name}: Metal-Schlüssel ist im Linux-Katalog nicht anwendbar")
    for name in ("nemochonk_vision_device", "ui_resource_profile"):
        expect(findings, not usage.check(option(name, "server"), metal).applicable,
               f"{name}: Metal wird nicht abgelehnt")
    expect(findings, not usage.check(option("STRATA_RAM_KEEP_GIB"), metal, action="environment").applicable,
           "STRATA_RAM_KEEP_GIB wird fälschlich auf Metal erlaubt")
    return findings


def value_forms_test() -> list[str]:
    findings: list[str] = []
    for name in ("--elastic", "--overlap", "--cuda-graph"):
        for raw, expected in (("1", "1"), ("0", "0"), (1, "1"), (0, "0")):
            value, errors = strata_io.normalize_value(option(name), raw)
            expect(findings, not errors and value == expected,
                   f"{name}: Wertform {raw!r} wird nicht als {expected!r} normalisiert: {errors}")
        data = config("/models/community.gguf")
        strata_io.set_value(data, name, "1")
        expect(findings, data["user_args"][-2:] == [name, "1"],
               f"{name}: set_value schreibt nicht [flag, '1']: {data['user_args']}")
    data = config("/models/community.gguf")
    value, errors = strata_io.normalize_value(option("--gpu-ids"), "0,1")
    expect(findings, not errors and value == "0,1", f"--gpu-ids CSV wird verändert: {value!r} {errors}")
    strata_io.set_value(data, "--gpu-ids", value)
    expect(findings, data["user_args"][-2:] == ["--gpu-ids", "0,1"],
           f"--gpu-ids wird nicht als ein CSV-Argument geschrieben: {data['user_args']}")
    pack = config("/models/model.strata")
    for name in ("--peer-auto", "--peer-pool"):
        strata_io.set_value(pack, name, True)
        expect(findings, pack["user_args"][-1:] == [name],
               f"{name} muss als Switch ohne Wert geschrieben werden: {pack['user_args']}")
        strata_io.set_value(pack, name, False)
        expect(findings, name not in pack["user_args"],
               f"{name} lässt sich nicht entfernen: {pack['user_args']}")
    for name in ("--max-ckpts", "--conversation-cache-mib",
                 "--conversation-cache-slots", "--conversation-cache-min-tokens"):
        strata_io.set_value(pack, name, 12)
        expect(findings, pack["user_args"][-2:] == [name, "12"],
               f"{name} wird nicht als manueller ncx-Wert geschrieben: {pack['user_args']}")
        expect(findings, name in strata_io.pack_engine_flags(pack, "cuda"),
               f"{name} wird durch den Pack-Filter abgelehnt")
        strata_io.set_value(pack, name, None)
    parsed = config("/models/model.strata")
    parsed["user_args"] = ["--peer-auto", "--ctx", "65536"]
    expect(findings, strata_io.arguments(parsed).get("--peer-auto") == ""
           and strata_io.arguments(parsed).get("--ctx") == "65536",
           f"--peer-auto frisst den Wert des nächsten Flags: {strata_io.arguments(parsed)}")
    return findings


def peer_pool_test() -> list[str]:
    findings: list[str] = []
    cases = (
        ("hip", 2, True, ""),
        ("rocm", 2, True, ""),
        ("cuda", 2, True, ""),
        ("sycl", 2, True, ""),
        ("hip", 1, False, "apply.condition.two_cards"),
    )
    for backend, cards, expected, reason in cases:
        data = config("/models/model.strata", cards=cards)
        verdict = usage.check(option("--peer-pool"), environment(data, backend=backend, cards=cards))
        expect(findings, verdict.applicable == expected,
               f"peer-pool {backend}/{cards}: erwartetes Urteil {expected}, erhalten {verdict.applicable}")
        if not expected:
            expect(findings, verdict.reason == reason,
                   f"peer-pool {backend}/{cards}: Grund {verdict.reason}, erwartet {reason}")

    # Auto-Tuning übergibt keinen cards-Zähler. Die Config-Liste muss trotzdem zählen.
    data = config("/models/model.strata", cards=2)
    verdict = usage.check(option("--peer-pool"), environment(data, backend="hip", cards=1))
    expect(findings, verdict.applicable,
           f"peer-pool verliert die zwei Karten aus der Config: {verdict.text()}")
    return findings


def auto_catalog_test() -> list[str]:
    """Der gleiche usage.check-Pfad auch im automatischen Kataloglauf prüfen."""
    findings: list[str] = []

    def offered(data: dict, backend: str) -> set[str]:
        info = {"familie": "nemochonk", "modellfamilie": "nemochonk", "backend": backend, "env": {}}
        with patch.object(auto_tune.strata_io, "engine_info", return_value=info), \
                patch.object(auto_tune.strata_io, "akzeptierte_flags", return_value=frozenset()), \
                patch.object(auto_tune.strata_io, "akzeptierte_umgebung", return_value=frozenset()), \
                patch.object(auto_tune, "family_of_config", return_value="nemochonk"), \
                patch.object(auto_tune, "backend_of_config", return_value=backend), \
                patch.object(auto_tune, "context_option", return_value=None):
            return {item.options_id for item in auto_tune.catalog_options(data)}

    ncx_hip = config("/models/model.strata", cards=2)
    ncx_cuda = config("/models/model.strata", cards=2)
    legacy = config("/models/community.gguf")
    hip_names = offered(ncx_hip, "hip")
    cuda_names = offered(ncx_cuda, "cuda")
    legacy_names = offered(legacy, "cuda")

    for name in ("peer_pool", "peer_auto", "kv_grow", "no_kv_grow"):
        expect(findings, name in hip_names, f"Auto-Katalog lässt {name} auf ncx nicht zu")
    # Numerische Flags ohne feste Wertliste erzeugen absichtlich keine Messkandidaten.
    # Ihre Config-Freigabe wird in abi_test geprüft, nicht durch erfundene Auto-Tuning-Werte.
    for name in ("max_ckpts", "conversation_cache_mib", "conversation_cache_slots",
                 "conversation_cache_min_tokens"):
        expect(findings, name not in hip_names, f"Auto-Katalog erfindet Werte für {name}")
    expect(findings, "peer_pool" in cuda_names,
           "Auto-Katalog blockiert peer-pool auf CUDA, obwohl der Parser es dort aktiviert")
    for name in ("mtp_adaptive", "mtp_sample"):
        expect(findings, name in legacy_names, f"Auto-Katalog lässt {name} im Legacy-ABI nicht zu")
        expect(findings, name not in hip_names, f"Auto-Katalog bietet {name} auf ncx an")
    for name in ("peer_pool", "peer_auto", "kv_grow", "no_kv_grow"):
        expect(findings, name not in legacy_names, f"Auto-Katalog bietet {name} im Legacy-ABI an")
    expect(findings, "nemochonk_tier" in hip_names and "nemochonk_tier" in legacy_names,
           "Auto-Katalog verliert nemochoink_tier auf Linux")
    expect(findings, "nemochonk_vision_device" in hip_names and
           "nemochonk_vision_device" not in legacy_names,
           "Auto-Katalog verwechselt den ncx-Vision-Schlüssel mit Legacy")
    expect(findings, "parallel" not in hip_names and "parallel" not in cuda_names,
           "Auto-Katalog bietet parallel außerhalb SYCL an")
    return findings


def parallel_slots_test() -> list[str]:
    """Mehrfache Ladung: Katalogzeile, Bedingungen und die Heilung, die Control nachstellt."""
    findings: list[str] = []
    row = option("--parallel")
    expect(findings, (row.min, row.max) == (1, 4) and row.values == ("1", "2", "3", "4"),
           f"parallel-Grenzen weichen von PARALLEL_CHOICES ab: {row.min}..{row.max} {row.values}")

    eine_karte = environment(config("/models/model.strata"), backend="cuda")
    zwei_karten = environment(config("/models/model.strata", cards=2), backend="cuda", cards=2)
    expect(findings, usage.check(row, eine_karte).applicable,
           "parallel wird auf einer Karte abgelehnt")
    grund = usage.check(row, zwei_karten)
    expect(findings, not grund.applicable and grund.reason == "apply.condition.one_card",
           f"parallel wird bei zwei Karten nicht gesperrt: {grund.reason}")
    still = config("/models/model.strata")
    still["user_args"] = ["--no-kv-grow"]
    grund = usage.check(row, environment(still, backend="cuda"))
    expect(findings, not grund.applicable and grund.reason == "apply.condition.kv_grow",
           f"parallel wird bei stillem KV nicht gesperrt: {grund.reason}")
    grund = usage.check(row, environment(config("/models/model.strata"), backend="hip"))
    expect(findings, not grund.applicable,
           "parallel wird auf HIP angeboten (Control will CUDA)")
    grund = usage.check(row, environment(config("/models/community.gguf"), backend="cuda"))
    expect(findings, not grund.applicable and grund.reason == "apply.condition.nemo_ncx",
           f"parallel wird der Legacy-Engine angeboten: {grund.reason}")

    # Control 0.1.100 (serve/nemochonk_kind.py:627-635) nimmt die Entwuerfe und das ruhende KV
    # beim Start selbst heraus: die Heilung muss dasselbe tun, damit keine Fehlermeldung kommt.
    daten = config("/models/model.strata")
    daten["user_args"] = ["--parallel", "3", "--dmtp5", "/models/dmtp5.strata", "--spec", "6",
                          "--no-kv-grow", "--kv-resident", "32768"]
    daten["args"] = daten["args"] + ["--dmtp5", "/models/dmtp5.strata", "--spec", "6",
                                     "--no-kv-grow", "--kv-resident", "32768"]
    daten["parallel"] = 3
    meldungen = strata_io.heal_parallel_slots(daten)
    geblieben = [str(g) for g in strata_io.groups(daten["user_args"])]
    expect(findings, bool(meldungen), "parallel-Heilung meldet nichts")
    for flag in ("--dmtp5", "--spec", "--no-kv-grow", "--kv-resident"):
        expect(findings, flag not in geblieben,
               f"parallel-Heilung lässt {flag} stehen: {daten['user_args']}")
        expect(findings, flag not in [str(t) for t in daten["args"]],
               f"parallel-Heilung lässt {flag} in args stehen")
    expect(findings, strata_io.arguments(daten).get("--parallel") == "3",
           f"parallel-Heilung nimmt die Ladung selbst weg: {daten['user_args']}")

    # Zwei Karten: Control lehrt ab, und nur der Mensch weiss, welche Karte dienen soll.
    daten = config("/models/model.strata", cards=2)
    daten["user_args"] = ["--parallel", "3", "--dmtp5", "/models/dmtp5.strata"]
    daten["parallel"] = 3
    expect(findings, strata_io.heal_parallel_slots(daten) == [],
           f"parallel-Heilung rührt ein Mehrenkarten-Start an: {daten['user_args']}")

    # Eine Anfrage: nichts zu tun.
    daten = config("/models/model.strata")
    daten["user_args"] = ["--dmtp5", "/models/dmtp5.strata"]
    expect(findings, strata_io.heal_parallel_slots(daten) == [],
           "parallel-Heilung rückt einer einfachen Ladung an")

    # start_check meldet, was Control beim Start selbst abbricht.
    with tempfile.TemporaryDirectory() as ordner:
        for name, karten, zusatz, suchtext in (
                ("ruhendes KV", 1, ["--no-kv-grow"], "GPU KV cache"),
                ("zwei Karten", 2, [], "one card"),
        ):
            daten = config("/models/model.strata", cards=karten)
            daten["user_args"] = ["--parallel", "3", *zusatz]
            pfad = Path(ordner) / f"{name}.json"
            pfad.write_text(json.dumps(daten), encoding="utf-8")
            bericht = strata_io.start_check(str(pfad))
            regeln = [str(f.get("text") or "") for f in (bericht.get("prüfung") or [])
                      if f.get("punkt") == "regeln" and f.get("befund") == "fehler"]
            expect(findings, any(suchtext in text for text in regeln),
                   f"start_check meldet {name} nicht: {regeln}")
    return findings


def main() -> int:
    findings: list[str] = []
    probes = (
        catalog_and_locale_test, abi_constants_test, abi_test, config_keys_test,
        value_forms_test, peer_pool_test, auto_catalog_test, parallel_slots_test,
    )
    for probe in probes:
        try:
            findings.extend(probe())
        except Exception as exc:  # noqa: BLE001 - ein Prüfstück darf nicht still scheitern
            findings.append(f"{probe.__name__}: {type(exc).__name__}: {exc}")
    for finding in findings:
        print(f"  {finding}")
    print(f"NemoChonk-Optionen: {len(findings)} Funde")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
