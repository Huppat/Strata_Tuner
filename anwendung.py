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

from katalog import Opt, familie_passt


@dataclass
class Umgebung:
    """Was über den Lauf bekannt ist: Engine, Familie, Karten, die gesetzten Argumente."""

    familie: str = "qwen"                 # breite Familie: qwen | dsv41 | nemochonk | inkling2
    modellfamilie: str = ""               # feine Familie für Reasoning: qwen3 | qwen4 | ...
    backend: str = ""                     # cuda | hip | sycl | metal | cpu
    karten: int = 1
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

    def wert(self, name: str) -> str | None:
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

def zahl(wert: Any) -> float | None:
    try:
        return float(str(wert).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def bedingungen(u: Umgebung) -> dict[str, tuple[bool, str, dict[str, object]]]:
    """Name -> (erfüllt, Schlüssel des Grundes, Werte für die Platzhalter des Grundes)."""
    a = u.args
    split = u.wert("--layer-split") or u.wert("--gpu-roles")
    erfuellt: dict[str, tuple[bool, str, dict[str, object]]] = {}

    def setze(name: str, ok: bool, schluessel: str, **werte: object) -> None:
        erfuellt[name] = (ok, "" if ok else schluessel, {} if ok else werte)

    setze("one_card", u.karten <= 1, "apply.condition.one_card", karten=u.karten)
    setze("two_cards", u.karten >= 2, "apply.condition.two_cards")
    setze("layer_split", bool(split), "apply.condition.layer_split")
    setze("vram_reserve", u.wert("--vram-reserve-mib") is not None or u.konfig.get("vram_reserve_mib") is not None,
          "apply.condition.vram_reserve")
    setze("vram_elastic", "--vram-elastic" in a, "apply.condition.vram_elastic")
    arena = "--mmap-experts" in a or "--resident-experts" in a or u.wert("--resident-budget-gib") is not None
    setze("resident_or_arena", "--resident-experts" in a or arena,
          "apply.condition.resident_or_arena")
    setze("expert_profile", u.wert("--expert-profile") is not None,
          "apply.condition.expert_profile")
    scaling = (u.wert("--rope-scaling") or "").lower()
    setze("rope_scaling", bool(scaling), "apply.condition.rope_scaling")
    setze("rope_yarn", scaling == "yarn", "apply.condition.rope_yarn")
    # Der Entwurf: die Engine-Flags nennt die Config selten, weil Control sie beim Start aus ihrem
    # Schlüssel „drafting“ baut (serve/qwen4_kind.py; die Modi in strata_control/drafting.py:46).
    # Der Schlüssel ist die Quelle, --draft ist die Ausgabe beim Start.
    modus = (u.konfig.get("drafting") or u.wert("--draft") or "").strip().lower()
    if not modus and u.konfig.get("mtp") is True:
        modus = "mtp"                                     # mtp ist das Modi-Wort „on“ (qwen4_family.py:1319)
    ebene = bool(u.wert("--mtp") is not None or u.konfig.get("mtp")) and modus != "off"
    setze("mtp", ebene, "apply.condition.mtp")
    setze("draft_on", bool(ebene or (u.wert("--suffix-draft") not in (None, "0")) or bool(u.wert("--draft"))),
          "apply.condition.draft_on")
    setze("lookup_chain", zahl(u.wert("--lookup-chain")) not in (None, 0),
          "apply.condition.lookup_chain")
    setze("draft_dflash2", modus in ("dflash2", "auto"), "apply.condition.draft_dflash2")
    setze("draft_auto", modus == "auto", "apply.condition.draft_auto")
    setze("prompt_cache", zahl(u.wert("--prompt-cache")) not in (None, 0) or "--prompt-cache" not in a,
          "apply.condition.prompt_cache")
    setze("prompt_cache_every", zahl(u.wert("--prompt-cache-every")) not in (None, 0),
          "apply.condition.prompt_cache_every")
    setze("control_vector", u.wert("--control-vector") is not None or u.wert("--control-vector-scaled") is not None,
          "apply.condition.control_vector")
    setze("vision_program", u.vision_programm, "apply.condition.vision_program")
    setze("io_prefetch", u.env.get("STRATA_IO_PREFETCH", "1") != "0", "apply.condition.io_prefetch")
    setze("ssd_cache", zahl(u.wert("--ssd-cache")) not in (None, 0), "apply.condition.ssd_cache")
    setze("dspark_on", (u.wert("--dspark") or "auto").lower() in ("auto", "on"),
          "apply.condition.dspark_on")
    return erfuellt


# --------------------------------------------------------------------------- das Urteil

@dataclass
class Urteil:
    anwendbar: bool
    grund: str = ""                 # der Schlüssel des Grundes (leer = geht)
    warnung: str = ""               # der Schlüssel des gemessenen Hinweises
    unbekannt: bool = False         # die Engine kennt den Namen nicht
    werte: dict[str, object] = field(default_factory=dict)  # Werte für die Platzhalter beider Texte

    def text(self) -> str:
        """Der Grund in Worten, mit den eigenen Werten eingesetzt."""
        if not self.grund:
            return ""
        return language.t(self.grund, values=self.werte)

    def warnungs_text(self) -> str:
        """Der gemessene Hinweis."""
        if not self.warnung:
            return ""
        return language.t(self.warnung, values=self.werte)

    def to_dict(self) -> dict[str, Any]:
        return {"anwendbar": self.anwendbar, "grund": self.text(),
                "warnung": self.warnungs_text(), "unbekannt": self.unbekannt}


def pruefe(opt: Opt, u: Umgebung) -> Urteil:
    """Passt diese Option zu diesem Lauf? Der Grund ist immer ein Satz in einfachen Worten."""
    if not familie_passt(opt.familien, u.familie, u.modellfamilie):
        return Urteil(False, "apply.other_family",
                      werte={"andere": ", ".join(f for f in opt.familien)})
    if opt.legacy and u.modellfamilie in ("qwen3", "qwen4", "nemochonk", "inkling2"):
        return Urteil(False, "apply.own_reasoning")

    if opt.name.startswith("--") and u.flags_der_engine and opt.name not in u.flags_der_engine:
        return Urteil(False, "apply.flag_unknown", unbekannt=True,
                      werte={"version": f" {u.engine_version}" if u.engine_version else ""})

    if opt.backends and u.backend and u.backend not in opt.backends:
        return Urteil(False, "apply.cards_wrong",
                      werte={"backends": ", ".join(opt.backends), "backend": u.backend})

    for name in opt.braucht:
        ok, grund, werte = bedingungen(u).get(name, (True, "", {}))
        if not ok:
            return Urteil(False, grund, werte=werte)

    warnung = opt.ausserhalb
    werte: dict[str, object] = {}
    if opt.name == "--kv-resident":
        n = zahl(u.wert("--kv-resident"))
        kontext = zahl(u.wert("--max-context")) or 0
        if n is not None and kontext and n < kontext and not (kontext >= 98304 and n in (49152, 65536)):
            warnung, werte = "apply.warning.kv_resident", {"kontext": int(kontext)}
    if opt.name == "--spec":
        n = zahl(u.wert("--spec"))
        if n is not None and n >= 6:
            warnung, werte = "apply.warning.spec", {"spec": int(n)}
    if opt.name == "--pcie-frac" and 0 < u.grafikspeicher_mib < 24000:
        warnung = "apply.warning.pcie_frac"
    return Urteil(True, "", warnung, werte=werte)
