#!/usr/bin/env python3
"""Prüft, was das „Anwenden" einer Option darf — ohne zu messen.

Vier Tests, die ersten drei am 20.12.2026 falsch:

  1. Eine Option, die nicht in der Config steht, sondern vom laufenden Server oder von der
     Anfrage kommt (`reasoning_effort`), wird beim Anwenden abgelehnt und nennt den Grund.
     Sie gehört in den Messplan, nicht in die Config-Übernahme.
  2. Die Optionsliste selbst sagt zu jeder Option, ob sie in die Config geschrieben werden kann.
  3. Ein Wert aus der festen Werteliste (zum Beispiel `dflash2` bei `drafting`) wird aktiert;
     bisher ist er an der Zahlumrechnung gescheitert.
   4. Ein gesetztes `--expert-profile` ohne `--expert-profile-save` bekommt beim Anwenden eine
      Save-Datei mit dem gleichen Namen daneben (#477); ein gesetztes Save-Flag bleibt.

Ein Modellstart geschieht dabei nicht. Geschrieben wird nur in eine Abschrift der Config.

Aufruf:  python3 check_apply_changes.py [mit_ordner]    (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).parent
REAL_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"


def _Import_prepare(with_folder: str | None) -> None:
    """Die Module der gewählten Fassung zuerst suchen, damit die Gegenprüfung helfen kann."""
    when = Path(with_folder).resolve() if with_folder else WURZEL
    sys.path.insert(0, str(when))


def _copy(directory: Path, name: str = "probe.json") -> Path:
    """Eine Abschrift der laufenden Config, damit die echte Datei unberührt bleibt."""
    target = directory / name
    shutil.copy2(REAL_CONFIG, target)
    return target


# --------------------------------------------------------------------------- 1. Live-Option gehört nicht in die Config


def base_option_goes_not_into_the_config() -> list[str]:
    """Nur die Klasse „pro Anfrage" hat keinen Platz in der Datei; die „sofort"-Optionen dagegen
    werden geschrieben (reasoning_effort oben in die Config, serve/server.py:10529 liest sie)."""
    import tuner

    with tempfile.TemporaryDirectory() as folder:
        path = _copy(Path(folder))
        answer = tuner.apply(str(path),
                                [{"name": "reasoning_effort", "klasse": "live", "wert": "high"},
                                 {"name": "sampling.temperature", "klasse": "live", "wert": "0.4"},
                                 {"name": "sampling.presence_penalty", "klasse": "server", "wert": "1.2"},
                                 {"name": "presence_penalty", "klasse": "anfrage", "wert": "1.2"}],
                                new_start=False)
        log = {e["name"]: str(e.get("erg", "")) for e in answer["protokoll"]}
        findings: list[str] = []
        if not log.get("reasoning_effort", "").startswith("set"):
            findings.append(f"reasoning_effort: {log.get('reasoning_effort')!r}")
        if not log.get("sampling.temperature", "").startswith("set"):
            findings.append(f"sampling.temperature: {log.get('sampling.temperature')!r}")
        if not log.get("sampling.presence_penalty", "").startswith("set"):
            findings.append(f"sampling.presence_penalty: {log.get('sampling.presence_penalty')!r}")
        if not log.get("presence_penalty", "").startswith("refused"):
            findings.append(f"presence_penalty (pro Anfrage) wird angenommen: {log.get('presence_penalty')!r}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("reasoning_effort") != "high":
            findings.append(f"reasoning_effort in der Datei: {data.get('reasoning_effort')!r}")
        if (data.get("sampling") or {}).get("temperature") != 0.4:
            findings.append(f"temperature im sampling-Block: {(data.get('sampling') or {}).get('temperature')!r}")
        if (data.get("sampling") or {}).get("presence_penalty") != 1.2:
            findings.append(f"presence_penalty im sampling-Block: {(data.get('sampling') or {}).get('presence_penalty')!r}")
        if "presence_penalty" in data:
            findings.append("presence_penalty steht in der Datei, obwohl es nur in der Anfrage steht")
        if sorted(data) != sorted(json.loads(path.read_text(encoding='utf-8'))):
            findings.append("die Abschrift hat nach dem Schreiben andere Schlüssel")
        return findings


# --------------------------------------------------------------------------- 2. die Liste kennt den Unterschied


def options_list_knows_the_apply() -> list[str]:
    import catalog

    for name, class_name, expects in (("reasoning_effort", "live", True),
                                   ("sampling.temperature", "live", True),
                                   ("sampling.presence_penalty", "server", True),
                                   ("presence_penalty", "anfrage", False),
                                   ("drafting", "server", True),
                                   ("--kv-grow", "engine", True)):
        opt = catalog.BY_NAME.get((name, class_name))
        if opt is None:
            return [f"{name} ({class_name}) steht nicht im Katalog"]
        if opt.to_dict().get("uebernehmbar") is not expects:
            return [f"{name} ({class_name}): uebernehmbar = {opt.to_dict().get('uebernehmbar')}, "
                    f"erwartet {expects}"]
    return []


# --------------------------------------------------------------------------- 3. Textwerte aus der Werteliste


def text_value_from_the_list() -> list[str]:
    import tuner

    findings: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        # der Config-Schlüssel drafting (Klasse server)
        path = _copy(Path(folder))
        answer = tuner.apply(str(path), [{"name": "drafting", "klasse": "server", "wert": "dflash2"}],
                                 new_start=False)
        erg = answer["protokoll"][0]
        if not str(erg.get("erg", "")).startswith("set"):
            findings.append(f"drafting=dflash2 abgelehnt: {erg.get('erg')}")
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("drafting") != "dflash2":
                findings.append(f"drafting steht in der Abschrift als {data.get('drafting')!r}")

        # ein Engine-Flag mit fester Werteliste
        path = _copy(Path(folder), "flag.json")
        answer = tuner.apply(str(path), [{"name": "--rope-scaling", "klasse": "engine", "wert": "linear"}],
                                 new_start=False)
        erg = answer["protokoll"][0]
        if not str(erg.get("erg", "")).startswith("set"):
            findings.append(f"--rope-scaling=linear abgelehnt: {erg.get('erg')}")
    return findings


def learned_save_file_next_to_profile() -> list[str]:
    """Ein gesetztes --expert-profile ohne --expert-profile-save bekommt beim Anwenden eine
    Save-Datei daneben (gleicher Name, -new vor der Endung); ein gesetztes Save-Flag bleibt,
    und ohne Profil entsteht kein Save-Flag. Die Datei selbst legt der Tuner nicht an."""
    import tuner

    findings: list[str] = []
    profil = "/tmp/expert-profile-40x256.bin"
    erwartet = "/tmp/expert-profile-40x256-new.bin"
    eigen = "/tmp/mein-cache.bin"

    def ohne(worte: list[str], flag: str) -> list[str]:
        out: list[str] = []
        i = 0
        while i < len(worte):
            if worte[i] == flag:
                i += 2
                continue
            out.append(worte[i])
            i += 1
        return out

    def abschrift(folder: Path, name: str, *, profil_set: bool, save_set: bool) -> Path:
        path = _copy(folder, name)
        data = json.loads(path.read_text(encoding="utf-8"))
        for liste in ("args", "user_args"):
            worte = list(data.get(liste) or [])
            if not profil_set:
                worte = ohne(worte, "--expert-profile")
            if not save_set:
                worte = ohne(worte, "--expert-profile-save")
            data[liste] = worte
        if profil_set:
            data["user_args"] = ohne(data["user_args"], "--expert-profile") + ["--expert-profile", profil]
        if save_set:
            data["user_args"] = ohne(data["user_args"], "--expert-profile-save") + \
                ["--expert-profile-save", eigen]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def save_wert(path: Path) -> object:
        data = json.loads(path.read_text(encoding="utf-8"))
        worte = data.get("user_args") or []
        return worte[worte.index("--expert-profile-save") + 1] if "--expert-profile-save" in worte else None

    with tempfile.TemporaryDirectory() as folder:
        # A: Profil gesetzt, kein Save-Flag -> abgeleitete Save-Datei daneben.
        path = abschrift(Path(folder), "a.json", profil_set=True, save_set=False)
        tuner.apply(str(path), [{"name": "sampling.temperature", "klasse": "live", "wert": "0.4"}],
                    new_start=False)
        if save_wert(path) != erwartet:
            findings.append(f"A: Save-Datei {save_wert(path)!r}, erwartet {erwartet!r}")
        # B: ein gesetztes Save-Flag gewinnt und bleibt stehen.
        path = abschrift(Path(folder), "b.json", profil_set=True, save_set=True)
        tuner.apply(str(path), [{"name": "sampling.temperature", "klasse": "live", "wert": "0.4"}],
                    new_start=False)
        if save_wert(path) != eigen:
            findings.append(f"B: gesetztes Save-Flag wurde überschrieben: {save_wert(path)!r}")
        # C: kein Profil, kein Save-Flag -> es entsteht nichts.
        path = abschrift(Path(folder), "c.json", profil_set=False, save_set=False)
        tuner.apply(str(path), [{"name": "sampling.temperature", "klasse": "live", "wert": "0.4"}],
                    new_start=False)
        if save_wert(path) is not None:
            findings.append(f"C: ohne Profil entstand {save_wert(path)!r}")
    return findings


def empty_field_removes_the_option() -> list[str]:
    """Ein leeres Eingabefeld meint „diese Option entfernen".

    Benutzer (28.12.2026): ein vertippter Pfad ließ sich nie ganz löschen — das Feld leer zu
    machen war abgelehnt. Der Helfer nimmt einen leeren Wert jetzt als Entfernung: der Schalter
    fällt aus args **und** user_args, und das Protokoll sagt „removed". Der Snapshot
    args_written behält ihn: strata_control/user_args.py, capture liest das Verschwinden aus
    args ausdrücklich als Handentfernung, sonst würde Control die Flag wieder einsetzen.
    """
    import strata_io
    import tuner

    findings: list[str] = []
    with tempfile.TemporaryDirectory() as ordner:
        path = _copy(Path(ordner), "leer.json")
        grund = json.loads(path.read_text(encoding="utf-8"))
        if "--expert-profile" not in (grund.get("args") or []):
            return []                      # die Vorlage dieser Prüfung braucht den Schalter
        data = dict(grund)
        data["user_args"] = [t for g in strata_io.groups(grund.get("user_args") or [])
                             if g and g[0] != "--expert-profile-save" for t in g]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        antwort = tuner.apply(str(path), [{"name": "--expert-profile", "klasse": "engine",
                                                "wert": None}], new_start=False)
        erg = antwort["protokoll"][0]
        if not str(erg.get("erg", "")).startswith("removed"):
            findings.append(f"leeres Feld meldet nicht entfernt: {erg.get('erg')!r}")
        neu = json.loads(path.read_text(encoding="utf-8"))
        for liste in ("args", "user_args"):
            if "--expert-profile" in (neu.get(liste) or []):
                findings.append(f"{liste} nennt den Schalter noch")
        if "--expert-profile" not in (neu.get("args_written") or []):
            findings.append("args_written verlor den Schalter — Control deutet die Entfernung "
                            "sonst als Standard, nicht als Handentfernung")
        if "--expert-profile-save" in (neu.get("user_args") or []):
            findings.append("ohne Profil entstand ein Save-Flag")

        # Die Start-Schalter bleiben stehen: ein leeres Feld dürfte sie entfernen, dann fährt die
        # Engine nicht mehr (Benutzer, 28.12.2026: „idiotensicher").
        for schutz in ("--model", "--pack", "--native", "--ple-gguf", "--gpus"):
            if strata_io.remove_value(dict(grund), schutz):
                findings.append(f"{schutz} ließ sich über ein leeres Feld entfernen")
        # Auch über den Helfer: die Flag bleibt in args stehen und das Protokoll lehnt ab.
        path = _copy(Path(ordner), "schutz.json")
        grund = json.loads(path.read_text(encoding="utf-8"))
        grund["args"] = list(grund.get("args") or []) + ["--gpus", "2"]
        grund["args_written"] = list(grund.get("args_written") or []) + ["--gpus", "2"]
        path.write_text(json.dumps(grund, ensure_ascii=False), encoding="utf-8")
        antwort = tuner.apply(str(path), [{"name": "--gpus", "klasse": "engine", "wert": None}],
                              new_start=False)
        erg = antwort["protokoll"][0]
        if "refused" not in str(erg.get("erg", "")):
            findings.append(f"--gpus ohne Wert meldet nicht abgelehnt: {erg.get('erg')!r}")
        neu = json.loads(path.read_text(encoding="utf-8"))
        if "--gpus" not in (neu.get("args") or []):
            findings.append("--gpus fiel trotz Sperre aus args")
    return findings


def setting_replaces_the_old_group() -> list[str]:
    """Beim Setzen einer Flag darf ihr alter Wert nicht als zweiter Wert in args stehen bleiben.

    Benutzer (28.12.2026): eine geänderte Option fiel in user_args, die alte Gruppe blieb in
    args stehen — der Check meldete „engine rules: the same flag stands twice with different
    values — --adapt-decay: 0.75 / 0.85". Nach dem Anwenden soll die Flag genau einmal mit dem
    neuen Wert dastehen, und der Snapshot args_written soll die Gruppe verlieren: Control
    deutete sie sonst als Handentfernung und verwürfe den neuen Wert (strata_control/user_args.py).
    """
    import strata_io
    import tuner

    findings: list[str] = []
    with tempfile.TemporaryDirectory() as ordner:
        path = _copy(Path(ordner), "doppel.json")
        grund = json.loads(path.read_text(encoding="utf-8"))
        # Die Flag steht mit altem Wert in args und im Snapshot, nicht in user_args.
        for schluessel in ("args", "args_written"):
            grund[schluessel] = list(grund.get(schluessel) or []) + ["--rope-scaling", "1.02"]
        path.write_text(json.dumps(grund, ensure_ascii=False), encoding="utf-8")
        antwort = tuner.apply(str(path), [{"name": "--rope-scaling", "klasse": "engine",
                                                "wert": "linear"}], new_start=False)
        erg = antwort["protokoll"][0]
        if not str(erg.get("erg", "")).startswith("set"):
            findings.append(f"--rope-scaling=linear abgelehnt: {erg.get('erg')!r}")
        neu = json.loads(path.read_text(encoding="utf-8"))
        doppelt = strata_io._flag_dopplungen(neu)
        if doppelt:
            findings.append(f"die Flag steht weiterhin doppelt: {doppelt}")
        if "1.02" in (neu.get("args") or []):
            findings.append("der alte Wert steht noch in args")
        if strata_io.arguments(neu).get("--rope-scaling") != "linear":
            findings.append(f"in der Datei steht: {strata_io.arguments(neu).get('--rope-scaling')!r}")
        if "--rope-scaling" in (neu.get("args_written") or []):
            findings.append("args_written behielt die Gruppe — Control würfe den neuen Wert "
                            "beim nächsten Start weg")
    return findings


def main() -> int:
    _Import_prepare(sys.argv[1] if len(sys.argv) > 1 else None)
    findings = 0
    for nam, probe in (("Grund-Option nicht in die Config", base_option_goes_not_into_the_config),
                       ("Liste kennt Übernahme", options_list_knows_the_apply),
                       ("Textwert aus der Werteliste", text_value_from_the_list),
                       ("Save-Datei neben dem Profil", learned_save_file_next_to_profile),
                       ("leeres Feld entfernt die Option", empty_field_removes_the_option),
                       ("Setzen ersetzt die alte args-Gruppe", setting_replaces_the_old_group)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError, KeyError, TypeError) as exc:
            print(f"  {nam}: {exc}")
            findings += 1
            continue
        if fehl:
            for reason in fehl:
                print(f"  {nam}: {reason}")
            findings += 1
        else:
            print(f"  {nam}: in Ordnung")
    print(f"Funde: {findings}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
