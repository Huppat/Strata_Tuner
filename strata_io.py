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
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import katalog
import language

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
#: Seit den Familien-Bauten liegt die Engine nicht mehr nur in einem Ordner, sondern nach Familie
#: sortiert: components/shapes/<Familie>/engine/<Bau>.
SHAPE_ROOT = HOME / ".local/share/strata/components/shapes"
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
            if isinstance(wert, (list, tuple)):
                # Listenwerte (pfadliste und MEHRWERT) bleiben einzelne Argumente. Ein Pfad mit
                # Leerzeichen oder Komma wird dadurch nicht in mehrere Werte zerlegt.
                teile = [str(v) for v in wert]
                n = MEHRWERT.get(flag, len(teile))
            elif flag in MEHRWERT:
                # Nur die ausdrücklich mehrwertigen Flags akzeptieren einen Text mit mehreren
                # Werten. Bei allen anderen Flags ist ein skalarer Wert genau ein Argument.
                teile = [t for t in re.split(r"[,;\s]+", str(wert)) if t]
                n = MEHRWERT[flag]
            else:
                teile = [str(wert)]
                n = 1
            neue.extend(teile[:n])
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
        zahl = float(teile)
        # Auch „1,0“ ist eine Zahl. Für Integer-Optionen wird sie hier zu 1, für
        # Kommazahlen bleibt die Dezimaldarstellung erhalten, wenn sie nötig ist.
        return int(zahl) if zahl.is_integer() else zahl
    return wert


def normalisiere_wert(opt: Any, wert: Any) -> tuple[Any, str]:
    """Einen Katalogwert vor dem Schreiben in das richtige Format bringen.

    Der Bildschirm liefert häufig Text. Komma-Dezimalwerte werden deshalb erst hier in Zahlen
    umgewandelt und danach gegen Typ, Wertebereich und feste Werteliste geprüft. Die Rückgabe ist
    ``(wert, fehler)``; ein leerer Fehlertext bedeutet, dass der Wert geschrieben werden darf.
    """
    typ = opt.typ
    if wert is None or wert == "":
        return None, ""
    if typ == "bool":
        if isinstance(wert, bool):
            return wert, ""
        if isinstance(wert, str):
            wort = wert.strip().lower()
            if wort in ("an", "ein", "ja", "true", "on", "1"):
                return True, ""
            if wort in ("aus", "nein", "false", "off", "0"):
                return False, ""
        return wert, f"abgelehnt: {opt.name} braucht an oder aus"

    if typ in ("int", "zahl"):
        if isinstance(wert, bool):
            return wert, language.t("helper.rejected_number", values={"name": opt.name})
        nummer = zahl_wert(wert)
        if isinstance(nummer, str):
            return wert, language.t("helper.rejected_number", values={"name": opt.name})
        try:
            zahl = float(nummer)
        except (TypeError, ValueError):
            return wert, language.t("helper.rejected_number", values={"name": opt.name})
        if not math.isfinite(zahl):
            return wert, language.t("helper.rejected_finite_number", values={"name": opt.name})
        if typ == "int":
            if not zahl.is_integer():
                return wert, language.t("helper.rejected_whole_number", values={"name": opt.name, "wert": wert})
            nummer = int(zahl)
        if opt.min is not None and nummer < opt.min:
            return wert, language.t("helper.rejected_below", values={"name": opt.name, "min": f"{opt.min:g}"})
        if opt.max is not None and nummer > opt.max:
            return wert, language.t("helper.rejected_over", values={"name": opt.name, "max": f"{opt.max:g}"})
        return nummer, ""

    if typ == "reasoning":
        # Inkling nimmt neben den benannten Stufen auch eine Zahl von 0 bis 0,99.
        if isinstance(wert, str):
            wort = wert.strip().lower()
            for fixed in opt.werte:
                if wort == str(fixed).lower():
                    return fixed, ""
        if not isinstance(wert, bool):
            nummer = zahl_wert(wert)
            if not isinstance(nummer, str):
                try:
                    zahl = float(nummer)
                except (TypeError, ValueError):
                    zahl = -1.0
                if math.isfinite(zahl) and 0.0 <= zahl <= 0.99:
                    return (int(zahl) if zahl.is_integer() else zahl), ""
        return wert, language.t("helper.rejected_inkling", values={"name": opt.name})

    if typ in ("enum", "enums"):
        if str(wert) in [str(v) for v in opt.werte]:
            return str(wert), ""
        return wert, language.t("helper.rejected_values", values={"name": opt.name, "werte": ", ".join(map(str, opt.werte))})

    if typ == "pfadliste":
        if isinstance(wert, (list, tuple)):
            teile = [str(v).strip() for v in wert if str(v).strip()]
        elif isinstance(wert, str):
            # Die pfadliste-Optionen sind Kartenlisten; Komma, Semikolon und neue Zeile trennen.
            teile = [t.strip() for t in re.split(r"[;,\n]+", wert) if t.strip()]
        else:
            return wert, language.t("helper.rejected_path_list", values={"name": opt.name})
        return teile, ""

    if typ in ("text", "pfad"):
        if isinstance(wert, (list, tuple, dict)):
            return wert, language.t("helper.rejected_text", values={"name": opt.name})
        return str(wert), ""
    return wert, ""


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

def _versionschluessel(pfad: Path) -> tuple[int, ...]:
    """Die Versionsnummer als Zahlenfolge; 0.1.10 ist neuer als 0.1.9."""
    manifest = _laden(pfad / "engine-component.json")
    version = str(manifest.get("version") or "")
    if not version:
        m = re.match(r"\d+(?:\.\d+)+", pfad.name)
        version = m.group(0) if m else ""
    return tuple(int(teil) for teil in re.findall(r"\d+", version))


def _engine_bauten() -> list[Path]:
    """Die Engine-Bauten auf der Platte, neueste zuerst. Frueher lag jeder in einem Ordner
    (components/engine/<Bau>), seit den Familien-Bauten in components/shapes/<Familie>/engine/<Bau>
    — deshalb werden beide Stellen gesammelt und zusammen sortiert."""
    bauten: list[Path] = []
    if ENGINE_ROOT.is_dir():
        bauten += [b for b in ENGINE_ROOT.glob("*") if b.is_dir()]
    if SHAPE_ROOT.is_dir():
        bauten += [b for b in SHAPE_ROOT.glob("*/engine/*") if b.is_dir()]
    return sorted(bauten, key=lambda b: (_versionschluessel(b), b.name), reverse=True)


def _engine_pfad(exe: str) -> str:
    """Die Engine-Datei zu einer Config-Referenz, aus dem eigenen Familienordner und der neuesten
    passenden Version. Ein generisches strata darf nicht als NemoChonk-Engine eingesetzt werden."""
    if not exe.startswith("component:"):
        return exe if exe and Path(exe).is_file() else ""
    name, _, programm = exe[len("component:"):].partition("/")
    name, programm = name.strip(), programm.strip()
    if programm.lower().endswith(".exe"):
        programm = programm[:-4]
    if not name.startswith("strata-") or "/" in programm or "\\" in programm:
        return ""
    if name == "strata-inkling":
        shape = "inkling2"
    elif name not in {"strata-engine", "strata-dsv41"}:
        shape = name[len("strata-"):].replace("-", "_")
    else:
        shape = ""
    for bau in _engine_bauten():
        manifest = _laden(bau / "engine-component.json")
        ident = str(manifest.get("id") or manifest.get("name") or "")
        if name in {"strata-engine", "strata-dsv41"}:
            if bau.parent != ENGINE_ROOT:
                continue
            if ident and ident not in {"strata-engine", "strata-dsv41"}:
                continue
            if name == "strata-engine" and ident == "strata-dsv41":
                continue
        elif shape:
            if bau.parent.parent != SHAPE_ROOT / shape:
                continue
            if ident and ident != name:
                continue
        elif ident and ident != name:
            continue
        if programm:
            programma = programm
        else:
            programma = str(manifest.get("entrypoint") or "")
            if not programma:
                if name == "strata-dsv41" and (bau / "strata-dsv41").is_file():
                    programma = "strata-dsv41"
                elif name in {"strata-engine", "strata-q4-lite"}:
                    programma = "strata"
                else:
                    programma = name
            if name == "strata-dsv41" and (bau / "strata-dsv41").is_file():
                programma = "strata-dsv41"
        rel = Path(programma)
        if rel.is_absolute() or ".." in rel.parts:
            continue
        kandidaten = [bau / rel]
        if rel.suffix.lower() != ".exe":
            kandidaten.append(bau / (programma + ".exe"))
        for kandidat in kandidaten:
            if kandidat.is_file():
                return str(kandidat)
    return ""


def modellfamilie(daten: dict[str, Any], exe: str = "", pfad: str = "") -> str:
    """Die feinere Modellfamilie für die Reasoning-Regeln.

    Maßgeblich ist die **Startdatei**: Qwen4, Inkling und Nemotron haben je eine eigene Engine und
    damit eigene Reasoning-Stufen. Ist eine genannt, entscheidet allein sie (21.12.2026: die
    `iq3_s`-Vorlage sieht aus wie eine Qwen4-Vorlage, läuft aber mit `component:strata-engine`).
    Nur wenn die Config keine Startdatei nennt, hilft die Namenssuche weiter.
    """
    exe = str(exe or daten.get("exe") or "")
    vorlage = katalog.vorlage_fuer(exe)
    if vorlage is not None:
        return vorlage.modellfamilie
    texte = " ".join(str(daten.get(feld) or "") for feld in
                     ("model_name", "model", "family", "pack", "profil", "arch", "engine"))
    text = f"{texte} {exe} {pfad}".lower()
    if "nemochonk" in text or "mistral 5 nano" in text or "mistral-5-nano" in text:
        return "nemochonk"
    if "inkling" in text or "strata-inkling" in text:
        return "inkling2"
    if re.search(r"qwen\s*4|qwen4|q4[-_ ]?lite|strata-q4", text):
        return "qwen4"
    if "deepseek" in text or "dsv41" in text or "dsv-41" in text:
        return "dsv41"
    if "qwen" in text:
        return "qwen3"
    return ""


def _familie(exe: str, pfad: str = "", daten: dict[str, Any] | None = None) -> str:
    """Zu welcher Familie diese Engine gehört. Der Name steht in exe, im Pfad und — bei den
    DeepSeek-Paketen — im Modellnamen; alles andere läuft unter dem alten Namen qwen. An anderen
    Stellen wird nur der Modellname gegeben, dann fällt die DeepSeek-Auskunft weg."""
    text = f"{exe} {pfad}".lower()
    for name in ("nemochonk", "dsv41"):
        if name in text:
            return name
    if "inkling" in text:
        return "inkling2"
    if "deepseek" in str((daten or {}).get("model_name", "")).lower():
        return "dsv41"
    return "qwen"


def engine_info(daten: dict[str, Any]) -> dict[str, Any]:
    """Woher die Engine kommt, welche Version, welches Backend und ob das Bildprogramm dabei ist."""
    exe = str(daten.get("exe") or "")
    pfad = _engine_pfad(exe)
    version = ""
    backend = ""
    if pfad:
        version = Path(pfad).parent.name
        m = re.search(r"-(cuda|hip|sycl|metal)-", version) or re.search(r"-(cuda|hip|sycl|metal)", version)
        backend = (m.group(1) if m else "")
    familie = _familie(exe, pfad, daten)
    fein = modellfamilie(daten, exe, pfad)
    if fein == "inkling2":
        familie = "inkling2"
    elif fein in ("nemochonk", "dsv41"):
        familie = fein
    elif fein in ("qwen3", "qwen4"):
        familie = "qwen"
    args = argumente(daten)
    return {"pfad": pfad, "version": version, "backend": backend, "familie": familie,
            "modellfamilie": fein,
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
            for art, einträge in daten.items():
                if art == "engines" or not isinstance(einträge, dict):
                    continue
                for flag, e in einträge.items():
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


def prozess_args(pid: int) -> list[str]:
    """Die Argumente eines Prozesses, so wie er sie bekommen hat."""
    try:
        roh = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [arg.decode("utf-8", "replace") for arg in roh.split(b"\0") if arg]


def config_auf_port(port: int) -> str:
    """Die Config-Datei, die der Server auf diesem Port tatsächlich liest.

    Die Config-Datei ist die einzige Stelle, an der die abgestimmten Werte stehen. `/health` nennt
    zwar das Modell, aber nicht die Datei: zwei Configs mit demselben Modell können sich in einer
    Option unterscheiden (21.12.2026: `mistral-5-nano-ultra-200k-2.json` mit Prefix-Cache gegen
    `mistral-5-nano-ultra-200k.json` ohne ihn)."""
    pid = arbeiter_auf_port(port)
    if pid is None:
        return ""
    args = prozess_args(pid)
    for i, arg in enumerate(args):
        if arg == "--config" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--config="):
            return arg.split("=", 1)[1]
    return ""


def eigene_laeufe() -> list[dict[str, Any]]:
    """Die Ports, auf denen Strata-Modelle dienen — direkt gefragt.

    Auf diesem Rechner dient jedes Modell auf Port 8080, deshalb werden die Ports der bekannten
    Configs nur gesammelt und jeder einmal gefragt; welche Config dort gerade läuft, steht in der
    Befehlszeile des Servers. Der Name kommt aus der Config (`model_name`), damit der Bildschirm das
    Modell nennt und nicht zweimal den Port.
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
        code, antwort = frage(port, "/health", timeout=1.5)
        if code != 200:
            continue
        pfad = config_auf_port(port)
        daten: dict[str, Any] = {}
        if pfad:
            p = Path(pfad)
            if p.is_file():
                try:
                    daten = _laden(p)
                except (OSError, ValueError):
                    daten = {}
        name, slug = halter.get(port, ("", ""))
        out.append({"name": str(daten.get("model_name") or antwort.get("model") or name),
                    "profile": Path(pfad).stem if pfad else slug,
                    "state": "ready", "port": port,
                    "url": url(port), "config": pfad or None,
                    "von": language.t("helper.not_started_by_launch")})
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


def update_befehl(*, modell_stopp: bool = False) -> list[str]:
    """Der Befehl, der Strata tatsächlich updad.

    Ohne `modell_stopp` verweigert Strata das Update, solange ein Modell lädt — es sei denn, man
    will das ausdrücklich (`--stop-model --start-again` hält das Modell an und startet es danach
    wieder). Das ist die einzige Variante, die einen laufenden Betrieb unterbricht.
    """
    befehl = strata_befehl() + ["update", "--yes"]
    if modell_stopp:
        befehl += ["--stop-model", "--start-again"]
    return befehl + ["--output", "json"]


def update_pruefbefehl() -> list[str]:
    """Der Befehl, der nur den Feed liest und sagt, was sich ändern würde — ohne etwas zu ändern."""
    return strata_befehl() + ["update", "--check", "--output", "json"]


def engine_zeile(engine: dict[str, Any]) -> str:
    """Die Engine-Aussage in einem Satz, mit der Karte, die gemeint ist.

    „Engine: aktuell" ist zu wenig: Die Engine-Fassung gilt je Plattform und je Backend, und für
    cuda13 kann der Feed eine neuere Fassung haben, die es für diese Karte gar nicht gibt
    (21.12.2026: 0.1.89 liegt nur als Metal-Build bei, die CUDA-Builds fehlen im Feed).
    """
    installiert = engine.get("installiert") or "?"
    karte = " ".join(x for x in (engine.get("plattform"), engine.get("karte")) if x)
    if engine.get("status") == "available":
        return (language.t("helper.engine_new", values={"installiert": installiert,
                        "angeboten": engine.get("angeboten"), "karte": karte})
                if installiert and engine.get("angeboten")
                else language.t("helper.engine_state", values={"installiert": installiert, "karte": karte}))
    karte_text = f" für {karte}" if karte else ""
    return language.t("helper.engine_no_new", values={"installiert": installiert, "karte": karte_text})


def update_auswerten(antwort: str) -> dict[str, Any]:
    """Die JSON-Auskunft von `strata update --check` in die Form des Tuners bringen.

    Die Antwort nennt je Modellform die **Startdatei** (`component`) samt installierter und
    angebotener Fassung — genau die Zuordnung, nach der der Tuner seine Optionen-Vorlagen pflegt.
    """
    try:
        daten = json.loads(antwort)
    except ValueError as exc:
        return {"fehler": f"die Update-Auskunft ist kein JSON: {exc}", "komponenten": [],
                "aktualisiert_notwendig": False, "modell_laeuft": False, "control": {}}
    komponenten = []
    for eintrag in daten.get("shape_engines") or []:
        komponenten.append({
            "name": katalog._startdatei_name(str(eintrag.get("component") or "")),
            "form": eintrag.get("shape", ""),
            "installiert": eintrag.get("installed") or "",
            "angeboten": eintrag.get("offered") or "",
            "status": eintrag.get("status") or "",
            "download_bytes": int(eintrag.get("download_bytes") or 0),
        })
    control = daten.get("control") or {}
    engine_kasten = daten.get("engine") or {}
    installiert = engine_kasten.get("installed") or {}
    angeboten = engine_kasten.get("offered") or {}
    engine = {
        "status": engine_kasten.get("status") or "",
        "installiert": installiert.get("version") or "",
        "angeboten": angeboten.get("version") or "",
        "plattform": installiert.get("platform") or angeboten.get("platform") or "",
        "karte": installiert.get("variant") or angeboten.get("variant")
                 or installiert.get("backend") or "",
        "download_bytes": int(angeboten.get("size") or engine_kasten.get("download_bytes") or 0),
    }
    zu_holen = [k["status"] for k in komponenten if k["status"] == "available"]
    if control.get("status") == "available":
        zu_holen.append("control")
    if engine.get("status") == "available":
        zu_holen.append("engine")
    laeuft = any(str(e.get("state")) == "serving" for e in daten.get("serving") or [])
    return {"fehler": None, "komponenten": komponenten, "control": control, "engine": engine,
            "aktualisiert_notwendig": bool(zu_holen), "modell_laeuft": laeuft,
            "feed": str(((daten.get("feed") or {}).get("source")) or "")}


def update_pruefung(timeout: int = 180) -> dict[str, Any]:
    """`strata update --check` lesen: ändert nichts, nennt aber jede verfügbare Fassung."""
    try:
        ergebnis = subprocess.run(update_pruefbefehl(), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"fehler": f"die Prüfung läuft nicht: {exc}", "komponenten": [],
                "aktualisiert_notwendig": False, "modell_laeuft": False, "control": {}}
    bericht = update_auswerten(ergebnis.stdout)
    if bericht["fehler"] is not None and ergebnis.stderr:
        bericht = update_auswerten("")                       # Grund ist die Fehlerausgabe, nicht das JSON
        bericht["fehler"] = f"die Update-Auskunft kommt nicht: {ergebnis.stderr.strip().splitlines()[-1]}"
    elif bericht["fehler"] is None and ergebnis.returncode not in (0, None):
        bericht["fehler"] = f"strata update --check meldete Fehler (Status {ergebnis.returncode})"
    return bericht


def update_erfolg(ausgabe: str) -> dict[str, Any]:
    """Die Ausgabe von `strata update` lesen: ok, Grund und die Meldung, die Strata nennt.

    Strata antwortet im JSON-Format, auch wenn es ablent — Fehler 7 heißt zum Beispiel, dass ein
    Server dient, den Strata nicht selbst gestartet hat und den es deshalb nicht anhalten kann.
    Diese Meldung aufzuschreiben ist der Unterschied zwischen „geht nicht" und einem Grund, den
    der Nutzer verstehen kann.
    """
    try:
        daten = json.loads(ausgabe)
    except ValueError:
        text = (ausgabe or "").strip()
        return {"ok": False, "code": None, "meldung": text or "keine Ausgabe", "daten": {}}
    fehler = daten.get("error") or {}
    return {"ok": bool(daten.get("ok")), "code": fehler.get("code"),
            "meldung": str(fehler.get("message") or ""), "daten": daten}


def stop(profil: str | None = None) -> dict[str, Any]:
    if pruefung_sichert():
        raise PortBelegtError(language.t("helper.test_piece_stop"))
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
        return False, language.t("helper.other_server", values={"port": port})
    t0 = time.monotonic()
    if profil:
        if stop(profil).get("ok") and port_wird_frei(int(port)):
            if melder:
                melder(language.t("helper.over_terminal_stopped",
                                 values={"profil": profil, "port": port,
                                        "zeit": f"{time.monotonic() - t0:.1f}"}))
            return True, ""
        if melder:
            melder(language.t("helper.over_terminal_nothing",
                             values={"port": port, "pid": pid,
                                    "zeit": f"{time.monotonic() - t0:.1f}"}))
    if not arbeiter_beenden(port, melder=melder):
        return False, language.t("helper.port_keeps_busy", values={"port": port, "pid": pid})
    if melder:
        melder(language.t("helper.worker_stopped",
                    values={"port": port, "zeit": f"{time.monotonic() - t0:.1f}"}))
    return True, ""


def neu_starten(profil: str | None = None, config: str | None = None, port: int | None = None,
                *, zwingen: bool = False, melder=None) -> dict[str, Any]:
    """Dasselbe Modell mit derselben Vorgabe neu starten. Mit config: eine geänderte Fassung starten.

    `zwingen` hält vorher den Arbeiter auf dem Port an: ohne das scheitert der Neustart an
    „Port already in use", wenn der laufende Arbeiter dem Terminal nicht bekannt ist."""
    vorher = ""
    if zwingen and port and not config:
        angehalten, vorher = port_freimachen(int(port), melder=melder, profil=profil)
        if vorher:
            return {"ok": False, "befehl": "Portfreigabe", "quelle": str(config or profil or ""),
                    "ausgabe": "", "fehler": vorher}
        if angehalten and melder:
            melder(f"der Arbeiter auf Port {port} wurde angehalten")
    if config:
        # Die Datei ist die Stelle, in der die abgestimmten Werte stehen: das Preset kennt sie nicht
        # (es hält die Aufbaustreit fest, nicht die Flags), und `strata launch --preset` schreibt die
        # Lauf-Config neu. Also direkt den Arbeiter mit dieser Datei starten.
        arbeiter = Arbeiter(str(config), int(port or 8080))
        arbeiter.profil = profil if zwingen else None
        try:
            bereit, grund = arbeiter.starten(timeout=900.0, melder=melder)
        except PortBelegtError as exc:
            bereit, grund = False, str(exc)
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


def warte_auf_bereit(port: int, timeout: float = 900.0, prozess: subprocess.Popen | None = None,
                     config: str | None = None) -> bool:
    """Auf /health warten; ein toter Prozess zählt sofort als Scheitern.

    Mit `prozess` und `config` wird nicht nur irgendein Server auf dem Port akzeptiert: der neue
    Arbeiter muss selbst dienen und genau diese Datei lesen. Ein `/health` des alten Servers ist sonst
    schon bereit, während der neue noch gar nicht gebunden hat (21.12.2026, beim Messlauf)."""
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if prozess is not None and prozess.poll() is not None:
            return False
        code, _ = frage(port, "/health", timeout=2.0)
        if code == 200:
            pid = getattr(prozess, "pid", None)
            if pid is None:
                return True
            if arbeiter_auf_port(port) == pid and (not config or config_auf_port(port) == str(config)):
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


def _letzte(muster: str, text: str) -> re.Match | None:
    """Der letzte Fund des Musters: ein Kandidat schreibt seine Zahlen erst am Ende seiner Engine."""
    fund = None
    for versuch in re.finditer(muster, text):
        fund = versuch
    return fund


def speicher_aus_protokoll(pfad: Path | str) -> dict[str, Any]:
    """Die Speicher- und Expertenzahlen aus der Engine-Ausgabe eines Kandidaten.

    Die Engine nennt sie beim Start und beim Ablauf (`expert cache: 13 cached, 0 missed, 10442 MB`
    und `Memory: 22.12 / 4.58 / 31.98 GB (38.8%), processes: total 22.12 GB = 17.44 GPU + 4.68 CPU`).
    Gelesen wird die **letzte** Zeile jeder Art, weil ein Kandidat seine eigene Engine hat."""
    ausgabe: dict[str, Any] = {}
    try:
        text = Path(pfad).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ausgabe
    zaehler = _letzte(r"experts cached:\s*(\d+) cached,\s*(\d+) missed(?:,\s*(\d+) MB)?", text)
    ohne_e = _letzte(r"expert cache:\s*(\d+) cached,\s*(\d+) missed(?:,\s*(\d+) MB)?", text)
    fund = zaehler or ohne_e
    if fund:
        ausgabe["experten_im_cache"] = int(fund.group(1))
        ausgabe["experten_verworfen"] = int(fund.group(2))
        if fund.group(3):
            ausgabe["experten_mib"] = int(fund.group(3))
    treffer = _letzte(r"Memory:\s*([\d.]+)\s*/\s*([\d.]+)\s*/\s*([\d.]+)\s*GB", text)
    wenn = _letzte(r"=\s*([\d.]+)\s*GPU\s*\+\s*([\d.]+)\s*CPU", text)
    if treffer:
        ausgabe["engine_belegt_ganz"] = float(treffer.group(1))
        ausgabe["engine_leer_ganz"] = float(treffer.group(2))
        ausgabe["engine_ganz_gesamt"] = float(treffer.group(3))
    if wenn:
        ausgabe["grafik_belegt_ganz"] = float(wenn.group(1))
        ausgabe["arbeiter_belegt_ganz"] = float(wenn.group(2))
    lader = _letzte(r"experts loaded:\s*([\d.]+)\s*GiB", text)
    if lader:
        ausgabe["experten_ganz_giB"] = float(lader.group(1))
    return ausgabe


def speicherstand() -> dict[str, Any]:
    """Der freie Speicher des Rechners in MiB: RAM aus `/proc/meminfo`, Grafik aus `nvidia-smi`.

    Beide Zahlen gehören zu jedem Kandidaten dazu: ein Wert, der Grafikspeicher oder RAM knapper
    macht, ist kein Tempo-Gewinn, sondern eine andere Rechnung."""
    ausgabe = {"ram_ganz": 0, "ram_leer": 0, "vram_belegt": 0, "vram_ganz": 0, "vram_leer": 0}
    try:
        zeilen = Path("/proc/meminfo").read_text(encoding="utf-8").splitlines()
        spalten = {zeile.split(":")[0]: int(zeile.split()[1]) for zeile in zeilen}
        ausgabe["ram_ganz"] = spalten.get("MemTotal", 0)
        ausgabe["ram_belegt"] = spalten.get("MemTotal", 0) - spalten.get("MemAvailable", 0)
        ausgabe["ram_leer"] = spalten.get("MemAvailable", 0)
    except (OSError, ValueError):
        pass
    try:
        ergebnis = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free",
                                   "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=6.0)
        spalten = [float(wert) for wert in ergebnis.stdout.strip().splitlines()[0].split(",")]
        ausgabe["vram_ganz"], ausgabe["vram_belegt"], ausgabe["vram_leer"] = spalten[:3]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return ausgabe


def port_frei(port: int) -> bool:
    """Ist der Port wirklich frei? `/health` allein reicht nicht: während des Herunterfahrens
    antwortet der Server oft schon nicht mehr, während sein Socket den Port noch belegt."""
    code, _ = frage(port, "/health", timeout=1.5)
    if code == 200:
        return False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            # Der neue Server bindet auf POSIX mit SO_REUSEADDR; genau so prüfen wir hier auch.
            # Sonst steht ein Port als „belegt" da, obwohl der neue Server problemlos starten würde.
            if os.name != "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", int(port)))
    except OSError:
        return False
    return True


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
    """Die Prozesse, die hier eine Strata-Engine darstellen und Grafikspeicher halten können.

    Seit den Familien-Bauten liegen die Engine-Programme nicht mehr nur unter `components/engine`,
    sondern auch unter `components/shapes/<familie>/engine` (NemoChonk heißt dort
    `strata-nemochonk`). Die alten Suchmuster haben diesen Prozess übersehen und hielten einen noch
    laufenden Engine-Prozess für leer (21.12.2026, gemessen an PID 777229)."""
    pfade = {str(d) for d in (HOME / ".local/share/strata/components/engine",
                              HOME / ".local/share/strata/components/shapes") if d.is_dir()}
    if not pfade or not Path("/proc").is_dir():
        try:
            proc = subprocess.run(["pgrep", "-f", "components/(engine|shapes)/[^ ]*/strata( |-|$)"],
                                  capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return []
        return [int(pid) for pid in (proc.stdout or "").split()
                if pid.isdigit() and int(pid) != os.getpid()]
    out: list[int] = []
    for eintrag in Path("/proc").glob("[0-9]*"):
        pid = int(eintrag.name)
        if pid == os.getpid():
            continue
        args = prozess_args(pid)
        if not args:
            continue
        exe = str(Path(args[0]))
        if not Path(exe).name.startswith("strata"):
            continue
        if any(exe.startswith(str(p) + "/") for p in pfade):
            out.append(pid)
    return out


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
    return language.t("helper.engine_keeps",
                      values={"prozesse": ", ".join(map(str, engine_prozesse()))})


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
        self.profil: str | None = None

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
        angehalten, grund = port_freimachen(int(self.port), melder=melder, profil=self.profil)
        if grund:
            raise PortBelegtError(language.t("helper.port_change", values={"grund": grund}))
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
        if warte_auf_bereit(self.port, timeout, self.prozess, self.config):
            return True, ""
        ende = self._fehler_protokoll()
        self.beenden()
        return False, ende

    def _fehler_protokoll(self) -> str:
        """Das Protokoll des gescheiterten Starts: die Arbeiterausgabe und die Engine-Datei.

        Die Engine schreibt bei Familien wie NemoChonk in ihre eigene Log-Datei; der eigentliche
        Fehler (zum Beispiel „VRAM budget too small for the expert pool“) steht dort und nicht in der
        kurzen Arbeiterausgabe (21.12.2026, Messlauf)."""
        teile: list[str] = []
        pfade = [self.protokoll]
        try:
            engine_pfad = str(json.loads(Path(self.config).read_text(encoding="utf-8")).get("log") or "")
            if engine_pfad:
                pfade.append(Path(engine_pfad))
        except (OSError, ValueError):
            pass
        for pfad in pfade:
            if not pfad.is_file():
                continue
            text = pfad.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                teile.append(text[-4000:])
        return "\n\n--- ---\n\n".join(teile)[-8000:]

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
    for build in sorted((HOME / ".local/share/strata/components/control").glob("*"),
                        key=lambda p: (_versionschluessel(p), p.name), reverse=True) \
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
