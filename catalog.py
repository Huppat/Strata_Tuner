"""Die Wissensbasis des Tuners: jede Option, die Strata kennt, mit deutschem Text, Wertebereich,
Aenderungswirkung und den Bedingungen, unter denen sie ueberhaupt gilt.

Drei Klassen von Aenderung, getrennt nach dem, was dafuer neu gestartet werden muss:

  "live"      wirkt auf den laufenden Server (POST /settings), Engine laeuft weiter
  "anfrage"   pro Anfrage im Request-Body, kein Eingriff noetig
  "server"    steht in der Laufzeit-Konfiguration und wird beim Start des Arbeiters gelesen
  "engine"    steht in args / user_args / env und braucht einen Neustart der Engine

Die Wertebereiche und Warnungen uebernehme ich nicht blind aus Stratas eigenem Tuner
(strata_control/tune_knobs.py), sondern kennzeichne sie als das, was sie sind: Messungen an
bestimmter Hardware. Sie sind Hinweis, nicht Verbot.

Grundlage der Vollstaendigkeit ist data/inventur.json (extract_flags.py): 192 Qwen-Flags und
40 DeepSeek-Flags aus dem Quelltext, davon nur 116 respektive 5 im Hilfetext der Engine.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import language

# --------------------------------------------------------------------------- Gruppen des Bildschirms

#: Die Felder einer Option, deren Inhalt ein Schlüssel in die Sprachdatei ist.
TEXT_FIELDS = ("deutsch", "ergebnis", "ergebnis_lang", "standard", "grundwert", "regel",
               "warnung", "herkunft")

GROUPS: tuple[tuple[str, str, str], ...] = (
    ("vram", "group.vram.title",
     "group.vram.text"),
    ("context", "group.context.title",
     "group.context.text"),
    ("prompt", "group.prompt.title",
     "group.prompt.text"),
    ("draft", "group.draft.title",
     "group.draft.text"),
    ("cpu", "group.cpu.title",
     "group.cpu.text"),
    ("files", "group.files.title",
     "group.files.text"),
    ("cache", "group.cache.title",
     "group.cache.text"),
    ("cards", "group.cards.title",
     "group.cards.text"),
    ("model", "group.model.title",
     "group.model.text"),
    ("sampling", "group.sampling.title",
     "group.sampling.text"),
    ("server", "group.server.title",
     "group.server.text"),
    ("environment", "group.environment.title",
     "group.environment.text"),
    ("developer", "group.developer.title",
     "group.developer.text"),
)

# --------------------------------------------------------------------------- die Antwortklassen

#: Die Klassen sind die **Ordnung hinter** den Sätzen der einzelnen Option, nicht ihr Text.
#: Jede Option sagt in `ergebnis` selbst, was sie mit den Antworten macht; diese Klasse steht im
#: Tooltip dabei, wenn eine Option keinen eigenen Langtext hat. Sie wird auch benutzt, um die
#: Sätze gleichmäßig zu halten.
ANSWER: dict[str, tuple[str, str]] = {
    "exact": ("answer.exact.short",
              "answer.exact.long"),
    "placement": ("answer.placement.short",
                  "answer.placement.long"),
    "quality": ("answer.quality.short",
                "answer.quality.long"),
    "nonrepeatable": ("answer.nonrepeatable.short",
                      "answer.nonrepeatable.long"),
    "different": ("answer.different.short",
               "answer.different.long"),
    "longer": ("answer.longer.short",
                "answer.longer.long"),
    "neutral": ("answer.neutral.short",
                "answer.neutral.long"),
}

# --------------------------------------------------------------------------- eine Option


# Die vier Klassen, in denen eine Option wirkt; die Sprachdatei nennt zu jedem Wert ihren Text.
CLASSES_VALUES = ("live", "anfrage", "server", "engine")


@dataclass(frozen=True)
class Opt:
    name: str                       # --flag, ENV-Name oder Konfigurations-Schlüssel
    group: str
    deutsch: str                    # ein Satz in einfachen Worten
    typ: str                        # bool | int | zahl | auto_int | text | pfad | enums | pfadliste
    class_name: str                     # live | anfrage | server | engine
    values: tuple[str, ...] = ()     # feste Werte (enum); bei int/zahl nur Vorschläge
    min: float | None = None
    max: float | None = None
    regel: str = ""                 # die Prüfung, die Strata selbst anstellt (wörtlich aus der Quelle)
    tip: tuple[float, float] = ()  # vom Tuner gesetzter Bereich für eine Messung, keine Grenze
    default: str = ""              # wie die Engine es ohne Angabe macht
    base_value: str = ""             # der Wert, der ohne Angabe wirklich zählt (mit der Stelle im Quelltext)
    answer: str = "neutral"        # Ordnung der Wirkung, siehe ANTWORT
    result: str = ""              # ein Satz in der Spalte „Ergebnis": was mit den Antworten passiert
    result_long: str = ""         # derselbe Satz genauer im Tooltip; leer = der Langtext der Klasse
    families: tuple[str, ...] = ("qwen",)
    backends: tuple[str, ...] = ()  # leer = gleichgueltig
    needs: tuple[str, ...] = ()   # Bedingungen, siehe anwendung.BEDINGUNGEN
    outside: str = ""            # gemessene Warnung aus Strata-eigenen Messungen (Hinweis, kein Verbot)
    origin: str = ""              # woher die Angabe stammt
    switch: str = ""              # zugehöriger Schalter in der App ("Faster long prompts" ...)
    step: str = ""               # Pfeiltasten-Schritt des Zahlenfelds; leer = nach Katalogregel
    levels: tuple[tuple[str, float], ...] = ()  # bei reasoning: Stufe → Zahl fürs Zahlenfeld
    legacy: bool = False            # alte generische Reasoning-Option für unbekannte Qwen-Configs

    @property
    def can_apply(self) -> bool:
        """Ob diese Option einen Platz in der Config-Datei hat.

        Nur die Klasse „pro Anfrage" hat keinen: sie steht allein in der Anfrage (penalties,
        logit_bias, cvec). Die „sofort"-Optionen haben sehr wohl einen Platz — `reasoning_effort`
        und `reasoning_budget_tokens` oben in der Datei (serve/server.py:10529, serve/runconfig.py),
        die Wort-Auswahl im `sampling`-Block — sie sind nur zusätzlich ohne Neustart über
        `POST /settings` einstellbar, und der Messlauf misst sie an der Anfrage."""
        return self.class_name != "anfrage"

    def to_dict(self) -> dict[str, Any]:
        d = {"name": self.name, "gruppe": self.group, "deutsch": self.deutsch, "typ": self.typ,
             "klasse": self.class_name, "werte": list(self.values), "min": self.min, "max": self.max,
             "regel": self.regel, "standard": self.default, "antwort": self.answer,
             "grundwert": self.base_value,
             "vorschlag": list(self.tip),
             "ergebnis": self.result or ANSWER.get(self.answer, ("", ""))[0],
             "ergebnis_lang": self.result_long or ANSWER.get(self.answer, ("", ""))[1],
             "familien": list(self.families),
             "backends": list(self.backends), "braucht": list(self.needs),
             "warnung": self.outside, "herkunft": self.origin, "schalter": self.switch,
             "schritt": self.step or ("1" if self.typ == "int" else
                                      "0.01" if self.typ == "reasoning" else
                                      STEPS.get(self.name, "0.01") if self.typ == "number" else ""),
             "stufen": [list(x) for x in self.levels],
             "legacy": self.legacy,
             # Der Katalog ist unveränderlich, die Tempo-Einordnung steht deshalb in TEMPO (unten).
             "tempo": self.name in SPEED or self.name.startswith(SPEED_BEGINNING),
             "uebernehmbar": self.can_apply}
        # Die Textfelder enthalten Schlüssel in die Sprachdatei; Werte wie `auto` gehen leer aus.
        for field in TEXT_FIELDS:
            if d.get(field):
                d[field] = language.t(d[field])
        return d


QWEN = ("qwen",)
QWEN3 = ("qwen3",)
QWEN4 = ("qwen4",)
#: der q36-Zweig der allgemeinen Engine (GGUF-Architektur `qwen35moe`, src/qwen35/q36_engine.cu).
#: Er fährt mit derselben Engine-Datei wie Qwen3.8 flash-next, hat aber einen eigenen, schmalen
#: Parse-Block — seine eigenen Schalter kennt nur diese Familie, alles andre bleibt bei qwen3.
QWEN36 = ("qwen36",)
ALL_ITEMS = ("qwen", "dsv41")
#: NemoChonk hat eigene Schalter (strata_control/nemochonk_fit.py); die sampling-Regeln dagegen
#: holt der Server aus serve/runconfig.py und gelten fuer jede Familie gleich.
NEMO = ("nemochonk",)
INKLING2 = ("inkling2",)
#: Die drei Formen-Engines, deren Schalter aus der Steuerung gelesen sind (23.12.2026):
#: Muse-Glimmer (`strata-glimmer`/`strata-muse`), Ling 3.2 (`strata-ling32`), Hy4-Flash (`strata-hy4`).
GLIMMER = ("glimmer",)
LING32 = ("ling32",)
HY4 = ("hy4",)
ALL_ITEMS_FAMILIES = ("qwen", "dsv41", "nemochonk", "inkling2", "glimmer", "ling32", "hy4")
DETAIL_FAMILIES = frozenset(("qwen3", "qwen4", "qwen36", "nemochonk", "inkling2", "dsv41", "glimmer",
                                            "ling32", "hy4"))

ENGINE_OPTS: tuple[Opt, ...] = (
    # ---------------------------------------------------------------- Grafikspeicher und Experten
    Opt("--expert-cache", "vram", "option.expert_cache.text",
        "auto_int", "engine", default="auto", answer="placement", families=QWEN,  # dsv41 only takes --no-expert-cache
        result="option.expert_cache.result",
        result_long="option.expert_cache.result_long",
        outside="option.expert_cache.outside"),
    Opt("--expert-cache-per-layer", "vram", "option.expert_cache_per_layer.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.expert_cache_per_layer.result"),
    Opt("--vram-reserve-mib", "vram", "option.vram_reserve_mib.engine.text",
        "int", "engine", min=0, max=24576, default="700", answer="placement", families=QWEN,  # dsv41 uses --reserve-mib
        result="option.vram_reserve_mib.result",
        origin="option.vram_reserve_mib.engine.origin",
        outside="option.vram_reserve_mib.outside"),
    Opt("--vram-reserve-later-mib", "vram", "option.vram_reserve_later_mib.text",
        "int", "engine", min=-1, default="option.vram_reserve_later_mib.default", answer="placement", families=QWEN,
        origin="option.vram_reserve_later_mib.origin",
        result="option.vram_reserve_later_mib.result",
        needs=("vram_reserve",)),
    Opt("--vram-elastic", "vram", "option.vram_elastic.text",
        "bool", "engine", answer="neutral", families=QWEN, backends=("cuda",),
        result="option.vram_elastic.result",
        origin="option.vram_elastic.origin"),
    Opt("--vram-segment-mib", "vram", "option.vram_segment_mib.text",
        "int", "engine", min=64, max=8192, default="512", answer="neutral", families=QWEN,
        result="option.vram_segment_mib.result",
        needs=("vram_elastic",)),
    Opt("--pcie-frac", "vram", "option.pcie_frac.text",
        "number", "engine", min=0.0, max=1.0, default="option.pcie_frac.default", answer="placement", families=QWEN,
        result="option.pcie_frac.result",
        result_long="option.pcie_frac.result_long",
        origin="option.pcie_frac.origin"),
    Opt("--pcie-mode", "vram", "option.pcie_mode.text",
        "enum", "engine", values=("dma", "direct", "auto"), default="option.pcie_mode.default", answer="placement",
        families=QWEN, backends=("cuda", "hip"),
        result="option.pcie_mode.result",
        origin="option.pcie_mode.origin"),
    Opt("--ram-keep-gib", "vram", "option.ram_keep_gib.text",
        "number", "engine", min=0.0, default="0", answer="neutral", families=QWEN,
        result="option.ram_keep_gib.result",
        origin="option.ram_keep_gib.origin"),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.qwen_dsv41.text",
        "path", "engine", answer="neutral", families=QWEN,
        result="option.expert_profile.result"),
    Opt("--expert-profile-save", "vram", "option.expert_profile_save.text",
        "path", "engine", answer="neutral", families=QWEN,
        result="option.expert_profile_save.result"),
    Opt("--expert-profile-save-every", "vram", "option.expert_profile_save_every.text",
        "int", "engine", min=0, max=1440, default="option.expert_profile_save_every.default", answer="neutral", families=QWEN,
        result="option.expert_profile_save_every.result",
        needs=("expert_profile_save",)),
    Opt("--adapt-every", "vram", "option.adapt_every.text",
        "int", "engine", min=1, max=100000, answer="placement", families=QWEN,
        default="4", origin="option.adapt_every.origin",
        result="option.adapt_every.result",
        outside="option.adapt_every.outside"),
    Opt("--adapt-swaps", "vram", "option.adapt_swaps.text",
        "int", "engine", min=1, max=512, answer="placement", families=QWEN,
        default="96", origin="option.adapt_swaps.origin",
        result="option.adapt_swaps.result"),
    Opt("--adapt-decay", "vram", "option.adapt_decay.text",
        "number", "engine", min=0.5, max=0.99, default="0.7", answer="placement", families=QWEN,
        result="option.adapt_decay.result",
        origin="option.adapt_decay.origin"),
    Opt("--adapt-min-gain", "vram", "option.adapt_min_gain.text",
        "number", "engine", min=1.0, max=4.0, default="1.5", answer="placement", families=QWEN,
        result="option.adapt_min_gain.result",
        origin="option.adapt_min_gain.origin"),
    Opt("--adapt-async", "vram", "option.adapt_async.text",
        "enum", "engine", values=("0", "1"), answer="nonrepeatable", families=QWEN,
        default="0", origin="option.adapt_async.origin",
        result="option.adapt_async.result",
        result_long="option.adapt_async.result_long",
        needs=("resident_or_arena",),
        outside="option.adapt_async.outside"),
    Opt("--resident-experts", "vram", "option.resident_experts.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.resident_experts.result"),
    Opt("--resident-cpu-experts", "vram", "option.resident_cpu_experts.text",
        "bool", "engine", answer="placement", families=QWEN,
        needs=("expert_arena", "expert_profile"),
        result="option.resident_cpu_experts.result"),
    Opt("--resident-budget-gib", "vram", "option.resident_budget_gib.text",
        "number", "engine", min=0, answer="placement", families=QWEN,
        result="option.resident_budget_gib.result",
        origin="option.resident_budget_gib.origin"),

    # ---------------------------------------------------------------- Kontext und Gesprächsspeicher
    Opt("--max-context", "context", "option.max_context.text",
        "int", "engine", min=1024, max=1048576, default="4096", answer="placement", families=QWEN,
        result="option.max_context.result",
        result_long="option.max_context.result_long",
        origin="option.max_context.origin"),
    Opt("--kv", "context", "option.kv.engine.qwen.text",
        "enum", "engine", values=("fp16", "int8", "q4_0", "k8v4"), default="int8 (Setup)", answer="quality", families=QWEN,
        result="option.kv.engine.qwen.result",
        result_long="option.kv.result_long",
        outside="option.kv.outside"),
    Opt("--kv-resident", "context", "option.kv_resident.text",
        "int", "engine", values=("20480", "32768", "65536"),
        min=20480, default="option.kv_resident.default", answer="placement", families=QWEN,
        result="option.kv_resident.result",
        outside="option.kv_resident.outside"),
    Opt("--kv-grow", "context", "option.kv_grow.text",
        "bool", "engine", answer="exact", families=QWEN,
        result="option.kv_grow.result",
        needs=("one_card", "expert_profile"),
        outside="option.kv_grow.outside"),
    Opt("--no-kv-grow", "context", "option.no_kv_grow.text",
        "bool", "engine", answer="exact", families=QWEN,
        result="option.no_kv_grow.result"),
    Opt("--rope-scaling", "context", "option.rope_scaling.text",
        "enum", "engine", values=("none", "linear", "yarn"), default="option.rope_scaling.default", answer="quality", families=QWEN,
        result="option.rope_scaling.result",
        result_long="option.rope_scaling.result_long",
        origin="option.rope_scaling.origin"),
    Opt("--rope-scale", "context", "option.rope_scale.text",
        "number", "engine", min=1.0, max=64.0, default="option.rope_scale.default", answer="quality", families=QWEN,
        result="option.rope_scale.result",
        needs=("rope_scaling",)),
    Opt("--yarn-orig-ctx", "context", "option.yarn_orig_ctx.text",
        "int", "engine", min=0, default="262144", answer="quality", families=QWEN, needs=("rope_yarn",),
        result="option.yarn_orig_ctx.result",
        origin="option.yarn_orig_ctx.origin"),
    Opt("--yarn-ext-factor", "context", "option.yarn_ext_factor.text",
        "number", "engine", min=-1.0, max=64.0, default="option.yarn_ext_factor.default", answer="quality", families=QWEN, needs=("rope_yarn",),
        origin="option.yarn_ext_factor.origin",
        result="option.yarn_ext_factor.result"),
    Opt("--yarn-attn-factor", "context", "option.yarn_attn_factor.text",
        "number", "engine", min=0.0, max=64.0, default="1", answer="quality", families=QWEN, needs=("rope_yarn",),
        result="option.yarn_attn_factor.result"),
    Opt("--yarn-beta-fast", "context", "option.yarn_beta_fast.text",
        "number", "engine", min=0.0, max=1024.0, default="32", answer="quality", families=QWEN, needs=("rope_yarn",),
        result="option.yarn_beta_fast.result"),
    Opt("--yarn-beta-slow", "context", "option.yarn_beta_slow.text",
        "number", "engine", min=0.0, max=1024.0, default="1", answer="quality", families=QWEN, needs=("rope_yarn",),
        result="option.yarn_beta_slow.result"),

    # ---------------------------------------------------------------- Prompt-Verarbeitung
    Opt("--prefill", "prompt", "option.prefill.text",
        "text", "engine", default="auto (bis 8192)", answer="exact", families=QWEN,
        result="option.prefill.result",
        outside="option.prefill.outside"),
    Opt("--prefill-pipe", "prompt", "option.prefill_pipe.text",
        "number", "engine", min=0.0, default="option.prefill_pipe.default", answer="placement", families=QWEN, needs=("layer_split",),
        result="option.prefill_pipe.result",
        origin="option.prefill_pipe.origin"),
    Opt("--prefill-head-alias", "prompt", "option.prefill_head_alias.text",
        "bool", "engine", answer="exact", families=QWEN,
        result="option.prefill_head_alias.result"),
    Opt("--short-read", "prompt", "option.short_read.text",
        "int", "engine", min=0, max=1024, default="option.short_read.default", answer="placement", families=QWEN,
        result="option.short_read.result"),
    Opt("--prefill-until", "prompt", "option.prefill_until.text",
        "int", "engine", min=0, families=QWEN, answer="placement",
        default="option.prefill_until.default", origin="option.prefill_until.origin",
        result="option.prefill_until.result"),
    Opt("--no-prefill-borrow", "prompt", "option.no_prefill_borrow.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.no_prefill_borrow.result"),

    # ---------------------------------------------------------------- Entwurfsebene
    Opt("--spec", "draft", "option.spec.text",
        "int", "engine", min=1, max=8, default="4 (Setup)", answer="placement", families=QWEN,
        result="option.spec.result",
        result_long="option.spec.result_long",
        outside="option.spec.outside"),
    Opt("--spec-min-p", "draft", "option.spec_min_p.text",
        "number", "engine", min=0.0, max=1.0, default="0.5 (Setup)", answer="exact", families=QWEN,
        result="option.spec_min_p.result",
        result_long="option.spec_min_p.result_long",
        needs=("draft_on",),
        origin="option.spec_min_p.origin"),
    Opt("--spec-long-ctx", "draft", "option.spec_long_ctx.text",
        "int", "engine", min=0, default="option.spec_long_ctx.default", answer="placement", families=QWEN,
        result="option.spec_long_ctx.result"),
    Opt("--mtp", "draft", "option.mtp.engine.text",
        "path", "engine", answer="placement", families=QWEN,
        result="option.mtp.engine.result",
        origin="option.mtp.engine.origin"),
    Opt("--mtp-max-t", "draft", "option.mtp_max_t.text",
        "int", "engine", min=0, max=8, default="option.mtp_max_t.default", answer="placement", families=QWEN, needs=("mtp",),
        result="option.mtp_max_t.result"),
    Opt("--mtp-q4", "draft", "option.mtp_q4.text",
        "enum", "engine", values=("all", "proj", "head"), answer="quality", families=QWEN, needs=("mtp",),
        result="option.mtp_q4.result",
        result_long="option.mtp_q4.result_long",),
    Opt("--mtp-hnorm", "draft", "option.mtp_hnorm.text",
        "enum", "engine", values=("pooled", "stream"), default="pooled", answer="quality", families=QWEN, needs=("mtp",),
        result="option.mtp_hnorm.result"),
    Opt("--mtp-draft-vocab", "draft", "option.mtp_draft_vocab.text",
        "path", "engine", default="<mtp>/draft_vocab.bin", answer="quality", families=QWEN, needs=("mtp",),
        result="option.mtp_draft_vocab.result"),
    Opt("--suffix-draft", "draft", "option.suffix_draft.text",
        "int", "engine", min=0, max=64, default="3 (0 = nur Entwurfs-Ebene)", answer="placement", families=QWEN,
        result="option.suffix_draft.result"),
    Opt("--lookup-chain", "draft", "option.lookup_chain.text",
        "int", "engine", min=0, max=8, default="option.lookup_chain.default", answer="placement", families=QWEN,
        result="option.lookup_chain.result",
        outside="option.lookup_chain.outside"),
    Opt("--lookup-chain-min", "draft", "option.lookup_chain_min.text",
        "int", "engine", min=1, max=16, default="3", answer="placement", families=QWEN, needs=("lookup_chain",),
        result="option.lookup_chain_min.result",
        origin="option.lookup_chain_min.origin"),
    Opt("--lookup-max-t", "draft", "option.lookup_max_t.text",
        "int", "engine", min=0, max=16, default="option.lookup_max_t.default", answer="exact", families=QWEN,
        needs=("draft_on",),
        result="option.lookup_max_t.result",
        result_long="option.lookup_max_t.result_long",
        origin="option.lookup_max_t.origin"),
    Opt("--lookup-sizes", "draft", "option.lookup_sizes.text",
        "text", "engine", default="option.lookup_sizes.default", answer="exact", families=QWEN,
        needs=("draft_on",),
        result="option.lookup_sizes.result",
        origin="option.lookup_sizes.origin"),
    Opt("--draft", "draft", "option.draft.engine.text",
        "enum", "engine", values=("mtp", "dflash2", "auto", "off"), default="mtp", answer="placement", families=QWEN,
        backends=("cuda", "hip"),
        result="option.draft.result"),
    Opt("--draft-model", "draft", "option.draft_model.text",
        "path", "engine", families=QWEN, answer="placement", needs=("draft_dflash2",),
        result="option.draft_model.result"),
    Opt("--draft-cap", "draft", "option.draft_cap.text",
        "int", "engine", min=0, max=16, default="option.draft_cap.default",
        origin="option.draft_cap.origin",
        answer="placement",
        families=QWEN, needs=("draft_dflash2",),
        result="option.draft_cap.result"),
    Opt("--draft-conf", "draft", "option.draft_conf.text",
        "number", "engine", min=0.0, max=1.0, default="option.draft_conf.default",
        answer="placement", families=QWEN, needs=("draft_dflash2",),
        result="option.draft_conf.result"),
    Opt("--draft-fallback", "draft", "option.draft_fallback.text",
        "enum", "engine", values=("none", "mtp"), default="none", answer="placement", families=QWEN, needs=("draft_dflash2",),
        result="option.draft_fallback.result"),

    # ---------------------------------------------------------------- CPU-Arbeit
    Opt("--pool-workers", "cpu", "option.pool_workers.text",
        "int", "engine", min=0, max=256, answer="exact", families=QWEN,
        default="option.pool_workers.default",
        origin="option.pool_workers.origin",
        result="option.pool_workers.result",
        outside="option.pool_workers.outside"),
    Opt("--pool-affinity", "cpu", "option.pool_affinity.text",
        "enum", "engine", values=("all", "auto", "p-cores"), default="all", answer="exact", families=QWEN,
        result="option.pool_affinity.result",
        outside="option.pool_affinity.outside"),
    Opt("--pool-cores", "cpu", "option.pool_cores.text",
        "text", "engine", answer="exact", families=QWEN,
        result="option.pool_cores.result"),
    Opt("--pool-tasks", "cpu", "option.pool_tasks.text",
        "int", "engine", min=0, max=64, answer="exact", families=QWEN,
        default="option.pool_tasks.default", origin="option.pool_tasks.origin",
        result="option.pool_tasks.result"),
    Opt("--aux-cpus", "cpu", "option.aux_cpus.text",
        "enum", "engine", values=("off", "auto"), default="off", answer="exact", families=QWEN,
        result="option.aux_cpus.result"),
    Opt("--no-pool", "cpu", "option.no_pool.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.no_pool.result",
        origin="option.no_pool.origin"),
    Opt("--host-core", "cpu", "option.host_core.text",
        "enum", "engine", values=("first", "last", "sibling"), answer="exact", families=QWEN,
        result="option.host_core.result"),
    Opt("--no-host-worker", "cpu", "option.no_host_worker.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.no_host_worker.result"),

    # ---------------------------------------------------------------- SSD und RAM-Schichten
    Opt("--mmap-experts", "files", "option.mmap_experts.engine.qwen_dsv41.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.mmap_experts.engine.qwen_dsv41.result",
        outside="option.mmap_experts.outside"),
    Opt("--ple-io", "files", "option.ple_io.text",
        "enum", "engine", values=("direct", "mmap", "ram"), default="direct", answer="placement", families=QWEN,
        result="option.ple_io.result",
        outside="option.ple_io.outside"),
    Opt("--ple-row-cache", "files", "option.ple_row_cache.text",
        "int", "engine", min=0, max=8388608, default="option.ple_row_cache.default", answer="exact", families=QWEN,
        result="option.ple_row_cache.result"),
    Opt("--ple-inflight", "files", "option.ple_inflight.text",
        "int", "engine", min=1, max=4096, default="256", answer="exact", families=QWEN,
        result="option.ple_inflight.result"),
    Opt("--no-ple-prefetch", "files", "option.no_ple_prefetch.text",
        "bool", "engine", answer="placement", families=QWEN,
        result="option.no_ple_prefetch.result"),

    # ---------------------------------------------------------------- Zwischenspeicher
    Opt("--prompt-cache", "cache", "option.prompt_cache.text",
        "int", "engine", min=0, max=64, default="6 (0 = Prompt jedes Mal ganz lesen)", answer="exact", families=QWEN,
        result="option.prompt_cache.result",
        result_long="option.prompt_cache.result_long"),
    Opt("--prompt-cache-every", "cache", "option.prompt_cache_every.text",
        "int", "engine", min=0, max=262144, default="option.prompt_cache_every.default", answer="exact", families=QWEN, needs=("prompt_cache",),
        result="option.prompt_cache_every.result"),
    Opt("--prompt-cache-tail", "cache", "option.prompt_cache_tail.text",
        "bool", "engine", answer="exact", families=QWEN, needs=("prompt_cache", "prompt_cache_every", "one_card"),
        result="option.prompt_cache_tail.result"),
    Opt("--prompt-cache-spread", "cache", "option.prompt_cache_spread.text",
        "bool", "engine", answer="exact", families=QWEN, needs=("prompt_cache",),
        result="option.prompt_cache_spread.result"),
    Opt("--conversation-cache-mib", "cache", "option.conversation_cache_mib.text",
        "int", "engine", min=0, max=262144, default="option.conversation_cache_mib.default", answer="exact", families=QWEN,
        result="option.conversation_cache_mib.result"),
    Opt("--conversation-cache-slots", "cache", "option.conversation_cache_slots.text",
        "int", "engine", min=0, max=64, default="4", answer="exact", families=QWEN,
        result="option.conversation_cache_slots.result"),
    Opt("--conversation-cache-min-tokens", "cache", "option.conversation_cache_min_tokens.text",
        "int", "engine", min=0, max=1048576, default="0 = jedes", answer="exact", families=QWEN,
        result="option.conversation_cache_min_tokens.result"),
    Opt("--conversation-cache-min-free-mib", "cache", "option.conversation_cache_min_free_mib.text",
        "int", "engine", min=0, max=262144, default="2560", answer="exact", families=QWEN,
        result="option.conversation_cache_min_free_mib.result"),
    Opt("--conversation-cache-park-gain", "cache", "option.conversation_cache_park_gain.text",
        "int", "engine", min=0, max=262144, default="0 = jeden Umschwung", answer="exact", families=QWEN,
        result="option.conversation_cache_park_gain.result"),
    # Only the q4_lite engine names this one (0.1.100 help); the general engine 0.1.97 does
    # not, so the row belongs to the Qwen4 page and not to the generic Qwen rows.
    Opt("--conversation-cache-side-prefix", "cache", "option.conversation_cache_side_prefix.text",
        "int", "engine", min=0, default="0 = auto", answer="neutral", families=QWEN4,
        result="option.conversation_cache_side_prefix.result",
        origin="option.conversation_cache_side_prefix.origin"),
    Opt("--memory-limit-mib", "cache", "option.memory_limit_mib.text",
        "int", "engine", min=0, default="option.memory_limit_mib.default", answer="neutral", families=QWEN,
        result="option.memory_limit_mib.result"),
    Opt("--session-min-free-mib", "cache", "option.session_min_free_mib.text",
        "int", "engine", min=0, default="option.session_min_free_mib.default", answer="neutral", families=QWEN,
        result="option.session_min_free_mib.result"),

    # ---------------------------------------------------------------- Mehrere Karten
    Opt("--layer-split", "cards", "option.layer_split.text",
        "text", "engine", answer="placement", families=QWEN, needs=("two_cards",),
        result="option.layer_split.result"),
    # Kein `--gpu-roles` im Katalog: die Qwen-Engine nimmt den Schalter nicht an
    # (im Binary nur das Karten-Helfer-Programm strata-concurrent; der Start läuft
    # ueber `strata launch --gpu-roles`, das die Rollen in die Laufzeit-Config schreibt).
    # Als Engine-Argument wuerde der Start mit "unknown argument" abbrechen.
    Opt("--gpus", "cards", "option.gpus.text",
        "path_list", "engine", answer="neutral", families=("dsv41",),  # qwen only knows --gpu (generate.cpp:2964)
        result="option.gpus.result"),
    Opt("--gpu", "cards", "option.gpu.text",
        "path_list", "engine", answer="neutral", families=QWEN,
        result="option.gpu.result"),
    Opt("--pipeline-windows", "cards", "option.pipeline_windows.text",
        "int", "engine", min=-1, max=2, default="option.pipeline_windows.default",
        origin="option.pipeline_windows.origin", answer="placement",
        families=QWEN, needs=("two_cards",),
        result="option.pipeline_windows.result"),
    Opt("--trim-stage-weights", "cards", "option.trim_stage_weights.text",
        "bool", "engine", answer="exact", families=QWEN, needs=("layer_split",),
        result="option.trim_stage_weights.result"),
    Opt("--peer-device", "cards", "option.peer_device.text",
        "int", "engine", min=-1, max=8, answer="placement", families=QWEN, needs=("two_cards",),
        default="option.peer_device.default", origin="option.peer_device.origin",
        result="option.peer_device.result"),
    Opt("--peer-reserve-mib", "cards", "option.peer_reserve_mib.text",
        "int", "engine", min=0, default="600", answer="placement", families=QWEN, needs=("two_cards",),
        result="option.peer_reserve_mib.result",
        origin="option.peer_reserve_mib.origin"),
    Opt("--peer-slots", "cards", "option.peer_slots.text",
        "int", "engine", min=0, default="option.peer_slots.default", answer="placement", families=QWEN, needs=("two_cards",),
        origin="option.peer_slots.origin",
        result="option.peer_slots.result"),
    Opt("--peer-adapt-swaps", "cards", "option.peer_adapt_swaps.text",
        "int", "engine", min=-1, max=512, default="option.peer_adapt_swaps.default", answer="placement", families=QWEN, needs=("two_cards",),
        origin="option.peer_adapt_swaps.origin",
        result="option.peer_adapt_swaps.result"),
    Opt("--peer-prefill-rows", "cards", "option.peer_prefill_rows.text",
        "int", "engine", min=-1, answer="placement", families=QWEN, needs=("two_cards",),
        default="option.peer_prefill_rows.default", origin="option.peer_prefill_rows.origin",
        result="option.peer_prefill_rows.result"),
    Opt("--split-device", "cards", "option.split_device.text",
        "int", "engine", min=0, max=8, answer="placement", families=QWEN, needs=("two_cards",),
        result="option.split_device.result"),
    Opt("--split-skip-if-fits", "cards", "option.split_skip_if_fits.text",
        "bool", "engine", answer="placement", families=QWEN, needs=("two_cards",),
        result="option.split_skip_if_fits.result"),

    # ---------------------------------------------------------------- Server-Verhalten
    Opt("--port", "server", "option.port.text", "int", "server", min=1, max=65535, default="8080",
        families=ALL_ITEMS, answer="neutral",
        result="option.port.result"),
    Opt("--serve", "server", "option.serve.text",
        "bool", "engine", answer="neutral", families=ALL_ITEMS, default="option.serve.default",
        origin="option.serve.origin",
        result="option.serve.result"),
    Opt("--batch", "server", "option.batch.text",
        "int", "engine", min=2, max=8, default="option.batch.default", answer="placement", families=QWEN,
        needs=("serve_on",),
        result="option.batch.result",
        result_long="option.batch.result_long",
        origin="option.batch.origin"),    Opt("--batch-mtp", "server", "option.batch_mtp.text",
        "bool", "engine", answer="placement", families=QWEN, needs=("mtp",),
        result="option.batch_mtp.result",
        origin="option.batch_mtp.origin"),
    Opt("--batch-groups", "server", "option.batch_groups.text",
        "int", "engine", min=1, max=8, answer="placement",
        families=QWEN, needs=("layer_split",),
        result="option.batch_groups.result"),
    Opt("--prefill-yield-tokens", "server", "option.prefill_yield_tokens.text",
        "int", "engine", min=0, answer="exact",
        families=QWEN, needs=("serve_on",),
        result="option.prefill_yield_tokens.result"),

    # ---------------------------------------------------------------- Diagnose und Experimente
    Opt("--deterministic", "developer", "option.deterministic.text",
        "bool", "engine", answer="exact", families=QWEN,
        result="option.deterministic.result",
        result_long="option.deterministic.result_long",
        origin="option.deterministic.origin"),
    Opt("--greedy", "developer", "option.greedy.text", "bool", "engine",
        default="option.greedy.default", origin="option.greedy.origin",
        families=QWEN, answer="neutral",
        result="option.greedy.result"),
    Opt("--seed", "developer", "option.seed.engine.text", "int", "engine", min=0, families=QWEN, answer="neutral",
        default="option.seed.engine.default",
        base_value="option.seed.engine.base_value",
        result="option.seed.engine.result",
        result_long="option.seed.engine.result_long",
        origin="option.seed.engine.origin"),
    Opt("--stats", "developer", "option.stats.text", "bool", "engine", families=QWEN, answer="neutral",
        result="option.stats.result"),
    Opt("--stage-timing", "developer", "option.stage_timing.text", "bool", "engine", families=QWEN, answer="neutral",
        result="option.stage_timing.result"),
    Opt("--gpu-only-full", "developer", "option.gpu_only_full.text",
        "bool", "engine", families=QWEN, answer="neutral",
        result="option.gpu_only_full.result"),
    Opt("--graph-only", "developer", "option.graph_only.text",
        "bool", "engine", families=QWEN, answer="neutral",
        result="option.graph_only.result"),
    Opt("--sync-every-layer", "developer", "option.sync_every_layer.text", "bool", "engine", families=QWEN, answer="neutral",
        result="option.sync_every_layer.result"),
    Opt("--no-capture", "developer", "option.no_capture.text",
        "bool", "engine", families=QWEN, answer="neutral",
        result="option.no_capture.result"),

    # -------------------------------------------------- NemoChonk: die allgemein gueltigen Schalter
    # Die Namen stehen wörtlich in strata_control/nemochonk_fit.py (PACK_ENGINE_FLAGS und
    # ENGINE_FLAGS) und in nemochonk_family.py; die Zahlen sind dort abgelesen, nicht gemessen.
    Opt("--ctx", "context", "option.ctx.text",
        "int", "engine", values=("4096", "8192", "16384", "32768", "65536", "131072",
                                "262144", "524288", "1048576"),
        min=4096, max=1048576, default="131072", answer="neutral", families=NEMO,
        result="option.ctx.result",
        origin="option.ctx.origin"),
    Opt("drafting", "draft", "option.drafting.engine.text",
        "enum", "engine", values=("auto", "mtp", "off"),
        default="auto", answer="neutral", families=NEMO,
        result="option.drafting.engine.result",
        result_long="option.drafting.engine.result_long",
        base_value="option.drafting.base_value",
        origin="option.drafting.engine.origin"),
    Opt("--mtp-depth", "draft", "option.mtp_depth.text",
        "int", "engine", min=1, max=5, default="2", answer="neutral", families=NEMO,
        result="option.mtp_depth.result",
        base_value="option.mtp_depth.base_value",
        origin="option.mtp_depth.origin"),
    Opt("--kv", "context", "option.kv.engine.nemochonk.text",
        "enum", "engine", values=("bf16", "q8_0", "q4_0"), default="bf16", answer="placement",
        families=NEMO, result="option.kv.engine.nemochonk.result",
        origin="option.kv.origin"),
    Opt("--elastic", "context", "option.elastic.text",
        "enum", "engine", values=("0", "1"), answer="neutral", families=NEMO,
        result="option.elastic.result",
        origin="option.elastic.origin"),
    Opt("--prefix-cache", "cache", "option.prefix_cache.text",
        "enum", "engine", values=("0", "1"), default="1", answer="neutral", families=NEMO,
        result="option.prefix_cache.result",
        result_long="option.prefix_cache.result_long",
        origin="option.prefix_cache.origin"),
    # Diese vier Flags erzeugt Control 0.1.99 nicht selbst, sondern die Engine parsed sie
    # aus der manuell editierbaren user_args. user_args.capture/merge und serve.nemochonk_kind
    # uebernehmen sie bei jedem Start. Deshalb gehoeren sie in den Config-Katalog, auch wenn
    # sie nicht in PACK_ENGINE_FLAGS stehen.
    Opt("--max-ckpts", "cache", "option.max_ckpts.text",
        "int", "engine", min=0, default="12", answer="neutral", families=NEMO,
        needs=("nemo_ncx",), result="option.max_ckpts.result", origin="option.max_ckpts.origin"),
    Opt("--conversation-cache-mib", "cache", "option.conversation_cache_mib.engine.nemochonk.text",
        "int", "engine", min=0, default="auto (0 = off)", answer="neutral", families=NEMO,
        needs=("nemo_ncx",), result="option.conversation_cache_mib.engine.nemochonk.result",
        origin="option.conversation_cache_mib.engine.nemochonk.origin"),
    Opt("--conversation-cache-slots", "cache", "option.conversation_cache_slots.engine.nemochonk.text",
        "int", "engine", min=0, default="12", answer="neutral", families=NEMO,
        needs=("nemo_ncx",), result="option.conversation_cache_slots.engine.nemochonk.result",
        origin="option.conversation_cache_slots.engine.nemochonk.origin"),
    Opt("--conversation-cache-min-tokens", "cache", "option.conversation_cache_min_tokens.engine.nemochonk.text",
        "int", "engine", min=0, default="1024", answer="neutral", families=NEMO,
        needs=("nemo_ncx",), result="option.conversation_cache_min_tokens.engine.nemochonk.result",
        origin="option.conversation_cache_min_tokens.engine.nemochonk.origin"),
    Opt("--vram-gib", "vram", "option.vram_gib.text",
        "number", "engine", min=0, answer="placement", families=NEMO,
        result="option.vram_gib.result",
        origin="option.vram_gib.origin"),
    Opt("--ram-gib", "files", "option.ram_gib.text",
        "number", "engine", min=0, answer="placement", families=NEMO,
        result="option.ram_gib.result",
        origin="option.ram_gib.origin"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.nemochonk.text",
        "int", "engine", min=1, answer="neutral", families=NEMO,
        result="option.cpu_threads.engine.nemochonk.result",
        origin="option.cpu_threads.origin"),
    Opt("--vision", "model", "option.vision.engine.nemochonk.text",
        "path", "engine", answer="neutral", families=NEMO,
        result="option.vision.engine.nemochonk.result",
        origin="option.vision.engine.nemochonk.origin"),
    Opt("--vision-mode", "model", "option.vision_mode.text",
        "enum", "engine", values=("cpu", "gpu"), default="gpu", answer="neutral", families=NEMO,
        result="option.vision_mode.result",
        origin="option.vision_mode.origin"),
    Opt("--chunk", "context", "option.chunk.text",
        "int", "engine", min=1, answer="neutral", families=NEMO,
        result="option.chunk.result",
        result_long="option.chunk.result_long",
        base_value="option.chunk.base_value",
        origin="option.chunk.origin"),
    Opt("--promote", "vram", "option.promote.text",
        "int", "engine", min=0, answer="placement", families=NEMO,
        result="option.promote.result",
        result_long="option.promote.result_long",
        base_value="option.promote.base_value",
        origin="option.promote.origin"),
    Opt("--kv-init", "context", "option.kv_init.text",
        "int", "engine", min=0, answer="neutral", families=NEMO,
        result="option.kv_init.result",
        result_long="option.kv_init.result_long",
        base_value="option.kv_init.base_value",
        origin="option.kv_init.origin"),
    Opt("--lookup", "draft", "option.lookup.text",
        "int", "engine", min=0, answer="exact", families=NEMO,
        result="option.lookup.result",
        result_long="option.lookup.result_long",
        base_value="option.lookup.base_value",
        origin="option.lookup.origin"),
    Opt("--overlap", "cpu", "option.overlap.text",
        "enum", "engine", values=("0", "1"), answer="neutral", families=NEMO,
        result="option.overlap.result",
        result_long="option.overlap.result_long",
        origin="option.overlap.origin"),
    Opt("--cuda-graph", "draft", "option.cuda_graph.text",
        "enum", "engine", values=("0", "1"), answer="exact", families=NEMO,
        result="option.cuda_graph.result",
        result_long="option.cuda_graph.result_long",
        origin="option.cuda_graph.origin"),
    Opt("--vram-experts-gb", "vram", "option.vram_experts_gb.text",
        "number", "engine", min=0, answer="placement", families=NEMO,
        result="option.vram_experts_gb.result",
        result_long="option.vram_experts_gb.result_long",
        origin="option.vram_experts_gb.origin"),
    Opt("--vram-reserve-gb", "vram", "option.vram_reserve_gb.text",
        "number", "engine", min=0, answer="placement", families=NEMO,
        result="option.vram_reserve_gb.result",
        result_long="option.vram_reserve_gb.result_long",
        origin="option.vram_reserve_gb.origin"),
    Opt("--mtp-gguf", "draft", "option.mtp_gguf.text",
        "path", "engine", answer="neutral", families=NEMO,
        result="option.mtp_gguf.result",
        result_long="option.mtp_gguf.result_long",
        origin="option.mtp_gguf.origin"),
    # Die folgenden Reihen lesen in Strata-Steuerung 0.1.96 (Strata's Control package) — die
    # ncx-Engine fehlt auf diesem Rechner, sie sind also gelesen, nicht gemessen. Die Werte
    # stehen wörtlich in strata_control/nemochonk_fit.py (ENGINE_FLAGS 79-86, PACK_ENGINE_FLAGS
    # 174-175, pack_args 186-206) und in serve/nemochonk_kind.py.
    Opt("--mtp", "draft", "option.mtp.engine.nemochonk.text",
        "enum", "engine", values=("0", "1"), default="0", answer="placement", families=NEMO,
        result="option.mtp.engine.nemochonk.result",
        origin="option.mtp.engine.nemochonk.origin"),
    Opt("--mtp-dir", "draft", "option.mtp_dir.engine.nemochonk.text",
        "path", "engine", answer="placement", families=NEMO, needs=("mtp",),
        result="option.mtp_dir.engine.nemochonk.result",
        origin="option.mtp_dir.engine.nemochonk.origin"),
    Opt("--cpu-experts", "vram", "option.cpu_experts.engine.nemochonk.text",
        "int", "engine", min=0, answer="placement", families=NEMO,
        result="option.cpu_experts.engine.nemochonk.result",
        origin="option.cpu_experts.engine.nemochonk.origin"),
    Opt("--vram-gib1", "vram", "option.vram_gib1.engine.nemochonk.text",
        "number", "engine", min=0, answer="placement", families=NEMO, needs=("two_cards",),
        result="option.vram_gib1.engine.nemochonk.result",
        origin="option.vram_gib1.engine.nemochonk.origin"),
    Opt("--peer-device", "cards", "option.peer_device.engine.nemochonk.text",
        "int", "engine", min=0, answer="placement", families=NEMO, needs=("two_cards",),
        result="option.peer_device.engine.nemochonk.result",
        origin="option.peer_device.engine.nemochonk.origin"),
    Opt("--peer-direct", "cards", "option.peer_direct.engine.nemochonk.text",
        "enum", "engine", values=("0", "1"), default="1", answer="placement", families=NEMO,
        needs=("two_cards",),
        result="option.peer_direct.engine.nemochonk.result",
        origin="option.peer_direct.engine.nemochonk.origin"),

    # Die beiden Engine-ABIs sind getrennt: ncx für .strata und die fünf offiziellen
    # GSQ-RCO-GGUFs, die alte Engine für community GGUF/safetensors. Die Herkunft ist
    # Strata Control 0.1.99; alles kommt aus dem Quelltext, nichts ist gemessen.
    Opt("--dmtp5", "draft", "option.dmtp5.engine.nemochonk.text",
        "path", "engine", answer="neutral", families=NEMO, needs=("nemo_ncx",),
        result="option.dmtp5.engine.nemochonk.result",
        origin="option.dmtp5.engine.nemochonk.origin"),
    Opt("--peer-auto", "cards", "option.peer_auto.engine.nemochonk.text",
        "bool", "engine", answer="neutral", families=NEMO,
        needs=("nemo_ncx",),
        result="option.peer_auto.engine.nemochonk.result",
        origin="option.peer_auto.engine.nemochonk.origin"),
    Opt("--peer-pool", "cards", "option.peer_pool.engine.nemochonk.text",
        "bool", "engine", answer="neutral", families=NEMO,
        needs=("nemo_ncx", "two_cards"),
        result="option.peer_pool.engine.nemochonk.result",
        origin="option.peer_pool.engine.nemochonk.origin"),
    Opt("--kv-resident", "context", "option.kv_resident.engine.nemochonk.text",
        "int", "engine", min=0, answer="neutral", families=NEMO,
        result="option.kv_resident.engine.nemochonk.result",
        origin="option.kv_resident.engine.nemochonk.origin"),
    Opt("--kv-grow", "context", "option.kv_grow.engine.nemochonk.text",
        "bool", "engine", answer="neutral", families=NEMO,
        result="option.kv_grow.engine.nemochonk.result",
        origin="option.kv_grow.engine.nemochonk.origin"),
    Opt("--no-kv-grow", "context", "option.no_kv_grow.engine.nemochonk.text",
        "bool", "engine", answer="neutral", families=NEMO,
        result="option.no_kv_grow.engine.nemochonk.result",
        origin="option.no_kv_grow.engine.nemochonk.origin"),
    # Several chats at once on one card (Control 0.1.100, serve/nemochonk_kind.py:601-634):
    # `--parallel` and `--batch` are one switch, the choices are PARALLEL_CHOICES (1..4), and
    # Control needs growing GPU KV plus exactly one card. Drafting goes away with slots.
    Opt("--parallel", "context", "option.parallel.engine.nemochonk.text",
        "int", "engine", values=("1", "2", "3", "4"), min=1, max=4, default="1", answer="neutral",
        families=NEMO, backends=("cuda",), needs=("nemo_ncx", "one_card", "kv_grow"),
        result="option.parallel.engine.nemochonk.result",
        origin="option.parallel.engine.nemochonk.origin"),

    # Community GGUF/safetensors: diese Schalter gehören nicht zur ncx-ABI.
    Opt("--gpu-ids", "cards", "option.gpu_ids.engine.nemochonk.text",
        "text", "engine", answer="neutral", families=NEMO, needs=("nemo_legacy",),
        result="option.gpu_ids.engine.nemochonk.result",
        origin="option.gpu_ids.engine.nemochonk.origin"),
    Opt("--gpus", "cards", "option.gpus.engine.nemochonk.text",
        "int", "engine", min=1, max=2, answer="neutral", families=NEMO, needs=("nemo_legacy",),
        result="option.gpus.engine.nemochonk.result",
        origin="option.gpus.engine.nemochonk.origin"),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.nemochonk.text",
        "path", "engine", answer="neutral", families=NEMO, needs=("nemo_legacy",),
        result="option.expert_profile.engine.nemochonk.result",
        origin="option.expert_profile.engine.nemochonk.origin"),
    Opt("--mmproj", "model", "option.mmproj.engine.nemochonk.text",
        "path", "engine", answer="neutral", families=NEMO, needs=("nemo_legacy",),
        result="option.mmproj.engine.nemochonk.result",
        origin="option.mmproj.engine.nemochonk.origin"),
    Opt("--mtp-adaptive", "draft", "option.mtp_adaptive.engine.nemochonk.text",
        "enum", "engine", values=("0", "1"), answer="neutral", families=NEMO,
        needs=("nemo_legacy",),
        result="option.mtp_adaptive.engine.nemochonk.result",
        origin="option.mtp_adaptive.engine.nemochonk.origin"),
    Opt("--mtp-sample", "draft", "option.mtp_sample.engine.nemochonk.text",
        "enum", "engine", values=("0", "1"), answer="neutral", families=NEMO,
        needs=("nemo_legacy",),
        result="option.mtp_sample.engine.nemochonk.result",
        origin="option.mtp_sample.engine.nemochonk.origin"),
    Opt("--pool-workers", "cpu", "option.pool_workers.engine.nemochonk.text",
        "int", "engine", min=1, answer="neutral", families=NEMO, needs=("nemo_legacy",),
        result="option.pool_workers.engine.nemochonk.result",
        origin="option.pool_workers.engine.nemochonk.origin"),

    # -------------------------------------------------- Qwen3.6 (q36-Pfad in der allgemeinen Engine)
    # Diese Schalter nennt nur der q36-Parse-Block (src/qwen35/q36_engine.cu): sie gelten für
    # qwen35moe-Dateien (Qwen3.6-35B-A3B), nicht für Qwen3.8-Flash-Next.
    Opt("--hybrid-rows", "vram", "option.hybrid_rows.text",
        "int", "engine", min=64, max=256, default="128", answer="neutral", families=QWEN36,
        result="option.hybrid_rows.result",
        origin="option.hybrid_rows.origin"),
    Opt("--expert-slots", "vram", "option.expert_slots.q36.text",
        "int", "engine", min=0, default="0 = auto", answer="neutral", families=QWEN36,
        result="option.expert_slots.q36.result",
        origin="option.expert_slots.q36.origin"),
    Opt("--expert-vram", "vram", "option.expert_vram.q36.text",
        "number", "engine", min=0.0, answer="neutral", families=QWEN36,
        result="option.expert_vram.q36.result",
        origin="option.expert_vram.q36.origin"),
    # Derselbe Schalter unter zwei Wörtern: der Parse-Block dieses Zweids vergleicht `--chunk`
    # und `--prefill` in einer Zeile (src/qwen35/q36_engine.cu:3744). Gezeigt wird der eine Name
    # (usage.check hält `--chunk` dafür zurück), die Grenze heißt 4096 (ebenda:3795), 0 läßt die
    # Engine selbst wählen, und Anwenden und Heilen bleiben bei beiden Wörtern.
    Opt("--prefill", "context", "option.prefill.q36.text",
        "int", "engine", min=0, max=4096, default="auto", answer="neutral", families=QWEN36,
        result="option.prefill.q36.result",
        origin="option.prefill.q36.origin"),
    # Der Kontext ist hier die Speicherfrage: der q36-Zweig teilt K / V in FP32 auf der Karte zu
    # (src/qwen35/q36_engine.cu:1455) und hat weder --kv noch --kv-resident. Die untere Grenze
    # steht wörtlich in seinem Parse-Block (:3795, ctx < 256); die obere holt das Modell selbst
    # aus seiner GGUF-Datei (qwen35moe.context_length, gemessen an Ornith 1.5 35B A3B: 262144).
    Opt("--max-context", "context", "option.max_context.q36.text",
        "int", "engine", min=256, max=262144, default="32768", answer="placement", families=QWEN36,
        result="option.max_context.q36.result",
        result_long="option.max_context.q36.result_long",
        origin="option.max_context.q36.origin"),
    # q36 sagt „--mtp N“ die Zahl der Entwürfe an, nicht den Ordner der Entwurfsschicht wie die
    # allgemeine Qwen-Engine: derselbe Name, andere Bedeutung („this family's MTP is the GGUF's own
    # block“, src/qwen35/q36_engine.cu:3751-3755; die Grenze 0..7 ebenda:3794).
    Opt("--mtp", "draft", "option.mtp.q36.text",
        "int", "engine", min=0, max=7, default="0", answer="neutral", families=QWEN36,
        result="option.mtp.q36.result",
        origin="option.mtp.q36.origin"),

    # -------------------------------------------------- Qwen4-35B-A3B: der Loop-Kern (q4_lite)
    Opt("--loop-adapter", "model", "option.loop_adapter.text",
        "path", "engine", answer="exact", families=QWEN4,
        result="option.loop_adapter.result",
        origin="option.loop_adapter.origin"),
    Opt("--loop-passes", "model", "option.loop_passes.text",
        "int", "engine", min=2, max=8, default="2", answer="exact", families=QWEN4,
        needs=("loop_adapter",),
        result="option.loop_passes.result",
        origin="option.loop_passes.origin"),
    Opt("--loop-coda", "model", "option.loop_coda.text",
        "enum", "engine", values=("universal", "compact"), default="universal", answer="exact",
        families=QWEN4, needs=("loop_adapter",),
        result="option.loop_coda.result",
        origin="option.loop_coda.origin"),
    Opt("--loop-cd-omega", "model", "option.loop_cd_omega.text",
        "number", "engine", min=0.0, default="0.0 = off", answer="exact", families=QWEN4,
        needs=("loop_adapter",),
        result="option.loop_cd_omega.result",
        origin="option.loop_cd_omega.origin"),
    Opt("--loop-cd-thinking", "model", "option.loop_cd_thinking.text",
        "bool", "engine", answer="exact", families=QWEN4,
        needs=("loop_cd_omega",),
        result="option.loop_cd_thinking.result",
        origin="option.loop_cd_thinking.origin"),
    Opt("--loop-cd-think-ids", "model", "option.loop_cd_think_ids.text",
        "text", "engine", default="248068 248069", answer="exact", families=QWEN4,
        needs=("loop_cd_thinking",),
        result="option.loop_cd_think_ids.result",
        origin="option.loop_cd_think_ids.origin"),
)

# Flags, die die Engine annimmt, aber keine Tuning-Option sind: Pfade, Diagnose, Experimente.
# Der Grund steht im Bildschirm dabei, damit nichts einfach fehlt.
DEVELOPER_FLAG_REASON = {
    "native": language.t("flag_reason.computation_paths"),
    "dump": language.t("flag_reason.raw_data"),
    "--ple-delay-us": language.t("flag_reason.fault_injection"),
    "--spec-follow": language.t("flag_reason.comparison_run"),
    "--spec-oracle": language.t("flag_reason.diagnosis_draft"),
    "--spec-corrupt": language.t("flag_reason.deliberate_corruption"),
    "--window-hashes": language.t("flag_reason.two_builds"),
    "--no-publish-kernel": language.t("flag_reason.a_b_path"),
    "--no-split-rows": language.t("flag_reason.a_b_path"),
    "--no-spec-split": language.t("flag_reason.a_b_path"),
    "--coupled-draft": language.t("flag_reason.experiment_draft"),
    "--remote-expert-opt": language.t("flag_reason.experiment_experts"),
    "--shared-expert-arena": language.t("flag_reason.experiment_buffer"),
    "--eos-ids": language.t("flag_reason.token_list"),
    "--prompt-cache-root": language.t("flag_reason.cache_path"),
}

# --------------------------------------------------------------------------- DeepSeek (strata-dsv41)

DSV41_OPTS: tuple[Opt, ...] = (
    Opt("--max-context", "context", "option.max_context.text", "int", "engine",
        min=1024, max=1048576, families=("dsv41",), answer="placement",
        result="option.max_context.result"),
    Opt("--dspark", "draft", "option.dspark.text",
        "enum", "engine", values=("auto", "on", "off", "none"), default="auto", families=("dsv41",), answer="placement",
        result="option.dspark.result"),
    Opt("--dspark-conf", "draft", "option.dspark_conf.text",
        "number", "engine", min=0.0, max=1.0, families=("dsv41",), answer="placement", needs=("dspark_on",),
        result="option.dspark_conf.result"),
    Opt("--dspark-block", "draft", "option.dspark_block.text",
        "int", "engine", min=1, max=16, families=("dsv41",), answer="placement", needs=("dspark_on",),
        result="option.dspark_block.result"),
    Opt("--ssd-cache", "files", "option.ssd_cache.text",
        "number", "engine", min=0, default="option.ssd_cache.default", families=("dsv41",), answer="placement",
        result="option.ssd_cache.result"),
    Opt("--ssd-policy", "files", "option.ssd_policy.text",
        "enum", "engine", values=("lru", "lfu", "lfulru"), families=("dsv41",), answer="placement", needs=("ssd_cache",),
        result="option.ssd_policy.result"),
    Opt("--prefill-chunk", "prompt", "option.prefill_chunk.text",
        "int", "engine", min=256, max=262144, families=("dsv41",), answer="placement",
        default="option.prefill_chunk.default",
        origin="option.prefill_chunk.origin",
        result="option.prefill_chunk.result"),
    Opt("--threads", "cpu", "option.threads.text",
        "enum", "engine", values=("on", "off"), families=("dsv41",), answer="placement",
        result="option.threads.result"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.dsv41.text",
        "int", "engine", min=0, max=256, families=("dsv41",), answer="exact",
        result="option.cpu_threads.engine.dsv41.result"),
    Opt("--tp", "cards", "option.tp.text",
        "int", "engine", min=1, max=8, families=("dsv41",), answer="placement", needs=("two_cards",),
        result="option.tp.result"),
    Opt("--reserve-mib", "vram", "option.reserve_mib.text",
        "int", "engine", min=0, families=("dsv41",), answer="placement",
        result="option.reserve_mib.result"),
    Opt("--vram-experts", "vram", "option.vram_experts.text",
        "number", "engine", min=0.0, max=1.0, families=("dsv41",), answer="placement",
        result="option.vram_experts.result"),
    Opt("--mmap-experts", "files", "option.mmap_experts.engine.dsv41.text",
        "enum", "engine", values=("auto", "on", "off"), default="auto", families=("dsv41",), answer="placement",
        result="option.mmap_experts.engine.dsv41.result"),
    Opt("--no-expert-cache", "vram", "option.no_expert_cache.text",
        "bool", "engine", families=("dsv41",), answer="placement",
        result="option.no_expert_cache.result"),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.dsv41.text",
        "path", "engine", families=("dsv41",), answer="neutral",
        result="option.expert_profile.result"),
    Opt("--vision", "model", "option.vision.engine.qwen_dsv41.text", "bool", "engine", families=ALL_ITEMS, answer="neutral",
        default="option.vision.default", origin="option.vision.engine.qwen_dsv41.origin",
        needs=("vision_program",),
        result="option.vision.engine.qwen_dsv41.result"),
    Opt("--verbose", "developer", "option.verbose.text", "bool", "engine", families=("dsv41",), answer="neutral",
        result="option.verbose.result"),
    Opt("--eos", "developer", "option.eos.text", "int", "engine", min=0, families=("dsv41",), answer="neutral",
        result="option.eos.result"),
    # Die folgenden Reihen lesen in Strata-Steuerung 0.1.96: die DeepSeek-Engine fehlt auf diesem
    # Rechner, sie sind also gelesen, nicht gemessen. Die Werte stehen wörtlich in
    # strata_control/dsv41_fit.py (ENGINE_FLAGS 34-43, launch_plan 212-242) und
    # serve/dsv41_kind.py (engine_args 97-139); dsv41_family.py nennt die Vorgaben
    # (PARALLEL_MAX 8, choices 1/2/4/8, Zeile 240-242, DEFAULT_PARALLEL 1, DEFAULT_DSPARK 280).
    Opt("--mmproj", "model", "option.mmproj.engine.dsv41.text",
        "path", "engine", answer="placement", families=("dsv41",), needs=("vision_program",),
        result="option.mmproj.engine.dsv41.result",
        origin="option.mmproj.engine.dsv41.origin"),
    Opt("--vision-mode", "model", "option.vision_mode.engine.dsv41.text",
        "enum", "engine", values=("cpu", "gpu"), answer="placement", families=("dsv41",),
        needs=("vision_program",),
        result="option.vision_mode.engine.dsv41.result",
        origin="option.vision_mode.engine.dsv41.origin"),
    Opt("--vision-resident", "model", "option.vision_resident.engine.dsv41.text",
        "bool", "engine", answer="placement", families=("dsv41",), needs=("vision_program",),
        result="option.vision_resident.engine.dsv41.result",
        origin="option.vision_resident.engine.dsv41.origin"),
    Opt("--engram", "files", "option.engram.engine.dsv41.text",
        "path", "engine", answer="placement", families=("dsv41",),
        result="option.engram.engine.dsv41.result",
        origin="option.engram.engine.dsv41.origin"),
    Opt("--dspark-gguf", "draft", "option.dspark_gguf.engine.dsv41.text",
        "path", "engine", answer="placement", families=("dsv41",), needs=("dspark_on",),
        result="option.dspark_gguf.engine.dsv41.result",
        origin="option.dspark_gguf.engine.dsv41.origin"),
    Opt("--parallel", "context", "option.parallel.engine.dsv41.text",
        "int", "engine", min=1, max=8, values=("1", "2", "4", "8"), default="1",
        answer="neutral", families=("dsv41",),
        result="option.parallel.engine.dsv41.result",
        origin="option.parallel.engine.dsv41.origin"),
)

# ------------------------------------------------- Muse-Glimmer (strata-glimmer, strata-muse)
# Die Namen stehen wörtlich in strata_control/glimmer_fit.py (ENGINE_FLAGS) und in
# serve/muse_kind.py. Seit 28.12.2026 ist die Glimmer-Engine auf diesem Rechner installiert
# (components/shapes/glimmer/engine/0.1.94-...): die Liste folgt ihrer eigenen Nutzung, die
# `strata-glimmer --help` auf diesem Rechner schreibt, und ist damit gemessen, nicht gelesen.
# muse_kind.py hält dagegen fest, dass Muse die Flash-Next-Schalter der Serve-Schicht nicht nimmt
# (--vram-reserve-mib, --resident-budget-gib, --batch, --expert-cache, die Expert-Profiltabelle)
# und ein unbekannter Schalter mit einer Zeile auf der Engine-Ausgabe übergangen wird.
#
# Zwei Reihen fielen dem Messlauf zum Opfer: `--chunk` und `--tier-hot` melden bei
# `strata-glimmer --serve` die Zeile „ignoring unknown argument in --serve mode" — die Engine
# nimmt sie nicht (28.12.2026, Engine 0.1.94). Der rechte Name für den Leschritt ist
# `--prefill-chunk`, und die Schicht-Stufe heißt bei dieser Engine nicht --tier-hot.

GLIMMER_OPTS: tuple[Opt, ...] = (
    Opt("--ctx", "context", "option.ctx.text",
        "int", "engine", min=1024, max=1048576, answer="neutral", families=GLIMMER,
        result="option.ctx.result",
        origin="option.ctx.engine.glimmer.origin"),
    Opt("--max-context", "context", "option.max_context.text",
        "int", "engine", min=1024, max=1048576, answer="placement", families=GLIMMER,
        result="option.max_context.result",
        origin="option.max_context.engine.glimmer.origin"),
    Opt("--parallel", "context", "option.parallel.engine.glimmer.text",
        "int", "engine", min=1, max=8, answer="neutral", families=GLIMMER,
        result="option.parallel.engine.glimmer.result",
        origin="option.parallel.engine.glimmer.origin"),
    Opt("--prefill-chunk", "context", "option.prefill_chunk.engine.glimmer.text",
        "int", "engine", min=1, answer="placement", families=GLIMMER,
        result="option.prefill_chunk.engine.glimmer.result",
        origin="option.prefill_chunk.engine.glimmer.origin"),
    Opt("--prefill-fp8", "context", "option.prefill_fp8.engine.glimmer.text",
        "enum", "engine", values=("auto", "0", "1"), default="auto", answer="placement",
        families=GLIMMER,
        result="option.prefill_fp8.engine.glimmer.result",
        origin="option.prefill_fp8.engine.glimmer.origin"),
    Opt("--kv", "context", "option.kv.engine.glimmer.text",
        "enum", "engine", values=("auto", "fp16", "q8_0", "q5_0", "q4_0", "q4_1", "nvfp4"),
        default="auto", answer="placement", families=GLIMMER,
        result="option.kv.engine.glimmer.result",
        result_long="option.kv.engine.glimmer.result_long",
        origin="option.kv.engine.glimmer.origin"),
    Opt("--kv-swa", "context", "option.kv_swa.engine.glimmer.text",
        "enum", "engine", values=("auto", "fp16", "q8_0"), default="auto", answer="placement",
        families=GLIMMER,
        result="option.kv_swa.engine.glimmer.result",
        result_long="option.kv_swa.engine.glimmer.result_long",
        origin="option.kv_swa.engine.glimmer.origin"),
    Opt("--kv-init", "context", "option.kv_init.engine.glimmer.text",
        "int", "engine", min=1, answer="placement", families=GLIMMER,
        result="option.kv_init.engine.glimmer.result",
        origin="option.kv_init.engine.glimmer.origin"),
    Opt("--elastic", "context", "option.elastic.engine.glimmer.text",
        "enum", "engine", values=("0", "1"), answer="placement", families=GLIMMER,
        result="option.elastic.engine.glimmer.result",
        origin="option.elastic.engine.glimmer.origin"),
    Opt("--host-selector", "vram", "option.host_selector.text",
        "text", "engine", answer="placement", families=GLIMMER,
        result="option.host_selector.result",
        origin="option.host_selector.origin"),
    Opt("--kv-spill-dir", "vram", "option.kv_spill_dir.engine.glimmer.text",
        "path", "engine", answer="placement", families=GLIMMER,
        result="option.kv_spill_dir.engine.glimmer.result",
        origin="option.kv_spill_dir.engine.glimmer.origin"),
    Opt("--split-layer", "cards", "option.split_layer.engine.glimmer.text",
        "int", "engine", min=0, max=52, answer="placement", families=GLIMMER,
        needs=("two_cards",),
        result="option.split_layer.engine.glimmer.result",
        origin="option.split_layer.engine.glimmer.origin"),
    Opt("--gpus", "cards", "option.gpus.engine.glimmer.text",
        "int", "engine", min=1, max=8, answer="neutral", families=GLIMMER,
        result="option.gpus.engine.glimmer.result",
        origin="option.gpus.engine.glimmer.origin"),
    Opt("--tp", "cards", "option.tp.engine.glimmer.text",
        "enum", "engine", values=("auto", "0", "1"), default="auto", answer="placement",
        families=GLIMMER,
        result="option.tp.engine.glimmer.result",
        origin="option.tp.engine.glimmer.origin"),
    Opt("--slot-cache-mib", "vram", "option.slot_cache_mib.engine.glimmer.text",
        "int", "engine", min=0, answer="placement", families=GLIMMER,
        result="option.slot_cache_mib.engine.glimmer.result",
        origin="option.slot_cache_mib.engine.glimmer.origin"),
    Opt("--cpu-ffn", "cpu", "option.cpu_ffn.engine.glimmer.text",
        "text", "engine", answer="placement", families=GLIMMER,
        result="option.cpu_ffn.engine.glimmer.result",
        origin="option.cpu_ffn.engine.glimmer.origin"),
    Opt("--fast-exp2", "cpu", "option.fast_exp2.engine.glimmer.text",
        "bool", "engine", answer="placement", families=GLIMMER,
        result="option.fast_exp2.engine.glimmer.result",
        origin="option.fast_exp2.engine.glimmer.origin"),
    Opt("--no-tc16", "cpu", "option.no_tc16.engine.glimmer.text",
        "bool", "engine", answer="placement", families=GLIMMER,
        result="option.no_tc16.engine.glimmer.result",
        origin="option.no_tc16.engine.glimmer.origin"),
    Opt("--suffix", "draft", "option.suffix.engine.glimmer.text",
        "bool", "engine", answer="placement", families=GLIMMER,
        result="option.suffix.engine.glimmer.result",
        origin="option.suffix.engine.glimmer.origin"),
    Opt("--draft", "draft", "option.draft.engine.glimmer.text",
        "path", "engine", answer="placement", families=GLIMMER,
        result="option.draft.engine.glimmer.result",
        origin="option.draft.engine.glimmer.origin"),
    Opt("--draft-k", "draft", "option.draft_k.engine.glimmer.text",
        "enum", "engine", values=("4", "7", "8", "15"), answer="placement", families=GLIMMER,
        needs=("draft_on",),
        result="option.draft_k.engine.glimmer.result",
        origin="option.draft_k.engine.glimmer.origin"),
    Opt("--vision-mode", "model", "option.vision_mode.text",
        "enum", "engine", values=("auto", "cpu", "gpu"), default="auto", answer="neutral",
        families=GLIMMER,
        result="option.vision_mode.result",
        origin="option.vision_mode.engine.glimmer.origin"),
    Opt("--mmproj", "model", "option.mmproj.engine.glimmer.text",
        "path", "engine", answer="neutral", families=GLIMMER,
        result="option.mmproj.engine.glimmer.result",
        result_long="option.mmproj.engine.glimmer.result_long",
        origin="option.mmproj.engine.glimmer.origin"),
    Opt("--mmproj-ram", "model", "option.mmproj_ram.engine.glimmer.text",
        "enum", "engine", values=("0", "1"), default="0", answer="placement", families=GLIMMER,
        result="option.mmproj_ram.engine.glimmer.result",
        origin="option.mmproj_ram.engine.glimmer.origin"),
    Opt("ui_vision_enabled", "model", "option.vision_enabled.engine.glimmer.text",
        "bool", "server", default="option.vision_enabled.default", answer="neutral",
        families=GLIMMER,
        result="option.vision_enabled.engine.glimmer.result",
        result_long="option.vision_enabled.engine.glimmer.result_long",
        origin="option.vision_enabled.engine.glimmer.origin"),
)

# --------------------------------------------------- Ling 3.2 Air (strata-ling32)
# Die Namen stehen wörtlich in strata_control/ling32_fit.py und in serve/ling32_kind.py. Auch hier:
# gelesen, nicht gemessen — die Engine fehlt auf diesem Rechner. Die Worte für die Speicherstufe
# (--tier A|B|C, TIER_FLAG in ling32_fit.py) und die Sprungbreite des Experten-Übersprungens
# (--skip-tau, env STRATA_L32_SKIP_TAU) sind dort belegt.

LING32_OPTS: tuple[Opt, ...] = (
    Opt("--ctx", "context", "option.ctx.text",
        "int", "engine", min=1024, max=1048576, answer="neutral", families=LING32,
        result="option.ctx.result",
        origin="option.ctx.engine.ling32.origin"),
    Opt("--chunk", "context", "option.chunk.engine.ling32.text",
        "int", "engine", min=1, answer="placement", families=LING32,
        result="option.chunk.engine.ling32.result",
        result_long="option.chunk.engine.ling32.result_long",
        origin="option.chunk.engine.ling32.origin"),
    Opt("--threads", "cpu", "option.threads.engine.ling32.text",
        "int", "engine", min=1, max=256, answer="neutral", families=LING32,
        result="option.threads.engine.ling32.result",
        origin="option.threads.engine.ling32.origin"),
    Opt("--tier", "vram", "option.tier.text",
        "enum", "engine", values=("auto", "vram", "hybrid", "nvme"), default="auto",
        answer="placement", families=LING32,
        result="option.tier.result",
        result_long="option.tier.result_long",
        origin="option.tier.origin"),
    Opt("--tier-pool", "vram", "option.tier_pool.text",
        "enum", "engine", values=("auto", "on", "off"), default="auto", answer="placement",
        families=LING32,
        result="option.tier_pool.result",
        result_long="option.tier_pool.result_long",
        origin="option.tier_pool.origin"),
    Opt("--vram-budget-gib", "vram", "option.vram_budget_gib.text",
        "number", "engine", min=0, answer="placement", families=LING32,
        result="option.vram_budget_gib.result",
        origin="option.vram_budget_gib.origin"),
    Opt("--ram-budget-gib", "files", "option.ram_budget_gib.text",
        "number", "engine", min=0, answer="placement", families=LING32,
        result="option.ram_budget_gib.result",
        origin="option.ram_budget_gib.origin"),
    Opt("--turbo-ssd", "files", "option.turbo_ssd.text",
        "bool", "engine", answer="placement", families=LING32,
        result="option.turbo_ssd.result",
        origin="option.turbo_ssd.origin"),
    Opt("--map-experts", "files", "option.map_experts.engine.ling32.text",
        "bool", "engine", answer="placement", families=LING32,
        result="option.map_experts.engine.ling32.result",
        origin="option.map_experts.engine.ling32.origin"),
    Opt("--cpu-coexec", "cpu", "option.cpu_coexec.text",
        "int", "engine", min=0, max=256, answer="placement", families=LING32,
        result="option.cpu_coexec.result",
        origin="option.cpu_coexec.origin"),
    Opt("--tc", "cpu", "option.tc.text",
        "int", "engine", min=1, max=256, answer="placement", families=LING32,
        backends=("cuda",),
        result="option.tc.result",
        result_long="option.tc.result_long",
        origin="option.tc.origin"),
    Opt("--tc-moe", "cpu", "option.tc_moe.text",
        "int", "engine", min=1, max=512, answer="placement", families=LING32,
        backends=("cuda",),
        result="option.tc_moe.result",
        origin="option.tc_moe.origin"),
    Opt("--mla-kernel", "cpu", "option.mla_kernel.text",
        "enum", "engine", values=("auto", "simt"), default="auto", answer="placement",
        families=LING32, backends=("cuda",),
        result="option.mla_kernel.result",
        origin="option.mla_kernel.origin"),
    Opt("--graph", "cpu", "option.graph.engine.ling32.text",
        "bool", "engine", answer="placement", families=LING32,
        result="option.graph.engine.ling32.result",
        origin="option.graph.engine.ling32.origin"),
    Opt("--skip-tau", "vram", "option.skip_tau.text",
        "number", "engine", min=0.0, max=1.0, answer="quality", families=LING32,
        result="option.skip_tau.result",
        result_long="option.skip_tau.result_long",
        origin="option.skip_tau.origin"),
    Opt("--spec-block", "draft", "option.spec_block.engine.ling32.text",
        "int", "engine", min=1, max=16, answer="placement", families=LING32,
        needs=("spec_on",),
        result="option.spec_block.engine.ling32.result",
        origin="option.spec_block.engine.ling32.origin"),
    Opt("--spec-k", "draft", "option.spec_k.text",
        "int", "engine", min=1, max=16, answer="placement", families=LING32,
        needs=("spec_on",),
        result="option.spec_k.result",
        origin="option.spec_k.origin"),
    Opt("--spec-adaptive", "draft", "option.spec_adaptive.text",
        "bool", "engine", answer="placement", families=LING32,
        needs=("spec_on",),
        result="option.spec_adaptive.result",
        origin="option.spec_adaptive.origin"),
    Opt("--mtp-auto", "draft", "option.mtp_auto.text",
        "path", "engine", answer="neutral", families=LING32,
        result="option.mtp_auto.result",
        origin="option.mtp_auto.origin"),
    Opt("thinking", "sampling", "option.thinking.text",
        "enum", "engine", values=("on", "off"), default="off", answer="longer", families=LING32,
        result="option.thinking.result",
        result_long="option.thinking.result_long",
        origin="option.thinking.origin"),
    Opt("--vision-device", "model", "option.vision_device.text",
        "enum", "engine", values=("cpu", "gpu"), answer="neutral", families=LING32,
        needs=("vision_program",),
        result="option.vision_device.result",
        origin="option.vision_device.origin"),
    Opt("--vision-max-pixels", "model", "option.vision_max_pixels.text",
        "int", "engine", min=0, answer="neutral", families=LING32,
        needs=("vision_program",),
        result="option.vision_max_pixels.result",
        origin="option.vision_max_pixels.origin"),
    # Gelesen in Strata-Steuerung 0.1.96 (die Ling-Engine fehlt auf diesem Rechner): der Pfad
    # steht in args, ling32_family.py 68-74 schreibt ihn, serve/ling32_kind.py 146-165 wirft ihn
    # weg, wenn die Engine `images≠1` meldet.
    Opt("--vision", "files", "option.vision.engine.ling32.text",
        "path", "engine", answer="placement", families=LING32,
        result="option.vision.engine.ling32.result",
        origin="option.vision.engine.ling32.origin"),
)

# ----------------------------------------------------------- Hy4-Flash (strata-hy4)
# Die Namen stehen wörtlich in strata_control/hy4_fit.py, hy4_family.py und in serve/hy4_kind.py.
# Gelesen, nicht gemessen. Hy4-Flash dient mit **einer** Karte in einer Anfrage (hy4_fit.py:
# „hy4-flash currently serves one inference request at the time“); die Speicherarten heßen
# --ssd-experts, --ram-experts-gb und --expert-vram.

HY4_OPTS: tuple[Opt, ...] = (
    Opt("--context", "context", "option.context.engine.hy4.text",
        "int", "engine", min=1024, max=1048576, answer="neutral", families=HY4,
        result="option.context.engine.hy4.result",
        origin="option.context.engine.hy4.origin"),
    Opt("--max-context", "context", "option.max_context.text",
        "int", "engine", min=1024, max=1048576, answer="placement", families=HY4,
        result="option.max_context.result",
        origin="option.max_context.engine.hy4.origin"),
    Opt("--parallel", "context", "option.parallel.engine.hy4.text",
        "int", "engine", min=1, max=1, default="1", answer="neutral", families=HY4,
        result="option.parallel.engine.hy4.result",
        origin="option.parallel.engine.hy4.origin"),
    Opt("--prefill-chunk", "prompt", "option.prefill_chunk.engine.hy4.text",
        "int", "engine", min=256, max=262144, answer="placement", families=HY4,
        result="option.prefill_chunk.engine.hy4.result",
        origin="option.prefill_chunk.engine.hy4.origin"),
    Opt("--expert-vram", "vram", "option.expert_vram.text",
        "number", "engine", min=0, answer="placement", families=HY4,
        result="option.expert_vram.result",
        origin="option.expert_vram.origin"),
    Opt("--ram-experts-gb", "files", "option.ram_experts_gb.text",
        "number", "engine", min=0, answer="placement", families=HY4,
        result="option.ram_experts_gb.result",
        result_long="option.ram_experts_gb.result_long",
        origin="option.ram_experts_gb.origin"),
    Opt("--ssd-experts", "files", "option.ssd_experts.text",
        "bool", "engine", answer="placement", families=HY4,
        result="option.ssd_experts.result",
        result_long="option.ssd_experts.result_long",
        origin="option.ssd_experts.origin"),
    Opt("--no-resident-experts", "vram", "option.no_resident_experts.text",
        "bool", "engine", answer="placement", families=HY4,
        result="option.no_resident_experts.result",
        origin="option.no_resident_experts.origin"),
    Opt("--layer-split", "cards", "option.layer_split.engine.hy4.text",
        "int", "engine", min=0, max=100, answer="placement", families=HY4,
        needs=("two_cards",),
        result="option.layer_split.engine.hy4.result",
        origin="option.layer_split.engine.hy4.origin"),
    Opt("--gpus", "cards", "option.gpus.engine.hy4.text",
        "int", "engine", min=1, max=8, answer="neutral", families=HY4,
        result="option.gpus.engine.hy4.result",
        origin="option.gpus.engine.hy4.origin"),
    Opt("--threads", "cpu", "option.threads.engine.hy4.text",
        "int", "engine", min=1, max=256, answer="neutral", families=HY4,
        result="option.threads.engine.hy4.result",
        origin="option.threads.engine.hy4.origin"),
    Opt("--session-reuse", "cache", "option.session_reuse.text",
        "enum", "engine", values=("1", "0"), default="1", answer="placement", families=HY4,
        result="option.session_reuse.result",
        origin="option.session_reuse.origin"),
    Opt("--conversation-cache-mib", "cache", "option.conversation_cache_mib.engine.hy4.text",
        "int", "engine", min=0, answer="placement", families=HY4,
        result="option.conversation_cache_mib.engine.hy4.result",
        origin="option.conversation_cache_mib.engine.hy4.origin"),
    Opt("--conversation-cache-slots", "cache", "option.conversation_cache_slots.engine.hy4.text",
        "int", "engine", min=0, answer="neutral", families=HY4,
        result="option.conversation_cache_slots.engine.hy4.result",
        origin="option.conversation_cache_slots.engine.hy4.origin"),
    Opt("--draft", "draft", "option.draft.engine.hy4.text",
        "enum", "engine", values=("off", "dfly2"), default="dfly2", answer="placement", families=HY4,
        result="option.draft.engine.hy4.result",
        result_long="option.draft.engine.hy4.result_long",
        origin="option.draft.engine.hy4.origin"),
    Opt("--draft-tokens", "draft", "option.draft_tokens.engine.hy4.text",
        "int", "engine", min=1, max=7, answer="placement", families=HY4,
        result="option.draft_tokens.engine.hy4.result",
        origin="option.draft_tokens.engine.hy4.origin"),
    Opt("--dfly-model", "draft", "option.dfly_model.text",
        "path", "engine", answer="neutral", families=HY4,
        result="option.dfly_model.result",
        origin="option.dfly_model.origin"),
    Opt("--vision-shard", "model", "option.vision_shard.text",
        "bool", "engine", answer="neutral", families=HY4,
        needs=("vision_program",),
        result="option.vision_shard.result",
        origin="option.vision_shard.origin"),
    # Die folgenden drei Reihen lesen in Strata-Steuerung 0.1.96 (die Hy4-Engine fehlt auf diesem
    # Rechner): setup.py 14987-14989 schreibt --vision und --engram in args, serve/hy4_kind.py
    # 165-173 macht --vision-mode aus dem Schlüssel vision_mode (cpu oder gpu, cpu ohne Karten-
    # platz), hy4_family.py 40 hält DEFAULT_VISION True fest und serve wirft das Bild, wenn
    # `--info` mit images≠1 meldet.
    Opt("--vision", "files", "option.vision.engine.hy4.text",
        "path", "engine", answer="placement", families=HY4,
        result="option.vision.engine.hy4.result",
        origin="option.vision.engine.hy4.origin"),
    Opt("--vision-mode", "model", "option.vision_mode.engine.hy4.text",
        "enum", "engine", values=("cpu", "gpu"), default="cpu", answer="placement", families=HY4,
        needs=("vision_program",),
        result="option.vision_mode.engine.hy4.result",
        origin="option.vision_mode.engine.hy4.origin"),
    Opt("--engram", "files", "option.engram.engine.hy4.text",
        "path", "engine", answer="placement", families=HY4,
        result="option.engram.engine.hy4.result",
        origin="option.engram.engine.hy4.origin"),
)

# --------------------------------------------------------------- Inkling-2-Mini (strata-inkling)
# Der Läufer `strata-inkling` hält bei den Startargumenten `--max-context` fest
# (serve/inkling_kind.py::build_start_args, Zeile 240); er steht wörtlich in der Hilfe des
# Läufers. Gelesen, nicht gemessen. Eine Kontextverlängerung über den angelernten Rahmen hinaus
# (bei den großen Engine-Zweigen --rope-scaling yarn) gibt es beim Inkling-Läufer nicht.

INKLING_OPTS: tuple[Opt, ...] = (
    Opt("--max-context", "context", "option.max_context.text",
        "int", "engine", min=1024, max=1048576, answer="placement", families=INKLING2,
        result="option.max_context.result",
        result_long="option.max_context.result_long",
        origin="option.max_context.engine.inkling2.origin"),
    # Die folgenden Reihen halten sich an die Hilfsseite des Läufers selbst (28.12.2026 auf diesem
    # Rechner gemessen: `strata-inkling --help`, Fassung 0.1.83). Die serve-Zeile nennt, was ein
    # laufendes Modell annimmt, die bench-Zeile das, was nur beim Messlauf der Engine zählt; die
    # Startdatei dieser Maschine (`strata-inkling-2-mini-sq-10.json`) schreibt --vision,
    # --vision-reader, --vram-experts-gb, --ram-experts-gb und --ssd-experts in args, die also
    # auch im Laufbetrieb stehen dürfen. Werkzeuge der Engine (--info, --selfcheck, --bench,
    # --kld-eval, --prompt-len, --gen, --verify-hash) haben hier nichts verloren.
    Opt("--parallel", "context", "option.parallel.engine.inkling2.text",
        "int", "engine", min=1, max=64, regel="1..64", answer="neutral", families=INKLING2,
        result="option.parallel.engine.inkling2.result",
        origin="option.parallel.engine.inkling2.origin"),
    Opt("--kv", "context", "option.kv.engine.inkling2.text",
        "enum", "engine", values=("auto", "fp16", "fp8", "k8v8", "k8v4"), default="auto",
        answer="placement", families=INKLING2,
        result="option.kv.engine.inkling2.result",
        result_long="option.kv.engine.inkling2.result_long",
        origin="option.kv.engine.inkling2.origin"),
    Opt("--kv-offload", "context", "option.kv_offload.engine.inkling2.text",
        "enum", "engine", values=("auto", "on", "off"), default="auto", answer="placement",
        families=INKLING2,
        result="option.kv_offload.engine.inkling2.result",
        origin="option.kv_offload.engine.inkling2.origin"),
    Opt("--kv-prealloc", "context", "option.kv_prealloc.engine.inkling2.text",
        "bool", "engine", answer="placement", families=INKLING2,
        result="option.kv_prealloc.engine.inkling2.result",
        result_long="option.kv_prealloc.engine.inkling2.result_long",
        origin="option.kv_prealloc.engine.inkling2.origin"),
    Opt("--draft", "draft", "option.draft.engine.inkling2.text",
        "enum", "engine", values=("auto", "dspark", "off"), default="auto", answer="placement",
        families=INKLING2,
        result="option.draft.engine.inkling2.result",
        origin="option.draft.engine.inkling2.origin"),
    Opt("--dspark", "draft", "option.dspark.engine.inkling2.text",
        "path", "engine", answer="placement", families=INKLING2, needs=("draft_on",),
        result="option.dspark.engine.inkling2.result",
        origin="option.dspark.engine.inkling2.origin"),
    Opt("--vision", "files", "option.vision.engine.inkling2.text",
        "path", "engine", answer="placement", families=INKLING2,
        result="option.vision.engine.inkling2.result",
        origin="option.vision.engine.inkling2.origin"),
    Opt("--vision-reader", "model", "option.vision_reader.engine.inkling2.text",
        "enum", "engine", values=("auto", "gpu", "cpu"), default="auto", answer="placement",
        families=INKLING2,
        result="option.vision_reader.engine.inkling2.result",
        origin="option.vision_reader.engine.inkling2.origin"),
    Opt("--vision-idle-s", "files", "option.vision_idle_s.engine.inkling2.text",
        "int", "engine", min=0, answer="neutral", families=INKLING2,
        result="option.vision_idle_s.engine.inkling2.result",
        origin="option.vision_idle_s.engine.inkling2.origin"),
    Opt("--gpu", "cards", "option.gpu.engine.inkling2.text",
        "int", "engine", min=0, answer="placement", families=INKLING2,
        result="option.gpu.engine.inkling2.result",
        origin="option.gpu.engine.inkling2.origin"),
    Opt("--gpus", "cards", "option.gpus.engine.inkling2.text",
        "int", "engine", min=1, max=4, regel="1..4", answer="placement", families=INKLING2,
        result="option.gpus.engine.inkling2.result",
        origin="option.gpus.engine.inkling2.origin"),
    Opt("--layer-split", "cards", "option.layer_split.engine.inkling2.text",
        "text", "engine", answer="placement", families=INKLING2, needs=("two_cards",),
        result="option.layer_split.engine.inkling2.result",
        origin="option.layer_split.engine.inkling2.origin"),
    Opt("--ep-split", "cards", "option.ep_split.engine.inkling2.text",
        "number", "engine", min=0, max=1, answer="placement", families=INKLING2,
        result="option.ep_split.engine.inkling2.result",
        origin="option.ep_split.engine.inkling2.origin"),
    Opt("--vram-experts-gb", "vram", "option.vram_experts_gb.engine.inkling2.text",
        "number", "engine", min=0, answer="placement", families=INKLING2,
        result="option.vram_experts_gb.engine.inkling2.result",
        origin="option.vram_experts_gb.engine.inkling2.origin"),
    Opt("--ram-experts-gb", "vram", "option.ram_experts_gb.engine.inkling2.text",
        "number", "engine", min=0, answer="placement", families=INKLING2,
        result="option.ram_experts_gb.engine.inkling2.result",
        origin="option.ram_experts_gb.engine.inkling2.origin"),
    Opt("--ssd-experts", "vram", "option.ssd_experts.engine.inkling2.text",
        "bool", "engine", answer="placement", families=INKLING2,
        result="option.ssd_experts.engine.inkling2.result",
        origin="option.ssd_experts.engine.inkling2.origin"),
    Opt("--vram-reserve-mib", "vram", "option.vram_reserve_mib.engine.inkling2.text",
        "int", "engine", min=0, answer="placement", families=INKLING2,
        result="option.vram_reserve_mib.engine.inkling2.result",
        origin="option.vram_reserve_mib.engine.inkling2.origin"),
    Opt("--cpu", "cpu", "option.cpu.engine.inkling2.text",
        "bool", "engine", answer="placement", families=INKLING2,
        result="option.cpu.engine.inkling2.result",
        origin="option.cpu.engine.inkling2.origin"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.inkling2.text",
        "int", "engine", min=1, answer="neutral", families=INKLING2,
        result="option.cpu_threads.engine.inkling2.result",
        origin="option.cpu_threads.engine.inkling2.origin"),
    Opt("--turbo", "model", "option.turbo.engine.inkling2.text",
        "bool", "engine", answer="different", families=INKLING2,
        result="option.turbo.engine.inkling2.result",
        origin="option.turbo.engine.inkling2.origin"),
    Opt("--turbo-max", "model", "option.turbo_max.engine.inkling2.text",
        "bool", "engine", answer="different", families=INKLING2,
        result="option.turbo_max.engine.inkling2.result",
        origin="option.turbo_max.engine.inkling2.origin"),
    Opt("--fast-kernels", "model", "option.fast_kernels.engine.inkling2.text",
        "bool", "engine", answer="different", families=INKLING2,
        result="option.fast_kernels.engine.inkling2.result",
        result_long="option.fast_kernels.engine.inkling2.result_long",
        origin="option.fast_kernels.engine.inkling2.origin"),
    # Die folgenden sechs Reihen nennt die Hilfsseite nicht; der Läufer-Datei selbst sind ihre
    # Schalter-Wörter aber zu entnehmen (28.12.2026 auf diesem Rechner gemessen: `grep` in
    # strata-inkling 0.1.83, die Wörter stehen in der Datei), und serve/inkling_kind.py schreibt
    # sie nur dann in die Startzeile, wenn die Datei das Schalter-Wort enthält (Zeilen 380-386,
    # 407-410). Die Werte stehen wörtlich in strata_control/inkling_family.py (Zeilen 43-51) und
    # serve/inkling_kind.py.
    Opt("--conversation-cache-dir", "cache", "option.conversation_cache_dir.engine.inkling2.text",
        "path", "engine", answer="neutral", families=INKLING2,
        result="option.conversation_cache_dir.engine.inkling2.result",
        origin="option.conversation_cache_dir.engine.inkling2.origin"),
    Opt("--conversation-cache-gb", "cache", "option.conversation_cache_gb.engine.inkling2.text",
        "number", "engine", min=0, default="8", answer="neutral", families=INKLING2,
        result="option.conversation_cache_gb.engine.inkling2.result",
        origin="option.conversation_cache_gb.engine.inkling2.origin"),
    Opt("--slot-cache-mib", "cache", "option.slot_cache_mib.engine.inkling2.text",
        "int", "engine", min=0, answer="neutral", families=INKLING2,
        result="option.slot_cache_mib.engine.inkling2.result",
        origin="option.slot_cache_mib.engine.inkling2.origin"),
    Opt("--draft-adapt", "draft", "option.draft_adapt.engine.inkling2.text",
        "bool", "engine", default="on", answer="placement", families=INKLING2,
        result="option.draft_adapt.engine.inkling2.result",
        origin="option.draft_adapt.engine.inkling2.origin"),
    Opt("--draft-beam", "draft", "option.draft_beam.engine.inkling2.text",
        "int", "engine", min=1, max=8, default="1", answer="placement", families=INKLING2,
        result="option.draft_beam.engine.inkling2.result",
        origin="option.draft_beam.engine.inkling2.origin"),
    Opt("--threads", "cpu", "option.threads.engine.inkling2.text",
        "int", "engine", min=1, answer="neutral", families=INKLING2,
        result="option.threads.engine.inkling2.result",
        origin="option.threads.engine.inkling2.origin"),
)

# --------------------------------------------------------------------------- Laufzeit-Konfiguration (Keys)

CONFIG_OPTS: tuple[Opt, ...] = (
    # Die Regeln und Vorgaben dieser Gruppe stammen aus serve/runconfig.py (EDITABLE, Zeile 21 bis 43)
    # und serve/server.py. `regel` ist wörtlich übernommen, `vorschlag` ist der Messbereich des Tuners.
    Opt("sampling.temperature", "sampling", "option.sampling_temperature.text",
        "number", "live", min=0.0, max=2.0, regel="num>=0", tip=(0.0, 1.5), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.sampling_temperature.default",
        base_value="option.sampling_temperature.base_value",
        result="option.sampling_temperature.result",
        result_long="option.sampling_temperature.result_long",
        origin="option.sampling_temperature.origin"),
    Opt("sampling.top_p", "sampling", "option.sampling_top_p.text",
        "number", "live", max=1.0, regel="0<x<=1", tip=(0.5, 1.0), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.sampling_top_p.default",
        base_value="option.sampling_top_p.base_value",
        result="option.sampling_top_p.result",
        result_long="option.sampling_top_p.result_long",
        origin="option.sampling_top_p.origin"),
    Opt("sampling.top_k", "sampling", "option.sampling_top_k.text",
        "int", "live", min=1, max=64, regel="1..64", tip=(5, 40), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.sampling_top_k.default",
        base_value="option.sampling_top_k.base_value",
        result="option.sampling_top_k.result",
        result_long="option.sampling_top_k.result_long",
        origin="option.sampling_top_k.origin"),
    Opt("sampling.min_p", "sampling", "option.sampling_min_p.text",
        "number", "live", min=0.0, max=1.0, regel="0<=x<=1", tip=(0.0, 0.5), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.sampling_min_p.default",
        base_value="option.sampling_min_p.base_value",
        result="option.sampling_min_p.result",
        origin="option.sampling_min_p.origin"),
    Opt("sampling.presence_penalty", "sampling", "option.presence_penalty.text",
        "number", "server", min=0.0, regel="num>=0", tip=(0.0, 1.0), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.presence_penalty.default",
        result="option.presence_penalty.result",
        origin="option.sampling_presence_penalty.origin"),
    Opt("reasoning_budget_tokens", "sampling", "option.reasoning_budget_tokens.text",
        "int", "live", min=0, regel="int>=0", tip=(0, 8192), answer="longer", families=ALL_ITEMS,
        default="option.reasoning_budget_tokens.default",
        result="option.reasoning_budget_tokens.result",
        result_long="option.reasoning_budget_tokens.result_long",
        origin="option.reasoning_budget_tokens.origin"),
    Opt("reasoning_effort", "sampling", "option.reasoning_effort.live.text",
        "enum", "live", values=("none", "low", "medium", "high", "xhigh"), answer="longer", families=ALL_ITEMS,
        legacy=True,
        default="option.reasoning_effort.live.default",
        result="option.reasoning_effort.live.result",
        result_long="option.reasoning_effort.live.result_long",
        origin="option.reasoning_effort.live.origin"),
    Opt("effort_position", "sampling", "option.effort_position.text",
        "enum", "server", values=("start", "end"), default="start", answer="longer", families=ALL_ITEMS,
        result="option.effort_position.result",
        result_long="option.effort_position.result_long",
        origin="option.effort_position.origin"),
    Opt("anthropic_thinking", "sampling", "option.anthropic_thinking.text",
        "enum", "server", values=("model", "on_request"), default="model", answer="longer", families=ALL_ITEMS,
        result="option.anthropic_thinking.result",
        result_long="option.anthropic_thinking.result_long",
        origin="option.anthropic_thinking.origin"),
    Opt("fit_max_tokens", "server", "option.fit_max_tokens.text",
        "bool", "server", default="option.fit_max_tokens.default", answer="neutral", families=ALL_ITEMS,
        result="option.fit_max_tokens.result",
        origin="option.fit_max_tokens.origin"),
    Opt("idle_unload_s", "server", "option.idle_unload_s.text",
        "number", "server", min=0, regel="num>=0", tip=(0, 600), answer="neutral", families=ALL_ITEMS,
        default="option.idle_unload_s.default",
        result="option.idle_unload_s.result",
        origin="option.idle_unload_s.origin"),
    Opt("min_free_vram_mib", "server", "option.min_free_vram_mib.text",
        "int", "server", min=0, tip=(0, 8192), answer="neutral", families=ALL_ITEMS,
        default="option.min_free_vram_mib.default",
        result="option.min_free_vram_mib.result",
        origin="option.min_free_vram_mib.origin"),
    Opt("mtp", "draft", "option.mtp.server.text",
        "bool", "server", default="option.mtp.default", answer="placement", families=QWEN,
        result="option.mtp.server.result",
        result_long="option.mtp.result_long",
        origin="option.mtp.server.origin"),
    Opt("drafting", "draft", "option.drafting.server.text",
        "enum", "server", values=("auto", "mtp", "dflash2", "off"), default="auto", answer="placement",
        families=QWEN,
        result="option.drafting.server.result",
        result_long="option.drafting.server.result_long",
        origin="option.drafting.server.origin"),
    Opt("lazy_load", "server", "option.lazy_load.text",
        "bool", "server", answer="neutral", families=ALL_ITEMS,
        default="option.lazy_load.default",
        result="option.lazy_load.result",
        origin="option.lazy_load.origin"),
    Opt("engine_silence_s", "server", "option.engine_silence_s.text",
        "number", "server", min=0, regel="num>=0", tip=(60, 600), default="300", answer="neutral", families=ALL_ITEMS,
        result="option.engine_silence_s.result",
        origin="option.engine_silence_s.origin"),
    Opt("api_monitor", "server", "option.api_monitor.text",
        "bool", "server", answer="neutral", families=ALL_ITEMS,
        default="option.api_monitor.default",
        result="option.api_monitor.result",
        origin="option.api_monitor.origin"),
    Opt("open_browser", "server", "option.open_browser.text",
        "bool", "server", answer="neutral", families=ALL_ITEMS,
        default="option.open_browser.default",
        result="option.open_browser.result",
        origin="option.open_browser.origin"),
    Opt("aliases", "server", "option.aliases.text",
        "text", "server", answer="neutral", families=ALL_ITEMS,
        default="option.aliases.default",
        result="option.aliases.result",
        origin="option.aliases.origin"),
    Opt("vram_reserve_mib", "vram", "option.vram_reserve_mib.server.text",
        "int", "server", min=0, default="700", answer="placement",
        families=tuple(f for f in ALL_ITEMS_FAMILIES if f != "nemochonk"),
        result="option.vram_reserve_mib.result",
        origin="option.vram_reserve_mib.server.origin"),
    # NemoChonk liest diesen Schlüssel in serve/nemochonk_kind.py: ncx plant daraus
    # --vram-gib/--ram-gib, die Legacy-Engine --vram-reserve-gb. Metal lässt ihn aus.
    Opt("vram_reserve_mib", "vram", "option.vram_reserve_mib.server.text",
        "int", "server", min=0, default="700", answer="placement", families=NEMO,
        backends=("cuda", "hip", "sycl"),
        result="option.vram_reserve_mib.result",
        origin="option.vram_reserve_mib.server.nemochonk.origin"),
    # These keys are read by the Control at start (0.1.100), not invented as engine flags.
    # Metal-only keys stay out of this Linux catalogue on purpose.
    # Control 0.1.100 reads this key on the CUDA path too (serve/nemochonk_kind.py:601-634), where
    # it needs one NVIDIA card and growing GPU KV; the SYCL path (613-617) caps it at PARALLEL_MAX.
    Opt("parallel", "server", "option.parallel.engine.nemochonk.text",
        "int", "server", min=1, max=4, answer="placement",
        families=NEMO, backends=("cuda", "sycl"), needs=("nemo_ncx", "kv_grow"),
        result="option.parallel.engine.nemochonk.result",
        origin="option.parallel.engine.nemochonk.origin"),
    Opt("nemochonk_tier", "vram", "option.nemochonk_tier.text",
        "enum", "server", values=("auto", "vram", "hybrid", "nvme"), default="auto",
        answer="placement", families=NEMO, backends=("cuda", "hip", "sycl"),
        result="option.nemochonk_tier.result",
        origin="option.nemochonk_tier.origin"),
    Opt("nemochonk_vision_device", "model", "option.nemochonk_vision_device.text",
        "enum", "server", values=("cpu", "gpu"), answer="placement", families=NEMO,
        needs=("nemo_ncx",),
        result="option.nemochonk_vision_device.result",
        origin="option.nemochonk_vision_device.origin"),
    Opt("ui_resource_profile", "server", "option.ui_resource_profile.text",
        "enum", "server", values=("performance", "work"), default="performance",
        answer="placement", families=NEMO, needs=("nemo_ncx",),
        result="option.ui_resource_profile.result",
        origin="option.ui_resource_profile.origin"),
)

# --------------------------------------------------------------------------- pro Anfrage

REQUEST_OPTS: tuple[Opt, ...] = (
    Opt("temperature", "sampling", "option.temperature.text",
        "number", "anfrage", min=0.0, max=2.0, tip=(0.0, 1.5), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.temperature.default",
        base_value="option.temperature.base_value",
        result="option.temperature.result",
        result_long="option.temperature.result_long",
        origin="option.temperature.origin"),
    Opt("top_p", "sampling", "option.top_p.text",
        "number", "anfrage", max=1.0, tip=(0.5, 1.0), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.top_p.default",
        base_value="option.top_p.base_value",
        result="option.top_p.result",
        origin="option.top_p.origin"),
    Opt("top_k", "sampling", "option.top_k.text",
        "int", "anfrage", min=1, max=64, tip=(5, 40), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.top_k.default",
        base_value="option.top_k.base_value",
        result="option.top_k.result",
        origin="option.top_k.origin"),
    Opt("min_p", "sampling", "option.min_p.text",
        "number", "anfrage", min=0.0, max=1.0, tip=(0.0, 0.5), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.min_p.default",
        base_value="option.min_p.base_value",
        result="option.min_p.result",
        origin="option.min_p.origin"),
    Opt("seed", "sampling", "option.seed.request.text",
        "int", "anfrage", min=1, tip=(1, 8), answer="nonrepeatable", families=ALL_ITEMS_FAMILIES,
        default="option.seed.request.default",
        base_value="option.seed.request.base_value",
        result="option.seed.request.result",
        result_long="option.seed.request.result_long",
        origin="option.seed.request.origin"),
    Opt("max_tokens", "server", "option.max_tokens.text",
        "int", "anfrage", min=1, tip=(64, 2048), answer="longer", families=ALL_ITEMS_FAMILIES,
        default="option.max_tokens.default",
        result="option.max_tokens.result",
        result_long="option.max_tokens.result_long"),
    Opt("repetition_penalty", "sampling", "option.repetition_penalty.text",
        "number", "anfrage", min=0.0, max=3.0, tip=(1.0, 1.3), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.repetition_penalty.default",
        result="option.repetition_penalty.result"),
    Opt("presence_penalty", "sampling", "option.presence_penalty.text",
        "number", "anfrage", min=-2.0, max=2.0, tip=(0.0, 1.0), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.presence_penalty.default",
        result="option.presence_penalty.result"),
    Opt("frequency_penalty", "sampling", "option.frequency_penalty.text",
        "number", "anfrage", min=-2.0, max=2.0, tip=(0.0, 1.0), answer="different", families=ALL_ITEMS_FAMILIES,
        default="option.frequency_penalty.default",
        result="option.frequency_penalty.result"),
    Opt("reasoning_effort", "sampling", "option.reasoning_effort.request.text",
        "enum", "anfrage", values=("none", "low", "medium", "high"), answer="longer", families=ALL_ITEMS,
        legacy=True,
        default="option.reasoning_effort.request.default",
        result="option.reasoning_effort.request.result",
        result_long="option.reasoning_effort.request.result_long"),
    Opt("draft", "draft", "option.draft.request.text",
        "enum", "anfrage", values=("mtp", "dflash2"), families=QWEN, answer="placement", needs=("draft_auto",),
        result="option.draft.result"),
    Opt("cvec", "model", "option.cvec.text",
        "enum", "anfrage", values=("0", "1"), families=QWEN, answer="different", needs=("control_vector",),
        result="option.cvec.result",
        result_long="option.cvec.result_long"),
)

# --------------------------------------------------------------------------- Umgebungsvariablen

ENV_OPTS: tuple[Opt, ...] = (
    Opt("STRATA_KVA", "environment", "option.strata_kva.text",
        "enum", "engine", values=("1", "off"), default="option.strata_kva.default", answer="quality", families=QWEN,
        result="option.strata_kva.result",
        result_long="option.strata_kva.result_long",
        switch="Faster long prompts"),
    Opt("STRATA_ROUTE_PRIOR", "environment", "option.strata_route_prior.text",
        "enum", "engine", values=("1", "0"), default="option.strata_route_prior.default", answer="placement", families=QWEN, backends=("cuda",),
        result="option.strata_route_prior.result",
        switch="Faster answers on 12 GB NVIDIA cards"),
    Opt("STRATA_INK_TAIL_SKIP", "environment", "option.strata_ink_tail_skip.text",
        "enum", "engine", values=("turbo", "turbo-max"),
        default="option.strata_ink_tail_skip.default", answer="different", families=INKLING2,
        backends=("cuda", "hip"),
        result="option.strata_ink_tail_skip.result",
        result_long="option.strata_ink_tail_skip.result_long",
        origin="option.strata_ink_tail_skip.origin"),
    Opt("STRATA_PCIE_FRAC_DEFAULT", "environment", "option.strata_pcie_frac_default.text",
        "enum", "engine", values=("new", "old"), default="new", answer="placement", families=QWEN, backends=("hip",),
        result="option.strata_pcie_frac_default.result",
        switch="Faster answers on Radeon RX 9000"),
    Opt("STRATA_DEFAULTS", "environment", "option.strata_defaults.text",
        "enum", "engine", values=("026", "off"), default="option.strata_defaults.default", answer="placement", families=QWEN,
        result="option.strata_defaults.result"),
    Opt("STRATA_KV_GROW", "environment", "option.strata_kv_grow.text",
        "enum", "engine", values=("1", "0"), answer="exact", families=QWEN,
        default="option.strata_kv_grow.default",
        result="option.strata_kv_grow.result"),
    Opt("STRATA_MEMORY_LIMIT_MIB", "cache", "option.strata_memory_limit_mib.text",
        "int", "engine", min=0, families=QWEN, answer="neutral",
        default="option.strata_memory_limit_mib.default",
        result="option.strata_memory_limit_mib.result"),
    Opt("STRATA_PIPELINE_AUTO", "cards", "option.strata_pipeline_auto.text",
        "int", "engine", min=0, max=2, families=QWEN, needs=("two_cards",), answer="placement",
        default="option.strata_pipeline_auto.default",
        result="option.strata_pipeline_auto.result"),
    Opt("STRATA_COLD_OVERLAP", "files", "option.strata_cold_overlap.text",
        "int", "engine", min=0, max=8, families=QWEN, answer="placement",
        default="option.strata_cold_overlap.default",
        result="option.strata_cold_overlap.result",
        origin="option.strata_cold_overlap.origin"),
    Opt("STRATA_IO_PREFETCH", "files", "option.strata_io_prefetch.text",
        "enum", "engine", values=("1", "0"), families=QWEN, answer="placement",
        default="option.strata_io_prefetch.default",
        result="option.strata_io_prefetch.result",
        origin="option.strata_io_prefetch.origin"),
    Opt("STRATA_IO_PREFETCH_DEPTH", "files", "option.strata_io_prefetch_depth.text",
        "int", "engine", min=0, max=16, default="2", families=QWEN, answer="placement", needs=("io_prefetch",),
        result="option.strata_io_prefetch_depth.result",
        origin="option.strata_io_prefetch_depth.origin"),
    Opt("STRATA_IO_PF_THREADS", "files", "option.strata_io_pf_threads.text",
        "int", "engine", min=1, max=32, default="8", families=QWEN, answer="placement", needs=("io_prefetch",),
        result="option.strata_io_pf_threads.result",
        origin="option.strata_io_pf_threads.origin"),
    Opt("STRATA_IO_PF_GATE", "files", "option.strata_io_pf_gate.text",
        "enum", "engine", values=("1", "0"), families=QWEN, answer="placement", needs=("io_prefetch",),
        default="option.strata_io_pf_gate.default",
        result="option.strata_io_pf_gate.result"),
    Opt("STRATA_DETERMINISTIC", "developer", "option.strata_deterministic.text",
        "enum", "engine", values=("1", "0"), families=QWEN, answer="exact",
        default="option.strata_deterministic.default",
        result="option.strata_deterministic.result"),
    Opt("STRATA_SH_STREAM", "developer", "option.strata_sh_stream.text",
        "enum", "engine", values=("1", "0"), families=QWEN, backends=("hip",), answer="placement",
        default="option.strata_sh_stream.default",
        result="option.strata_sh_stream.result",
        outside="option.strata_sh_stream.outside"),
    Opt("STRATA_RDNA2_SGEMM", "developer", "option.strata_rdna2_sgemm.text",
        "enum", "engine", values=("all", "off"), families=QWEN, backends=("hip",), answer="placement",
        default="option.strata_rdna2_sgemm.default",
        result="option.strata_rdna2_sgemm.result",
        outside="option.strata_rdna2_sgemm.outside"),
    Opt("STRATA_HIP_WMMA", "developer", "option.strata_hip_wmma.text",
        "enum", "engine", values=("1", "0"), families=QWEN, backends=("hip",), answer="quality",
        default="option.strata_hip_wmma.default",
        result="option.strata_hip_wmma.result",
        result_long="option.strata_hip_wmma.result_long",
        outside="option.strata_hip_wmma.outside"),
    # Nur ncx liest diesen Reservewert in serve/nemochonk_kind.py. Die Legacy- und
    # Metal-Pfade verwenden ihn nicht; deshalb ist die ABI-Bedingung Teil der Option.
    Opt("STRATA_RAM_KEEP_GIB", "files", "option.strata_ram_keep_gib.text",
        "number", "engine", min=0, answer="placement", families=NEMO, needs=("nemo_ncx",),
        result="option.strata_ram_keep_gib.result",
        origin="option.strata_ram_keep_gib.origin"),
)

# --------------------------------------------------------------------------- die Startdateien

#: Jede Modellfamilie hat ihre **eigene Startdatei**. Sie allein entscheidet, welche Optionen und
#: welche Reasoning-Stufen gelten — nicht der Modellname (21.12.2026: `iq3_s` heißt intern wie eine
#: Qwen4-Vorlage, läuft aber mit `component:strata-engine` und braucht deshalb die Qwen3-Regeln).
#: Die Namen sind die `exe`-Felder der Configs; ein Anhang nach dem Schrägstrich zählt nicht mit.
@dataclass(frozen=True)
class Template:
    """Was eine Startdatei an Optionen und Reasoning-Stufen kennt."""
    start_file: str
    model_family: str
    deutsch: str
    reasoning_live: tuple[str, ...]      # was POST /settings und die Config-Prüfung annehmen
    reasoning_request: tuple[str, ...]   # was die einzelne Anfrage annimmt
    options: tuple[str, ...] = ()         # Namen der Optionen, die zu diesem Template gehören


START_TEMPLATES: tuple[Template, ...] = (
    Template("component:strata-engine", "qwen3", "Strata selbst (Qwen3.8 flash-next, Qwen3.6)",
            ("none", "low", "medium", "high"),
            ("none", "low", "medium", "high", "xhigh"),
            options=("qwen", "qwen3", "qwen36")),
    Template("component:strata-q4-lite", "qwen4", "Qwen4-35B-A3B",
            ("none", "low", "high", "xhigh"),
            ("none", "low", "high", "xhigh"),
            # The engine is a compile of the Strata engine program at the q4_lite
            # geometry (control 0.1.99, qwen4_family.py: "its command line is the
            # Strata engine's"), and ENGINE_FILE_FLAGS hands it the generic
            # Strata switches (--native, --mtp, --vision; verified by Q4-GGUF
            # running the real model): so the generic Qwen rows belong here too.
            options=("qwen4", "qwen")),
    Template("component:strata-inkling", "inkling2", "Inkling-2-Mini",
            ("none", "low", "medium", "high"),
            ("none", "minimal", "low", "medium", "high", "xhigh", "max"),
            options=("inkling2",)),
    Template("component:strata-nemochonk", "nemochonk", "Nemotron/Mistral 5 Nano",
            ("none", "low", "medium", "high", "max"),
            ("none", "low", "high", "max"),
            options=("nemochonk",)),
    # NemoChonk: die Config-Prüfung kennt medium und max (xhigh→max, serve/server_parts/http_api.py::
    # clean_shared_defaults), die Anfrage selbst nur low/high/max (serve/nemochonk_dialect.py:344, 350).
    # Vorgabe der Familie ist high (serve/nemochonk_kind.py:90).
    Template("component:strata-dsv41", "dsv41", "DeepSeek-V4.1-Flash-1214",
            ("none", "low", "medium", "high"),
            ("none", "low", "medium", "high", "max"),
            options=("dsv41",)),
    # DeepSeek: die Config-Prüfung des servers lässt nur none/low/medium/high zu (http_api.py:401,
    # dsv41 ist dort keine eigene Gruppe), die Familie selbst nennt none/low/medium/high/max
    # (strata_control/dsv41_family.py::REASONING_LEVELS, Vorgabe high).
    Template("component:strata-muse", "glimmer", "Meta Muse-Glimmer 1.5 30B",
            ("none", "low", "medium", "high", "xhigh"),
            ("none", "low", "medium", "high", "xhigh"),
            options=("glimmer",)),
    Template("component:strata-glimmer", "glimmer", "Meta Muse-Glimmer 1.5 30B",
            ("none", "low", "medium", "high", "xhigh"),
            ("none", "low", "medium", "high", "xhigh"),
            options=("glimmer",)),
    # Muse-Glimmer: die Config-Prüfung nimmt none/off/low/medium/high/xhigh (http_api.py:403, muse)
    # und kehrt max auf xhigh um; die Anfrage nimmt dasselbe, hat aber kein Aus — ihr nächster Wert
    # ist low (serve/muse_dialect.py::EFFORT und OFF_KWARGS). Beide Startdateien gehören zu ihr:
    # `strata-muse` und `strata-glimmer` (serve/muse_kind.py::EXE_PREFIXES).
    Template("component:strata-ling32", "ling32", "inclusionAI Ling-3.2-Air",
            ("none", "low", "medium", "high", "max"),
            ("none", "low", "medium", "high", "max"),
            options=("ling32",)),
    # Ling 3.2: die Config-Prüfung nimmt none/low/medium/high/max (http_api.py:401). Die einzelne
    # Anfrage entscheidet dagegen nur an: jede Stufe macht Denken an, nur none/off machen aus
    # (serve/ling32_dialect.py::wants_thinking). Vorgabe ist aus (P1, ling32_kind.py).
    Template("component:strata-hy4", "hy4", "Tencent Hy4-Flash",
            ("none", "low", "medium", "high", "max"),
            ("none", "low", "medium", "high", "max"),
            options=("hy4",)),
    # Hy4-Flash: die Config-Prüfung nimmt none/low/medium/high/max und kehrt xhigh auf max um
    # (http_api.py:395, 401). Die eigene Vorlage der Familie kennt nur no_think/high/max
    # (serve/hy4_dialect.py::EFFORT) — low und medium landen dort bei high.
)


def _start_file_name(exe: str) -> str:
    """Der reine Startdateiname aus dem `exe`-Feld einer Config (`component:strata-q4-lite/strata-q4-lite`)."""
    name = str(exe or "").strip()
    if name.startswith("component:"):
        name = name[len("component:"):]
    return name.split("/", 1)[0].strip().lower()


def template_for(exe: str) -> Template | None:
    """Die Optionen-Vorlage zu dieser Startdatei — None, wenn der Tuner sie nicht kennt."""
    name = _start_file_name(exe)
    if not name:
        return None
    for template in START_TEMPLATES:
        if _start_file_name(template.start_file) == name:
            return template
    return None


def options_for_template(exe: str, model_family: str = "") -> tuple[Opt, ...]:
    """Die Optionen, die zu dieser Startdatei und Modellfamilie gehören.

    Ein Template nennt seine Familien in ``options``. Eine Option gehört dazu, wenn eine ihrer
    Familien in der Liste steht. Ohne Template (unbekannte Startdatei) oder ohne ``options``
    in der Vorlage werden alle Optionen zurückgegeben — der Katalog bleibt dann vollständig.
    """
    template = template_for(exe)
    if not template or not template.options:
        return ALL_ITEMS_OPTS
    wanted = set(template.options)
    if model_family:
        wanted.add(model_family)
        wanted.update(familien_wörter(model_family))
    return tuple(opt for opt in ALL_ITEMS_OPTS
                 if any(f in wanted for f in opt.families))


def templates_lack(components: list[dict]) -> list[dict]:
    """Die Startdateien aus Stratas Update-Auskunft, für die es hier keine Vorlage gibt.

    Strata nennt in `shape_engines` jede Modellform mit ihrer Startdatei. Kommt ein Update eine
    neue Startdatei, fehlt dem Tuner die zugehörige Vorlage: dieselbe Zeile, die dann in der
    Oberfläche steht, sagt dem Nutzer, dass der Katalog für dieses Modell noch angepasst werden
    muss, statt stillschweigend die Qwen-Regeln zu benutzen.
    """
    missing = []
    for entry in components:
        name = _start_file_name(str(entry.get("name") or ""))
        if name and template_for(name) is None:
            missing.append({"name": name, "form": entry.get("form", ""),
                             "installiert": entry.get("installiert", ""),
                             "angeboten": entry.get("angeboten", "")})
    return missing


# --------------------------------------------------------------------------- Reasoning nach Familie

def _reasoning_opt(class_name: str, families: tuple[str, ...], values: tuple[str, ...],
                   typ: str = "enum", *, result: str = "", origin: str = "") -> Opt:
    """Eine Reasoning-Option mit den Werten des jeweiligen Modell-Dialekts."""
    return Opt(
        "reasoning_effort", "sampling",
        # Die beiden Zeilen heißen gleich und meinen doch Verschiedenes: die Config-Vorgabe und
        # der Wert der einzelnen Anfrage. Gleiche Sätze würden wie ein Duplik wirken.
        "option.reasoning_effort.live.text" if class_name == "live" else "option.reasoning_effort.request.text",
        typ, class_name, values=values,
        min=0.0 if typ == "reasoning" else None,
        max=1.0 if typ == "reasoning" else None,
        step="0.01" if typ == "reasoning" else "",
        levels=_STUFEN if typ == "reasoning" else (),
        default="option.reasoning_effort.general.default", answer="longer", families=families,
        result=result or "option.reasoning_effort.general.result",
        origin=origin or "option.reasoning_effort.general.origin",
    )


#: Zu welcher Familien-Gruppe eine Vorlage im Katalog gehört.
FAMILY_TO_TEMPLATE: dict[str, tuple[str, ...]] = {
    "qwen3": QWEN3, "qwen4": QWEN4, "inkling2": INKLING2, "nemochonk": NEMO, "dsv41": ("dsv41",),
    "glimmer": GLIMMER, "ling32": LING32, "hy4": HY4,
}

#: Sätze, die den Grund der Stufen erklären. Ling 3.2 und Hy4-Flash kennen weniger Zustände, als
#: ihre Namen hergeben: eine Anfrage an Ling entscheidet nur an oder aus (serve/ling32_dialect.py),
#: Hy4 kehrt low und medium auf high um (serve/hy4_dialect.py::EFFORT), und Muse-Glimmer hat kein
#: Aus — dort steht low an seiner Stelle (serve/muse_dialect.py::OFF_KWARGS). Ohne diesen Satz
#: stünde der allgemeine da, und der wäre für diese Familien falsch.
REASONING_RESULT: dict[tuple[str, str], str] = {
    ("ling32", "anfrage"): "option.reasoning_effort.ling32.request",
    ("hy4", "anfrage"): "option.reasoning_effort.hy4.request",
    ("glimmer", "anfrage"): "option.reasoning_effort.glimmer.request",
}

#: Familien, deren einzelne Anfrage Zahlen von 0 bis 0,99 annimmt statt fester Stufen
#: (serve/inkling_dialect.py::normalize_effort); alles darüber zählt als Maximum.
NUMBERS_STAGED = ("inkling2",)

#: Die Zahl, die hinter den benannten Stufen steckt (serve/inkling_dialect.py::EFFORT_LEVEL):
#: sie zeigt das Zahlenfeld, wenn man eine Stufe wählt.
_STUFEN = (("none", 0.0), ("minimal", 0.1), ("low", 0.2), ("medium", 0.7),
           ("high", 0.9), ("xhigh", 0.99), ("max", 0.99))

#: Eine Reasoning-Option je Familie: eine für Config und POST /settings, eine für die Anfrage.
#: Die Familien kommen dabei nur einmal vor — `strata-muse` und `strata-glimmer` sind dieselbe.
REASONING_OPTS: tuple[Opt, ...] = tuple(
    opt
    for familie in tuple(dict.fromkeys(t.model_family for t in START_TEMPLATES))
    for opt in (
        _reasoning_opt("live", FAMILY_TO_TEMPLATE[familie],
                       next(t.reasoning_live for t in START_TEMPLATES if t.model_family == familie),
                       "reasoning" if familie in NUMBERS_STAGED else "enum",
                       result=REASONING_RESULT.get((familie, "live"), "")),
        _reasoning_opt("anfrage", FAMILY_TO_TEMPLATE[familie],
                       next(t.reasoning_request for t in START_TEMPLATES if t.model_family == familie),
                       "reasoning" if familie in NUMBERS_STAGED else "enum",
                       result=REASONING_RESULT.get((familie, "anfrage"), "")),
    )
)


# Pfeiltasten-Schritte: Feldern mit ganzzahligen Werten bleibt Schritt 1; jedes andere Kommafeld
# schreitet mit 0,01 (Standard in to_dict, zwei Nachkommastellen, ein Pfeilklick = 0,01).
STEPS: dict[str, str] = {
    "--yarn-beta-fast": "1",
    "--yarn-beta-slow": "1",
    "idle_unload_s": "1",
    "engine_silence_s": "1",
}


ALL_ITEMS_OPTS: tuple[Opt, ...] = (ENGINE_OPTS + DSV41_OPTS + GLIMMER_OPTS + LING32_OPTS + HY4_OPTS
                                   + INKLING_OPTS + CONFIG_OPTS + REQUEST_OPTS + ENV_OPTS + REASONING_OPTS)
BY_NAME: dict[str, Opt] = {}
# Ältere Prüfskripte erwarten für eine unbekannte Qwen-Config den generischen Eintrag. Die
# familienabhängige Auswahl erfolgt ausdrücklich über option_fuer, nicht über diese Reihenfolge.
for _o in sorted(ALL_ITEMS_OPTS, key=lambda o: not o.legacy):
    BY_NAME.setdefault((_o.name, _o.class_name), _o)


def familien_wörter(fein: str) -> tuple[str, ...]:
    """Die Familiennamen, die für eine feine Familie gelten — der q36-Zweig gehört zur
    allgemeinen Engine dazu (0.1.71): seine Dateien laufen mit derselben Engine-Datei und dem
    allgemeinen Reasoning, haben aber ihren eigenen Parse-Block."""
    return ("qwen36", "qwen3") if fein == "qwen36" else ((fein,) if fein else ())


def family_fits(opt_families: tuple[str, ...], family: str, model_family: str = "") -> bool:
    """Ob eine Option zur breiten und zur feinen Modellfamilie passt."""
    if not opt_families:
        return True
    if model_family:
        return any(wort in opt_families for wort in familien_wörter(model_family)) or family in opt_families
    if family == "qwen":
        # Ohne erkennbare feine Familie bleibt der generische Qwen-Eintrag maßgeblich.
        return "qwen" in opt_families
    return family in opt_families


def option_for(name: str, class_name: str, family: str = "", model_family: str = "") -> Opt | None:
    """Die zu dieser Config passende Katalogoption, auch bei doppelten Namen.

    Ein detaillierter Familienname gewinnt immer. Nur bei einer unbekannten Qwen-Config wird der
    generische Legacy-Eintrag genommen; eine fremde Reasoning-Werteliste wird nie still gewählt.
    """
    candidates = [o for o in ALL_ITEMS_OPTS if o.name == name and o.class_name == class_name]
    if not candidates:
        return None
    if model_family:
        wörter = familien_wörter(model_family)
        for wort in wörter:
            for opt in sorted(candidates, key=lambda o: o.legacy):
                if wort in opt.families:
                    return opt
        # Wenn es familienabhängige Alternativen gibt, aber keine passt, nicht auf einen
        # anderen Dialekt ausweichen. Die eigene Engine-Familie der Config ist dabei kein
        # Ausweichen: eine qwen3-Config nimmt ihre qwen-Reihe, auch wenn derselbe Name bei
        # Hy4-Flash oder Muse-Glimmer eine andere Bedeutung hat (`--max-context`).
        eigene = any(family in o.families for o in candidates)
        if not eigene and any(any(f in DETAIL_FAMILIES for f in o.families) and
                              not any(f in ("qwen", "dsv41") for f in o.families)
                              for o in candidates):
            return None
    if family:
        for opt in candidates:
            if family in opt.families and not opt.legacy:
                return opt
        for opt in candidates:
            if family in opt.families:
                return opt
    if family == "qwen" and not model_family:
        for opt in candidates:
            if opt.legacy:
                return opt
    if not family and not model_family:
        return BY_NAME.get((name, class_name))
    return None


# Die Tempo-Option: Optionen, die nachweislich die Wörter/s oder die Reaktion einer Antwort bewegen.
# Nach dieser Regel ist die Liste gesetzt — alles, was sagt, was wo liegt (Grafikspeicher, Rechner,
# Festplatte), wie die Schichten nachgeladen werden, was vorgekaut wird und was das Modell selbst
# erzeugen muss. Nicht aufgenommen sind reine Text-, Zier- und Prüfoptionen (Rope, Bilder,
# Netzwerk, Logging) und solche, die nur den Start betreffen (lazy_load, idle_unload_s).
SPEED = {
    # Experten und Grafikspeicher: was auf der Karte steht, kostet Nachladen
    "--expert-cache", "--expert-cache-per-layer", "--no-expert-cache", "--expert-profile",
    "--expert-profile-save", "--expert-profile-save-every", "--vram-experts", "--vram-elastic",
    "--vram-reserve-mib", "--vram-reserve-later-mib", "--vram-segment-mib", "vram_reserve_mib",
    "--memory-limit-mib", "--reserve-mib", "--session-min-free-mib",
    "min_free_vram_mib", "--resident-budget-gib", "--resident-experts", "--resident-cpu-experts",
    "--mmap-experts", "--gpu-only-full", "--layer-split", "--graph-only",
    "--split-device", "--split-skip-if-fits", "--tp",
    # dieselben Lager bei den Formen-Engines von Ling 3.2, Hy4-Flash und Muse-Glimmer (die Namen
    # stehen in ihrer Steuerung: strata_control/ling32_fit.py::TIER_FLAG, strata_control/hy4_fit.py
    # ::ssd_mode_flags, serve/muse_kind.py::engine_args)
    "--tier", "--tier-pool", "--tier-hot", "--vram-budget-gib", "--ram-budget-gib",
    "--expert-vram", "--ram-experts-gb", "--ssd-experts", "--no-resident-experts",
    "--turbo-ssd", "--map-experts", "--host-selector", "--cpu-ffn",
    # Nachschichten und Anordnen während des Laufes
    "--adapt-async", "--adapt-decay", "--adapt-every", "--adapt-min-gain", "--adapt-swaps",
    "--peer-adapt-swaps", "--peer-device", "--peer-prefill-rows", "--peer-reserve-mib",
    "--peer-slots", "--sync-every-layer", "--trim-stage-weights", "--short-read",
    # Festplatte und Zwischenspeicher
    "--ssd-cache", "--ssd-policy", "--prompt-cache", "--prompt-cache-every", "--prompt-cache-spread",
    "--prompt-cache-tail", "--conversation-cache-mib", "--conversation-cache-min-free-mib",
    "--conversation-cache-min-tokens", "--conversation-cache-park-gain", "--conversation-cache-slots",
    "--ple-inflight", "--ple-io", "--ple-row-cache", "--no-ple-prefetch", "--prefill-head-alias",
    # Rechenarbeit und Vorladen
    "--prefill", "--prefill-chunk", "--prefill-pipe", "--prefill-until", "--no-prefill-borrow",
    "--chunk", "--session-reuse",
    "--kv", "--kv-grow", "--no-kv-grow", "--kv-resident", "--max-context", "--threads",
    "--cpu-coexec", "--tc", "--tc-moe", "--mla-kernel", "--graph",
    "--aux-cpus", "--cpu-threads", "--host-core", "--pool-affinity", "--pool-cores",
    "--pool-tasks", "--pool-workers", "--no-pool", "--no-host-worker", "--no-capture",
    "--pipeline-windows",
    # Spekulieren und Entwerfen (Spekulation)
    "drafting", "mtp",
    "--draft", "--draft-cap", "--draft-conf", "--draft-fallback", "--draft-model", "--dspark",
    "--dspark-block", "--dspark-conf", "--suffix-draft", "--spec", "--spec-long-ctx",
    "--spec-min-p", "--lookup-chain", "--lookup-chain-min", "--lookup-max-t", "--lookup-sizes",
    "--mtp", "--mtp-draft-vocab",
    "--mtp-hnorm", "--mtp-max-t", "--mtp-q4",
    "--spec-block", "--spec-k", "--spec-adaptive", "--mtp-auto", "--suffix", "--draft-tokens",
    # mehrere Anfragen gemeinsam und die Schubleiter dahinter
    "--batch", "--batch-mtp", "--batch-groups", "--prefill-yield-tokens",
    "--pcie-frac", "--pcie-mode", "--ram-keep-gib",
    # was die Anfrage erzeugen muss
    "reasoning_budget_tokens", "reasoning_effort", "max_tokens", "--greedy",
    "repetition_penalty", "presence_penalty", "frequency_penalty", "sampling.presence_penalty",
    # die Umgebungs-Schalter der Engine für ihre eigenen Tempowege
    "STRATA_COLD_OVERLAP", "STRATA_DEFAULTS", "STRATA_INK_TAIL_SKIP", "STRATA_IO_PF_GATE",
    "STRATA_IO_PF_THREADS",
    "STRATA_IO_PREFETCH", "STRATA_IO_PREFETCH_DEPTH", "STRATA_KVA", "STRATA_KV_GROW",
    "STRATA_MEMORY_LIMIT_MIB", "STRATA_PCIE_FRAC_DEFAULT", "STRATA_PIPELINE_AUTO",
    "STRATA_SH_STREAM", "STRATA_RDNA2_SGEMM", "STRATA_HIP_WMMA", "STRATA_ROUTE_PRIOR",
}
SPEED_BEGINNING = ("--adapt-", "--peer-", "--ple-", "--pool-", "--conversation-cache-",
                "--prompt-cache", "--mtp-", "--dspark-", "--spec-", "--vram-", "--prefill-")


def groups_text() -> list[dict[str, str]]:
    """Die Gruppen der Optionsseite mituebersetzt: GROUPS traegt Sprachschluessel
    (23.12.2026: ohne t() stand in den Ueberschriften group.server.title)."""
    return [{"id": g, "titel": language.t(t), "text": language.t(x)} for g, t, x in GROUPS]
