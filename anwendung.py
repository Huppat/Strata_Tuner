"""Entscheidet, ob eine Option zu diesem Modell, dieser Engine und diesem Rechner passt.

Das ist der Teil, der Im Bildschirm ausgraut und den Grund daneben schreibt. Eine Option ist
unavailable, wenn

  - die Engine ihn nicht kennt (ihr Hilfetext und ihr Quelltext nennen ihn nicht),
  - die Modellfamilie ihn nicht hat (DeepSeek-Flags auf einer Qwen-Engine und umgekehrt),
  - die Bedingung fehlt, von der er abhängt (--draft-conf ohne --draft dflash2),
  - die Maschine ihn nicht hat (Option für zwei Karten auf einem Rechner mit einer Karte).

Der Grund wird immer dazugeschrieben; eine Option verschwindet nicht still.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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


def bedingungen(u: Umgebung) -> dict[str, tuple[bool, str]]:
    """Name -> (erfüllt, Grund wenn nicht)."""
    a = u.args
    split = u.wert("--layer-split") or u.wert("--gpu-roles")
    erfuellt: dict[str, tuple[bool, str]] = {}

    def setze(name: str, ok: bool, grund: str) -> None:
        erfuellt[name] = (ok, "" if ok else grund)

    setze("eine_karte", u.karten <= 1, f"auf diesem Rechner arbeiten {u.karten} Karten zusammen")
    setze("zwei_karten", u.karten >= 2, "dafür sind zwei oder mehr Grafikkarten nötig")
    setze("layer_split", bool(split), "dafür muss die Aufteilung über die Karten eingeschaltet sein (--layer-split oder --gpu-roles)")
    setze("vram_reserve", u.wert("--vram-reserve-mib") is not None or u.konfig.get("vram_reserve_mib") is not None,
          "ohne Rücklage (--vram-reserve-mib) gibt es nichts, was später geändert werden könnte")
    setze("vram_elastic", "--vram-elastic" in a, "dafür muss die Engine mit --vram-elastic starten")
    arena = "--mmap-experts" in a or "--resident-experts" in a or u.wert("--resident-budget-gib") is not None
    setze("resident_oder_arena", "--resident-experts" in a or arena,
          "dafür braucht es den Dauer-im-Speicher-Modus (--resident-experts) oder den Experten-Puffer aus Dateien")
    setze("expert_profile", u.wert("--expert-profile") is not None,
          "dafür braucht es eine Experten-Tabelle (--expert-profile)")
    scaling = (u.wert("--rope-scaling") or "").lower()
    setze("rope_scaling", bool(scaling), "dafür muss --rope-scaling auf linear oder yarn stehen")
    setze("rope_yarn", scaling == "yarn", "dafür muss --rope-scaling yarn sein")
    # Der Entwurf: die Engine-Flags nennt die Config selten, weil Control sie beim Start aus ihrem
    # Schlüssel „drafting“ baut (serve/qwen4_kind.py; die Modi in strata_control/drafting.py:46).
    # Der Schlüssel ist die Quelle, --draft ist die Ausgabe beim Start.
    modus = (u.konfig.get("drafting") or u.wert("--draft") or "").strip().lower()
    if not modus and u.konfig.get("mtp") is True:
        modus = "mtp"                                     # mtp ist das Modi-Wort „on“ (qwen4_family.py:1319)
    ebene = bool(u.wert("--mtp") is not None or u.konfig.get("mtp")) and modus != "off"
    setze("mtp", ebene, "ohne die Entwurfs-Ebene (drafting oder --mtp) gibt es diese Feineinstellung nicht")
    setze("entwurf_an", bool(ebene or (u.wert("--suffix-draft") not in (None, "0")) or bool(u.wert("--draft"))),
          "ohne Entwurf (drafting, --mtp, --suffix-draft oder --draft) greift dieser Wert nicht")
    setze("lookup_chain", zahl(u.wert("--lookup-chain")) not in (None, 0), "dafür muss --lookup-chain größer als 0 sein")
    setze("draft_dflash2", modus in ("dflash2", "auto"),
          "dafür muss drafting (oder --draft) auf dflash2 oder auto stehen")
    setze("draft_auto", modus == "auto", "pro Anfrage nur wählbar, wenn drafting auto die Wahl lässt")
    setze("prompt_cache", zahl(u.wert("--prompt-cache")) not in (None, 0) or "--prompt-cache" not in a,
          "der Prompt-Zwischenspeicher ist mit --prompt-cache 0 abgeschaltet")
    setze("prompt_cache_every", zahl(u.wert("--prompt-cache-every")) not in (None, 0),
          "dafür muss --prompt-cache-every größer als 0 sein")
    setze("control_vector", u.wert("--control-vector") is not None or u.wert("--control-vector-scaled") is not None,
          "ohne Regelungsvektor (--control-vector) gibt es nichts ein- oder auszuschalten")
    setze("vision_programm", u.vision_programm, "das Bildprogramm (strata-vision) gehört nicht zu dieser Engine")
    setze("io_prefetch", u.env.get("STRATA_IO_PREFETCH", "1") != "0", "das Vorlesen ist mit STRATA_IO_PREFETCH=0 abgeschaltet")
    setze("ssd_cache", zahl(u.wert("--ssd-cache")) not in (None, 0), "dafür muss --ssd-cache größer als 0 sein")
    setze("dspark_an", (u.wert("--dspark") or "auto").lower() in ("auto", "on"), "dafür muss --dspark an oder auto sein")
    return erfuellt


# --------------------------------------------------------------------------- das Urteil

@dataclass
class Urteil:
    anwendbar: bool
    grund: str = ""                 # warum nicht (leer = geht)
    warnung: str = ""               # gemessener Hinweis, der trotzdem gilt
    unbekannt: bool = False         # die Engine kennt den Namen nicht

    def to_dict(self) -> dict[str, Any]:
        return {"anwendbar": self.anwendbar, "grund": self.grund, "warnung": self.warnung,
                "unbekannt": self.unbekannt}


def pruefe(opt: Opt, u: Umgebung) -> Urteil:
    """Passt diese Option zu diesem Lauf? Der Grund ist immer ein Satz in einfachen Worten."""
    if not familie_passt(opt.familien, u.familie, u.modellfamilie):
        andere = ", ".join(f for f in opt.familien)
        return Urteil(False, f"diese Option gehört zu {andere}, nicht zur Engine dieses Modells")
    if opt.legacy and u.modellfamilie in ("qwen3", "qwen4", "nemochonk", "inkling2"):
        return Urteil(False, "für diese Modellfamilie ist die eigene Reasoning-Option zu verwenden")

    if opt.name.startswith("--") and u.flags_der_engine and opt.name not in u.flags_der_engine:
        version = f" {u.engine_version}" if u.engine_version else ""
        return Urteil(False, f"diese Flag kommt in der Engine{version} nicht vor", unbekannt=True)

    if opt.backends and u.backend and u.backend not in opt.backends:
        return Urteil(False, f"nur auf {', '.join(opt.backends)}-Grafikkarten, dieser Rechner läuft mit {u.backend}")

    for name in opt.braucht:
        ok, grund = bedingungen(u).get(name, (True, ""))
        if not ok:
            return Urteil(False, grund)

    warnung = opt.ausserhalb
    if opt.name == "--kv-resident":
        n = zahl(u.wert("--kv-resident"))
        kontext = zahl(u.wert("--max-context")) or 0
        if n is not None and kontext and n < kontext and not (kontext >= 98304 and n in (49152, 65536)):
            warnung = ("Unterhalb des Kontextes gemessen: 22 % bis 34 % langsamer. "
                       f"Bei {int(kontext)} Kontext wären 49152 oder 65536 gemessen flach oder besser.")
    if opt.name == "--spec":
        n = zahl(u.wert("--spec"))
        if n is not None and n >= 6:
            warnung = f"--spec {int(n)}: breitere Fenster waren 4 % bis 16 % langsamer (Strata: gemessen)."
    if opt.name == "--pcie-frac" and 0 < u.grafikspeicher_mib < 24000:
        warnung = "Auf dieser Karte gilt: ein hoher PCIe-Anteil machte Antworten 14 % bis 37 % langsamer (Strata: gemessen)."
    return Urteil(True, "", warnung)
