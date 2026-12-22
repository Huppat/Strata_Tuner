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
TEXT_FELDER = ("deutsch", "ergebnis", "ergebnis_lang", "standard", "grundwert", "regel",
               "warnung", "herkunft")

GRUPPEN: tuple[tuple[str, str, str], ...] = (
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
ANTWORT: dict[str, tuple[str, str]] = {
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
KLASSENWERTE = ("live", "anfrage", "server", "engine")


@dataclass(frozen=True)
class Opt:
    name: str                       # --flag, ENV-Name oder Konfigurations-Schlüssel
    gruppe: str
    deutsch: str                    # ein Satz in einfachen Worten
    typ: str                        # bool | int | zahl | text | pfad | enums | pfadliste
    klasse: str                     # live | anfrage | server | engine
    werte: tuple[str, ...] = ()     # feste Werte (enum); bei int/zahl nur Vorschläge
    min: float | None = None
    max: float | None = None
    regel: str = ""                 # die Prüfung, die Strata selbst anstellt (wörtlich aus der Quelle)
    vorschlag: tuple[float, float] = ()  # vom Tuner gesetzter Bereich für eine Messung, keine Grenze
    standard: str = ""              # wie die Engine es ohne Angabe macht
    grundwert: str = ""             # der Wert, der ohne Angabe wirklich zählt (mit der Stelle im Quelltext)
    antwort: str = "neutral"        # Ordnung der Wirkung, siehe ANTWORT
    ergebnis: str = ""              # ein Satz in der Spalte „Ergebnis": was mit den Antworten passiert
    ergebnis_lang: str = ""         # derselbe Satz genauer im Tooltip; leer = der Langtext der Klasse
    familien: tuple[str, ...] = ("qwen",)
    backends: tuple[str, ...] = ()  # leer = gleichgueltig
    braucht: tuple[str, ...] = ()   # Bedingungen, siehe anwendung.BEDINGUNGEN
    ausserhalb: str = ""            # gemessene Warnung aus Strata-eigenen Messungen (Hinweis, kein Verbot)
    herkunft: str = ""              # woher die Angabe stammt
    schalter: str = ""              # zugehöriger Schalter in der App ("Faster long prompts" ...)
    schritt: str = ""               # Pfeiltasten-Schritt des Zahlenfelds; leer = nach Katalogregel
    legacy: bool = False            # alte generische Reasoning-Option für unbekannte Qwen-Configs

    @property
    def uebernehmbar(self) -> bool:
        """Ob diese Option einen Platz in der Config-Datei hat.

        Nur die Klasse „pro Anfrage" hat keinen: sie steht allein in der Anfrage (penalties,
        logit_bias, cvec). Die „sofort"-Optionen haben sehr wohl einen Platz — `reasoning_effort`
        und `reasoning_budget_tokens` oben in der Datei (serve/server.py:10529, serve/runconfig.py),
        die Wort-Auswahl im `sampling`-Block — sie sind nur zusätzlich ohne Neustart über
        `POST /settings` einstellbar, und der Messlauf misst sie an der Anfrage."""
        return self.klasse != "anfrage"

    def to_dict(self) -> dict[str, Any]:
        d = {"name": self.name, "gruppe": self.gruppe, "deutsch": self.deutsch, "typ": self.typ,
             "klasse": self.klasse, "werte": list(self.werte), "min": self.min, "max": self.max,
             "regel": self.regel, "standard": self.standard, "antwort": self.antwort,
             "grundwert": self.grundwert,
             "vorschlag": list(self.vorschlag),
             "ergebnis": self.ergebnis or ANTWORT.get(self.antwort, ("", ""))[0],
             "ergebnis_lang": self.ergebnis_lang or ANTWORT.get(self.antwort, ("", ""))[1],
             "familien": list(self.familien),
             "backends": list(self.backends), "braucht": list(self.braucht),
             "warnung": self.ausserhalb, "herkunft": self.herkunft, "schalter": self.schalter,
             "schritt": self.schritt or ("1" if self.typ == "int" else
                                         "0.1" if self.typ == "reasoning" else
                                         SCHRITTE.get(self.name, "any") if self.typ == "zahl" else ""),
             "legacy": self.legacy,
             # Der Katalog ist unveränderlich, die Tempo-Einordnung steht deshalb in TEMPO (unten).
             "tempo": self.name in TEMPO or self.name.startswith(TEMPO_ANFANG),
             "uebernehmbar": self.uebernehmbar}
        # Die Textfelder enthalten Schlüssel in die Sprachdatei; Werte wie `auto` gehen leer aus.
        for feld in TEXT_FELDER:
            if d.get(feld):
                d[feld] = language.t(d[feld])
        return d


QWEN = ("qwen",)
QWEN3 = ("qwen3",)
QWEN4 = ("qwen4",)
ALLE = ("qwen", "dsv41")
#: NemoChonk hat eigene Schalter (strata_control/nemochonk_fit.py); die sampling-Regeln dagegen
#: holt der Server aus serve/runconfig.py und gelten fuer jede Familie gleich.
NEMO = ("nemochonk",)
INKLING2 = ("inkling2",)
ALLE_FAMILIEN = ("qwen", "dsv41", "nemochonk", "inkling2")
DETAIL_FAMILIEN = frozenset(("qwen3", "qwen4", "nemochonk", "inkling2"))

ENGINE_OPTS: tuple[Opt, ...] = (
    # ---------------------------------------------------------------- Grafikspeicher und Experten
    Opt("--expert-cache", "vram", "option.expert_cache.text",
        "text", "engine", standard="auto", antwort="placement", familien=ALLE,
        ergebnis="option.expert_cache.result",
        ergebnis_lang="option.expert_cache.result_long",
        ausserhalb="option.expert_cache.outside"),
    Opt("--expert-cache-per-layer", "vram", "option.expert_cache_per_layer.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.expert_cache_per_layer.result"),
    Opt("--vram-reserve-mib", "vram", "option.vram_reserve_mib.engine.text",
        "int", "engine", min=0, max=24576, standard="700", antwort="placement", familien=ALLE,
        ergebnis="option.vram_reserve_mib.result",
        herkunft="option.vram_reserve_mib.engine.origin",
        ausserhalb="option.vram_reserve_mib.outside"),
    Opt("--vram-reserve-later-mib", "vram", "option.vram_reserve_later_mib.text",
        "int", "engine", min=-1, standard="option.vram_reserve_later_mib.default", antwort="placement", familien=QWEN,
        herkunft="option.vram_reserve_later_mib.origin",
        ergebnis="option.vram_reserve_later_mib.result",
        braucht=("vram_reserve",)),
    Opt("--vram-elastic", "vram", "option.vram_elastic.text",
        "bool", "engine", antwort="neutral", familien=QWEN, backends=("cuda",),
        ergebnis="option.vram_elastic.result",
        herkunft="option.vram_elastic.origin"),
    Opt("--vram-segment-mib", "vram", "option.vram_segment_mib.text",
        "int", "engine", min=64, max=8192, standard="512", antwort="neutral", familien=QWEN,
        ergebnis="option.vram_segment_mib.result",
        braucht=("vram_elastic",)),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.qwen_dsv41.text",
        "pfad", "engine", antwort="neutral", familien=ALLE,
        ergebnis="option.expert_profile.result"),
    Opt("--expert-profile-save", "vram", "option.expert_profile_save.text",
        "pfad", "engine", antwort="neutral", familien=QWEN,
        ergebnis="option.expert_profile_save.result"),
    Opt("--expert-profile-save-every", "vram", "option.expert_profile_save_every.text",
        "int", "engine", min=0, max=1440, standard="option.expert_profile_save_every.default", antwort="neutral", familien=QWEN,
        ergebnis="option.expert_profile_save_every.result",
        braucht=("expert_profile_save",)),
    Opt("--adapt-every", "vram", "option.adapt_every.text",
        "int", "engine", min=1, max=100000, antwort="placement", familien=QWEN,
        standard="4", herkunft="option.adapt_every.origin",
        ergebnis="option.adapt_every.result",
        ausserhalb="option.adapt_every.outside"),
    Opt("--adapt-swaps", "vram", "option.adapt_swaps.text",
        "int", "engine", min=1, max=512, antwort="placement", familien=QWEN,
        standard="96", herkunft="option.adapt_swaps.origin",
        ergebnis="option.adapt_swaps.result"),
    Opt("--adapt-decay", "vram", "option.adapt_decay.text",
        "zahl", "engine", min=0.5, max=0.99, standard="0.7", antwort="placement", familien=QWEN,
        ergebnis="option.adapt_decay.result",
        herkunft="option.adapt_decay.origin"),
    Opt("--adapt-min-gain", "vram", "option.adapt_min_gain.text",
        "zahl", "engine", min=1.0, max=4.0, standard="1.5", antwort="placement", familien=QWEN,
        ergebnis="option.adapt_min_gain.result",
        herkunft="option.adapt_min_gain.origin"),
    Opt("--adapt-async", "vram", "option.adapt_async.text",
        "enum", "engine", werte=("0", "1"), antwort="nonrepeatable", familien=QWEN,
        standard="0", herkunft="option.adapt_async.origin",
        ergebnis="option.adapt_async.result",
        ergebnis_lang="option.adapt_async.result_long",
        braucht=("resident_or_arena",),
        ausserhalb="option.adapt_async.outside"),
    Opt("--resident-experts", "vram", "option.resident_experts.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.resident_experts.result"),
    Opt("--resident-cpu-experts", "vram", "option.resident_cpu_experts.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.resident_cpu_experts.result"),
    Opt("--resident-budget-gib", "vram", "option.resident_budget_gib.text",
        "zahl", "engine", min=0, antwort="placement", familien=QWEN,
        ergebnis="option.resident_budget_gib.result",
        herkunft="option.resident_budget_gib.origin"),

    # ---------------------------------------------------------------- Kontext und Gesprächsspeicher
    Opt("--max-context", "context", "option.max_context.text",
        "int", "engine", min=1024, max=1048576, standard="4096", antwort="placement", familien=ALLE,
        ergebnis="option.max_context.result",
        ergebnis_lang="option.max_context.result_long",
        herkunft="option.max_context.origin"),
    Opt("--kv", "context", "option.kv.engine.qwen.text",
        "enum", "engine", werte=("fp16", "int8", "q4_0", "k8v4"), standard="int8 (Setup)", antwort="quality", familien=QWEN,
        ergebnis="option.kv.engine.qwen.result",
        ergebnis_lang="option.kv.result_long",
        ausserhalb="option.kv.outside"),
    Opt("--kv-resident", "context", "option.kv_resident.text",
        "int", "engine", min=20480, standard="option.kv_resident.default", antwort="placement", familien=QWEN,
        ergebnis="option.kv_resident.result",
        ausserhalb="option.kv_resident.outside"),
    Opt("--kv-grow", "context", "option.kv_grow.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.kv_grow.result",
        braucht=("one_card", "expert_profile"),
        ausserhalb="option.kv_grow.outside"),
    Opt("--no-kv-grow", "context", "option.no_kv_grow.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.no_kv_grow.result"),
    Opt("--rope-scaling", "context", "option.rope_scaling.text",
        "enum", "engine", werte=("none", "linear", "yarn"), standard="option.rope_scaling.default", antwort="quality", familien=QWEN,
        ergebnis="option.rope_scaling.result",
        ergebnis_lang="option.rope_scaling.result_long",
        herkunft="option.rope_scaling.origin"),
    Opt("--rope-scale", "context", "option.rope_scale.text",
        "zahl", "engine", min=1.0, max=64.0, standard="option.rope_scale.default", antwort="quality", familien=QWEN,
        ergebnis="option.rope_scale.result",
        braucht=("rope_scaling",)),
    Opt("--yarn-orig-ctx", "context", "option.yarn_orig_ctx.text",
        "int", "engine", min=0, standard="262144", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_orig_ctx.result",
        herkunft="option.yarn_orig_ctx.origin"),
    Opt("--yarn-ext-factor", "context", "option.yarn_ext_factor.text",
        "zahl", "engine", min=-1.0, max=64.0, standard="option.yarn_ext_factor.default", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        herkunft="option.yarn_ext_factor.origin",
        ergebnis="option.yarn_ext_factor.result"),
    Opt("--yarn-attn-factor", "context", "option.yarn_attn_factor.text",
        "zahl", "engine", min=0.0, max=64.0, standard="1", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_attn_factor.result"),
    Opt("--yarn-beta-fast", "context", "option.yarn_beta_fast.text",
        "zahl", "engine", min=0.0, max=1024.0, standard="32", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_beta_fast.result"),
    Opt("--yarn-beta-slow", "context", "option.yarn_beta_slow.text",
        "zahl", "engine", min=0.0, max=1024.0, standard="1", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_beta_slow.result"),

    # ---------------------------------------------------------------- Prompt-Verarbeitung
    Opt("--prefill", "prompt", "option.prefill.text",
        "text", "engine", standard="auto (bis 8192)", antwort="exact", familien=QWEN,
        ergebnis="option.prefill.result",
        ausserhalb="option.prefill.outside"),
    Opt("--prefill-pipe", "prompt", "option.prefill_pipe.text",
        "zahl", "engine", min=0.0, standard="option.prefill_pipe.default", antwort="placement", familien=QWEN, braucht=("layer_split",),
        ergebnis="option.prefill_pipe.result",
        herkunft="option.prefill_pipe.origin"),
    Opt("--prefill-head-gguf", "prompt", "option.prefill_head_gguf.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.prefill_head_gguf.result"),
    Opt("--short-read", "prompt", "option.short_read.text",
        "int", "engine", min=0, max=1024, standard="option.short_read.default", antwort="placement", familien=QWEN,
        ergebnis="option.short_read.result"),
    Opt("--prefill-until", "prompt", "option.prefill_until.text",
        "int", "engine", min=0, familien=QWEN, antwort="placement",
        standard="option.prefill_until.default", herkunft="option.prefill_until.origin",
        ergebnis="option.prefill_until.result"),
    Opt("--no-prefill-borrow", "prompt", "option.no_prefill_borrow.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_prefill_borrow.result"),

    # ---------------------------------------------------------------- Entwurfsebene
    Opt("--spec", "draft", "option.spec.text",
        "int", "engine", min=1, max=8, standard="4 (Setup)", antwort="placement", familien=QWEN,
        ergebnis="option.spec.result",
        ergebnis_lang="option.spec.result_long",
        ausserhalb="option.spec.outside"),
    Opt("--spec-min-p", "draft", "option.spec_min_p.text",
        "zahl", "engine", min=0.0, max=1.0, standard="0.5 (Setup)", antwort="exact", familien=QWEN,
        ergebnis="option.spec_min_p.result",
        ergebnis_lang="option.spec_min_p.result_long",
        braucht=("draft_on",),
        herkunft="option.spec_min_p.origin"),
    Opt("--spec-long-ctx", "draft", "option.spec_long_ctx.text",
        "int", "engine", min=0, standard="option.spec_long_ctx.default", antwort="placement", familien=QWEN,
        ergebnis="option.spec_long_ctx.result"),
    Opt("--mtp", "draft", "option.mtp.engine.text",
        "pfad", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.mtp.engine.result",
        herkunft="option.mtp.engine.origin"),
    Opt("--mtp-max-t", "draft", "option.mtp_max_t.text",
        "int", "engine", min=0, max=8, standard="option.mtp_max_t.default", antwort="placement", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_max_t.result"),
    Opt("--mtp-q4", "draft", "option.mtp_q4.text",
        "enum", "engine", werte=("all", "proj", "head"), antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_q4.result",
        ergebnis_lang="option.mtp_q4.result_long",),
    Opt("--mtp-hnorm", "draft", "option.mtp_hnorm.text",
        "enum", "engine", werte=("pooled", "stream"), standard="pooled", antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_hnorm.result"),
    Opt("--mtp-draft-vocab", "draft", "option.mtp_draft_vocab.text",
        "pfad", "engine", standard="<mtp>/draft_vocab.bin", antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_draft_vocab.result"),
    Opt("--suffix-draft", "draft", "option.suffix_draft.text",
        "int", "engine", min=0, max=64, standard="3 (0 = nur Entwurfs-Ebene)", antwort="placement", familien=QWEN,
        ergebnis="option.suffix_draft.result"),
    Opt("--lookup-chain", "draft", "option.lookup_chain.text",
        "int", "engine", min=0, max=8, standard="option.lookup_chain.default", antwort="placement", familien=QWEN,
        ergebnis="option.lookup_chain.result",
        ausserhalb="option.lookup_chain.outside"),
    Opt("--lookup-chain-min", "draft", "option.lookup_chain_min.text",
        "int", "engine", min=1, max=16, standard="3", antwort="placement", familien=QWEN, braucht=("lookup_chain",),
        ergebnis="option.lookup_chain_min.result",
        herkunft="option.lookup_chain_min.origin"),
    Opt("--draft", "draft", "option.draft.engine.text",
        "enum", "engine", werte=("mtp", "dflash2", "auto", "off"), standard="mtp", antwort="placement", familien=QWEN,
        backends=("cuda", "hip"),
        ergebnis="option.draft.result"),
    Opt("--draft-model", "draft", "option.draft_model.text",
        "pfad", "engine", familien=QWEN, antwort="placement", braucht=("draft_dflash2",),
        ergebnis="option.draft_model.result"),
    Opt("--draft-cap", "draft", "option.draft_cap.text",
        "int", "engine", min=0, max=16, standard="option.draft_cap.default",
        herkunft="option.draft_cap.origin",
        antwort="placement",
        familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="option.draft_cap.result"),
    Opt("--draft-conf", "draft", "option.draft_conf.text",
        "zahl", "engine", min=0.0, max=1.0, standard="option.draft_conf.default",
        antwort="placement", familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="option.draft_conf.result"),
    Opt("--draft-fallback", "draft", "option.draft_fallback.text",
        "enum", "engine", werte=("none", "mtp"), standard="none", antwort="placement", familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="option.draft_fallback.result"),

    # ---------------------------------------------------------------- CPU-Arbeit
    Opt("--pool-workers", "cpu", "option.pool_workers.text",
        "int", "engine", min=0, max=256, antwort="exact", familien=QWEN,
        standard="option.pool_workers.default",
        herkunft="option.pool_workers.origin",
        ergebnis="option.pool_workers.result",
        ausserhalb="option.pool_workers.outside"),
    Opt("--pool-affinity", "cpu", "option.pool_affinity.text",
        "enum", "engine", werte=("auto", "p-cores", "none"), antwort="exact", familien=QWEN,
        ergebnis="option.pool_affinity.result",
        ausserhalb="option.pool_affinity.outside"),
    Opt("--pool-cores", "cpu", "option.pool_cores.text",
        "text", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.pool_cores.result"),
    Opt("--pool-tasks", "cpu", "option.pool_tasks.text",
        "int", "engine", min=0, max=64, antwort="exact", familien=QWEN,
        standard="option.pool_tasks.default", herkunft="option.pool_tasks.origin",
        ergebnis="option.pool_tasks.result"),
    Opt("--aux-cpus", "cpu", "option.aux_cpus.text",
        "int", "engine", min=0, max=64, antwort="exact", familien=QWEN,
        ergebnis="option.aux_cpus.result"),
    Opt("--no-pool", "cpu", "option.no_pool.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_pool.result",
        herkunft="option.no_pool.origin"),
    Opt("--host-core", "cpu", "option.host_core.text",
        "enum", "engine", werte=("first", "last", "sibling"), antwort="exact", familien=QWEN,
        ergebnis="option.host_core.result"),
    Opt("--no-host-worker", "cpu", "option.no_host_worker.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_host_worker.result"),

    # ---------------------------------------------------------------- SSD und RAM-Schichten
    Opt("--mmap-experts", "files", "option.mmap_experts.engine.qwen_dsv41.text",
        "bool", "engine", antwort="placement", familien=ALLE,
        ergebnis="option.mmap_experts.engine.qwen_dsv41.result",
        ausserhalb="option.mmap_experts.outside"),
    Opt("--ple-io", "files", "option.ple_io.text",
        "enum", "engine", werte=("direct", "mmap", "ram"), standard="direct", antwort="placement", familien=QWEN,
        ergebnis="option.ple_io.result",
        ausserhalb="option.ple_io.outside"),
    Opt("--ple-row-cache", "files", "option.ple_row_cache.text",
        "int", "engine", min=0, max=8388608, standard="option.ple_row_cache.default", antwort="exact", familien=QWEN,
        ergebnis="option.ple_row_cache.result"),
    Opt("--ple-inflight", "files", "option.ple_inflight.text",
        "int", "engine", min=1, max=4096, standard="256", antwort="exact", familien=QWEN,
        ergebnis="option.ple_inflight.result"),
    Opt("--no-ple-prefetch", "files", "option.no_ple_prefetch.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_ple_prefetch.result"),

    # ---------------------------------------------------------------- Zwischenspeicher
    Opt("--prompt-cache", "cache", "option.prompt_cache.text",
        "int", "engine", min=0, max=64, standard="6 (0 = Prompt jedes Mal ganz lesen)", antwort="exact", familien=QWEN,
        ergebnis="option.prompt_cache.result",
        ergebnis_lang="option.prompt_cache.result_long"),
    Opt("--prompt-cache-every", "cache", "option.prompt_cache_every.text",
        "int", "engine", min=0, max=262144, standard="option.prompt_cache_every.default", antwort="exact", familien=QWEN, braucht=("prompt_cache",),
        ergebnis="option.prompt_cache_every.result"),
    Opt("--prompt-cache-tail", "cache", "option.prompt_cache_tail.text",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("prompt_cache", "prompt_cache_every", "one_card"),
        ergebnis="option.prompt_cache_tail.result"),
    Opt("--prompt-cache-spread", "cache", "option.prompt_cache_spread.text",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("prompt_cache",),
        ergebnis="option.prompt_cache_spread.result"),
    Opt("--conversation-cache-mib", "cache", "option.conversation_cache_mib.text",
        "int", "engine", min=0, max=262144, standard="option.conversation_cache_mib.default", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_mib.result"),
    Opt("--conversation-cache-slots", "cache", "option.conversation_cache_slots.text",
        "int", "engine", min=0, max=64, standard="4", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_slots.result"),
    Opt("--conversation-cache-min-tokens", "cache", "option.conversation_cache_min_tokens.text",
        "int", "engine", min=0, max=1048576, standard="0 = jedes", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_min_tokens.result"),
    Opt("--conversation-cache-min-free-mib", "cache", "option.conversation_cache_min_free_mib.text",
        "int", "engine", min=0, max=262144, standard="2560", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_min_free_mib.result"),
    Opt("--conversation-cache-park-gain", "cache", "option.conversation_cache_park_gain.text",
        "int", "engine", min=0, max=262144, standard="0 = jeden Umschwung", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_park_gain.result"),
    Opt("--memory-limit-mib", "cache", "option.memory_limit_mib.text",
        "int", "engine", min=0, standard="option.memory_limit_mib.default", antwort="neutral", familien=QWEN,
        ergebnis="option.memory_limit_mib.result"),
    Opt("--session-min-free-mib", "cache", "option.session_min_free_mib.text",
        "int", "engine", min=0, standard="option.session_min_free_mib.default", antwort="neutral", familien=QWEN,
        ergebnis="option.session_min_free_mib.result"),

    # ---------------------------------------------------------------- Mehrere Karten
    Opt("--layer-split", "cards", "option.layer_split.text",
        "text", "engine", antwort="placement", familien=QWEN, braucht=("two_cards",),
        ergebnis="option.layer_split.result"),
    Opt("--gpu-roles", "cards", "option.gpu_roles.text",
        "text", "engine", antwort="placement", familien=QWEN, braucht=("two_cards",),
        ergebnis="option.gpu_roles.result"),
    Opt("--gpus", "cards", "option.gpus.text",
        "pfadliste", "engine", antwort="neutral", familien=ALLE,
        ergebnis="option.gpus.result"),
    Opt("--gpu", "cards", "option.gpu.text",
        "pfadliste", "engine", antwort="neutral", familien=QWEN,
        ergebnis="option.gpu.result"),
    Opt("--pipeline-windows", "cards", "option.pipeline_windows.text",
        "int", "engine", min=-1, max=2, standard="option.pipeline_windows.default",
        herkunft="option.pipeline_windows.origin", antwort="placement",
        familien=QWEN, braucht=("two_cards",),
        ergebnis="option.pipeline_windows.result"),
    Opt("--trim-stage-weights", "cards", "option.trim_stage_weights.text",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("layer_split",),
        ergebnis="option.trim_stage_weights.result"),
    Opt("--peer-device", "cards", "option.peer_device.text",
        "int", "engine", min=-1, max=8, antwort="placement", familien=QWEN, braucht=("two_cards",),
        standard="option.peer_device.default", herkunft="option.peer_device.origin",
        ergebnis="option.peer_device.result"),
    Opt("--peer-reserve-mib", "cards", "option.peer_reserve_mib.text",
        "int", "engine", min=0, standard="600", antwort="placement", familien=QWEN, braucht=("two_cards",),
        ergebnis="option.peer_reserve_mib.result",
        herkunft="option.peer_reserve_mib.origin"),
    Opt("--peer-slots", "cards", "option.peer_slots.text",
        "int", "engine", min=0, standard="option.peer_slots.default", antwort="placement", familien=QWEN, braucht=("two_cards",),
        herkunft="option.peer_slots.origin",
        ergebnis="option.peer_slots.result"),
    Opt("--peer-adapt-swaps", "cards", "option.peer_adapt_swaps.text",
        "int", "engine", min=-1, max=512, standard="option.peer_adapt_swaps.default", antwort="placement", familien=QWEN, braucht=("two_cards",),
        herkunft="option.peer_adapt_swaps.origin",
        ergebnis="option.peer_adapt_swaps.result"),
    Opt("--peer-prefill-rows", "cards", "option.peer_prefill_rows.text",
        "int", "engine", min=-1, antwort="placement", familien=QWEN, braucht=("two_cards",),
        standard="option.peer_prefill_rows.default", herkunft="option.peer_prefill_rows.origin",
        ergebnis="option.peer_prefill_rows.result"),
    Opt("--split-device", "cards", "option.split_device.text",
        "int", "engine", min=0, max=8, antwort="placement", familien=QWEN, braucht=("two_cards",),
        ergebnis="option.split_device.result"),
    Opt("--split-skip-if-fits", "cards", "option.split_skip_if_fits.text",
        "bool", "engine", antwort="placement", familien=QWEN, braucht=("two_cards",),
        ergebnis="option.split_skip_if_fits.result"),

    # ---------------------------------------------------------------- Server-Verhalten
    Opt("--port", "server", "option.port.text", "int", "server", min=1, max=65535, standard="8080",
        familien=ALLE, antwort="neutral",
        ergebnis="option.port.result"),
    Opt("--serve", "server", "option.serve.text",
        "bool", "engine", antwort="neutral", familien=ALLE, standard="option.serve.default",
        herkunft="option.serve.origin",
        ergebnis="option.serve.result"),

    # ---------------------------------------------------------------- Diagnose und Experimente
    Opt("--deterministic", "developer", "option.deterministic.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.deterministic.result",
        ergebnis_lang="option.deterministic.result_long",
        herkunft="option.deterministic.origin"),
    Opt("--greedy", "developer", "option.greedy.text", "bool", "engine",
        standard="option.greedy.default", herkunft="option.greedy.origin",
        familien=QWEN, antwort="neutral",
        ergebnis="option.greedy.result"),
    Opt("--seed", "developer", "option.seed.engine.text", "int", "engine", min=0, familien=QWEN, antwort="neutral",
        standard="option.seed.engine.default",
        grundwert="option.seed.engine.base_value",
        ergebnis="option.seed.engine.result",
        ergebnis_lang="option.seed.engine.result_long",
        herkunft="option.seed.engine.origin"),
    Opt("--stats", "developer", "option.stats.text", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.stats.result"),
    Opt("--stage-timing", "developer", "option.stage_timing.text", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.stage_timing.result"),
    Opt("--gpu-only-full", "developer", "option.gpu_only_full.text",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.gpu_only_full.result"),
    Opt("--graph-only", "developer", "option.graph_only.text",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.graph_only.result"),
    Opt("--sync-every-layer", "developer", "option.sync_every_layer.text", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.sync_every_layer.result"),
    Opt("--no-capture", "developer", "option.no_capture.text",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.no_capture.result"),

    # -------------------------------------------------- NemoChonk: die allgemein gueltigen Schalter
    # Die Namen stehen wörtlich in strata_control/nemochonk_fit.py (PACK_ENGINE_FLAGS und
    # ENGINE_FLAGS) und in nemochonk_family.py; die Zahlen sind dort abgelesen, nicht gemessen.
    Opt("--ctx", "context", "option.ctx.text",
        "int", "engine", werte=("4096", "8192", "16384", "32768", "65536", "131072",
                                "262144", "524288", "1048576"),
        min=4096, max=1048576, standard="131072", antwort="neutral", familien=NEMO,
        ergebnis="option.ctx.result",
        herkunft="option.ctx.origin"),
    Opt("drafting", "draft", "option.drafting.engine.text",
        "enums", "engine", werte=("auto", "mtp", "off"),
        standard="auto", antwort="neutral", familien=NEMO,
        ergebnis="option.drafting.engine.result",
        ergebnis_lang="option.drafting.engine.result_long",
        grundwert="option.drafting.base_value",
        herkunft="option.drafting.engine.origin"),
    Opt("--mtp-depth", "draft", "option.mtp_depth.text",
        "int", "engine", min=1, max=5, standard="2", antwort="neutral", familien=NEMO,
        ergebnis="option.mtp_depth.result",
        grundwert="option.mtp_depth.base_value",
        herkunft="option.mtp_depth.origin"),
    Opt("--kv", "context", "option.kv.engine.nemochonk.text",
        "enums", "engine", werte=("bf16", "q8_0", "q4_0"), standard="bf16", antwort="placement",
        familien=NEMO, ergebnis="option.kv.engine.nemochonk.result",
        herkunft="option.kv.origin"),
    Opt("--elastic", "context", "option.elastic.text",
        "bool", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.elastic.result",
        herkunft="option.elastic.origin"),
    Opt("--prefix-cache", "cache", "option.prefix_cache.text",
        "enums", "engine", werte=("0", "1"), standard="1", antwort="neutral", familien=NEMO,
        ergebnis="option.prefix_cache.result",
        ergebnis_lang="option.prefix_cache.result_long",
        herkunft="option.prefix_cache.origin"),
    Opt("--max-ckpts", "cache", "option.max_ckpts.text",
        "int", "engine", standard="12", antwort="neutral", familien=NEMO,
        ergebnis="option.max_ckpts.result",
        ergebnis_lang="option.max_ckpts.result_long",
        herkunft="option.max_ckpts.origin"),
    Opt("--vram-gib", "vram", "option.vram_gib.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.vram_gib.result",
        herkunft="option.vram_gib.origin"),
    Opt("--ram-gib", "files", "option.ram_gib.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.ram_gib.result",
        herkunft="option.ram_gib.origin"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.nemochonk.text",
        "int", "engine", min=1, antwort="neutral", familien=NEMO,
        ergebnis="option.cpu_threads.engine.nemochonk.result",
        herkunft="option.cpu_threads.origin"),
    Opt("--vision", "model", "option.vision.engine.nemochonk.text",
        "pfad", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.vision.engine.nemochonk.result",
        herkunft="option.vision.engine.nemochonk.origin"),
    Opt("--vision-mode", "model", "option.vision_mode.text",
        "enums", "engine", werte=("cpu", "gpu"), standard="gpu", antwort="neutral", familien=NEMO,
        ergebnis="option.vision_mode.result",
        herkunft="option.vision_mode.origin"),
    Opt("--chunk", "context", "option.chunk.text",
        "int", "engine", min=1, antwort="neutral", familien=NEMO,
        ergebnis="option.chunk.result",
        ergebnis_lang="option.chunk.result_long",
        grundwert="option.chunk.base_value",
        herkunft="option.chunk.origin"),
    Opt("--promote", "vram", "option.promote.text",
        "int", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.promote.result",
        ergebnis_lang="option.promote.result_long",
        grundwert="option.promote.base_value",
        herkunft="option.promote.origin"),
    Opt("--kv-init", "context", "option.kv_init.text",
        "int", "engine", min=0, antwort="neutral", familien=NEMO,
        ergebnis="option.kv_init.result",
        ergebnis_lang="option.kv_init.result_long",
        grundwert="option.kv_init.base_value",
        herkunft="option.kv_init.origin"),
    Opt("--lookup", "draft", "option.lookup.text",
        "int", "engine", min=0, antwort="exact", familien=NEMO,
        ergebnis="option.lookup.result",
        ergebnis_lang="option.lookup.result_long",
        grundwert="option.lookup.base_value",
        herkunft="option.lookup.origin"),
    Opt("--overlap", "cpu", "option.overlap.text",
        "bool", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.overlap.result",
        ergebnis_lang="option.overlap.result_long",
        herkunft="option.overlap.origin"),
    Opt("--cuda-graph", "draft", "option.cuda_graph.text",
        "bool", "engine", antwort="exact", familien=NEMO,
        ergebnis="option.cuda_graph.result",
        ergebnis_lang="option.cuda_graph.result_long",
        herkunft="option.cuda_graph.origin"),
    Opt("--vram-experts-gb", "vram", "option.vram_experts_gb.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.vram_experts_gb.result",
        ergebnis_lang="option.vram_experts_gb.result_long",
        herkunft="option.vram_experts_gb.origin"),
    Opt("--vram-reserve-gb", "vram", "option.vram_reserve_gb.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.vram_reserve_gb.result",
        ergebnis_lang="option.vram_reserve_gb.result_long",
        herkunft="option.vram_reserve_gb.origin"),
    Opt("--mtp-gguf", "draft", "option.mtp_gguf.text",
        "pfad", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.mtp_gguf.result",
        ergebnis_lang="option.mtp_gguf.result_long",
        herkunft="option.mtp_gguf.origin"),
)

# Flags, die die Engine annimmt, aber keine Tuning-Option sind: Pfade, Diagnose, Experimente.
# Der Grund steht im Bildschirm dabei, damit nichts einfach fehlt.
ENTWICKLER_FLAGGRUND = {
    "native": "Einzelne Rechenpfade der Engine; nur für die Entwickler.",
    "dump": "Schreibt Rohdaten für die Fehlersuche.",
    "--ple-delay-us": "Fehler-Einspritzung für Tests.",
    "--spec-follow": "Vergleichslauf für Messreihen der Engine-Entwickler.",
    "--spec-oracle": "Diagnose der Entwurfs-Ebene.",
    "--spec-corrupt": "Absichtliche Beschädigung für Tests.",
    "--window-hashes": "Vergleich von zwei Engine-Bauten.",
    "--no-publish-kernel": "A/B-Pfad der Engine-Entwickler.",
    "--no-split-rows": "A/B-Pfad der Engine-Entwickler.",
    "--no-spec-split": "A/B-Pfad der Engine-Entwickler.",
    "--coupled-draft": "Experiment der Entwurfs-Ebene.",
    "--remote-expert-opt": "Experiment der Experten-Aufteilung.",
    "--shared-expert-arena": "Experiment mit dem gemeinsamen Experten-Puffer.",
    "--eos-ids": "Token-Liste für die Engine-Entwickler.",
    "--prompt-cache-root": "Interner Pfad des Zwischenspeichers.",
}

# --------------------------------------------------------------------------- DeepSeek (strata-dsv41)

DSV41_OPTS: tuple[Opt, ...] = (
    Opt("--max-context", "context", "option.max_context.text", "int", "engine",
        min=1024, max=1048576, familien=("dsv41",), antwort="placement",
        ergebnis="option.max_context.result"),
    Opt("--dspark", "draft", "option.dspark.text",
        "enum", "engine", werte=("auto", "on", "off", "none"), standard="auto", familien=("dsv41",), antwort="placement",
        ergebnis="option.dspark.result"),
    Opt("--dspark-conf", "draft", "option.dspark_conf.text",
        "zahl", "engine", min=0.0, max=1.0, familien=("dsv41",), antwort="placement", braucht=("dspark_on",),
        ergebnis="option.dspark_conf.result"),
    Opt("--dspark-block", "draft", "option.dspark_block.text",
        "int", "engine", min=1, max=16, familien=("dsv41",), antwort="placement", braucht=("dspark_on",),
        ergebnis="option.dspark_block.result"),
    Opt("--ssd-cache", "files", "option.ssd_cache.text",
        "zahl", "engine", min=0, standard="option.ssd_cache.default", familien=("dsv41",), antwort="placement",
        ergebnis="option.ssd_cache.result"),
    Opt("--ssd-policy", "files", "option.ssd_policy.text",
        "enum", "engine", werte=("lru", "lfu", "lfulru"), familien=("dsv41",), antwort="placement", braucht=("ssd_cache",),
        ergebnis="option.ssd_policy.result"),
    Opt("--prefill-chunk", "prompt", "option.prefill_chunk.text",
        "int", "engine", min=256, max=262144, familien=("dsv41",), antwort="placement",
        standard="option.prefill_chunk.default",
        herkunft="option.prefill_chunk.origin",
        ergebnis="option.prefill_chunk.result"),
    Opt("--threads", "cpu", "option.threads.text",
        "enum", "engine", werte=("on", "off"), familien=("dsv41",), antwort="placement",
        ergebnis="option.threads.result"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.dsv41.text",
        "int", "engine", min=0, max=256, familien=("dsv41",), antwort="exact",
        ergebnis="option.cpu_threads.engine.dsv41.result"),
    Opt("--tp", "cards", "option.tp.text",
        "int", "engine", min=1, max=8, familien=("dsv41",), antwort="placement", braucht=("two_cards",),
        ergebnis="option.tp.result"),
    Opt("--reserve-mib", "vram", "option.reserve_mib.text",
        "int", "engine", min=0, familien=("dsv41",), antwort="placement",
        ergebnis="option.reserve_mib.result"),
    Opt("--vram-experts", "vram", "option.vram_experts.text",
        "zahl", "engine", min=0.0, max=1.0, familien=("dsv41",), antwort="placement",
        ergebnis="option.vram_experts.result"),
    Opt("--mmap-experts", "files", "option.mmap_experts.engine.dsv41.text",
        "enum", "engine", werte=("auto", "on", "off"), standard="auto", familien=("dsv41",), antwort="placement",
        ergebnis="option.mmap_experts.engine.dsv41.result"),
    Opt("--no-expert-cache", "vram", "option.no_expert_cache.text",
        "bool", "engine", familien=("dsv41",), antwort="placement",
        ergebnis="option.no_expert_cache.result"),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.dsv41.text",
        "pfad", "engine", familien=("dsv41",), antwort="neutral",
        ergebnis="option.expert_profile.result"),
    Opt("--vision", "model", "option.vision.engine.qwen_dsv41.text", "bool", "engine", familien=ALLE, antwort="neutral",
        standard="option.vision.default", herkunft="option.vision.engine.qwen_dsv41.origin",
        braucht=("vision_program",),
        ergebnis="option.vision.engine.qwen_dsv41.result"),
    Opt("--verbose", "developer", "option.verbose.text", "bool", "engine", familien=ALLE, antwort="neutral",
        ergebnis="option.verbose.result"),
    Opt("--eos", "developer", "option.eos.text", "int", "engine", familien=("dsv41",), antwort="neutral",
        ergebnis="option.eos.result"),
)

# --------------------------------------------------------------------------- Laufzeit-Konfiguration (Keys)

CONFIG_OPTS: tuple[Opt, ...] = (
    # Die Regeln und Vorgaben dieser Gruppe stammen aus serve/runconfig.py (EDITABLE, Zeile 21 bis 43)
    # und serve/server.py. `regel` ist wörtlich übernommen, `vorschlag` ist der Messbereich des Tuners.
    Opt("sampling.temperature", "sampling", "option.sampling_temperature.text",
        "zahl", "live", min=0.0, max=2.0, regel="num>=0", vorschlag=(0.0, 1.5), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.sampling_temperature.default",
        grundwert="option.sampling_temperature.base_value",
        ergebnis="option.sampling_temperature.result",
        ergebnis_lang="option.sampling_temperature.result_long",
        herkunft="option.sampling_temperature.origin"),
    Opt("sampling.top_p", "sampling", "option.sampling_top_p.text",
        "zahl", "live", max=1.0, regel="0<x<=1", vorschlag=(0.5, 1.0), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.sampling_top_p.default",
        grundwert="option.sampling_top_p.base_value",
        ergebnis="option.sampling_top_p.result",
        ergebnis_lang="option.sampling_top_p.result_long",
        herkunft="option.sampling_top_p.origin"),
    Opt("sampling.top_k", "sampling", "option.sampling_top_k.text",
        "int", "live", min=1, max=64, regel="1..64", vorschlag=(5, 40), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.sampling_top_k.default",
        grundwert="option.sampling_top_k.base_value",
        ergebnis="option.sampling_top_k.result",
        ergebnis_lang="option.sampling_top_k.result_long",
        herkunft="option.sampling_top_k.origin"),
    Opt("sampling.min_p", "sampling", "option.sampling_min_p.text",
        "zahl", "live", min=0.0, max=1.0, regel="0<=x<=1", vorschlag=(0.0, 0.5), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.sampling_min_p.default",
        grundwert="option.sampling_min_p.base_value",
        ergebnis="option.sampling_min_p.result",
        herkunft="option.sampling_min_p.origin"),
    Opt("reasoning_budget_tokens", "sampling", "option.reasoning_budget_tokens.text",
        "int", "live", min=0, regel="int>=0", vorschlag=(0, 8192), antwort="longer", familien=ALLE,
        standard="option.reasoning_budget_tokens.default",
        ergebnis="option.reasoning_budget_tokens.result",
        ergebnis_lang="option.reasoning_budget_tokens.result_long",
        herkunft="option.reasoning_budget_tokens.origin"),
    Opt("reasoning_effort", "sampling", "option.reasoning_effort.live.text",
        "enum", "live", werte=("none", "low", "medium", "high", "xhigh"), antwort="longer", familien=ALLE,
        legacy=True,
        standard="option.reasoning_effort.live.default",
        ergebnis="option.reasoning_effort.live.result",
        ergebnis_lang="option.reasoning_effort.live.result_long",
        herkunft="option.reasoning_effort.live.origin"),
    Opt("effort_position", "sampling", "option.effort_position.text",
        "enum", "server", werte=("start", "end"), standard="start", antwort="longer", familien=ALLE,
        ergebnis="option.effort_position.result",
        ergebnis_lang="option.effort_position.result_long",
        herkunft="option.effort_position.origin"),
    Opt("anthropic_thinking", "sampling", "option.anthropic_thinking.text",
        "enum", "server", werte=("model", "on_request"), standard="model", antwort="longer", familien=ALLE,
        ergebnis="option.anthropic_thinking.result",
        ergebnis_lang="option.anthropic_thinking.result_long",
        herkunft="option.anthropic_thinking.origin"),
    Opt("fit_max_tokens", "server", "option.fit_max_tokens.text",
        "bool", "server", standard="option.fit_max_tokens.default", antwort="neutral", familien=ALLE,
        ergebnis="option.fit_max_tokens.result",
        herkunft="option.fit_max_tokens.origin"),
    Opt("idle_unload_s", "server", "option.idle_unload_s.text",
        "zahl", "server", min=0, regel="num>=0", vorschlag=(0, 600), antwort="neutral", familien=ALLE,
        standard="option.idle_unload_s.default",
        ergebnis="option.idle_unload_s.result",
        herkunft="option.idle_unload_s.origin"),
    Opt("min_free_vram_mib", "server", "option.min_free_vram_mib.text",
        "int", "server", min=0, vorschlag=(0, 8192), antwort="neutral", familien=ALLE,
        standard="option.min_free_vram_mib.default",
        ergebnis="option.min_free_vram_mib.result",
        herkunft="option.min_free_vram_mib.origin"),
    Opt("mtp", "draft", "option.mtp.server.text",
        "bool", "server", standard="option.mtp.default", antwort="placement", familien=QWEN,
        ergebnis="option.mtp.server.result",
        ergebnis_lang="option.mtp.result_long",
        herkunft="option.mtp.server.origin"),
    Opt("drafting", "draft", "option.drafting.server.text",
        "enum", "server", werte=("auto", "mtp", "dflash2", "off"), standard="auto", antwort="placement",
        familien=QWEN,
        ergebnis="option.drafting.server.result",
        ergebnis_lang="option.drafting.server.result_long",
        herkunft="option.drafting.server.origin"),
    Opt("lazy_load", "server", "option.lazy_load.text",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="option.lazy_load.default",
        ergebnis="option.lazy_load.result",
        herkunft="option.lazy_load.origin"),
    Opt("engine_silence_s", "server", "option.engine_silence_s.text",
        "zahl", "server", min=0, regel="num>=0", vorschlag=(60, 600), standard="300", antwort="neutral", familien=ALLE,
        ergebnis="option.engine_silence_s.result",
        herkunft="option.engine_silence_s.origin"),
    Opt("api_monitor", "server", "option.api_monitor.text",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="option.api_monitor.default",
        ergebnis="option.api_monitor.result",
        herkunft="option.api_monitor.origin"),
    Opt("open_browser", "server", "option.open_browser.text",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="option.open_browser.default",
        ergebnis="option.open_browser.result",
        herkunft="option.open_browser.origin"),
    Opt("aliases", "server", "option.aliases.text",
        "text", "server", antwort="neutral", familien=ALLE,
        standard="option.aliases.default",
        ergebnis="option.aliases.result",
        herkunft="option.aliases.origin"),
    Opt("vram_reserve_mib", "vram", "option.vram_reserve_mib.server.text",
        "int", "server", min=0, standard="700", antwort="placement", familien=ALLE,
        ergebnis="option.vram_reserve_mib.result",
        herkunft="option.vram_reserve_mib.server.origin"),
)

# --------------------------------------------------------------------------- pro Anfrage

REQUEST_OPTS: tuple[Opt, ...] = (
    Opt("temperature", "sampling", "option.temperature.text",
        "zahl", "anfrage", min=0.0, max=2.0, vorschlag=(0.0, 1.5), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.temperature.default",
        grundwert="option.temperature.base_value",
        ergebnis="option.temperature.result",
        ergebnis_lang="option.temperature.result_long",
        herkunft="option.temperature.origin"),
    Opt("top_p", "sampling", "option.top_p.text",
        "zahl", "anfrage", max=1.0, vorschlag=(0.5, 1.0), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.top_p.default",
        grundwert="option.top_p.base_value",
        ergebnis="option.top_p.result",
        herkunft="option.top_p.origin"),
    Opt("top_k", "sampling", "option.top_k.text",
        "int", "anfrage", min=1, max=64, vorschlag=(5, 40), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.top_k.default",
        grundwert="option.top_k.base_value",
        ergebnis="option.top_k.result",
        herkunft="option.top_k.origin"),
    Opt("min_p", "sampling", "option.min_p.text",
        "zahl", "anfrage", min=0.0, max=1.0, vorschlag=(0.0, 0.5), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.min_p.default",
        grundwert="option.min_p.base_value",
        ergebnis="option.min_p.result",
        herkunft="option.min_p.origin"),
    Opt("seed", "sampling", "option.seed.request.text",
        "int", "anfrage", min=1, vorschlag=(1, 8), antwort="nonrepeatable", familien=ALLE_FAMILIEN,
        standard="option.seed.request.default",
        grundwert="option.seed.request.base_value",
        ergebnis="option.seed.request.result",
        ergebnis_lang="option.seed.request.result_long",
        herkunft="option.seed.request.origin"),
    Opt("max_tokens", "server", "option.max_tokens.text",
        "int", "anfrage", min=1, vorschlag=(64, 2048), antwort="longer", familien=ALLE_FAMILIEN,
        standard="option.max_tokens.default",
        ergebnis="option.max_tokens.result",
        ergebnis_lang="option.max_tokens.result_long"),
    Opt("repetition_penalty", "sampling", "option.repetition_penalty.text",
        "zahl", "anfrage", min=0.0, max=3.0, vorschlag=(1.0, 1.3), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.repetition_penalty.default",
        ergebnis="option.repetition_penalty.result"),
    Opt("presence_penalty", "sampling", "option.presence_penalty.text",
        "zahl", "anfrage", min=-2.0, max=2.0, vorschlag=(0.0, 1.0), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.presence_penalty.default",
        ergebnis="option.presence_penalty.result"),
    Opt("frequency_penalty", "sampling", "option.frequency_penalty.text",
        "zahl", "anfrage", min=-2.0, max=2.0, vorschlag=(0.0, 1.0), antwort="different", familien=ALLE_FAMILIEN,
        standard="option.frequency_penalty.default",
        ergebnis="option.frequency_penalty.result"),
    Opt("reasoning_effort", "sampling", "option.reasoning_effort.request.text",
        "enum", "anfrage", werte=("none", "low", "medium", "high"), antwort="longer", familien=ALLE,
        legacy=True,
        standard="option.reasoning_effort.request.default",
        ergebnis="option.reasoning_effort.request.result",
        ergebnis_lang="option.reasoning_effort.request.result_long"),
    Opt("draft", "draft", "option.draft.request.text",
        "enum", "anfrage", werte=("mtp", "dflash2"), familien=QWEN, antwort="placement", braucht=("draft_auto",),
        ergebnis="option.draft.result"),
    Opt("cvec", "model", "option.cvec.text",
        "enum", "anfrage", werte=("0", "1"), familien=QWEN, antwort="different", braucht=("control_vector",),
        ergebnis="option.cvec.result",
        ergebnis_lang="option.cvec.result_long"),
)

# --------------------------------------------------------------------------- Umgebungsvariablen

ENV_OPTS: tuple[Opt, ...] = (
    Opt("STRATA_KVA", "environment", "option.strata_kva.text",
        "enum", "engine", werte=("1", "off"), standard="option.strata_kva.default", antwort="quality", familien=QWEN,
        ergebnis="option.strata_kva.result",
        ergebnis_lang="option.strata_kva.result_long",
        schalter="Faster long prompts"),
    Opt("STRATA_ROUTE_PRIOR", "environment", "option.strata_route_prior.text",
        "enum", "engine", werte=("1", "0"), standard="option.strata_route_prior.default", antwort="placement", familien=QWEN, backends=("cuda",),
        ergebnis="option.strata_route_prior.result",
        schalter="Faster answers on 12 GB NVIDIA cards"),
    Opt("STRATA_PCIE_FRAC_DEFAULT", "environment", "option.strata_pcie_frac_default.text",
        "enum", "engine", werte=("new", "old"), standard="new", antwort="placement", familien=QWEN, backends=("hip",),
        ergebnis="option.strata_pcie_frac_default.result",
        schalter="Faster answers on Radeon RX 9000"),
    Opt("STRATA_DEFAULTS", "environment", "option.strata_defaults.text",
        "enum", "engine", werte=("026", "off"), standard="option.strata_defaults.default", antwort="placement", familien=QWEN,
        ergebnis="option.strata_defaults.result"),
    Opt("STRATA_KV_GROW", "environment", "option.strata_kv_grow.text",
        "enum", "engine", werte=("1", "0"), antwort="exact", familien=QWEN,
        standard="option.strata_kv_grow.default",
        ergebnis="option.strata_kv_grow.result"),
    Opt("STRATA_MEMORY_LIMIT_MIB", "cache", "option.strata_memory_limit_mib.text",
        "int", "engine", min=0, familien=QWEN, antwort="neutral",
        standard="option.strata_memory_limit_mib.default",
        ergebnis="option.strata_memory_limit_mib.result"),
    Opt("STRATA_PIPELINE_AUTO", "cards", "option.strata_pipeline_auto.text",
        "int", "engine", min=0, max=2, familien=QWEN, braucht=("two_cards",), antwort="placement",
        standard="option.strata_pipeline_auto.default",
        ergebnis="option.strata_pipeline_auto.result"),
    Opt("STRATA_COLD_OVERLAP", "files", "option.strata_cold_overlap.text",
        "int", "engine", min=0, max=8, familien=QWEN, antwort="placement",
        standard="option.strata_cold_overlap.default",
        ergebnis="option.strata_cold_overlap.result",
        herkunft="option.strata_cold_overlap.origin"),
    Opt("STRATA_IO_PREFETCH", "files", "option.strata_io_prefetch.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="placement",
        standard="option.strata_io_prefetch.default",
        ergebnis="option.strata_io_prefetch.result",
        herkunft="option.strata_io_prefetch.origin"),
    Opt("STRATA_IO_PREFETCH_DEPTH", "files", "option.strata_io_prefetch_depth.text",
        "int", "engine", min=0, max=16, standard="2", familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        ergebnis="option.strata_io_prefetch_depth.result",
        herkunft="option.strata_io_prefetch_depth.origin"),
    Opt("STRATA_IO_PF_THREADS", "files", "option.strata_io_pf_threads.text",
        "int", "engine", min=1, max=32, standard="8", familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        ergebnis="option.strata_io_pf_threads.result",
        herkunft="option.strata_io_pf_threads.origin"),
    Opt("STRATA_IO_PF_GATE", "files", "option.strata_io_pf_gate.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        standard="option.strata_io_pf_gate.default",
        ergebnis="option.strata_io_pf_gate.result"),
    Opt("STRATA_DETERMINISTIC", "developer", "option.strata_deterministic.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="exact",
        standard="option.strata_deterministic.default",
        ergebnis="option.strata_deterministic.result"),
    Opt("STRATA_SH_STREAM", "developer", "option.strata_sh_stream.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, backends=("hip",), antwort="placement",
        standard="option.strata_sh_stream.default",
        ergebnis="option.strata_sh_stream.result",
        ausserhalb="option.strata_sh_stream.outside"),
    Opt("STRATA_RDNA2_SGEMM", "developer", "option.strata_rdna2_sgemm.text",
        "enum", "engine", werte=("all", "off"), familien=QWEN, backends=("hip",), antwort="placement",
        standard="option.strata_rdna2_sgemm.default",
        ergebnis="option.strata_rdna2_sgemm.result",
        ausserhalb="option.strata_rdna2_sgemm.outside"),
    Opt("STRATA_HIP_WMMA", "developer", "option.strata_hip_wmma.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, backends=("hip",), antwort="quality",
        standard="option.strata_hip_wmma.default",
        ergebnis="option.strata_hip_wmma.result",
        ergebnis_lang="option.strata_hip_wmma.result_long",
        ausserhalb="option.strata_hip_wmma.outside"),
)

# --------------------------------------------------------------------------- die Startdateien

#: Jede Modellfamilie hat ihre **eigene Startdatei**. Sie allein entscheidet, welche Optionen und
#: welche Reasoning-Stufen gelten — nicht der Modellname (21.12.2026: `iq3_s` heißt intern wie eine
#: Qwen4-Vorlage, läuft aber mit `component:strata-engine` und braucht deshalb die Qwen3-Regeln).
#: Die Namen sind die `exe`-Felder der Configs; ein Anhang nach dem Schrägstrich zählt nicht mit.
@dataclass(frozen=True)
class Vorlage:
    """Was eine Startdatei an Optionen und Reasoning-Stufen kennt."""
    startdatei: str
    modellfamilie: str
    deutsch: str
    reasoning_live: tuple[str, ...]      # was POST /settings und die Config-Prüfung annehmen
    reasoning_anfrage: tuple[str, ...]   # was die einzelne Anfrage annimmt


STARTE_VORLAGEN: tuple[Vorlage, ...] = (
    Vorlage("component:strata-engine", "qwen3", "Strata selbst (Qwen3.8 flash-next, Qwen3.6)",
            ("none", "low", "medium", "high"),
            ("none", "low", "medium", "high", "xhigh")),
    Vorlage("component:strata-q4-lite", "qwen4", "Qwen4-35B-A3B",
            ("none", "low", "high", "xhigh"),
            ("none", "low", "high", "xhigh")),
    Vorlage("component:strata-inkling", "inkling2", "Inkling-2-Mini",
            ("none", "low", "medium", "high"),
            ("none", "minimal", "low", "medium", "high", "xhigh", "max")),
    Vorlage("component:strata-nemochonk", "nemochonk", "Nemotron/Mistral 5 Nano",
            ("none", "low", "medium", "high", "max"),
            ("none", "low", "high", "max")),
    # NemoChonk: die Config-Prüfung kennt medium und max (xhigh→max, serve/server_parts/http_api.py::
    # clean_shared_defaults), die Anfrage selbst nur low/high/max (serve/nemochonk_dialect.py:344, 350).
    # Vorgabe der Familie ist high (serve/nemochonk_kind.py:90).
)


def _startdatei_name(exe: str) -> str:
    """Der reine Startdateiname aus dem `exe`-Feld einer Config (`component:strata-q4-lite/strata-q4-lite`)."""
    name = str(exe or "").strip()
    if name.startswith("component:"):
        name = name[len("component:"):]
    return name.split("/", 1)[0].strip().lower()


def vorlage_fuer(exe: str) -> Vorlage | None:
    """Die Optionen-Vorlage zu dieser Startdatei — None, wenn der Tuner sie nicht kennt."""
    name = _startdatei_name(exe)
    if not name:
        return None
    for vorlage in STARTE_VORLAGEN:
        if _startdatei_name(vorlage.startdatei) == name:
            return vorlage
    return None


def vorlagen_fehlen(komponenten: list[dict]) -> list[dict]:
    """Die Startdateien aus Stratas Update-Auskunft, für die es hier keine Vorlage gibt.

    Strata nennt in `shape_engines` jede Modellform mit ihrer Startdatei. Kommt ein Update eine
    neue Startdatei, fehlt dem Tuner die zugehörige Vorlage: dieselbe Zeile, die dann in der
    Oberfläche steht, sagt dem Nutzer, dass der Katalog für dieses Modell noch angepasst werden
    muss, statt stillschweigend die Qwen-Regeln zu benutzen.
    """
    fehlende = []
    for eintrag in komponenten:
        name = _startdatei_name(str(eintrag.get("name") or ""))
        if name and vorlage_fuer(name) is None:
            fehlende.append({"name": name, "form": eintrag.get("form", ""),
                             "installiert": eintrag.get("installiert", ""),
                             "angeboten": eintrag.get("angeboten", "")})
    return fehlende


# --------------------------------------------------------------------------- Reasoning nach Familie

def _reasoning_opt(klasse: str, familien: tuple[str, ...], werte: tuple[str, ...],
                   typ: str = "enum") -> Opt:
    """Eine Reasoning-Option mit den Werten des jeweiligen Modell-Dialekts."""
    return Opt(
        "reasoning_effort", "sampling",
        "option.reasoning_effort.general.text",
        typ, klasse, werte=werte,
        min=0.0 if typ == "reasoning" else None,
        max=0.99 if typ == "reasoning" else None,
        schritt="0.1" if typ == "reasoning" else "",
        standard="option.reasoning_effort.general.default", antwort="longer", familien=familien,
        ergebnis="option.reasoning_effort.general.result",
        herkunft="option.reasoning_effort.general.origin",
    )


#: Zu welcher Familien-Gruppe eine Vorlage im Katalog gehört.
FAMILIE_ZU_VORLAGE: dict[str, tuple[str, ...]] = {
    "qwen3": QWEN3, "qwen4": QWEN4, "inkling2": INKLING2, "nemochonk": NEMO,
}

#: Familien, deren einzelne Anfrage Zahlen von 0 bis 0,99 annimmt statt fester Stufen
#: (serve/inkling_dialect.py::normalize_effort). Die Config-Prüfung bleibt bei den Namen.
ZAHLEN_STUFIG = ("inkling2",)

#: Eine Reasoning-Option je Startdatei: eine für Config und POST /settings, eine für die Anfrage.
REASONING_OPTS: tuple[Opt, ...] = tuple(
    opt
    for vorlage in STARTE_VORLAGEN
    for opt in (
        _reasoning_opt("live", FAMILIE_ZU_VORLAGE[vorlage.modellfamilie], vorlage.reasoning_live),
        _reasoning_opt("anfrage", FAMILIE_ZU_VORLAGE[vorlage.modellfamilie], vorlage.reasoning_anfrage,
                       "reasoning" if vorlage.modellfamilie in ZAHLEN_STUFIG else "enum"),
    )
)


# Explizite Pfeiltasten-Schritte für jede Kommazahl. Integer bleibt immer Schritt 1.
SCHRITTE: dict[str, str] = {
    "--adapt-decay": "0.01",
    "--adapt-min-gain": "0.1",
    "--resident-budget-gib": "0.5",
    "--rope-scale": "0.1",
    "--yarn-ext-factor": "0.1",
    "--yarn-attn-factor": "0.1",
    "--yarn-beta-fast": "1",
    "--yarn-beta-slow": "1",
    "--prefill-pipe": "0.01",
    "--spec-min-p": "0.01",
    "--draft-conf": "0.01",
    "--vram-gib": "0.5",
    "--ram-gib": "0.5",
    "--vram-experts-gb": "0.5",
    "--vram-reserve-gb": "0.5",
    "--dspark-conf": "0.01",
    "--ssd-cache": "0.5",
    "--vram-experts": "0.01",
    "sampling.temperature": "0.1",
    "sampling.top_p": "0.01",
    "sampling.min_p": "0.01",
    "idle_unload_s": "1",
    "engine_silence_s": "1",
    "temperature": "0.1",
    "top_p": "0.01",
    "min_p": "0.01",
    "repetition_penalty": "0.1",
    "presence_penalty": "0.1",
    "frequency_penalty": "0.1",
}


ALLE_OPTS: tuple[Opt, ...] = ENGINE_OPTS + DSV41_OPTS + CONFIG_OPTS + REQUEST_OPTS + ENV_OPTS + REASONING_OPTS
BY_NAME: dict[str, Opt] = {}
# Ältere Prüfskripte erwarten für eine unbekannte Qwen-Config den generischen Eintrag. Die
# familienabhängige Auswahl erfolgt ausdrücklich über option_fuer, nicht über diese Reihenfolge.
for _o in sorted(ALLE_OPTS, key=lambda o: not o.legacy):
    BY_NAME.setdefault((_o.name, _o.klasse), _o)


def familie_passt(opt_familien: tuple[str, ...], familie: str, modellfamilie: str = "") -> bool:
    """Ob eine Option zur breiten und zur feinen Modellfamilie passt."""
    if not opt_familien:
        return True
    if modellfamilie:
        return modellfamilie in opt_familien or familie in opt_familien
    if familie == "qwen":
        # Ohne erkennbare feine Familie bleibt der generische Qwen-Eintrag maßgeblich.
        return "qwen" in opt_familien
    return familie in opt_familien


def option_fuer(name: str, klasse: str, familie: str = "", modellfamilie: str = "") -> Opt | None:
    """Die zu dieser Config passende Katalogoption, auch bei doppelten Namen.

    Ein detaillierter Familienname gewinnt immer. Nur bei einer unbekannten Qwen-Config wird der
    generische Legacy-Eintrag genommen; eine fremde Reasoning-Werteliste wird nie still gewählt.
    """
    kandidaten = [o for o in ALLE_OPTS if o.name == name and o.klasse == klasse]
    if not kandidaten:
        return None
    if modellfamilie:
        for opt in sorted(kandidaten, key=lambda o: o.legacy):
            if modellfamilie in opt.familien:
                return opt
        # Wenn es familienabhängige Alternativen gibt, aber keine passt, nicht auf einen
        # anderen Dialekt ausweichen.
        if any(any(f in DETAIL_FAMILIEN for f in o.familien) and
               not any(f in ("qwen", "dsv41") for f in o.familien) for o in kandidaten):
            return None
    if familie:
        for opt in kandidaten:
            if familie in opt.familien and not opt.legacy:
                return opt
        for opt in kandidaten:
            if familie in opt.familien:
                return opt
    if familie == "qwen" and not modellfamilie:
        for opt in kandidaten:
            if opt.legacy:
                return opt
    if not familie and not modellfamilie:
        return BY_NAME.get((name, klasse))
    return None


# Die Tempo-Option: Optionen, die nachweislich die Wörter/s oder die Reaktion einer Antwort bewegen.
# Nach dieser Regel ist die Liste gesetzt — alles, was sagt, was wo liegt (Grafikspeicher, Rechner,
# Festplatte), wie die Schichten nachgeladen werden, was vorgekaut wird und was das Modell selbst
# erzeugen muss. Nicht aufgenommen sind reine Text-, Zier- und Prüfoptionen (Rope, Bilder,
# Netzwerk, Logging) und solche, die nur den Start betreffen (lazy_load, idle_unload_s).
TEMPO = {
    # Experten und Grafikspeicher: was auf der Karte steht, kostet Nachladen
    "--expert-cache", "--expert-cache-per-layer", "--no-expert-cache", "--expert-profile",
    "--expert-profile-save", "--expert-profile-save-every", "--vram-experts", "--vram-elastic",
    "--vram-reserve-mib", "--vram-reserve-later-mib", "--vram-segment-mib", "vram_reserve_mib",
    "--memory-limit-mib", "--reserve-mib", "--session-min-free-mib",
    "min_free_vram_mib", "--resident-budget-gib", "--resident-experts", "--resident-cpu-experts",
    "--mmap-experts", "--gpu-only-full", "--gpu-roles", "--layer-split", "--graph-only",
    "--split-device", "--split-skip-if-fits", "--tp",
    # Nachschichten und Anordnen während des Laufes
    "--adapt-async", "--adapt-decay", "--adapt-every", "--adapt-min-gain", "--adapt-swaps",
    "--peer-adapt-swaps", "--peer-device", "--peer-prefill-rows", "--peer-reserve-mib",
    "--peer-slots", "--sync-every-layer", "--trim-stage-weights", "--short-read",
    # Festplatte und Zwischenspeicher
    "--ssd-cache", "--ssd-policy", "--prompt-cache", "--prompt-cache-every", "--prompt-cache-spread",
    "--prompt-cache-tail", "--conversation-cache-mib", "--conversation-cache-min-free-mib",
    "--conversation-cache-min-tokens", "--conversation-cache-park-gain", "--conversation-cache-slots",
    "--ple-inflight", "--ple-io", "--ple-row-cache", "--no-ple-prefetch", "--prefill-head-gguf",
    # Rechenarbeit und Vorladen
    "--prefill", "--prefill-chunk", "--prefill-pipe", "--prefill-until", "--no-prefill-borrow",
    "--kv", "--kv-grow", "--no-kv-grow", "--kv-resident", "--max-context", "--threads",
    "--aux-cpus", "--cpu-threads", "--host-core", "--pool-affinity", "--pool-cores",
    "--pool-tasks", "--pool-workers", "--no-pool", "--no-host-worker", "--no-capture",
    "--pipeline-windows",
    # Spekulieren und Entwerfen (Spekulation)
    "drafting", "mtp",
    "--draft", "--draft-cap", "--draft-conf", "--draft-fallback", "--draft-model", "--dspark",
    "--dspark-block", "--dspark-conf", "--suffix-draft", "--spec", "--spec-long-ctx",
    "--spec-min-p", "--lookup-chain", "--lookup-chain-min", "--mtp", "--mtp-draft-vocab",
    "--mtp-hnorm", "--mtp-max-t", "--mtp-q4",
    # was die Anfrage erzeugen muss
    "reasoning_budget_tokens", "reasoning_effort", "max_tokens", "--greedy",
    "repetition_penalty", "presence_penalty", "frequency_penalty",
    # die Umgebungs-Schalter der Engine für ihre eigenen Tempowege
    "STRATA_COLD_OVERLAP", "STRATA_DEFAULTS", "STRATA_IO_PF_GATE", "STRATA_IO_PF_THREADS",
    "STRATA_IO_PREFETCH", "STRATA_IO_PREFETCH_DEPTH", "STRATA_KVA", "STRATA_KV_GROW",
    "STRATA_MEMORY_LIMIT_MIB", "STRATA_PCIE_FRAC_DEFAULT", "STRATA_PIPELINE_AUTO",
    "STRATA_SH_STREAM", "STRATA_RDNA2_SGEMM", "STRATA_HIP_WMMA", "STRATA_ROUTE_PRIOR",
}
TEMPO_ANFANG = ("--adapt-", "--peer-", "--ple-", "--pool-", "--conversation-cache-",
                "--prompt-cache", "--mtp-", "--dspark-", "--spec-", "--vram-", "--prefill-")


def gruppen_text() -> list[dict[str, str]]:
    return [{"id": g, "titel": t, "text": x} for g, t, x in GRUPPEN]
