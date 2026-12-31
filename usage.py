"""Entscheidet, ob eine Option zu diesem Modell, dieser Engine und diesem Rechner passt.

Das ist der Teil, der Im Bildschirm ausgraut und den Grund daneben schreibt. Eine Option ist
unavailable, wenn

  - die Engine ihn nicht kennt (ihr Hilfetext und ihr Quelltext nennen ihn nicht),
  - die Modellfamilie ihn nicht hat (DeepSeek-Flags auf einer Qwen-Engine und umgekehrt),
  - die Bedingung fehlt, von der er abhängt (--draft-conf ohne --draft dflash2),
  - die Maschine ihn nicht hat (Option für zwei Karten auf einem Rechner mit einer Karte).

Der Grund wird immer dazugeschrieben; eine Option verschwindet nicht still.

Die Gründe und Warnungen sind Schlüssel in die Sprachdatei (`apply.condition.…`,
`apply.warning.…`); die Sätze stehen dort und die Werte für ihre Platzhalter
(`{andere}`, `{karten}`, `{backend}` …) beim Urteil selbst.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

import language
import strata_io

from catalog import DETAIL_FAMILIES, Opt, family_fits


@dataclass
class Environment:
    """Was über den Lauf bekannt ist: Engine, Familie, Karten, die gesetzten Argumente."""

    family: str = "qwen"                 # breite Familie: qwen | dsv41 | nemochonk | inkling2
    #                                        | glimmer | ling32 | hy4
    model_family: str = ""               # feine Familie für Reasoning: qwen3 | qwen4 | ...
    backend: str = ""                     # cuda | hip | sycl | metal | cpu
    cards: int = 1
    engine_path: str = ""
    engine_version: str = ""
    vision_program: bool = False
    flags_of_engine: frozenset[str] = frozenset()
    #: die Umgebungsvariaten, die dieser Engine-Zweig liest — leer heißt: nicht bekannt, also
    #: wird keine Umgebungszeile gegengehalten (Stand 0.1.71: nur der q36-Zweig gibt das her)
    umgebung_of_engine: frozenset[str] = frozenset()
    args: dict[str, str] = field(default_factory=dict)      # --flag -> Wert ("" bei Boolean)
    env: dict[str, str] = field(default_factory=dict)
    konfig: dict[str, Any] = field(default_factory=dict)
    grafikspeicher_mib: int = 0
    work_memory_gib: int = 0

    def has_flag(self, name: str) -> bool:
        return name in self.args or bool(self.env.get(_env_aequivalent(name)))

    def value(self, name: str) -> str | None:
        if name in self.args:
            return self.args[name]
        return self.env.get(_env_aequivalent(name)) or None


def _env_aequivalent(flag: str) -> str:
    return {
        "--kv-grow": "STRATA_KV_GROW",
        "--pcie-frac": "STRATA_PCIE_FRAC_DEFAULT",
        "--host-core": "STRATA_HOST_CORE",
        "--prefill": "STRATA_PREFILL_AUTO_MAX",
        "--memory-limit-mib": "STRATA_MEMORY_LIMIT_MIB",
    }.get(flag, "")


# --------------------------------------------------------------------------- die Bedingungen

def number(value: Any) -> float | None:
    try:
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _card_count(u: Environment) -> int:
    """Karten aus der Config lesen, auch wenn auto_tune keinen separaten Zähler setzt.

    Die manuelle Anwendung übergibt ``cards`` schon. Der automatische Kataloglauf nicht;
    dort stehen die IDs in ``gpus`` oder in den Engine-Argumenten. Ein expliziter Zähler
    größer als eins hat Vorrang, damit ein bereits bekanntes Lauf-Ergebnis nicht verändert wird.
    """
    if u.cards > 1:
        return u.cards
    raw = (u.konfig or {}).get("gpus") or (u.konfig or {}).get("gpu")
    if isinstance(raw, (list, tuple)):
        if raw:
            return len(raw)
    elif raw is not None and str(raw).strip():
        word = str(raw).strip()
        if word.isdigit():
            return max(1, int(word))
        parts = [part for part in re.split(r"[;,\s]+", word) if part]
        if parts:
            return len(parts)
    for flag in ("--gpu-ids", "--gpu", "--gpu-roles"):
        value = u.value(flag)
        if value:
            parts = [part for part in re.split(r"[;,\s]+", value) if part]
            if parts:
                return len(parts)
    value = u.value("--gpus")
    if value and value.strip().isdigit():
        return max(1, int(value.strip()))
    return max(1, int(u.cards or 1))


def _is_nemo_pack(u: Environment) -> bool:
    """Pack-Erkennung auch mit der Familie aus dem Environment verwenden.

    Manche Aufrufer übergeben nur ``Environment.family`` und die Modell-Argumente;
    die Config selbst enthält dann noch kein Familienfeld.
    """
    data = u.konfig or {}
    if u.family == "nemochonk" and not data.get("family"):
        data = {**data, "family": u.family}
    return strata_io.is_nemochonk_pack(data)


def conditions(u: Environment) -> dict[str, tuple[bool, str, dict[str, object]]]:
    """Name -> (erfüllt, Schlüssel des Grundes, Werte für die Platzhalter des Grundes)."""
    a = u.args
    split = u.value("--layer-split") or u.value("--gpu-roles")
    meets: dict[str, tuple[bool, str, dict[str, object]]] = {}

    def set_value(name: str, ok: bool, keys: str, **values: object) -> None:
        meets[name] = (ok, "" if ok else keys, {} if ok else values)

    cards = _card_count(u) if u.family == "nemochonk" else u.cards
    set_value("one_card", cards <= 1, "apply.condition.one_card", cards=cards)
    set_value("two_cards", cards >= 2, "apply.condition.two_cards")
    pack = _is_nemo_pack(u)
    metal = strata_io.is_nemochonk_metal(u.konfig) or str(u.backend or "").strip().lower() == "metal"
    set_value("nemo_ncx", pack and not metal, "apply.condition.nemo_ncx")
    set_value("nemo_legacy", not pack and not metal, "apply.condition.nemo_legacy")
    set_value("layer_split", bool(split), "apply.condition.layer_split")
    # Several chat slots on one card need growing GPU KV: Control 0.1.100
    # (serve/nemochonk_kind.py:629) aborts the start when `--no-kv-grow` stands or
    # `--kv-resident` moves cells out of the streaming, and says
    # "NemoChonk --parallel requires growing GPU KV".
    kv_resident = str(u.value("--kv-resident") or "").strip()
    try:
        resident = float(kv_resident.split()[0]) > 0 if kv_resident else False
    except ValueError:
        resident = False
    set_value("kv_grow", "--no-kv-grow" not in a and not resident, "apply.condition.kv_grow")
    set_value("serve_on", bool(u.konfig.get("serve", True)), "apply.condition.serve_on")
    set_value("vram_reserve", u.value("--vram-reserve-mib") is not None or u.konfig.get("vram_reserve_mib") is not None,
          "apply.condition.vram_reserve")
    set_value("vram_elastic", "--vram-elastic" in a, "apply.condition.vram_elastic")
    arena = "--mmap-experts" in a or "--resident-experts" in a or u.value("--resident-budget-gib") is not None
    set_value("resident_or_arena", "--resident-experts" in a or arena,
          "apply.condition.resident_or_arena")
    # Die Engine selbst verlangt zu `--resident-cpu-experts` das mmap (oder die Kurzform
    # `--resident-experts`) und eine stehende `--expert-profile`-Vorlage: ohne sie endet der Start
    # (Engine 0.1.93 und 0.1.94 schreiben „--resident-cpu-experts requires --mmap-experts and a
    # static --expert-profile“, am 24.12.2026 siebenmal in einem Engine-Protokoll gelesen).
    set_value("expert_arena", "--mmap-experts" in a or "--resident-experts" in a,
          "apply.condition.expert_arena")
    set_value("expert_profile", u.value("--expert-profile") is not None,
          "apply.condition.expert_profile")
    scaling = (u.value("--rope-scaling") or "").lower()
    set_value("rope_scaling", bool(scaling), "apply.condition.rope_scaling")
    set_value("rope_yarn", scaling == "yarn", "apply.condition.rope_yarn")
    # Der Loop-Kern der q4_lite-Engine: die Vorlagen-Datei entscheidet, ihre Zahlenfelder
    # gehören erst dazu (Hilfetext 0.1.94: „when --loop-adapter is set“).
    set_value("loop_adapter", u.value("--loop-adapter") is not None, "apply.condition.loop_adapter")
    set_value("loop_cd_omega", u.value("--loop-cd-omega") is not None, "apply.condition.loop_cd_omega")
    set_value("loop_cd_thinking", "--loop-cd-thinking" in a, "apply.condition.loop_cd_thinking")
    # Der Entwurf: die Engine-Flags nennt die Config selten, weil Control sie beim Start aus ihrem
    # Schlüssel „drafting“ baut (serve/qwen4_kind.py; die Modi in strata_control/drafting.py:46).
    # Der Schlüssel ist die Quelle, --draft ist die Ausgabe beim Start.
    mode = (u.konfig.get("drafting") or u.value("--draft") or "").strip().lower()
    if _is_nemo_pack(u):
        # Für Packs ist der Shard-Schlüssel die eigentliche Quelle; drafting ist nur die UI-Spur.
        mode = strata_io.nemo_drafting_mode(u.konfig)
    if not mode and u.konfig.get("mtp") is True:
        mode = "mtp"                                     # mtp ist das Modi-Wort „on“ (qwen4_family.py:1319)
    ebene = bool(u.value("--mtp") is not None or u.value("--dmtp5") is not None
                 or u.value("--spec-pack") is not None
                 or u.konfig.get("nemochonk_dmtp5") or u.konfig.get("mtp")) and mode != "off"
    set_value("mtp", ebene, "apply.condition.mtp")
    set_value("draft_on", bool(ebene or (u.value("--suffix-draft") not in (None, "0")) or bool(u.value("--draft"))),
          "apply.condition.draft_on")
    set_value("lookup_chain", number(u.value("--lookup-chain")) not in (None, 0),
          "apply.condition.lookup_chain")
    set_value("draft_dflash2", mode in ("dflash2", "auto"), "apply.condition.draft_dflash2")
    set_value("draft_auto", mode == "auto", "apply.condition.draft_auto")
    set_value("prompt_cache", number(u.value("--prompt-cache")) not in (None, 0) or "--prompt-cache" not in a,
          "apply.condition.prompt_cache")
    set_value("prompt_cache_every", number(u.value("--prompt-cache-every")) not in (None, 0),
          "apply.condition.prompt_cache_every")
    set_value("control_vector", u.value("--control-vector") is not None or u.value("--control-vector-scaled") is not None,
          "apply.condition.control_vector")
    set_value("vision_program", u.vision_program, "apply.condition.vision_program")
    set_value("io_prefetch", u.env.get("STRATA_IO_PREFETCH", "1") != "0", "apply.condition.io_prefetch")
    set_value("ssd_cache", number(u.value("--ssd-cache")) not in (None, 0), "apply.condition.ssd_cache")
    set_value("dspark_on", (u.value("--dspark") or "auto").lower() in ("auto", "on"),
          "apply.condition.dspark_on")
    return meets


# --------------------------------------------------------------------------- das Urteil

@dataclass
class Verdict:
    applicable: bool
    reason: str = ""                 # der Schlüssel des Grundes (leer = geht)
    warning: str = ""               # der Schlüssel des gemessenen Hinweises
    unknown: bool = False         # die Engine kennt den Namen nicht
    values: dict[str, object] = field(default_factory=dict)  # Werte für die Platzhalter beider Texte

    def text(self) -> str:
        """Der Grund in Worten, mit den eigenen Werten eingesetzt."""
        if not self.reason:
            return ""
        return language.t(self.reason, values=self.values)

    def warning_text(self) -> str:
        """Der gemessene Hinweis."""
        if not self.warning:
            return ""
        return language.t(self.warning, values=self.values)

    def to_dict(self) -> dict[str, Any]:
        return {"anwendbar": self.applicable, "grund": self.text(),
                "warnung": self.warning_text(), "unbekannt": self.unknown}


def check(opt: Opt, u: Environment, *, action: str = "") -> Verdict:
    """Passt diese Option zu diesem Lauf? Der Grund ist immer ein Satz in einfachen Worten.

    ``action="environment"`` bedeutet cfg["env"], nicht argv; Pack-Flag-Sperren gelten nur für
    echte Engine-Argumente.
    """
    if not family_fits(opt.families, u.family, u.model_family):
        return Verdict(False, "apply.other_family",
                      values={"andere": ", ".join(f for f in opt.families)})
    # Die ABI-Bedingungen kommen vor dem allgemeinen Pack-Filter. So erhält ein
    # Community-Flag auf ncx und ein ncx-Flag auf der alten Engine einen eindeutigen
    # Grund, statt nur einen fremden Schalter zu melden.
    abi_needs = tuple(name for name in ("nemo_ncx", "nemo_legacy") if name in opt.needs)
    if u.family == "nemochonk":
        # Apply the same ABI split to the older NemoChonk rows too.  Without this
        # central rule an ncx-only memory flag could still be written to a legacy
        # community GGUF start (and vice versa).  Vision and KV growth/resident
        # cells are the exception: Metal accepts them too, but only inside its
        # own pack ABI.  They remain in the Linux catalogue because ncx accepts
        # them there as well; Metal-only flags never get a catalogue row.
        metal = strata_io.is_nemochonk_metal(u.konfig) or str(u.backend or "").strip().lower() == "metal"
        if opt.name in strata_io.NEMO_NCX_ONLY_FLAGS:
            if not metal or opt.name not in strata_io.METAL_PACK_ENGINE_FLAGS:
                abi_needs = (*abi_needs, "nemo_ncx")
        elif opt.name in strata_io.NEMO_LEGACY_ONLY_FLAGS:
            abi_needs = (*abi_needs, "nemo_legacy")
    if abi_needs:
        abi = conditions(u)
        for name in abi_needs:
            ok, reason, values = abi.get(name, (True, "", {}))
            if not ok:
                return Verdict(False, reason, values=values)
    if _is_nemo_pack(u):
        # The pack engine ignores unknown flags silently. drafting is a logical
        # option, mapped through nemochonk_dmtp5; Metal uses --spec-pack for it.
        # Only Engine-class rows: --port (Server) belongs to the launcher, not the engine.
        if (action != "environment" and opt.class_name == "engine"
                and opt.name.startswith("--")
                and opt.name not in strata_io.pack_engine_flags(u.konfig, u.backend)):
            return Verdict(False, "apply.pack_flag_unsupported", values={"flag": opt.name})
    # Eine Legacy-Option ist die allgemeine Qwen-Reihe: eine Familie, die ihre eigenen Stufen
    # kennt, nimmt sie nicht. DETAIL_FAMILIES ist dieselbe Liste, die auch im Katalog steht.
    if opt.legacy and u.model_family in DETAIL_FAMILIES:
        return Verdict(False, "apply.own_reasoning")

    # Only Engine-class rows hand their switch to the engine; a Server-class row
    # (--port, the only one) belongs to the launcher's command line, which the
    # engine's flag set says nothing about (0.1.97: the check page wrongly said
    # "the engine does not have this flag" for --port).
    if (action != "environment" and opt.class_name == "engine"
            and opt.name.startswith("--") and u.flags_of_engine
            and opt.name not in u.flags_of_engine):
        return Verdict(False, "apply.flag_unknown", unknown=True,
                      values={"version": f" {u.engine_version}" if u.engine_version else ""})

    # Eine Umgebungszeile, deren Varinat dieser Engine-Zweig nie liest, schreibt ins Leere: der
    # q36-Zweig kennt nur STRATA_Q36_* und drei gemeinsame Variaten (gelesen aus
    # src/qwen35/q36_engine.cu), die Umgebungszeilen der allgemeinen Qwen-Engine gehen ihn nichts
    # an. Gehalten wird nur, wo die Quelle die Menge hergibt — sonst bleibt es beim Familienurteil.
    if opt.name.isupper() and u.umgebung_of_engine and opt.name not in u.umgebung_of_engine:
        return Verdict(False, "apply.env_unknown", unknown=True)

    # Dasselbe Schalterwort in zwei Namen: der q36-Block vergleicht `--chunk` und `--prefill` in
    # einer Zeile (src/qwen35/q36_engine.cu:3744). Die Seite zeigt `--prefill` — so schreibt die
    # Config es — und `--chunk` fällt aus demselben Grund raus. Anwenden und Heilen bleiben bei
    # beiden Wörtern, die Engine nimmt beide.
    if opt.name == "--chunk" and u.model_family == "qwen36":
        return Verdict(False, "apply.q36_prefill_word")

    # Ein Config-Schlüssel, beim Start Schalter der Engine schreibt, ist in dieser Laufbahn
    # wirkungslos, wenn der Zweig jeden dieser Schalter verwirft — auch dasselbe Wort in anderer
    # Form: die Entwurfs-Angabe der Steuerung schreibt `--mtp <Ordner>`, der q36-Zweig nimmt dort
    # nur die Zahl der Entwürfe und sagt das selbst („ignoring --mtp …“, q36_engine.cu:3758).
    # Gehalten wird nur, wo die Inventur beide Seiten kennt (Reihe `config_schluessel`).
    if (action != "environment" and u.flags_of_engine and opt.can_apply
            and not opt.name.startswith("--") and not opt.name.isupper()):
        fahnen = strata_io.config_fahnen(opt.name)
        if fahnen and not any(strata_io.fahne_nutzt(u.konfig, f) for f in fahnen):
            return Verdict(False, "apply.config_flag_unknown", unknown=True,
                           values={"schluessel": opt.name,
                                   "flag": str(fahnen[0].get("flag") or "")})

    if opt.backends and u.backend and u.backend not in opt.backends:
        return Verdict(False, "apply.cards_wrong",
                      values={"backends": ", ".join(opt.backends), "backend": u.backend})

    for name in opt.needs:
        ok, reason, values = conditions(u).get(name, (True, "", {}))
        if not ok:
            return Verdict(False, reason, values=values)

    warning = opt.outside
    values: dict[str, object] = {}
    if opt.name == "--kv-resident" and opt.families == ("qwen",):
        n = number(u.value("--kv-resident"))
        context = number(u.value("--max-context")) or 0
        if n is not None and context and n < context and not (context >= 98304 and n in (49152, 65536)):
            warning, values = "apply.warning.kv_resident", {"kontext": int(context)}
    if opt.name == "--spec":
        n = number(u.value("--spec"))
        if n is not None and n >= 6:
            warning, values = "apply.warning.spec", {"spec": int(n)}
    if opt.name == "--pcie-frac" and 0 < u.grafikspeicher_mib < 24000:
        warning = "apply.warning.pcie_frac"
    if opt.name == "sampling.presence_penalty" and _is_nemo_pack(u):
        warning = "apply.warning.nemo_presence_penalty"
    return Verdict(True, "", warning, values=values)
