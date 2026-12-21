"""Entscheidet, ob eine Option zu diesem Modell, dieser Engine und diesem Rechner passt.

Das ist der Teil, der Im Bildschirm ausgraut und den Grund daneben schreibt. Eine Option ist
unavailable, wenn

  - die Engine ihn nicht kennt (ihr Hilfetext und ihr Quelltext nennen ihn nicht),
  - die Modellfamilie ihn nicht hat (DeepSeek-Flags auf einer Qwen-Engine und umgekehrt),
  - die Bedingung fehlt, von der er abhängt (--draft-conf ohne --draft dflash2),
  - die Maschine ihn nicht hat (Option für zwei Karten auf einem Rechner mit einer Karte).

Der Grund wird immer dazugeschrieben; eine Option verschwindet nicht still.

Die Gründe und Warnungen sind Schlüssel in die Sprachdatei (`anwendung.bedingung.…`,
`anwendung.warnung.…`); die Sätze stehen dort und die Werte für ihre Platzhalter
(`{andere}`, `{karten}`, `{backend}` …) beim Urteil selbst.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import sprache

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

    setze("eine_karte", u.karten <= 1, "anwendung.bedingung.eine_karte", karten=u.karten)
    setze("zwei_karten", u.karten >= 2, "anwendung.bedingung.zwei_karten")
    setze("layer_split", bool(split), "anwendung.bedingung.layer_split")
    setze("vram_reserve", u.wert("--vram-reserve-mib") is not None or u.konfig.get("vram_reserve_mib") is not None,
          "anwendung.bedingung.vram_reserve")
    setze("vram_elastic", "--vram-elastic" in a, "anwendung.bedingung.vram_elastic")
    arena = "--mmap-experts" in a or "--resident-experts" in a or u.wert("--resident-budget-gib") is not None
    setze("resident_oder_arena", "--resident-experts" in a or arena,
          "anwendung.bedingung.resident_oder_arena")
    setze("expert_profile", u.wert("--expert-profile") is not None,
          "anwendung.bedingung.expert_profile")
    scaling = (u.wert("--rope-scaling") or "").lower()
    setze("rope_scaling", bool(scaling), "anwendung.bedingung.rope_scaling")
    setze("rope_yarn", scaling == "yarn", "anwendung.bedingung.rope_yarn")
    # Der Entwurf: die Engine-Flags nennt die Config selten, weil Control sie beim Start aus ihrem
    # Schlüssel „drafting“ baut (serve/qwen4_kind.py; die Modi in strata_control/drafting.py:46).
    # Der Schlüssel ist die Quelle, --draft ist die Ausgabe beim Start.
    modus = (u.konfig.get("drafting") or u.wert("--draft") or "").strip().lower()
    if not modus and u.konfig.get("mtp") is True:
        modus = "mtp"                                     # mtp ist das Modi-Wort „on“ (qwen4_family.py:1319)
    ebene = bool(u.wert("--mtp") is not None or u.konfig.get("mtp")) and modus != "off"
    setze("mtp", ebene, "anwendung.bedingung.mtp")
    setze("entwurf_an", bool(ebene or (u.wert("--suffix-draft") not in (None, "0")) or bool(u.wert("--draft"))),
          "anwendung.bedingung.entwurf_an")
    setze("lookup_chain", zahl(u.wert("--lookup-chain")) not in (None, 0),
          "anwendung.bedingung.lookup_chain")
    setze("draft_dflash2", modus in ("dflash2", "auto"), "anwendung.bedingung.draft_dflash2")
    setze("draft_auto", modus == "auto", "anwendung.bedingung.draft_auto")
    setze("prompt_cache", zahl(u.wert("--prompt-cache")) not in (None, 0) or "--prompt-cache" not in a,
          "anwendung.bedingung.prompt_cache")
    setze("prompt_cache_every", zahl(u.wert("--prompt-cache-every")) not in (None, 0),
          "anwendung.bedingung.prompt_cache_every")
    setze("control_vector", u.wert("--control-vector") is not None or u.wert("--control-vector-scaled") is not None,
          "anwendung.bedingung.control_vector")
    setze("vision_programm", u.vision_programm, "anwendung.bedingung.vision_programm")
    setze("io_prefetch", u.env.get("STRATA_IO_PREFETCH", "1") != "0", "anwendung.bedingung.io_prefetch")
    setze("ssd_cache", zahl(u.wert("--ssd-cache")) not in (None, 0), "anwendung.bedingung.ssd_cache")
    setze("dspark_an", (u.wert("--dspark") or "auto").lower() in ("auto", "on"),
          "anwendung.bedingung.dspark_an")
    return erfuellt


# --------------------------------------------------------------------------- das Urteil

@dataclass
class Urteil:
    anwendbar: bool
    grund: str = ""                 # der Schlüssel des Grundes (leer = geht)
    warnung: str = ""               # der Schlüssel des gemessenen Hinweises
    unbekannt: bool = False         # die Engine kennt den Namen nicht
    werte: dict[str, object] = field(default_factory=dict)  # Werte für die Platzhalter beider Texte

    def text(self, sprache_name: str | None = None) -> str:
        """Der Grund in der gewählten Sprache, mit den eigenen Werten eingesetzt."""
        if not self.grund:
            return ""
        return sprache.t(self.grund, sprache_name=sprache_name, werte=self.werte)

    def warnungs_text(self, sprache_name: str | None = None) -> str:
        """Der gemessene Hinweis in der gewählten Sprache."""
        if not self.warnung:
            return ""
        return sprache.t(self.warnung, sprache_name=sprache_name, werte=self.werte)

    def to_dict(self, sprache_name: str | None = None) -> dict[str, Any]:
        return {"anwendbar": self.anwendbar, "grund": self.text(sprache_name),
                "warnung": self.warnungs_text(sprache_name), "unbekannt": self.unbekannt}


def pruefe(opt: Opt, u: Umgebung) -> Urteil:
    """Passt diese Option zu diesem Lauf? Der Grund ist immer ein Satz in einfachen Worten."""
    if not familie_passt(opt.familien, u.familie, u.modellfamilie):
        return Urteil(False, "anwendung.fremde_familie",
                      werte={"andere": ", ".join(f for f in opt.familien)})
    if opt.legacy and u.modellfamilie in ("qwen3", "qwen4", "nemochonk", "inkling2"):
        return Urteil(False, "anwendung.eigene_reasoning")

    if opt.name.startswith("--") and u.flags_der_engine and opt.name not in u.flags_der_engine:
        return Urteil(False, "anwendung.flag_unbekannt", unbekannt=True,
                      werte={"version": f" {u.engine_version}" if u.engine_version else ""})

    if opt.backends and u.backend and u.backend not in opt.backends:
        return Urteil(False, "anwendung.karten_falsch",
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
            warnung, werte = "anwendung.warnung.kv_resident", {"kontext": int(kontext)}
    if opt.name == "--spec":
        n = zahl(u.wert("--spec"))
        if n is not None and n >= 6:
            warnung, werte = "anwendung.warnung.spec", {"spec": int(n)}
    if opt.name == "--pcie-frac" and 0 < u.grafikspeicher_mib < 24000:
        warnung = "anwendung.warnung.pcie_frac"
    return Urteil(True, "", warnung, werte=werte)
