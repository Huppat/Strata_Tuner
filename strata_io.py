"""Alles, was Strata auf dieser Maschine ausmacht: Configs finden, lesen, schreiben, Engine anhalten
und wieder starten, und dem laufenden Server etwas befehlen.

Die Laufzeit-Konfiguration (strata-<name>.json) kennt zwei Argument-Listen:

  "args"        das, was Setup oder App geschrieben haben
  "user_args"   die Optionen, die von Hand gesetzt wurden und bei jedem Start obendrauf kommen

Dieses Modul schreibt immer in user_args und ersetzt dort nur die Gruppe desselben Schalters.
Das ist dieselbe Regel, die Strata selbst seit #3216 benutzt; sie verhindert, dass eine von Hand
gesetzte Option beim nächsten Neuaufbau verschwindet. Vor jedem Schreiben bleibt die alte Datei als
.vor-tuner erhalten.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HOME = Path.home()

#: Die Stellen, an denen Strata Teile derselben Konfiguration ablegt. Eine Konfiguration trägt
#: ihren Slug in allen Ordnern gleich: launch-presets/iq3_s-324k-dflash2.json und
#: state/strata/launch/iq3_s-324k-dflash2.json gehören zum selben Startvorgang.
VORGABEN_ORDNER = HOME / ".config/strata/launch-presets"        # gespeicherte Startvorgaben
LAUF_ORDNER = HOME / ".local/state/strata/launch"               # Lauf-Config: args und user_args
INSTALL_ORDNER = HOME / ".local/share/strata/install"           # Modellinstallation (App-Weg)
PROFIL_ORDNER = HOME / ".config/strata/profiles"                # Serving-Profile (host, port)
TUNING_ORDNER = HOME / ".config/strata/presets"                 # Ergebnisse von strata tune
ENGINE_ROOT = HOME / ".local/share/strata/components/engine"
TERMINAL_ROOT = HOME / ".local/share/strata/terminal"

#: Optionen, die mehr als einen Wert brauchen (--control-vector-layer-range 4 44)
MEHRWERT = {"--control-vector-layer-range": 2}
#: Optionen ohne Wert (da = an, weg = aus)
BOOLEAN = frozenset({
    "--kv-grow", "--no-kv-grow", "--trim-stage-weights", "--no-host-worker", "--no-pool", "--mmap-experts",
    "--resident-experts", "--prompt-cache-tail", "--vram-elastic", "--split-skip-if-fits",
    "--resident-cpu-experts", "--no-hit-poke", "--expert-cache-per-layer", "--batch-mtp", "--vision",
    "--vram-elastic", "--session-save-reclaim", "--prompt-cache-spread", "--prefill-head-alias",
    "--deterministic", "--greedy", "--stats", "--stage-timing", "--gpu-only-full", "--graph-only",
    "--no-capture", "--sync-every-layer", "--serve", "--no-ple-prefetch", "--no-prefill-borrow",
    "--no-fused-gr", "--no-token-graph", "--shared-late", "--keep-canonical", "--no-ple",
})


# --------------------------------------------------------------------------- finden

def _zeit(pfad: Path) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(pfad.stat().st_mtime))


def _zeitwert(text: str) -> float:
    """Aus „2026-12-20 03:02“ eine Zahl zum Sortieren; ohne Angabe ganz nach hinten."""
    for muster in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %Hh", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime((text or "")[:19], muster))
        except ValueError:
            continue
    return 0.0


def _lesbar(pfad: Path) -> bool:
    """Ja für eine Datei, die zu einer Konfiguration gehört; nein für Backups, Kopien,
    Nebendateien und Fremdordner."""
    name = pfad.name
    if pfad.suffix != ".json" or name.startswith("."):
        return False
    if ".bak" in name or ".vor-" in name:
        return False
    if name.endswith((".choices.json", ".tune.json")) or name in {"active.json", "history.jsonl"}:
        return False
    if "shared-settings" in name:
        return False
    if "kopie" in name.lower() or "copy" in name.lower():
        return False
    if "moe-mtp" in pfad.parts:
        return False
    return True


def _laden(pfad: Path) -> dict[str, Any]:
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def _terminal_json(zusatz: list[str], timeout: int = 120) -> dict[str, Any]:
    """Das Wörterbuch, das das Terminal auf diese Befehle antwortet; leer, wenn keines kommt.

    Das Terminal meldet erst Text und dann die JSON-Zeile, deshalb zählt die erste Zeile, die mit
    einer Klammer anfängt. Diese Datei wird nicht über `_ausfuehren` gelesen: das kürzt die Ausgabe
    auf die letzten Zeichen, und eine abgeschnittene Modell-Liste wäre ein halbes JSON."""
    try:
        proc = subprocess.run(strata_befehl() + zusatz, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return {}
    for zeile in (proc.stdout or "").splitlines():
        zeile = zeile.strip()
        if zeile.startswith("{"):
            try:
                daten = json.loads(zeile)
            except ValueError:
                continue
            if isinstance(daten, dict):
                return daten
    return {}


def modell_registry() -> list[dict[str, Any]]:
    """Die Modellinstallationen, wie Strata sie selbst meldet: `id`, `name`, `source_config`,
    `component_status`.

    Die Registry entscheidet, welche Installationsdatei zu einem Modell gehört. Ein Vergleich der
    Modellpfade greift daneben: `strata-iq3_xxs.json` und `strata-iq3_xxs Kopie.json` zeigen auf
    verschiedene Mounts, und nur die Registry kennt die maßgebliche Datei."""
    return [m for m in (_terminal_json(["models", "list", "--output", "json"]).get("models") or [])
            if isinstance(m, dict)]


def _familie(modell: str) -> str:
    """Der Familienname aus dem Modellnamen: qwen3.8-flash-next-iq3_s → qwen3.8,
    qwen4-35b-a3b-ultra → qwen4-35b-a3b."""
    treffer = re.match(r"(qwen\d+(?:\.\d+)?(?:-\d+b-a\d+b)?|nemochonk|inkling[-\w]*)", modell or "")
    return treffer.group(1) if treffer else ""


def konfigurationen(zusaetzliche: list[str] | None = None) -> list[dict[str, Any]]:
    """Die Konfigurationen dieser Installation: eine pro gespeicherter Startvorgabe.

    Strata verteilt eine Konfiguration auf bis zu fünf Dateien in vier Ordnern. Diese Funktion
    sucht sie zusammen und meldet daraus genau einen Eintrag. Der Pfad des Eintrags ist die
    Lauf-Config, denn nur sie enthält `args` und `user_args`, die der Tuner schreibt; die übrigen
    Dateien stehen unter `dateien` daneben.

    Was nicht zur Standardkonfiguration gehört, bleibt weg: Backups und .vor-Dateien, Kopien,
    Läufe ohne gespeicherten Startvorgang, Fremdordner und die Tuning-Vorlagen.

    `zusaetzliche` sind Ordner, die der Nutzer über die Dateiauswahl hinzugnommen hat; ihre Dateien
    kommen als eigene Punkte dazu, damit eine frei gewählte Config weiter ladinbar bleibt.
    """
    registry = {str(m.get("name") or ""): m for m in modell_registry() if m.get("name")}
    laufende = {str(l.get("config") or "") for l in lauf_info()}

    vorgaben: dict[str, dict[str, Any]] = {}
    if VORGABEN_ORDNER.is_dir():
        for p in sorted(VORGABEN_ORDNER.glob("*.json")):
            if _lesbar(p):
                vorgaben[p.stem] = _laden(p)

    laufe: dict[str, dict[str, Any]] = {}
    if LAUF_ORDNER.is_dir():
        for p in sorted(LAUF_ORDNER.glob("*.json")):
            if not _lesbar(p):
                continue
            daten = _laden(p)
            if "args" in daten:
                laufe[p.stem] = daten

    aus: list[dict[str, Any]] = []
    benutzt: set[str] = set()        # Modellnamen, die schon einer Konfiguration gehören

    def aufbau(slug: str, vorgabe: dict | None, lauf: dict | None, quelle: Path | None,
               art: str, hinweis: str = "") -> dict[str, Any]:
        """Ein Eintrag: die Dateien derselben Konfiguration beisammen, die Lauf-Config als Pfad."""
        modell = str((lauf or {}).get("model_name") or "")
        grund = registry.get(modell)
        if not grund and quelle is not None:
            # Eine Modellinstallation hat keine Lauf-Config: die Registry-Grundlage über den Pfad finden.
            grund = next((m for m in registry.values()
                          if str(m.get("source_config") or "") == str(quelle)), None)
        if grund:
            benutzt.add(str(grund.get("name") or ""))
        dateien: dict[str, str] = {}
        if lauf is not None and quelle is not None:
            dateien["Lauf-Config"] = str(quelle)
        vorgaben_pfad = VORGABEN_ORDNER / f"{slug}.json"
        if slug in vorgaben:
            dateien["Startvorgabe"] = str(vorgaben_pfad)
        werte = LAUF_ORDNER / f"{slug}.choices.json"
        if werte.is_file():
            dateien["gewählte Werte"] = str(werte)
        profil = PROFIL_ORDNER / f"launch-{slug}.json"
        if profil.is_file():
            dateien["Serving-Profil"] = str(profil)
        if grund and grund.get("source_config"):
            installation = Path(str(grund["source_config"]))
            dateien["Modellinstallation"] = str(installation)
            skript = INSTALL_ORDNER / f"run-{installation.stem.removeprefix('strata-')}.sh"
            if skript.is_file():
                dateien["Startskript"] = str(skript)
        tuning: dict[str, Any] = {}
        kennung = str((vorgabe or {}).get("tuned_preset") or "")
        if kennung:
            tuning_pfad = TUNING_ORDNER / f"{kennung}.json"
            if tuning_pfad.is_file():
                ergebnis = _laden(tuning_pfad)
                dateien["Tuning-Ergebnis"] = str(tuning_pfad)
                tuning = {"name": str(ergebnis.get("name") or kennung),
                          "gewinn": (ergebnis.get("measured") or {}).get("gain_decode_pct"),
                          "seit": str(ergebnis.get("created") or "")[:16]}
        return {
            "slug": slug,
            "pfad": str(quelle) if quelle else "",
            "art": art,
            "anzeige": str((vorgabe or {}).get("name") or slug),
            "modell": modell or str((vorgabe or {}).get("model") or ""),
            "familie": str((vorgabe or {}).get("family") or _familie(modell)),
            "modell_zustand": str((grund or {}).get("component_status") or ""),
            "port": (lauf or {}).get("port") or (vorgabe or {}).get("port"),
            "laeuft": bool(quelle) and str(quelle) in laufende,
            "schreibbar": quelle is not None and quelle.is_file() and "args" in _laden(quelle),
            "geaendert": _zeit(quelle) if quelle and quelle.is_file() else "",
            "zuletzt": str((vorgabe or {}).get("last_used") or "")[:16],
            "dateien": dateien,
            "tuning": tuning,
            "hinweis": hinweis,
        }

    for slug, vorgabe in vorgaben.items():
        lauf_pfad = LAUF_ORDNER / f"{slug}.json"
        vorgaben_pfad = VORGABEN_ORDNER / f"{slug}.json"
        lauf = laufe.get(slug)
        aus.append(aufbau(slug, vorgabe, lauf, lauf_pfad if lauf else vorgaben_pfad, "startvorgabe",
                          "" if lauf else "diese Startvorgabe wurde noch nie gestartet; die "
                                          "Lauf-Config legt Strata beim ersten Start an"))

    # Läufe ohne gespeicherte Startvorgabe: nur behalten, wenn ihr Modell sonst nirgends vorkommt.
    # Sonst wäre es ein alter Lauf genau derselben Konfiguration, die oben schon steht.
    for slug, lauf in laufe.items():
        if slug in vorgaben:
            continue
        modell = str(lauf.get("model_name") or "")
        if not modell or modell not in registry or modell in benutzt:
            continue
        aus.append(aufbau(slug, None, lauf, LAUF_ORDNER / f"{slug}.json", "lauf",
                          "nicht als Startvorgabe gespeichert"))

    # Modelle, die nie gestartet wurden: über ihre Installations-Config zu erreichen. Die
    # unvollständigen unter ihnen (qwen4, qwen4-test) sind alte Eigenanlegen und bleiben weg.
    for name, grund in registry.items():
        if name in benutzt or str(grund.get("component_status")) == "missing_or_invalid":
            continue
        installation = Path(str(grund.get("source_config") or ""))
        if not installation.is_file():
            continue
        eintrag = aufbau(installation.stem, None, None, installation, "modell",
                         "kein Startvorgang: diese Modellinstallation wurde nie gestartet")
        eintrag["anzeige"] = name                 # der Name der Registry, nicht der Dateiname
        eintrag["modell"] = name
        eintrag["familie"] = _familie(name)
        aus.append(eintrag)

    # Frei hinzugewählte Ordner: ihre Configs bleiben ladinbar, soweit sie nicht schon dabei sind.
    bekannt = {e["pfad"] for e in aus}
    for ordner in (zusaetzliche or []):
        d = Path(ordner)
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.json")):
            if not _lesbar(p) or str(p) in bekannt or "args" not in _laden(p):
                continue
            bekannt.add(str(p))
            aus.append(aufbau(p.stem, None, _laden(p), p, "zusatz",
                              "außerhalb der bekannten Ordner hinzugewählt"))

    aus.sort(key=lambda e: (not e["laeuft"], -_zeitwert(e["zuletzt"] or e["geaendert"]),
                            e["anzeige"].lower()))
    return aus


def lies_config(pfad: str | Path) -> dict[str, Any]:
    p = Path(pfad)
    daten = json.loads(p.read_text(encoding="utf-8"))
    daten["_pfad"] = str(p)
    return daten


def config_fuer_name(name: str) -> str:
    """Die Lauf-Config zu einem Startvorgang-Namen, oder „“ wenn es sie nicht gibt.

    Ein Messlauf trägt nur den Namen der Config; über ihn lässt sich die Datei wiederfinden, die der
    Lauf beim Anwenden brauchen würde."""
    if not name or not re.fullmatch(r"[A-Za-z0-9._-]+", str(name)):
        return ""
    p = LAUF_ORDNER / f"{name}.json"
    return str(p) if p.is_file() else ""


def argumente(daten: dict[str, Any]) -> dict[str, str]:
    """args und user_args zu einer Flag-Zuordnung; user_args gewinnt. Eine Boolean-Flag ohne Wert
    steht als leerer String drin, eine Flag mit Wert mit ihren (einzelnen oder mehreren) Werten."""
    out: dict[str, str] = {}
    for liste in (daten.get("args") or [], daten.get("user_args") or []):
        i = 0
        while i < len(liste):
            tok = str(liste[i])
            if tok.startswith("--"):
                werte: list[str] = []
                if tok not in BOOLEAN:
                    erlaubt = MEHRWERT.get(tok, 1)
                    n = 1
                    while n <= erlaubt and i + n < len(liste) and not str(liste[i + n]).startswith("--"):
                        werte.append(str(liste[i + n]))
                        n += 1
                out[tok] = " ".join(werte)
            i += 1
    return out


def umgebung(daten: dict[str, Any]) -> dict[str, str]:
    env = daten.get("env")
    return {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}


# --------------------------------------------------------------------------- schreiben

def gruppen(liste: Any) -> list[list[str]]:
    """Eine Argumentliste in Gruppen teilen: eine Option und die Werte dahinter (bis zur nächsten Option)."""
    out: list[list[str]] = []
    for a in liste if isinstance(liste, list) else []:
        a = str(a)
        if a.startswith("--") or not out:
            out.append([a])
        else:
            out[-1].append(a)
    return out


def setze(daten: dict[str, Any], flag: str, wert: Any) -> None:
    """Eine Option in user_args setzen (None oder False: entfernen). Nur ihre eigene Gruppe wird ersetzt."""
    grp = [g for g in gruppen(daten.get("user_args") or []) if g and g[0] != flag]
    if wert is not None and wert is not False:
        neue = [flag]
        if wert is not True and flag not in BOOLEAN:
            teile = [str(v) for v in wert] if isinstance(wert, (list, tuple)) else \
                [t for t in re.split(r"[,;\s]+", str(wert)) if t]
            n = MEHRWERT.get(flag, 1)
            neue.extend((teile[:n] if n > 1 else teile[:1]))
        grp.append(neue)
    daten["user_args"] = [t for g in grp for t in g]


def setze_entwurf(daten: dict[str, Any], wert: Any) -> bool:
    """Den Entwurf über den Config-Schlüssel „drafting“ schreiben.

    Der Schlüssel ist die Quelle: Control baut aus ihm beim Start --draft, --draft-model und
    --draft-fallback (serve/qwen4_kind.py; die Modi-Wörter in strata_control/drafting.py:46). Das
    Engine-Flag --draft zu setzen wäre vergeblich, weil beim nächsten Start wieder der Schlüssel
    gewinnt. Ein altes Flag wird dabei entfernt. Wahr zurück heißt: geschrieben ist der Schlüssel;
    nennt diese Config ihn nicht, bleibt nur das Flag."""
    if not daten.get("drafting") and "drafting" not in daten:
        return False
    daten["drafting"] = "off" if wert in (None, False, "", "aus") else str(wert)
    setze(daten, "--draft", None)
    return True


def setze_env(daten: dict[str, Any], name: str, wert: Any) -> None:
    """Eine Umgebungsvariable der Engine in die Config schreiben (None oder False: entfernen).

    Die Engine schaltet ihre eigenen Tempowege ueber Umgebungsvariaben; der mitgelieferte Tuner
    nennt sie in seiner Optionstabelle genauso wie ihre Schalter."""
    umgebung = dict(daten.get("env") or {})
    if wert is None or wert is False:
        umgebung.pop(name, None)
    else:
        umgebung[name] = str(wert)
    daten["env"] = umgebung


# Die Felder, die eine Anfrage selbst nennen kann; `max_tokens` nicht: die Messung setzt sie selbst.
ANFRAGE_FELDER = ("temperature", "top_p", "top_k", "min_p", "seed",
                  "reasoning_effort", "reasoning_budget_tokens")


def anfrage_vorgaben(daten: dict[str, Any]) -> dict[str, Any]:
    """Was eine Messanfrage nennen muss, damit sie misst, was eingestellt ist.

    Die Config-Datei nennt die Wort-Auswahl im `sampling`-Block und die Denkschlüssel
    `reasoning_effort` und `reasoning_budget_tokens` (serve/runconfig.py::EDITABLE); die Datei
    `<Name>.shared-settings.json` daneben nennt dasselbe für den laufenden Server, weil
    `POST /settings` dorthin schreibt. Beides kommt in die Anfrage, die Datei zuerst als Grund und
    dann ihre Werte darüber: die Anfrage gewinnt gegen beide (serve/server.py:5187
    `reasoning_budget`, serve/server_parts/http_api.py `sampling_defaults_from_config`)."""
    vorgaben: dict[str, Any] = {}
    block = daten.get("sampling")
    if isinstance(block, dict):
        vorgaben.update({k: v for k, v in block.items() if k in ANFRAGE_FELDER and v is not None})
    vorgaben.update({k: daten[k] for k in ANFRAGE_FELDER if daten.get(k) is not None})
    chat = lies_chat_vorgaben(str(daten.get("_pfad") or ""))
    vorgaben.update({k: v for k, v in chat.items() if k in ANFRAGE_FELDER and v is not None})
    return vorgaben


def lies_chat_vorgaben(config_pfad: str) -> dict[str, Any]:
    """Die Chat-Vorgaben neben der Config-Datei: `<Name>.shared-settings.json`.

    `POST /settings` schreibt dorthin, und der Server liest die Datei beim nächsten Start wieder
    (serve/server_parts/http_api.py `load_shared_settings`, Zeile 336). Was hier steht, ist also die
    Einstellung des laufenden Servers — für `reasoning_effort` und die Wort-Auswahl ist sie die
    einzige Stelle, die beim Lauf zählt. Fehlt die Datei, kommt ein leeres Wörterbuch."""
    wenn = str(config_pfad or "")
    if not wenn:
        return {}
    pfad = Path(wenn)
    neben = pfad.with_name(pfad.stem + ".shared-settings.json")
    if not neben.is_file():
        return {}
    try:
        inhalt = json.loads(neben.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}
    return inhalt if isinstance(inhalt, dict) else {}


def zahl_wert(wert: Any) -> Any:
    """Zahlen aus dem Bildschirm als Zahlen, nicht als Text.

    Der Bildschirm meldet jede Eingabe als Text; den Server und die Config-Regeln (serve/runconfig.py
    `_number`, serve/server_parts/http_api.py:396) kümmern Zahlen. Ohne diese Umrechnung lehnt der
    Server `top_p: 0 < top_p <= 1` ab. Alles, was nicht wie eine Zahl aussieht, bleibt unangetastet."""
    if not isinstance(wert, str):
        return wert
    teile = wert.strip().replace(",", ".")
    if re.fullmatch(r"[-+]?\d+", teile):
        return int(teile)
    if re.fullmatch(r"[-+]?\d*\.\d+", teile):
        return float(teile)
    return wert


def setze_config(daten: dict[str, Any], name: str, wert: Any) -> None:
    """Einen Schlüssel der Laufzeit-Konfiguration setzen (None: entfernen).

    Diese Schlüssel stehen oben in der Config, nicht in user_args — der Arbeiter liest sie beim Start.
    `sampling.` steht im Unterblock, ein Schalter als „an“/„aus“ wird zu True/False."""
    if wert is None:
        daten.pop(name, None)
        return
    if isinstance(wert, str) and wert.strip().lower() in {"an", "wahr", "ja", "true"}:
        wert = True
    elif isinstance(wert, str) and wert.strip().lower() in {"aus", "falsch", "nein", "false"}:
        wert = False
    else:
        wert = zahl_wert(wert)
    if name.startswith("sampling."):
        block = daten.setdefault("sampling", {})
        if isinstance(block, dict):
            block[name.split(".", 1)[1]] = wert
        return
    daten[name] = wert


def schreibe_config(daten: dict[str, Any], *, sicherung: bool = True) -> str:
    """Die Config zurück schreiben; die alte Datei bleibt als .vor-tuner erhalten."""
    pfad = Path(daten["_pfad"])
    if sicherung and pfad.is_file():
        shutil.copy2(pfad, pfad.with_name(pfad.name + ".vor-tuner"))
    sauber = {k: v for k, v in daten.items() if not k.startswith("_")}
    tmp = pfad.with_name(pfad.name + ".tmp-tuner")
    tmp.write_text(json.dumps(sauber, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, pfad)
    return str(pfad)


# --------------------------------------------------------------------------- Engine und Lauf

def engine_info(daten: dict[str, Any]) -> dict[str, Any]:
    """Woher die Engine kommt, welche Version, welches Backend und ob das Bildprogramm dabei ist."""
    exe = str(daten.get("exe") or "")
    pfad = ""
    if exe.startswith("component:"):
        for build in sorted(ENGINE_ROOT.glob("*"), reverse=True) if ENGINE_ROOT.is_dir() else []:
            kandidat = build / "strata"
            if "dsv41" in exe and (build / "strata-dsv41").is_file():
                kandidat = build / "strata-dsv41"
            if kandidat.is_file():
                pfad = str(kandidat)
                break
    elif exe and Path(exe).is_file():
        pfad = exe
    version = ""
    backend = ""
    if pfad:
        version = Path(pfad).parent.name
        m = re.search(r"-(cuda|hip|sycl|metal)-", version) or re.search(r"-(cuda|hip|sycl|metal)", version)
        backend = (m.group(1) if m else "")
    familie = "dsv41" if ("dsv41" in exe or "dsv41" in Path(pfad).name or "deepseek" in str(daten.get("model_name", "")).lower()) else "qwen"
    args = argumente(daten)
    return {"pfad": pfad, "version": version, "backend": backend, "familie": familie,
            "vision_programm": bool(daten.get("vision")), "args": args, "env": umgebung(daten)}


def flags_der_engine(pfad: str) -> frozenset[str]:
    """Die Flags, die diese Engine annimmt. Der Hilfetext bricht bei der Qwen-Engine mit einem
    Segfault ab und nennt längst nicht alles, deshalb wird er mit der Inventur aus dem Quelltext
    zusammengeführt, wenn sie vorhanden ist."""
    aus_hilfe: set[str] = set()
    if pfad and Path(pfad).is_file():
        try:
            proc = subprocess.run([pfad, "--help"], capture_output=True, text=True, timeout=30)
            text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
            aus_hilfe = set(re.findall(r"^\s+(--[a-z0-9-]+)", text, re.MULTILINE))
        except (OSError, subprocess.SubprocessError):
            aus_hilfe = set()
    inventur = Path(__file__).resolve().parent / "data" / "inventur.json"
    extra: set[str] = set()
    if inventur.is_file():
        try:
            daten = json.loads(inventur.read_text(encoding="utf-8"))
            for art in ("qwen", "dsv41"):
                for flag, e in (daten.get(art) or {}).items():
                    if e.get("accepted_by_source"):
                        extra.add(flag)
        except (OSError, ValueError):
            extra = set()
    return frozenset(aus_hilfe | extra) if (aus_hilfe or extra) else frozenset()


def lauf_info() -> list[dict[str, Any]]:
    """Was gerade dient: über das Terminal, damit Adresse und Port stimmen.

    Dient ein Modell, das der Tuner selbst gestartet hat (nach einem Messlauf mit „übernehmen“),
    kennt das Terminal nichts davon. Dann wird der Port der Config direkt gefragt."""
    cmd = strata_befehl() + ["launch", "--status", "--output", "json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return []
    for zeile in (proc.stdout or "").splitlines():
        zeile = zeile.strip()
        if zeile.startswith("{"):
            try:
                daten = json.loads(zeile)
            except ValueError:
                continue
            laufende = daten.get("running") or []
            for l in laufende:
                l.setdefault("profil_ordner", str(HOME / ".local/state/strata/launch"))
            if laufende:
                return laufende
            break
    return eigene_laeufe()


def eigene_laeufe() -> list[dict[str, Any]]:
    """Die Ports, auf denen Strata-Modelle dienen — direkt gefragt.

    Auf diesem Rechner dient jedes Modell auf Port 8080, deshalb werden die Ports der bekannten
    Configs nur gesammelt und jeder einmal gefragt; welche Config dort gerade läuft, ist damit nicht
    gesagt und wird auch nicht behauptet. Der Name kommt aus der Config (`model_name`), damit der
    Bildschirm das Modell nennt und nicht zweimal den Port.
    """
    out: list[dict[str, Any]] = []
    halter: dict[int, tuple[str, str]] = {}
    for d in (LAUF_ORDNER, INSTALL_ORDNER):
        if not d.is_dir():
            continue
        for p in d.glob("*.json"):
            if not _lesbar(p) or p.name.endswith(".choices.json"):
                continue
            try:
                daten = _laden(p)
                port = int(daten.get("port") or 0)
            except (TypeError, ValueError):
                continue
            if port and port not in halter:
                halter[port] = (str(daten.get("model_name") or p.stem), p.stem)
    for port in sorted(p for p in halter if p):
        code, _ = frage(port, "/health", timeout=1.5)
        if code == 200:
            name, slug = halter[port]
            out.append({"name": name, "profile": slug, "state": "ready", "port": port,
                        "url": url(port), "config": None, "von": "nicht von strata launch gestartet"})
    return out


def strata_befehl() -> list[str]:
    """Den Terminal-Befehl finden: das eingetragene `strata`, sonst das kopierte Terminal unter ~/.local/share."""
    for ordner in (HOME / ".local/bin", HOME / ".local/share/strata/terminal/current"):
        p = ordner / "strata"
        if p.is_file() and os.access(p, os.X_OK):
            return [str(p)]
        p = ordner / "strata.py"
        if p.is_file():
            return [sys.executable, str(p)]
    for d in sorted(TERMINAL_ROOT.glob("*"), reverse=True) if TERMINAL_ROOT.is_dir() else []:
        p = d / "strata.py"
        if p.is_file():
            return [sys.executable, str(p)]
    return ["strata"]


def stop(profil: str | None = None) -> dict[str, Any]:
    if pruefung_sichert():
        raise PortBelegtError("ein Prüfstück darf das laufende Modell nicht anhalten; für eine "
                              "echte Prüfung die Variable STRATA_TUNER_PRUEFUNG absetzen")
    cmd = strata_befehl() + ["launch", "--stop"]
    if profil:
        cmd += ["--preset", profil]
    return _ausfuehren(cmd)


def pgrep_server_argv(port: int) -> list[str]:
    """Der pgrep-Befehl, der einen Strata-Server auf diesem Port findet.

    Der Strich `--` vor dem Muster ist nötig: ein Muster, das mit `--port` anfängt, gilt pgrep sonst
    als eigene Option und der Suchlauf meldet nichts zurück (so geschehen am 21.12.2026, 00:36 Uhr,
    als der Tuner das laufende Modell des Terminals nicht fand)."""
    return ["pgrep", "-f", "--", rf"--port {port}( |$)"]


def server_befehl_erkannt(befehlszeile: str, port: int) -> bool:
    """Ob eine Befehlszeile einen Strata-Server auf diesem Port nennt.

    Zwei Formen: der Arbeiter des Tuners (`…/serve/server.py --config … --port 8080`) und der Server
    des Terminals oder der App (`… -m serve.server --config … --port 8080`). Die zweite Form wurde am
    21.12.2026, 00:36 Uhr nicht erkannt: ein über `strata launch` laufendes Modell galt als „Server,
    der kein Strata-Arbeiter ist", und der Neustart brach ab, obwohl die Config geschrieben war."""
    if f"--port {port}" not in befehlszeile and f"--port={port}" not in befehlszeile:
        return False
    return "serve/server.py" in befehlszeile or "-m serve.server" in befehlszeile


def port_wird_frei(port: int, timeout: float = 30.0) -> bool:
    """Auf das Freiwerden des Portes warten — ein angehaltenes Modell gibt seine Adresse erst nach
    dem Herunterfahren frei."""
    ende = time.time() + timeout
    while time.time() < ende:
        if port_frei(port):
            return True
        time.sleep(0.5)
    return port_frei(port)


def port_freimachen(port: int, melder=None, profil: str | None = None) -> tuple[bool, str]:
    """Den Port eines Strata-Servers frei machen, bevor etwas Neues startet.

    Das Terminal kennt einen Arbeiter nicht wieder, den der Tuner oder ein Lauf hochgeladen hat:
    `strata launch --stop` und `--restart` laufen dann ins Leere, und der Start endet bei
    „Port 8080 is already in use by another program." (so geschehen am 20.12.2026 ab 23:30 Uhr).

    Mit `profil` — dem Startvorgang, unter dem das Modell läuft — wird zuerst das Terminal gefragt:
    ein Modell, das über `strata launch` läuft, hat eine Aufsicht (`strata_control.runtime`), die ihr
    Kind sonst einfach neu hochstartet (21.12.2026, 00:36 Uhr). Gibt (angehalten, grund) zurück."""
    if port_frei(port):
        return False, ""
    pid = arbeiter_auf_port(port)
    if pid is None:
        return False, (f"auf Port {port} dient ein Server, der kein Strata-Arbeiter ist "
                       f"(Prozess unbekannt): erst von Hand beenden, sonst misst der Lauf dagegen")
    if profil:
        if stop(profil).get("ok") and port_wird_frei(int(port)):
            if melder:
                melder(f"das Modell „{profil}“ auf Port {port} wurde über das Terminal angehalten")
            return True, ""
        if melder:
            melder(f"über das Terminal war auf Port {port} nichts anzuhalten; der Prozess {pid} "
                   f"wird direkt angehalten")
    if not arbeiter_beenden(port, melder=melder):
        return False, f"Port {port} bleibt nach dem Anhalten von Prozess {pid} belegt"
    return True, ""


def neu_starten(profil: str | None = None, config: str | None = None, port: int | None = None,
                *, zwingen: bool = False, melder=None) -> dict[str, Any]:
    """Dasselbe Modell mit derselben Vorgabe neu starten. Mit config: eine geänderte Fassung starten.

    `zwingen` hält vorher den Arbeiter auf dem Port an: ohne das scheitert der Neustart an
    „Port already in use", wenn der laufende Arbeiter dem Terminal nicht bekannt ist."""
    vorher = ""
    if zwingen and port:
        angehalten, vorher = port_freimachen(int(port), melder=melder, profil=profil)
        if angehalten and melder:
            melder(f"der Arbeiter auf Port {port} wurde angehalten")
    if config:
        # Die Datei ist die Stelle, in der die abgestimmten Werte stehen: das Preset kennt sie nicht
        # (es hält die Aufbaustreit fest, nicht die Flags), und `strata launch --preset` schreibt die
        # Lauf-Config neu. Also direkt den Arbeiter mit dieser Datei starten.
        arbeiter = Arbeiter(str(config), int(port or 8080))
        bereit, grund = arbeiter.starten(timeout=900.0, melder=melder)
        return {"ok": bereit, "befehl": f"Arbeiter auf Port {int(port or 8080)} aus {config}",
                "quelle": str(config), "ausgabe": grund or "",
                "fehler": "" if bereit else (grund or "der Arbeiter startet nicht")}
    cmd = strata_befehl() + ["launch", "--yes", "--no-tui", "--restart"]
    if profil:
        cmd += ["--preset", profil]
    if port:
        cmd += ["--port", str(port)]
    ergebnis = _ausfuehren(cmd)
    if vorher and not ergebnis.get("ok"):
        ergebnis["vorher"] = vorher
    return ergebnis


def _ausfuehren(cmd: list[str], timeout: int = 900) -> dict[str, Any]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "befehl": " ".join(cmd), "fehler": str(exc)}
    return {"ok": proc.returncode == 0, "befehl": " ".join(cmd),
            "ausgabe": (proc.stdout or "").strip()[-4000:], "fehler": (proc.stderr or "").strip()[-2000:]}


# --------------------------------------------------------------------------- der laufende Server

def url(port: int, host: str = "127.0.0.1") -> str:
    return f"http://{host}:{port}"


def frage(port: int, pfad: str, *, daten: dict | None = None, methode: str = "GET",
          timeout: float = 30.0, schluessel: str | None = None) -> tuple[int, Any]:
    """Eine Anfrage an den laufenden Strata-Server; der API-Schluessel wird nur weitergegeben, wenn er gegeben ist."""
    req = urllib.request.Request(url(port) + pfad, method=methode)
    if daten is not None:
        req.add_header("content-type", "application/json")
        req.data = json.dumps(daten).encode("utf-8")
    if schluessel:
        req.add_header("authorization", f"Bearer {schluessel}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as antwort:
            text = antwort.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(text)
        except ValueError:
            return exc.code, {"roh": text[:2000]}
    except (urllib.error.URLError, OSError) as exc:
        return 0, {"fehler": str(exc)}
    try:
        return 200, json.loads(text)
    except ValueError:
        return 200, {"roh": text[:2000]}


def warte_auf_bereit(port: int, timeout: float = 900.0, prozess: subprocess.Popen | None = None) -> bool:
    """Auf /health warten; ein toter Prozess zählt sofort als Scheitern."""
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if prozess is not None and prozess.poll() is not None:
            return False
        code, _ = frage(port, "/health", timeout=2.0)
        if code == 200:
            return True
        time.sleep(0.4)
    return False


# --------------------------------------------------------------------------- ein Arbeiter für Messläufe

class PortBelegtError(RuntimeError):
    """Auf dem Port dient ein Server, den der Tuner nicht selbst gestartet hat. Ein Messlauf darf
    dann nicht einfach weiterlaufen: er würde sonst die alten Werte des laufenden Modells messen und
    das Ergebnis für die neuen halten (so geschehen am 20.12.2026 ab 17:04 Uhr)."""


def pruefung_sichert() -> bool:
    """True, während ein Prüfstück läuft: nichts auf dieser Maschine darf ein laufendes Modell
    anhalten, solange ein Prüfstück es nicht wieder hochfährt.

    Am 21.12.2026, 00:47 Uhr hat ein Prüfstück das laufende Modell des Terminals beendet — es hat
    `arbeiter_beenden` nicht durchgespielt bekommen und der Port war durch die echte Engine belegt.
    Die Prüfstücke setzen die Umgebungsvariable `STRATA_TUNER_PRUEFUNG`; wer ein echtes Anhalten
    wirklich prüfen will, schaltet die Variable bewusst ab."""
    return bool(os.environ.get("STRATA_TUNER_PRUEFUNG"))


def port_frei(port: int) -> bool:
    """Steht auf dem Port schon ein Server? Wer das vor dem Start nicht prüft, misst hinterher
    gegen den alten Server statt gegen den eigenen."""
    code, _ = frage(port, "/health", timeout=1.5)
    return code != 200


def arbeiter_auf_port(port: int) -> int | None:
    """Der Prozess des Strata-Arbeiters auf diesem Port — gleich, ob das Terminal, die App oder der
    Tuner ihn gestartet hat.

    Ein Modell, das der Tuner am Laufende wieder hochgeladen hat, kennt das Terminal nicht — ein
    `strata launch --stop` läuft dann ins Leere und hält trotzdem weiter. Deshalb wird hier der
    Arbeiter direkt gesucht (seine Befehlszeile enthält serve/server.py und den Port)."""
    try:
        proc = subprocess.run(pgrep_server_argv(port),
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    zeilen = (proc.stdout or "").split()
    for pid in zeilen:
        if not (pid.isdigit() and int(pid) != os.getpid()):
            continue
        try:
            befehlszeile = Path(f"/proc/{int(pid)}/cmdline").read_text(encoding="utf-8")
        except OSError:
            continue
        if server_befehl_erkannt(befehlszeile.replace("\0", " "), port):
            return int(pid)
    return None


def prozess_startzeit(pid: int) -> float | None:
    """Der Zeitpunkt (Sekunden seit Epoch) des Prozessstarts; der /proc-Eintrag entsteht mit dem
    Prozess, sein `st_ctime` ist deshalb dessen Startzeit."""
    try:
        return Path(f"/proc/{pid}").stat().st_ctime
    except OSError:
        return None


def arbeiter_beenden(port: int, timeout: float = 30.0, melder=None) -> bool:
    """Einen eigenen Arbeiter auf diesem Port anhalten und auf das Freiwerden des Portes warten.

    Angehalten wird nur der Arbeiterprozess selbst, nicht seine Prozessgruppe: eine Gruppe, die der
    Tuner nicht gegründet hat, kann alles Mögliche enthalten — ein killpg trifft dann die Shell des
    Terminals. Der Arbeiter fährt sein Kind (die Engine) beim SIGTERM selbst herunter."""
    if pruefung_sichert():
        raise PortBelegtError(
            f"ein Prüfstück darf auf Port {port} kein laufendes Modell anhalten — es startet es "
            f"nicht wieder hoch; für eine echte Prüfung die Variable STRATA_TUNER_PRUEFUNG absetzen")
    pid = arbeiter_auf_port(port)
    if pid is None:
        return port_frei(port)
    if melder:
        melder(f"der eigene Arbeiter auf Port {port} (Prozess {pid}) wird angehalten")
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    ende = time.time() + timeout
    while time.time() < ende:
        if port_frei(port):
            return True
        time.sleep(0.5)
    return port_frei(port)


def engine_prozesse() -> list[int]:
    """Die Prozesse, die hier eine Strata-Engine darstellen und Grafikspeicher halten können."""
    try:
        proc = subprocess.run(["pgrep", "-f", "components/engine/[^ ]*/strata( |-|$)"],
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(pid) for pid in (proc.stdout or "").split()
            if pid.isdigit() and int(pid) != os.getpid()]


def engine_beenden(timeout: float = 20.0, melder=None) -> str:
    """Engine-Prozesse, die nach einem Arbeiter sterben wollten und es nicht taten, hart beenden.

    Ein hängender Engine-Prozess hält den Grafikspeicher: der nächste Start schlägt beim ersten
    cudaMalloc fehl, statt neu zu messen. Angehalten wird nur, was der Tuner selbst übernommen hat."""
    pids = engine_prozesse()
    if not pids:
        return ""
    if melder:
        melder(f"die Engine (Prozess {' '.join(map(str, pids))}) gibt den Speicher nicht frei; "
               f"sie wird hart beendet")
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    ende = time.time() + timeout
    while time.time() < ende:
        if not engine_prozesse():
            return ""
        time.sleep(0.5)
    for pid in engine_prozesse():
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    ende = time.time() + 5.0
    while time.time() < ende:
        if not engine_prozesse():
            return ""
        time.sleep(0.5)
    return f"die Engine (Prozess {', '.join(map(str, engine_prozesse()))}) bleibt laufen: " \
           f"Grafikspeicher ist nicht frei"


def warte_auf_leere_engine(timeout: float = 45.0, melder=None) -> bool:
    """Warten, bis kein Engine-Prozess mehr läuft, der den Grafikspeicher hält.

    Ein beendeter Arbeiter gibt den Speicher erst beim letzten Kind ab. Wer zu früh startet, scheitert
    am ersten cudaMalloc — gemessen am 20.12.2026: 9 804 MiB eines noch sterbenden Prozesses gegen
    980 MiB frei. `melder` bekommt einmal den Satz fürs Protokoll, damit ein Warten nicht bloß
    stillsteht. Wahr zurück gibt an, ob alles frei ist; nach der Frist wird trotzdem gestartet."""
    ende = time.time() + timeout
    gemeldet = False
    while time.time() < ende:
        pids = engine_prozesse()
        if not pids:
            return True
        if not gemeldet and melder:
            gemeldet = True
            melder("wartet, bis der vorige Engine-Prozess den Grafikspeicher freigibt")
        time.sleep(1.0)
    return not engine_prozesse()


class Arbeiter:
    """Startet den Strata-Arbeiter mit einer gegebenen Config selbst, damit ein Messlauf die
    laufende Konfiguration nicht anfassen muss, solange genug Speicher frei ist."""

    def __init__(self, config: str, port: int, *, protokol: str | None = None) -> None:
        self.config = str(config)
        self.port = int(port)
        self.protokoll = Path(protokol) if protokol else Path(config).with_suffix(".tuner.log")
        self.prozess: subprocess.Popen | None = None

    def _argv(self) -> list[str]:
        daten = json.loads(Path(self.config).read_text(encoding="utf-8"))
        exe = str(daten.get("exe") or "")
        arbeiter_dir = _arbeiter_ordner(daten)
        python = _python(daten, arbeiter_dir)
        # Die Adresse der Config, nicht die schlechteste: ein Modell, das dem Rechner im Netz dient,
        # soll nach dem Lauf wieder im Netz dienen (access lan, gemerkt am 20.12.2026, 19:28 Uhr).
        host = str(daten.get("host") or "127.0.0.1")
        return [python, str(Path(arbeiter_dir) / "serve" / "server.py"), "--engine", "strata",
                "--config", self.config, "--host", host, "--port", str(self.port)]

    def _port_freimachen(self, melder=None) -> tuple[bool, str]:
        """Den eigenen Port frei machen, bevor der Arbeiter startet.

        Ohne das läuft der neue Arbeiter nicht an („port is already in use“), die alte Engine aber
        antwortet weiter auf /health — der Lauf misst dann still gegen das alte Modell mit den alten
        Werten. Ein Strata-Arbeiter auf dem Port wird übernommen, weil das in diesem Modus der Zweck
        ist; ein anderer Server ist ein Grund abzubrechen. Gibt (übernommen, grund) zurück."""
        angehalten, grund = port_freimachen(int(self.port), melder=melder)
        if grund:
            raise PortBelegtError(f"{grund} — Port ändern (port_eigen) oder den Server beenden")
        return angehalten, ""


    def starten(self, timeout: float = 900.0, melder=None) -> tuple[bool, str]:
        argv = self._argv()
        uebernommen, grund = self._port_freimachen(melder)
        if grund:
            return False, grund
        if not warte_auf_leere_engine(melder=melder) and uebernommen:
            # Der übernommene Arbeiter hat seine Engine nicht mitgenommen: ohne das hier bliebe der
            # Speicher belegt und der nächste Start scheitert beim ersten cudaMalloc.
            grund = engine_beenden(melder=melder)
            if grund:
                return False, grund
        self.protokoll.parent.mkdir(parents=True, exist_ok=True)
        datei = self.protokoll.open("w", encoding="utf-8")
        self.prozess = subprocess.Popen(argv, cwd=_arbeiter_ordner(json.loads(Path(self.config).read_text(encoding="utf-8"))),
                                        stdout=datei, stderr=subprocess.STDOUT, start_new_session=True)
        if warte_auf_bereit(self.port, timeout, self.prozess):
            return True, ""
        ende = self.protokoll.read_text(encoding="utf-8", errors="replace")[-1500:] if self.protokoll.is_file() else ""
        self.beenden()
        return False, ende

    def beenden(self) -> None:
        if self.prozess is None:
            return
        try:
            os.killpg(os.getpgid(self.prozess.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            try:
                self.prozess.terminate()
            except OSError:
                pass
        try:
            self.prozess.wait(timeout=60)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(self.prozess.pid), signal.SIGKILL)
            except OSError:
                self.prozess.kill()
        self.prozess = None


def _arbeiter_ordner(daten: dict[str, Any]) -> str:
    cwd = str(daten.get("cwd") or "")
    if cwd and (Path(cwd) / "serve" / "server.py").is_file():
        return cwd
    for build in sorted((HOME / ".local/share/strata/components/control").glob("*"), reverse=True) \
            if (HOME / ".local/share/strata/components/control").is_dir() else []:
        if (build / "serve" / "server.py").is_file():
            return str(build)
    return str(HOME / ".local/share/strata/terminal/current")


def _python(daten: dict[str, Any], arbeiter_dir: str) -> str:
    p = Path(arbeiter_dir) / "python"
    if p.is_dir():
        for kandidat in sorted(p.glob("bin/python3*")):
            return str(kandidat)
    return sys.executable
