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
from typing import Any

import language

from katalog import Opt, family_fits


@dataclass
class Environment:
    """Was über den Lauf bekannt ist: Engine, Familie, Karten, die gesetzten Argumente."""

    family: str = "qwen"                 # breite Familie: qwen | dsv41 | nemochonk | inkling2
    model_family: str = ""               # feine Familie für Reasoning: qwen3 | qwen4 | ...
    backend: str = ""                     # cuda | hip | sycl | metal | cpu
    cards: int = 1
    engine_pfad: str = ""
    engine_version: str = ""
    vision_programm: bool = False
    flags_der_engine: frozenset[str] = frozenset()
    args: dict[str, str] = field(default_factory=dict)      # --flag -> Wert ("" bei Boolean)
    env: dict[str, str] = field(default_factory=dict)
    konfig: dict[str, Any] = field(default_factory=dict)
    grafikspeicher_mib: int = 0
    arbeitsspeicher_gib: int = 0

    def hat_flag(self, name: str) -> bool:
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


def conditions(u: Environment) -> dict[str, tuple[bool, str, dict[str, object]]]:
    """Name -> (erfüllt, Schlüssel des Grundes, Werte für die Platzhalter des Grundes)."""
    a = u.args
    split = u.value("--layer-split") or u.value("--gpu-roles")
    meets: dict[str, tuple[bool, str, dict[str, object]]] = {}

    def set_value(name: str, ok: bool, keys: str, **values: object) -> None:
        meets[name] = (ok, "" if ok else keys, {} if ok else values)

    set_value("one_card", u.cards <= 1, "apply.condition.one_card", cards=u.cards)
    set_value("two_cards", u.cards >= 2, "apply.condition.two_cards")
    set_value("layer_split", bool(split), "apply.condition.layer_split")
    set_value("vram_reserve", u.value("--vram-reserve-mib") is not None or u.konfig.get("vram_reserve_mib") is not None,
          "apply.condition.vram_reserve")
    set_value("vram_elastic", "--vram-elastic" in a, "apply.condition.vram_elastic")
    arena = "--mmap-experts" in a or "--resident-experts" in a or u.value("--resident-budget-gib") is not None
    set_value("resident_or_arena", "--resident-experts" in a or arena,
          "apply.condition.resident_or_arena")
    set_value("expert_profile", u.value("--expert-profile") is not None,
          "apply.condition.expert_profile")
    scaling = (u.value("--rope-scaling") or "").lower()
    set_value("rope_scaling", bool(scaling), "apply.condition.rope_scaling")
    set_value("rope_yarn", scaling == "yarn", "apply.condition.rope_yarn")
    # Der Entwurf: die Engine-Flags nennt die Config selten, weil Control sie beim Start aus ihrem
    # Schlüssel „drafting“ baut (serve/qwen4_kind.py; die Modi in strata_control/drafting.py:46).
    # Der Schlüssel ist die Quelle, --draft ist die Ausgabe beim Start.
    modus = (u.konfig.get("drafting") or u.value("--draft") or "").strip().lower()
    if not modus and u.konfig.get("mtp") is True:
        modus = "mtp"                                     # mtp ist das Modi-Wort „on“ (qwen4_family.py:1319)
    ebene = bool(u.value("--mtp") is not None or u.konfig.get("mtp")) and modus != "off"
    set_value("mtp", ebene, "apply.condition.mtp")
    set_value("draft_on", bool(ebene or (u.value("--suffix-draft") not in (None, "0")) or bool(u.value("--draft"))),
          "apply.condition.draft_on")
    set_value("lookup_chain", number(u.value("--lookup-chain")) not in (None, 0),
          "apply.condition.lookup_chain")
    set_value("draft_dflash2", modus in ("dflash2", "auto"), "apply.condition.draft_dflash2")
    set_value("draft_auto", modus == "auto", "apply.condition.draft_auto")
    set_value("prompt_cache", number(u.value("--prompt-cache")) not in (None, 0) or "--prompt-cache" not in a,
          "apply.condition.prompt_cache")
    set_value("prompt_cache_every", number(u.value("--prompt-cache-every")) not in (None, 0),
          "apply.condition.prompt_cache_every")
    set_value("control_vector", u.value("--control-vector") is not None or u.value("--control-vector-scaled") is not None,
          "apply.condition.control_vector")
    set_value("vision_program", u.vision_programm, "apply.condition.vision_program")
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

    def warnungs_text(self) -> str:
        """Der gemessene Hinweis."""
        if not self.warning:
            return ""
        return language.t(self.warning, values=self.values)

    def to_dict(self) -> dict[str, Any]:
        return {"anwendbar": self.applicable, "grund": self.text(),
                "warnung": self.warnungs_text(), "unbekannt": self.unknown}


def check(opt: Opt, u: Environment) -> Verdict:
    """Passt diese Option zu diesem Lauf? Der Grund ist immer ein Satz in einfachen Worten."""
    if not family_fits(opt.families, u.family, u.model_family):
        return Verdict(False, "apply.other_family",
                      values={"andere": ", ".join(f for f in opt.families)})
    if opt.legacy and u.model_family in ("qwen3", "qwen4", "nemochonk", "inkling2"):
        return Verdict(False, "apply.own_reasoning")

    if opt.name.startswith("--") and u.flags_der_engine and opt.name not in u.flags_der_engine:
        return Verdict(False, "apply.flag_unknown", unknown=True,
                      values={"version": f" {u.engine_version}" if u.engine_version else ""})

    if opt.backends and u.backend and u.backend not in opt.backends:
        return Verdict(False, "apply.cards_wrong",
                      values={"backends": ", ".join(opt.backends), "backend": u.backend})

    for name in opt.needs:
        ok, reason, values = conditions(u).get(name, (True, "", {}))
        if not ok:
            return Verdict(False, reason, values=values)

    warning = opt.outside
    values: dict[str, object] = {}
    if opt.name == "--kv-resident":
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
    return Verdict(True, "", warning, values=values)
