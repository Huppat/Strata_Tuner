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

import sprache

# --------------------------------------------------------------------------- Gruppen des Bildschirms

#: Die Felder einer Option, deren Inhalt ein Schlüssel in die Sprachdatei ist.
TEXT_FELDER = ("deutsch", "ergebnis", "ergebnis_lang", "standard", "grundwert", "regel",
               "warnung", "herkunft")

GRUPPEN: tuple[tuple[str, str, str], ...] = (
    ("vram", "gruppe.vram.titel",
     "gruppe.vram.text"),
    ("kontext", "gruppe.kontext.titel",
     "gruppe.kontext.text"),
    ("prompt", "gruppe.prompt.titel",
     "gruppe.prompt.text"),
    ("entwurf", "gruppe.entwurf.titel",
     "gruppe.entwurf.text"),
    ("cpu", "gruppe.cpu.titel",
     "gruppe.cpu.text"),
    ("dateien", "gruppe.dateien.titel",
     "gruppe.dateien.text"),
    ("cache", "gruppe.cache.titel",
     "gruppe.cache.text"),
    ("karten", "gruppe.karten.titel",
     "gruppe.karten.text"),
    ("modell", "gruppe.modell.titel",
     "gruppe.modell.text"),
    ("sampling", "gruppe.sampling.titel",
     "gruppe.sampling.text"),
    ("server", "gruppe.server.titel",
     "gruppe.server.text"),
    ("umgebung", "gruppe.umgebung.titel",
     "gruppe.umgebung.text"),
    ("entwickler", "gruppe.entwickler.titel",
     "gruppe.entwickler.text"),
)

# --------------------------------------------------------------------------- die Antwortklassen

#: Die Klassen sind die **Ordnung hinter** den Sätzen der einzelnen Option, nicht ihr Text.
#: Jede Option sagt in `ergebnis` selbst, was sie mit den Antworten macht; diese Klasse steht im
#: Tooltip dabei, wenn eine Option keinen eigenen Langtext hat. Sie wird auch benutzt, um die
#: Sätze gleichmäßig zu halten.
ANTWORT: dict[str, tuple[str, str]] = {
    "exact": ("antwort.exact.kurz",
              "antwort.exact.lang"),
    "placement": ("antwort.placement.kurz",
                  "antwort.placement.lang"),
    "quality": ("antwort.quality.kurz",
                "antwort.quality.lang"),
    "nonrepeatable": ("antwort.nonrepeatable.kurz",
                      "antwort.nonrepeatable.lang"),
    "anders": ("antwort.anders.kurz",
               "antwort.anders.lang"),
    "laenger": ("antwort.laenger.kurz",
                "antwort.laenger.lang"),
    "neutral": ("antwort.neutral.kurz",
                "antwort.neutral.lang"),
}

# --------------------------------------------------------------------------- eine Option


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

    def to_dict(self, sprache_name: str | None = None) -> dict[str, Any]:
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
                d[feld] = sprache.t(d[feld], sprache_name=sprache_name)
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
        ergebnis="option.expert_cache.ergebnis",
        ergebnis_lang="option.expert_cache.ergebnis_lang",
        ausserhalb="option.expert_cache.ausserhalb"),
    Opt("--expert-cache-per-layer", "vram", "option.expert_cache_per_layer.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.expert_cache_per_layer.ergebnis"),
    Opt("--vram-reserve-mib", "vram", "option.vram_reserve_mib.engine.text",
        "int", "engine", min=0, max=24576, standard="700", antwort="placement", familien=ALLE,
        ergebnis="option.vram_reserve_mib.ergebnis",
        herkunft="option.vram_reserve_mib.engine.herkunft",
        ausserhalb="option.vram_reserve_mib.ausserhalb"),
    Opt("--vram-reserve-later-mib", "vram", "option.vram_reserve_later_mib.text",
        "int", "engine", min=-1, standard="option.vram_reserve_later_mib.standard", antwort="placement", familien=QWEN,
        herkunft="option.vram_reserve_later_mib.herkunft",
        ergebnis="option.vram_reserve_later_mib.ergebnis",
        braucht=("vram_reserve",)),
    Opt("--vram-elastic", "vram", "option.vram_elastic.text",
        "bool", "engine", antwort="neutral", familien=QWEN, backends=("cuda",),
        ergebnis="option.vram_elastic.ergebnis",
        herkunft="option.vram_elastic.herkunft"),
    Opt("--vram-segment-mib", "vram", "option.vram_segment_mib.text",
        "int", "engine", min=64, max=8192, standard="512", antwort="neutral", familien=QWEN,
        ergebnis="option.vram_segment_mib.ergebnis",
        braucht=("vram_elastic",)),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.qwen_dsv41.text",
        "pfad", "engine", antwort="neutral", familien=ALLE,
        ergebnis="option.expert_profile.ergebnis"),
    Opt("--expert-profile-save", "vram", "option.expert_profile_save.text",
        "pfad", "engine", antwort="neutral", familien=QWEN,
        ergebnis="option.expert_profile_save.ergebnis"),
    Opt("--expert-profile-save-every", "vram", "option.expert_profile_save_every.text",
        "int", "engine", min=0, max=1440, standard="option.expert_profile_save_every.standard", antwort="neutral", familien=QWEN,
        ergebnis="option.expert_profile_save_every.ergebnis",
        braucht=("expert_profile_save",)),
    Opt("--adapt-every", "vram", "option.adapt_every.text",
        "int", "engine", min=1, max=100000, antwort="placement", familien=QWEN,
        standard="4", herkunft="option.adapt_every.herkunft",
        ergebnis="option.adapt_every.ergebnis",
        ausserhalb="option.adapt_every.ausserhalb"),
    Opt("--adapt-swaps", "vram", "option.adapt_swaps.text",
        "int", "engine", min=1, max=512, antwort="placement", familien=QWEN,
        standard="96", herkunft="option.adapt_swaps.herkunft",
        ergebnis="option.adapt_swaps.ergebnis"),
    Opt("--adapt-decay", "vram", "option.adapt_decay.text",
        "zahl", "engine", min=0.5, max=0.99, standard="0.7", antwort="placement", familien=QWEN,
        ergebnis="option.adapt_decay.ergebnis",
        herkunft="option.adapt_decay.herkunft"),
    Opt("--adapt-min-gain", "vram", "option.adapt_min_gain.text",
        "zahl", "engine", min=1.0, max=4.0, standard="1.5", antwort="placement", familien=QWEN,
        ergebnis="option.adapt_min_gain.ergebnis",
        herkunft="option.adapt_min_gain.herkunft"),
    Opt("--adapt-async", "vram", "option.adapt_async.text",
        "enum", "engine", werte=("0", "1"), antwort="nonrepeatable", familien=QWEN,
        standard="0", herkunft="option.adapt_async.herkunft",
        ergebnis="option.adapt_async.ergebnis",
        ergebnis_lang="option.adapt_async.ergebnis_lang",
        braucht=("resident_oder_arena",),
        ausserhalb="option.adapt_async.ausserhalb"),
    Opt("--resident-experts", "vram", "option.resident_experts.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.resident_experts.ergebnis"),
    Opt("--resident-cpu-experts", "vram", "option.resident_cpu_experts.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.resident_cpu_experts.ergebnis"),
    Opt("--resident-budget-gib", "vram", "option.resident_budget_gib.text",
        "zahl", "engine", min=0, antwort="placement", familien=QWEN,
        ergebnis="option.resident_budget_gib.ergebnis",
        herkunft="option.resident_budget_gib.herkunft"),

    # ---------------------------------------------------------------- Kontext und Gesprächsspeicher
    Opt("--max-context", "kontext", "option.max_context.text",
        "int", "engine", min=1024, max=1048576, standard="4096", antwort="placement", familien=ALLE,
        ergebnis="option.max_context.ergebnis",
        ergebnis_lang="option.max_context.ergebnis_lang",
        herkunft="option.max_context.herkunft"),
    Opt("--kv", "kontext", "option.kv.engine.qwen.text",
        "enum", "engine", werte=("fp16", "int8", "q4_0", "k8v4"), standard="int8 (Setup)", antwort="quality", familien=QWEN,
        ergebnis="option.kv.engine.qwen.ergebnis",
        ergebnis_lang="option.kv.ergebnis_lang",
        ausserhalb="option.kv.ausserhalb"),
    Opt("--kv-resident", "kontext", "option.kv_resident.text",
        "int", "engine", min=20480, standard="option.kv_resident.standard", antwort="placement", familien=QWEN,
        ergebnis="option.kv_resident.ergebnis",
        ausserhalb="option.kv_resident.ausserhalb"),
    Opt("--kv-grow", "kontext", "option.kv_grow.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.kv_grow.ergebnis",
        braucht=("eine_karte", "expert_profile"),
        ausserhalb="option.kv_grow.ausserhalb"),
    Opt("--no-kv-grow", "kontext", "option.no_kv_grow.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.no_kv_grow.ergebnis"),
    Opt("--rope-scaling", "kontext", "option.rope_scaling.text",
        "enum", "engine", werte=("none", "linear", "yarn"), standard="option.rope_scaling.standard", antwort="quality", familien=QWEN,
        ergebnis="option.rope_scaling.ergebnis",
        ergebnis_lang="option.rope_scaling.ergebnis_lang",
        herkunft="option.rope_scaling.herkunft"),
    Opt("--rope-scale", "kontext", "option.rope_scale.text",
        "zahl", "engine", min=1.0, max=64.0, standard="option.rope_scale.standard", antwort="quality", familien=QWEN,
        ergebnis="option.rope_scale.ergebnis",
        braucht=("rope_scaling",)),
    Opt("--yarn-orig-ctx", "kontext", "option.yarn_orig_ctx.text",
        "int", "engine", min=0, standard="262144", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_orig_ctx.ergebnis",
        herkunft="option.yarn_orig_ctx.herkunft"),
    Opt("--yarn-ext-factor", "kontext", "option.yarn_ext_factor.text",
        "zahl", "engine", min=-1.0, max=64.0, standard="option.yarn_ext_factor.standard", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        herkunft="option.yarn_ext_factor.herkunft",
        ergebnis="option.yarn_ext_factor.ergebnis"),
    Opt("--yarn-attn-factor", "kontext", "option.yarn_attn_factor.text",
        "zahl", "engine", min=0.0, max=64.0, standard="1", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_attn_factor.ergebnis"),
    Opt("--yarn-beta-fast", "kontext", "option.yarn_beta_fast.text",
        "zahl", "engine", min=0.0, max=1024.0, standard="32", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_beta_fast.ergebnis"),
    Opt("--yarn-beta-slow", "kontext", "option.yarn_beta_slow.text",
        "zahl", "engine", min=0.0, max=1024.0, standard="1", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="option.yarn_beta_slow.ergebnis"),

    # ---------------------------------------------------------------- Prompt-Verarbeitung
    Opt("--prefill", "prompt", "option.prefill.text",
        "text", "engine", standard="auto (bis 8192)", antwort="exact", familien=QWEN,
        ergebnis="option.prefill.ergebnis",
        ausserhalb="option.prefill.ausserhalb"),
    Opt("--prefill-pipe", "prompt", "option.prefill_pipe.text",
        "zahl", "engine", min=0.0, standard="option.prefill_pipe.standard", antwort="placement", familien=QWEN, braucht=("layer_split",),
        ergebnis="option.prefill_pipe.ergebnis",
        herkunft="option.prefill_pipe.herkunft"),
    Opt("--prefill-head-gguf", "prompt", "option.prefill_head_gguf.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.prefill_head_gguf.ergebnis"),
    Opt("--short-read", "prompt", "option.short_read.text",
        "int", "engine", min=0, max=1024, standard="option.short_read.standard", antwort="placement", familien=QWEN,
        ergebnis="option.short_read.ergebnis"),
    Opt("--prefill-until", "prompt", "option.prefill_until.text",
        "int", "engine", min=0, familien=QWEN, antwort="placement",
        standard="option.prefill_until.standard", herkunft="option.prefill_until.herkunft",
        ergebnis="option.prefill_until.ergebnis"),
    Opt("--no-prefill-borrow", "prompt", "option.no_prefill_borrow.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_prefill_borrow.ergebnis"),

    # ---------------------------------------------------------------- Entwurfsebene
    Opt("--spec", "entwurf", "option.spec.text",
        "int", "engine", min=1, max=8, standard="4 (Setup)", antwort="placement", familien=QWEN,
        ergebnis="option.spec.ergebnis",
        ergebnis_lang="option.spec.ergebnis_lang",
        ausserhalb="option.spec.ausserhalb"),
    Opt("--spec-min-p", "entwurf", "option.spec_min_p.text",
        "zahl", "engine", min=0.0, max=1.0, standard="0.5 (Setup)", antwort="exact", familien=QWEN,
        ergebnis="option.spec_min_p.ergebnis",
        ergebnis_lang="option.spec_min_p.ergebnis_lang",
        braucht=("entwurf_an",),
        herkunft="option.spec_min_p.herkunft"),
    Opt("--spec-long-ctx", "entwurf", "option.spec_long_ctx.text",
        "int", "engine", min=0, standard="option.spec_long_ctx.standard", antwort="placement", familien=QWEN,
        ergebnis="option.spec_long_ctx.ergebnis"),
    Opt("--mtp", "entwurf", "option.mtp.engine.text",
        "pfad", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.mtp.engine.ergebnis",
        herkunft="option.mtp.engine.herkunft"),
    Opt("--mtp-max-t", "entwurf", "option.mtp_max_t.text",
        "int", "engine", min=0, max=8, standard="option.mtp_max_t.standard", antwort="placement", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_max_t.ergebnis"),
    Opt("--mtp-q4", "entwurf", "option.mtp_q4.text",
        "enum", "engine", werte=("all", "proj", "head"), antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_q4.ergebnis",
        ergebnis_lang="option.mtp_q4.ergebnis_lang",),
    Opt("--mtp-hnorm", "entwurf", "option.mtp_hnorm.text",
        "enum", "engine", werte=("pooled", "stream"), standard="pooled", antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_hnorm.ergebnis"),
    Opt("--mtp-draft-vocab", "entwurf", "option.mtp_draft_vocab.text",
        "pfad", "engine", standard="<mtp>/draft_vocab.bin", antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="option.mtp_draft_vocab.ergebnis"),
    Opt("--suffix-draft", "entwurf", "option.suffix_draft.text",
        "int", "engine", min=0, max=64, standard="3 (0 = nur Entwurfs-Ebene)", antwort="placement", familien=QWEN,
        ergebnis="option.suffix_draft.ergebnis"),
    Opt("--lookup-chain", "entwurf", "option.lookup_chain.text",
        "int", "engine", min=0, max=8, standard="option.lookup_chain.standard", antwort="placement", familien=QWEN,
        ergebnis="option.lookup_chain.ergebnis",
        ausserhalb="option.lookup_chain.ausserhalb"),
    Opt("--lookup-chain-min", "entwurf", "option.lookup_chain_min.text",
        "int", "engine", min=1, max=16, standard="3", antwort="placement", familien=QWEN, braucht=("lookup_chain",),
        ergebnis="option.lookup_chain_min.ergebnis",
        herkunft="option.lookup_chain_min.herkunft"),
    Opt("--draft", "entwurf", "option.draft.engine.text",
        "enum", "engine", werte=("mtp", "dflash2", "auto", "off"), standard="mtp", antwort="placement", familien=QWEN,
        backends=("cuda", "hip"),
        ergebnis="option.draft.ergebnis"),
    Opt("--draft-model", "entwurf", "option.draft_model.text",
        "pfad", "engine", familien=QWEN, antwort="placement", braucht=("draft_dflash2",),
        ergebnis="option.draft_model.ergebnis"),
    Opt("--draft-cap", "entwurf", "option.draft_cap.text",
        "int", "engine", min=0, max=16, standard="option.draft_cap.standard",
        herkunft="option.draft_cap.herkunft",
        antwort="placement",
        familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="option.draft_cap.ergebnis"),
    Opt("--draft-conf", "entwurf", "option.draft_conf.text",
        "zahl", "engine", min=0.0, max=1.0, standard="option.draft_conf.standard",
        antwort="placement", familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="option.draft_conf.ergebnis"),
    Opt("--draft-fallback", "entwurf", "option.draft_fallback.text",
        "enum", "engine", werte=("none", "mtp"), standard="none", antwort="placement", familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="option.draft_fallback.ergebnis"),

    # ---------------------------------------------------------------- CPU-Arbeit
    Opt("--pool-workers", "cpu", "option.pool_workers.text",
        "int", "engine", min=0, max=256, antwort="exact", familien=QWEN,
        standard="option.pool_workers.standard",
        herkunft="option.pool_workers.herkunft",
        ergebnis="option.pool_workers.ergebnis",
        ausserhalb="option.pool_workers.ausserhalb"),
    Opt("--pool-affinity", "cpu", "option.pool_affinity.text",
        "enum", "engine", werte=("auto", "p-cores", "none"), antwort="exact", familien=QWEN,
        ergebnis="option.pool_affinity.ergebnis",
        ausserhalb="option.pool_affinity.ausserhalb"),
    Opt("--pool-cores", "cpu", "option.pool_cores.text",
        "text", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.pool_cores.ergebnis"),
    Opt("--pool-tasks", "cpu", "option.pool_tasks.text",
        "int", "engine", min=0, max=64, antwort="exact", familien=QWEN,
        standard="option.pool_tasks.standard", herkunft="option.pool_tasks.herkunft",
        ergebnis="option.pool_tasks.ergebnis"),
    Opt("--aux-cpus", "cpu", "option.aux_cpus.text",
        "int", "engine", min=0, max=64, antwort="exact", familien=QWEN,
        ergebnis="option.aux_cpus.ergebnis"),
    Opt("--no-pool", "cpu", "option.no_pool.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_pool.ergebnis",
        herkunft="option.no_pool.herkunft"),
    Opt("--host-core", "cpu", "option.host_core.text",
        "enum", "engine", werte=("first", "last", "sibling"), antwort="exact", familien=QWEN,
        ergebnis="option.host_core.ergebnis"),
    Opt("--no-host-worker", "cpu", "option.no_host_worker.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_host_worker.ergebnis"),

    # ---------------------------------------------------------------- SSD und RAM-Schichten
    Opt("--mmap-experts", "dateien", "option.mmap_experts.engine.qwen_dsv41.text",
        "bool", "engine", antwort="placement", familien=ALLE,
        ergebnis="option.mmap_experts.engine.qwen_dsv41.ergebnis",
        ausserhalb="option.mmap_experts.ausserhalb"),
    Opt("--ple-io", "dateien", "option.ple_io.text",
        "enum", "engine", werte=("direct", "mmap", "ram"), standard="direct", antwort="placement", familien=QWEN,
        ergebnis="option.ple_io.ergebnis",
        ausserhalb="option.ple_io.ausserhalb"),
    Opt("--ple-row-cache", "dateien", "option.ple_row_cache.text",
        "int", "engine", min=0, max=8388608, standard="option.ple_row_cache.standard", antwort="exact", familien=QWEN,
        ergebnis="option.ple_row_cache.ergebnis"),
    Opt("--ple-inflight", "dateien", "option.ple_inflight.text",
        "int", "engine", min=1, max=4096, standard="256", antwort="exact", familien=QWEN,
        ergebnis="option.ple_inflight.ergebnis"),
    Opt("--no-ple-prefetch", "dateien", "option.no_ple_prefetch.text",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="option.no_ple_prefetch.ergebnis"),

    # ---------------------------------------------------------------- Zwischenspeicher
    Opt("--prompt-cache", "cache", "option.prompt_cache.text",
        "int", "engine", min=0, max=64, standard="6 (0 = Prompt jedes Mal ganz lesen)", antwort="exact", familien=QWEN,
        ergebnis="option.prompt_cache.ergebnis",
        ergebnis_lang="option.prompt_cache.ergebnis_lang"),
    Opt("--prompt-cache-every", "cache", "option.prompt_cache_every.text",
        "int", "engine", min=0, max=262144, standard="option.prompt_cache_every.standard", antwort="exact", familien=QWEN, braucht=("prompt_cache",),
        ergebnis="option.prompt_cache_every.ergebnis"),
    Opt("--prompt-cache-tail", "cache", "option.prompt_cache_tail.text",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("prompt_cache", "prompt_cache_every", "eine_karte"),
        ergebnis="option.prompt_cache_tail.ergebnis"),
    Opt("--prompt-cache-spread", "cache", "option.prompt_cache_spread.text",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("prompt_cache",),
        ergebnis="option.prompt_cache_spread.ergebnis"),
    Opt("--conversation-cache-mib", "cache", "option.conversation_cache_mib.text",
        "int", "engine", min=0, max=262144, standard="option.conversation_cache_mib.standard", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_mib.ergebnis"),
    Opt("--conversation-cache-slots", "cache", "option.conversation_cache_slots.text",
        "int", "engine", min=0, max=64, standard="4", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_slots.ergebnis"),
    Opt("--conversation-cache-min-tokens", "cache", "option.conversation_cache_min_tokens.text",
        "int", "engine", min=0, max=1048576, standard="0 = jedes", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_min_tokens.ergebnis"),
    Opt("--conversation-cache-min-free-mib", "cache", "option.conversation_cache_min_free_mib.text",
        "int", "engine", min=0, max=262144, standard="2560", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_min_free_mib.ergebnis"),
    Opt("--conversation-cache-park-gain", "cache", "option.conversation_cache_park_gain.text",
        "int", "engine", min=0, max=262144, standard="0 = jeden Umschwung", antwort="exact", familien=QWEN,
        ergebnis="option.conversation_cache_park_gain.ergebnis"),
    Opt("--memory-limit-mib", "cache", "option.memory_limit_mib.text",
        "int", "engine", min=0, standard="option.memory_limit_mib.standard", antwort="neutral", familien=QWEN,
        ergebnis="option.memory_limit_mib.ergebnis"),
    Opt("--session-min-free-mib", "cache", "option.session_min_free_mib.text",
        "int", "engine", min=0, standard="option.session_min_free_mib.standard", antwort="neutral", familien=QWEN,
        ergebnis="option.session_min_free_mib.ergebnis"),

    # ---------------------------------------------------------------- Mehrere Karten
    Opt("--layer-split", "karten", "option.layer_split.text",
        "text", "engine", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="option.layer_split.ergebnis"),
    Opt("--gpu-roles", "karten", "option.gpu_roles.text",
        "text", "engine", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="option.gpu_roles.ergebnis"),
    Opt("--gpus", "karten", "option.gpus.text",
        "pfadliste", "engine", antwort="neutral", familien=ALLE,
        ergebnis="option.gpus.ergebnis"),
    Opt("--gpu", "karten", "option.gpu.text",
        "pfadliste", "engine", antwort="neutral", familien=QWEN,
        ergebnis="option.gpu.ergebnis"),
    Opt("--pipeline-windows", "karten", "option.pipeline_windows.text",
        "int", "engine", min=-1, max=2, standard="option.pipeline_windows.standard",
        herkunft="option.pipeline_windows.herkunft", antwort="placement",
        familien=QWEN, braucht=("zwei_karten",),
        ergebnis="option.pipeline_windows.ergebnis"),
    Opt("--trim-stage-weights", "karten", "option.trim_stage_weights.text",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("layer_split",),
        ergebnis="option.trim_stage_weights.ergebnis"),
    Opt("--peer-device", "karten", "option.peer_device.text",
        "int", "engine", min=-1, max=8, antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        standard="option.peer_device.standard", herkunft="option.peer_device.herkunft",
        ergebnis="option.peer_device.ergebnis"),
    Opt("--peer-reserve-mib", "karten", "option.peer_reserve_mib.text",
        "int", "engine", min=0, standard="600", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="option.peer_reserve_mib.ergebnis",
        herkunft="option.peer_reserve_mib.herkunft"),
    Opt("--peer-slots", "karten", "option.peer_slots.text",
        "int", "engine", min=0, standard="option.peer_slots.standard", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        herkunft="option.peer_slots.herkunft",
        ergebnis="option.peer_slots.ergebnis"),
    Opt("--peer-adapt-swaps", "karten", "option.peer_adapt_swaps.text",
        "int", "engine", min=-1, max=512, standard="option.peer_adapt_swaps.standard", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        herkunft="option.peer_adapt_swaps.herkunft",
        ergebnis="option.peer_adapt_swaps.ergebnis"),
    Opt("--peer-prefill-rows", "karten", "option.peer_prefill_rows.text",
        "int", "engine", min=-1, antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        standard="option.peer_prefill_rows.standard", herkunft="option.peer_prefill_rows.herkunft",
        ergebnis="option.peer_prefill_rows.ergebnis"),
    Opt("--split-device", "karten", "option.split_device.text",
        "int", "engine", min=0, max=8, antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="option.split_device.ergebnis"),
    Opt("--split-skip-if-fits", "karten", "option.split_skip_if_fits.text",
        "bool", "engine", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="option.split_skip_if_fits.ergebnis"),

    # ---------------------------------------------------------------- Server-Verhalten
    Opt("--port", "server", "option.port.text", "int", "server", min=1, max=65535, standard="8080",
        familien=ALLE, antwort="neutral",
        ergebnis="option.port.ergebnis"),
    Opt("--serve", "server", "option.serve.text",
        "bool", "engine", antwort="neutral", familien=ALLE, standard="option.serve.standard",
        herkunft="option.serve.herkunft",
        ergebnis="option.serve.ergebnis"),

    # ---------------------------------------------------------------- Diagnose und Experimente
    Opt("--deterministic", "entwickler", "option.deterministic.text",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="option.deterministic.ergebnis",
        ergebnis_lang="option.deterministic.ergebnis_lang",
        herkunft="option.deterministic.herkunft"),
    Opt("--greedy", "entwickler", "option.greedy.text", "bool", "engine",
        standard="option.greedy.standard", herkunft="option.greedy.herkunft",
        familien=QWEN, antwort="neutral",
        ergebnis="option.greedy.ergebnis"),
    Opt("--seed", "entwickler", "option.seed.engine.text", "int", "engine", min=0, familien=QWEN, antwort="neutral",
        standard="option.seed.engine.standard",
        grundwert="option.seed.engine.grundwert",
        ergebnis="option.seed.engine.ergebnis",
        ergebnis_lang="option.seed.engine.ergebnis_lang",
        herkunft="option.seed.engine.herkunft"),
    Opt("--stats", "entwickler", "option.stats.text", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.stats.ergebnis"),
    Opt("--stage-timing", "entwickler", "option.stage_timing.text", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.stage_timing.ergebnis"),
    Opt("--gpu-only-full", "entwickler", "option.gpu_only_full.text",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.gpu_only_full.ergebnis"),
    Opt("--graph-only", "entwickler", "option.graph_only.text",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.graph_only.ergebnis"),
    Opt("--sync-every-layer", "entwickler", "option.sync_every_layer.text", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.sync_every_layer.ergebnis"),
    Opt("--no-capture", "entwickler", "option.no_capture.text",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="option.no_capture.ergebnis"),

    # -------------------------------------------------- NemoChonk: die allgemein gueltigen Schalter
    # Die Namen stehen wörtlich in strata_control/nemochonk_fit.py (PACK_ENGINE_FLAGS und
    # ENGINE_FLAGS) und in nemochonk_family.py; die Zahlen sind dort abgelesen, nicht gemessen.
    Opt("--ctx", "kontext", "option.ctx.text",
        "int", "engine", werte=("4096", "8192", "16384", "32768", "65536", "131072",
                                "262144", "524288", "1048576"),
        min=4096, max=1048576, standard="131072", antwort="neutral", familien=NEMO,
        ergebnis="option.ctx.ergebnis",
        herkunft="option.ctx.herkunft"),
    Opt("drafting", "entwurf", "option.drafting.engine.text",
        "enums", "engine", werte=("auto", "mtp", "off"),
        standard="auto", antwort="neutral", familien=NEMO,
        ergebnis="option.drafting.engine.ergebnis",
        ergebnis_lang="option.drafting.engine.ergebnis_lang",
        grundwert="option.drafting.grundwert",
        herkunft="option.drafting.engine.herkunft"),
    Opt("--mtp-depth", "entwurf", "option.mtp_depth.text",
        "int", "engine", min=1, max=5, standard="2", antwort="neutral", familien=NEMO,
        ergebnis="option.mtp_depth.ergebnis",
        grundwert="option.mtp_depth.grundwert",
        herkunft="option.mtp_depth.herkunft"),
    Opt("--kv", "kontext", "option.kv.engine.nemochonk.text",
        "enums", "engine", werte=("bf16", "q8_0", "q4_0"), standard="bf16", antwort="placement",
        familien=NEMO, ergebnis="option.kv.engine.nemochonk.ergebnis",
        herkunft="option.kv.herkunft"),
    Opt("--elastic", "kontext", "option.elastic.text",
        "bool", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.elastic.ergebnis",
        herkunft="option.elastic.herkunft"),
    Opt("--prefix-cache", "cache", "option.prefix_cache.text",
        "enums", "engine", werte=("0", "1"), standard="1", antwort="neutral", familien=NEMO,
        ergebnis="option.prefix_cache.ergebnis",
        ergebnis_lang="option.prefix_cache.ergebnis_lang",
        herkunft="option.prefix_cache.herkunft"),
    Opt("--max-ckpts", "cache", "option.max_ckpts.text",
        "int", "engine", standard="12", antwort="neutral", familien=NEMO,
        ergebnis="option.max_ckpts.ergebnis",
        ergebnis_lang="option.max_ckpts.ergebnis_lang",
        herkunft="option.max_ckpts.herkunft"),
    Opt("--vram-gib", "vram", "option.vram_gib.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.vram_gib.ergebnis",
        herkunft="option.vram_gib.herkunft"),
    Opt("--ram-gib", "dateien", "option.ram_gib.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.ram_gib.ergebnis",
        herkunft="option.ram_gib.herkunft"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.nemochonk.text",
        "int", "engine", min=1, antwort="neutral", familien=NEMO,
        ergebnis="option.cpu_threads.engine.nemochonk.ergebnis",
        herkunft="option.cpu_threads.herkunft"),
    Opt("--vision", "modell", "option.vision.engine.nemochonk.text",
        "pfad", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.vision.engine.nemochonk.ergebnis",
        herkunft="option.vision.engine.nemochonk.herkunft"),
    Opt("--vision-mode", "modell", "option.vision_mode.text",
        "enums", "engine", werte=("cpu", "gpu"), standard="gpu", antwort="neutral", familien=NEMO,
        ergebnis="option.vision_mode.ergebnis",
        herkunft="option.vision_mode.herkunft"),
    Opt("--chunk", "kontext", "option.chunk.text",
        "int", "engine", min=1, antwort="neutral", familien=NEMO,
        ergebnis="option.chunk.ergebnis",
        ergebnis_lang="option.chunk.ergebnis_lang",
        grundwert="option.chunk.grundwert",
        herkunft="option.chunk.herkunft"),
    Opt("--promote", "vram", "option.promote.text",
        "int", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.promote.ergebnis",
        ergebnis_lang="option.promote.ergebnis_lang",
        grundwert="option.promote.grundwert",
        herkunft="option.promote.herkunft"),
    Opt("--kv-init", "kontext", "option.kv_init.text",
        "int", "engine", min=0, antwort="neutral", familien=NEMO,
        ergebnis="option.kv_init.ergebnis",
        ergebnis_lang="option.kv_init.ergebnis_lang",
        grundwert="option.kv_init.grundwert",
        herkunft="option.kv_init.herkunft"),
    Opt("--lookup", "entwurf", "option.lookup.text",
        "int", "engine", min=0, antwort="exact", familien=NEMO,
        ergebnis="option.lookup.ergebnis",
        ergebnis_lang="option.lookup.ergebnis_lang",
        grundwert="option.lookup.grundwert",
        herkunft="option.lookup.herkunft"),
    Opt("--overlap", "cpu", "option.overlap.text",
        "bool", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.overlap.ergebnis",
        ergebnis_lang="option.overlap.ergebnis_lang",
        herkunft="option.overlap.herkunft"),
    Opt("--cuda-graph", "entwurf", "option.cuda_graph.text",
        "bool", "engine", antwort="exact", familien=NEMO,
        ergebnis="option.cuda_graph.ergebnis",
        ergebnis_lang="option.cuda_graph.ergebnis_lang",
        herkunft="option.cuda_graph.herkunft"),
    Opt("--vram-experts-gb", "vram", "option.vram_experts_gb.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.vram_experts_gb.ergebnis",
        ergebnis_lang="option.vram_experts_gb.ergebnis_lang",
        herkunft="option.vram_experts_gb.herkunft"),
    Opt("--vram-reserve-gb", "vram", "option.vram_reserve_gb.text",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="option.vram_reserve_gb.ergebnis",
        ergebnis_lang="option.vram_reserve_gb.ergebnis_lang",
        herkunft="option.vram_reserve_gb.herkunft"),
    Opt("--mtp-gguf", "entwurf", "option.mtp_gguf.text",
        "pfad", "engine", antwort="neutral", familien=NEMO,
        ergebnis="option.mtp_gguf.ergebnis",
        ergebnis_lang="option.mtp_gguf.ergebnis_lang",
        herkunft="option.mtp_gguf.herkunft"),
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
    Opt("--max-context", "kontext", "option.max_context.text", "int", "engine",
        min=1024, max=1048576, familien=("dsv41",), antwort="placement",
        ergebnis="option.max_context.ergebnis"),
    Opt("--dspark", "entwurf", "option.dspark.text",
        "enum", "engine", werte=("auto", "on", "off", "none"), standard="auto", familien=("dsv41",), antwort="placement",
        ergebnis="option.dspark.ergebnis"),
    Opt("--dspark-conf", "entwurf", "option.dspark_conf.text",
        "zahl", "engine", min=0.0, max=1.0, familien=("dsv41",), antwort="placement", braucht=("dspark_an",),
        ergebnis="option.dspark_conf.ergebnis"),
    Opt("--dspark-block", "entwurf", "option.dspark_block.text",
        "int", "engine", min=1, max=16, familien=("dsv41",), antwort="placement", braucht=("dspark_an",),
        ergebnis="option.dspark_block.ergebnis"),
    Opt("--ssd-cache", "dateien", "option.ssd_cache.text",
        "zahl", "engine", min=0, standard="option.ssd_cache.standard", familien=("dsv41",), antwort="placement",
        ergebnis="option.ssd_cache.ergebnis"),
    Opt("--ssd-policy", "dateien", "option.ssd_policy.text",
        "enum", "engine", werte=("lru", "lfu", "lfulru"), familien=("dsv41",), antwort="placement", braucht=("ssd_cache",),
        ergebnis="option.ssd_policy.ergebnis"),
    Opt("--prefill-chunk", "prompt", "option.prefill_chunk.text",
        "int", "engine", min=256, max=262144, familien=("dsv41",), antwort="placement",
        standard="option.prefill_chunk.standard",
        herkunft="option.prefill_chunk.herkunft",
        ergebnis="option.prefill_chunk.ergebnis"),
    Opt("--threads", "cpu", "option.threads.text",
        "enum", "engine", werte=("on", "off"), familien=("dsv41",), antwort="placement",
        ergebnis="option.threads.ergebnis"),
    Opt("--cpu-threads", "cpu", "option.cpu_threads.engine.dsv41.text",
        "int", "engine", min=0, max=256, familien=("dsv41",), antwort="exact",
        ergebnis="option.cpu_threads.engine.dsv41.ergebnis"),
    Opt("--tp", "karten", "option.tp.text",
        "int", "engine", min=1, max=8, familien=("dsv41",), antwort="placement", braucht=("zwei_karten",),
        ergebnis="option.tp.ergebnis"),
    Opt("--reserve-mib", "vram", "option.reserve_mib.text",
        "int", "engine", min=0, familien=("dsv41",), antwort="placement",
        ergebnis="option.reserve_mib.ergebnis"),
    Opt("--vram-experts", "vram", "option.vram_experts.text",
        "zahl", "engine", min=0.0, max=1.0, familien=("dsv41",), antwort="placement",
        ergebnis="option.vram_experts.ergebnis"),
    Opt("--mmap-experts", "dateien", "option.mmap_experts.engine.dsv41.text",
        "enum", "engine", werte=("auto", "on", "off"), standard="auto", familien=("dsv41",), antwort="placement",
        ergebnis="option.mmap_experts.engine.dsv41.ergebnis"),
    Opt("--no-expert-cache", "vram", "option.no_expert_cache.text",
        "bool", "engine", familien=("dsv41",), antwort="placement",
        ergebnis="option.no_expert_cache.ergebnis"),
    Opt("--expert-profile", "vram", "option.expert_profile.engine.dsv41.text",
        "pfad", "engine", familien=("dsv41",), antwort="neutral",
        ergebnis="option.expert_profile.ergebnis"),
    Opt("--vision", "modell", "option.vision.engine.qwen_dsv41.text", "bool", "engine", familien=ALLE, antwort="neutral",
        standard="option.vision.standard", herkunft="option.vision.engine.qwen_dsv41.herkunft",
        braucht=("vision_programm",),
        ergebnis="option.vision.engine.qwen_dsv41.ergebnis"),
    Opt("--verbose", "entwickler", "option.verbose.text", "bool", "engine", familien=ALLE, antwort="neutral",
        ergebnis="option.verbose.ergebnis"),
    Opt("--eos", "entwickler", "option.eos.text", "int", "engine", familien=("dsv41",), antwort="neutral",
        ergebnis="option.eos.ergebnis"),
)

# --------------------------------------------------------------------------- Laufzeit-Konfiguration (Keys)

CONFIG_OPTS: tuple[Opt, ...] = (
    # Die Regeln und Vorgaben dieser Gruppe stammen aus serve/runconfig.py (EDITABLE, Zeile 21 bis 43)
    # und serve/server.py. `regel` ist wörtlich übernommen, `vorschlag` ist der Messbereich des Tuners.
    Opt("sampling.temperature", "sampling", "option.sampling_temperature.text",
        "zahl", "live", min=0.0, max=2.0, regel="num>=0", vorschlag=(0.0, 1.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.sampling_temperature.standard",
        grundwert="option.sampling_temperature.grundwert",
        ergebnis="option.sampling_temperature.ergebnis",
        ergebnis_lang="option.sampling_temperature.ergebnis_lang",
        herkunft="option.sampling_temperature.herkunft"),
    Opt("sampling.top_p", "sampling", "option.sampling_top_p.text",
        "zahl", "live", max=1.0, regel="0<x<=1", vorschlag=(0.5, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.sampling_top_p.standard",
        grundwert="option.sampling_top_p.grundwert",
        ergebnis="option.sampling_top_p.ergebnis",
        ergebnis_lang="option.sampling_top_p.ergebnis_lang",
        herkunft="option.sampling_top_p.herkunft"),
    Opt("sampling.top_k", "sampling", "option.sampling_top_k.text",
        "int", "live", min=1, max=64, regel="1..64", vorschlag=(5, 40), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.sampling_top_k.standard",
        grundwert="option.sampling_top_k.grundwert",
        ergebnis="option.sampling_top_k.ergebnis",
        ergebnis_lang="option.sampling_top_k.ergebnis_lang",
        herkunft="option.sampling_top_k.herkunft"),
    Opt("sampling.min_p", "sampling", "option.sampling_min_p.text",
        "zahl", "live", min=0.0, max=1.0, regel="0<=x<=1", vorschlag=(0.0, 0.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.sampling_min_p.standard",
        grundwert="option.sampling_min_p.grundwert",
        ergebnis="option.sampling_min_p.ergebnis",
        herkunft="option.sampling_min_p.herkunft"),
    Opt("reasoning_budget_tokens", "sampling", "option.reasoning_budget_tokens.text",
        "int", "live", min=0, regel="int>=0", vorschlag=(0, 8192), antwort="laenger", familien=ALLE,
        standard="option.reasoning_budget_tokens.standard",
        ergebnis="option.reasoning_budget_tokens.ergebnis",
        ergebnis_lang="option.reasoning_budget_tokens.ergebnis_lang",
        herkunft="option.reasoning_budget_tokens.herkunft"),
    Opt("reasoning_effort", "sampling", "option.reasoning_effort.live.text",
        "enum", "live", werte=("none", "low", "medium", "high", "xhigh"), antwort="laenger", familien=ALLE,
        legacy=True,
        standard="option.reasoning_effort.live.standard",
        ergebnis="option.reasoning_effort.live.ergebnis",
        ergebnis_lang="option.reasoning_effort.live.ergebnis_lang",
        herkunft="option.reasoning_effort.live.herkunft"),
    Opt("effort_position", "sampling", "option.effort_position.text",
        "enum", "server", werte=("start", "end"), standard="start", antwort="laenger", familien=ALLE,
        ergebnis="option.effort_position.ergebnis",
        ergebnis_lang="option.effort_position.ergebnis_lang",
        herkunft="option.effort_position.herkunft"),
    Opt("anthropic_thinking", "sampling", "option.anthropic_thinking.text",
        "enum", "server", werte=("model", "on_request"), standard="model", antwort="laenger", familien=ALLE,
        ergebnis="option.anthropic_thinking.ergebnis",
        ergebnis_lang="option.anthropic_thinking.ergebnis_lang",
        herkunft="option.anthropic_thinking.herkunft"),
    Opt("fit_max_tokens", "server", "option.fit_max_tokens.text",
        "bool", "server", standard="option.fit_max_tokens.standard", antwort="neutral", familien=ALLE,
        ergebnis="option.fit_max_tokens.ergebnis",
        herkunft="option.fit_max_tokens.herkunft"),
    Opt("idle_unload_s", "server", "option.idle_unload_s.text",
        "zahl", "server", min=0, regel="num>=0", vorschlag=(0, 600), antwort="neutral", familien=ALLE,
        standard="option.idle_unload_s.standard",
        ergebnis="option.idle_unload_s.ergebnis",
        herkunft="option.idle_unload_s.herkunft"),
    Opt("min_free_vram_mib", "server", "option.min_free_vram_mib.text",
        "int", "server", min=0, vorschlag=(0, 8192), antwort="neutral", familien=ALLE,
        standard="option.min_free_vram_mib.standard",
        ergebnis="option.min_free_vram_mib.ergebnis",
        herkunft="option.min_free_vram_mib.herkunft"),
    Opt("mtp", "entwurf", "option.mtp.server.text",
        "bool", "server", standard="option.mtp.standard", antwort="placement", familien=QWEN,
        ergebnis="option.mtp.server.ergebnis",
        ergebnis_lang="option.mtp.ergebnis_lang",
        herkunft="option.mtp.server.herkunft"),
    Opt("drafting", "entwurf", "option.drafting.server.text",
        "enum", "server", werte=("auto", "mtp", "dflash2", "off"), standard="auto", antwort="placement",
        familien=QWEN,
        ergebnis="option.drafting.server.ergebnis",
        ergebnis_lang="option.drafting.server.ergebnis_lang",
        herkunft="option.drafting.server.herkunft"),
    Opt("lazy_load", "server", "option.lazy_load.text",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="option.lazy_load.standard",
        ergebnis="option.lazy_load.ergebnis",
        herkunft="option.lazy_load.herkunft"),
    Opt("engine_silence_s", "server", "option.engine_silence_s.text",
        "zahl", "server", min=0, regel="num>=0", vorschlag=(60, 600), standard="300", antwort="neutral", familien=ALLE,
        ergebnis="option.engine_silence_s.ergebnis",
        herkunft="option.engine_silence_s.herkunft"),
    Opt("api_monitor", "server", "option.api_monitor.text",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="option.api_monitor.standard",
        ergebnis="option.api_monitor.ergebnis",
        herkunft="option.api_monitor.herkunft"),
    Opt("open_browser", "server", "option.open_browser.text",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="option.open_browser.standard",
        ergebnis="option.open_browser.ergebnis",
        herkunft="option.open_browser.herkunft"),
    Opt("aliases", "server", "option.aliases.text",
        "text", "server", antwort="neutral", familien=ALLE,
        standard="option.aliases.standard",
        ergebnis="option.aliases.ergebnis",
        herkunft="option.aliases.herkunft"),
    Opt("vram_reserve_mib", "vram", "option.vram_reserve_mib.server.text",
        "int", "server", min=0, standard="700", antwort="placement", familien=ALLE,
        ergebnis="option.vram_reserve_mib.ergebnis",
        herkunft="option.vram_reserve_mib.server.herkunft"),
)

# --------------------------------------------------------------------------- pro Anfrage

REQUEST_OPTS: tuple[Opt, ...] = (
    Opt("temperature", "sampling", "option.temperature.text",
        "zahl", "anfrage", min=0.0, max=2.0, vorschlag=(0.0, 1.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.temperature.standard",
        grundwert="option.temperature.grundwert",
        ergebnis="option.temperature.ergebnis",
        ergebnis_lang="option.temperature.ergebnis_lang",
        herkunft="option.temperature.herkunft"),
    Opt("top_p", "sampling", "option.top_p.text",
        "zahl", "anfrage", max=1.0, vorschlag=(0.5, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.top_p.standard",
        grundwert="option.top_p.grundwert",
        ergebnis="option.top_p.ergebnis",
        herkunft="option.top_p.herkunft"),
    Opt("top_k", "sampling", "option.top_k.text",
        "int", "anfrage", min=1, max=64, vorschlag=(5, 40), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.top_k.standard",
        grundwert="option.top_k.grundwert",
        ergebnis="option.top_k.ergebnis",
        herkunft="option.top_k.herkunft"),
    Opt("min_p", "sampling", "option.min_p.text",
        "zahl", "anfrage", min=0.0, max=1.0, vorschlag=(0.0, 0.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.min_p.standard",
        grundwert="option.min_p.grundwert",
        ergebnis="option.min_p.ergebnis",
        herkunft="option.min_p.herkunft"),
    Opt("seed", "sampling", "option.seed.anfrage.text",
        "int", "anfrage", min=1, vorschlag=(1, 8), antwort="nonrepeatable", familien=ALLE_FAMILIEN,
        standard="option.seed.anfrage.standard",
        grundwert="option.seed.anfrage.grundwert",
        ergebnis="option.seed.anfrage.ergebnis",
        ergebnis_lang="option.seed.anfrage.ergebnis_lang",
        herkunft="option.seed.anfrage.herkunft"),
    Opt("max_tokens", "server", "option.max_tokens.text",
        "int", "anfrage", min=1, vorschlag=(64, 2048), antwort="laenger", familien=ALLE_FAMILIEN,
        standard="option.max_tokens.standard",
        ergebnis="option.max_tokens.ergebnis",
        ergebnis_lang="option.max_tokens.ergebnis_lang"),
    Opt("repetition_penalty", "sampling", "option.repetition_penalty.text",
        "zahl", "anfrage", min=0.0, max=3.0, vorschlag=(1.0, 1.3), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.repetition_penalty.standard",
        ergebnis="option.repetition_penalty.ergebnis"),
    Opt("presence_penalty", "sampling", "option.presence_penalty.text",
        "zahl", "anfrage", min=-2.0, max=2.0, vorschlag=(0.0, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.presence_penalty.standard",
        ergebnis="option.presence_penalty.ergebnis"),
    Opt("frequency_penalty", "sampling", "option.frequency_penalty.text",
        "zahl", "anfrage", min=-2.0, max=2.0, vorschlag=(0.0, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="option.frequency_penalty.standard",
        ergebnis="option.frequency_penalty.ergebnis"),
    Opt("reasoning_effort", "sampling", "option.reasoning_effort.anfrage.text",
        "enum", "anfrage", werte=("none", "low", "medium", "high"), antwort="laenger", familien=ALLE,
        legacy=True,
        standard="option.reasoning_effort.anfrage.standard",
        ergebnis="option.reasoning_effort.anfrage.ergebnis",
        ergebnis_lang="option.reasoning_effort.anfrage.ergebnis_lang"),
    Opt("draft", "entwurf", "option.draft.anfrage.text",
        "enum", "anfrage", werte=("mtp", "dflash2"), familien=QWEN, antwort="placement", braucht=("draft_auto",),
        ergebnis="option.draft.ergebnis"),
    Opt("cvec", "modell", "option.cvec.text",
        "enum", "anfrage", werte=("0", "1"), familien=QWEN, antwort="anders", braucht=("control_vector",),
        ergebnis="option.cvec.ergebnis",
        ergebnis_lang="option.cvec.ergebnis_lang"),
)

# --------------------------------------------------------------------------- Umgebungsvariablen

ENV_OPTS: tuple[Opt, ...] = (
    Opt("STRATA_KVA", "umgebung", "option.strata_kva.text",
        "enum", "engine", werte=("1", "off"), standard="option.strata_kva.standard", antwort="quality", familien=QWEN,
        ergebnis="option.strata_kva.ergebnis",
        ergebnis_lang="option.strata_kva.ergebnis_lang",
        schalter="Faster long prompts"),
    Opt("STRATA_ROUTE_PRIOR", "umgebung", "option.strata_route_prior.text",
        "enum", "engine", werte=("1", "0"), standard="option.strata_route_prior.standard", antwort="placement", familien=QWEN, backends=("cuda",),
        ergebnis="option.strata_route_prior.ergebnis",
        schalter="Faster answers on 12 GB NVIDIA cards"),
    Opt("STRATA_PCIE_FRAC_DEFAULT", "umgebung", "option.strata_pcie_frac_default.text",
        "enum", "engine", werte=("new", "old"), standard="new", antwort="placement", familien=QWEN, backends=("hip",),
        ergebnis="option.strata_pcie_frac_default.ergebnis",
        schalter="Faster answers on Radeon RX 9000"),
    Opt("STRATA_DEFAULTS", "umgebung", "option.strata_defaults.text",
        "enum", "engine", werte=("026", "off"), standard="option.strata_defaults.standard", antwort="placement", familien=QWEN,
        ergebnis="option.strata_defaults.ergebnis"),
    Opt("STRATA_KV_GROW", "umgebung", "option.strata_kv_grow.text",
        "enum", "engine", werte=("1", "0"), antwort="exact", familien=QWEN,
        standard="option.strata_kv_grow.standard",
        ergebnis="option.strata_kv_grow.ergebnis"),
    Opt("STRATA_MEMORY_LIMIT_MIB", "cache", "option.strata_memory_limit_mib.text",
        "int", "engine", min=0, familien=QWEN, antwort="neutral",
        standard="option.strata_memory_limit_mib.standard",
        ergebnis="option.strata_memory_limit_mib.ergebnis"),
    Opt("STRATA_PIPELINE_AUTO", "karten", "option.strata_pipeline_auto.text",
        "int", "engine", min=0, max=2, familien=QWEN, braucht=("zwei_karten",), antwort="placement",
        standard="option.strata_pipeline_auto.standard",
        ergebnis="option.strata_pipeline_auto.ergebnis"),
    Opt("STRATA_COLD_OVERLAP", "dateien", "option.strata_cold_overlap.text",
        "int", "engine", min=0, max=8, familien=QWEN, antwort="placement",
        standard="option.strata_cold_overlap.standard",
        ergebnis="option.strata_cold_overlap.ergebnis",
        herkunft="option.strata_cold_overlap.herkunft"),
    Opt("STRATA_IO_PREFETCH", "dateien", "option.strata_io_prefetch.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="placement",
        standard="option.strata_io_prefetch.standard",
        ergebnis="option.strata_io_prefetch.ergebnis",
        herkunft="option.strata_io_prefetch.herkunft"),
    Opt("STRATA_IO_PREFETCH_DEPTH", "dateien", "option.strata_io_prefetch_depth.text",
        "int", "engine", min=0, max=16, standard="2", familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        ergebnis="option.strata_io_prefetch_depth.ergebnis",
        herkunft="option.strata_io_prefetch_depth.herkunft"),
    Opt("STRATA_IO_PF_THREADS", "dateien", "option.strata_io_pf_threads.text",
        "int", "engine", min=1, max=32, standard="8", familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        ergebnis="option.strata_io_pf_threads.ergebnis",
        herkunft="option.strata_io_pf_threads.herkunft"),
    Opt("STRATA_IO_PF_GATE", "dateien", "option.strata_io_pf_gate.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        standard="option.strata_io_pf_gate.standard",
        ergebnis="option.strata_io_pf_gate.ergebnis"),
    Opt("STRATA_DETERMINISTIC", "entwickler", "option.strata_deterministic.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="exact",
        standard="option.strata_deterministic.standard",
        ergebnis="option.strata_deterministic.ergebnis"),
    Opt("STRATA_SH_STREAM", "entwickler", "option.strata_sh_stream.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, backends=("hip",), antwort="placement",
        standard="option.strata_sh_stream.standard",
        ergebnis="option.strata_sh_stream.ergebnis",
        ausserhalb="option.strata_sh_stream.ausserhalb"),
    Opt("STRATA_RDNA2_SGEMM", "entwickler", "option.strata_rdna2_sgemm.text",
        "enum", "engine", werte=("all", "off"), familien=QWEN, backends=("hip",), antwort="placement",
        standard="option.strata_rdna2_sgemm.standard",
        ergebnis="option.strata_rdna2_sgemm.ergebnis",
        ausserhalb="option.strata_rdna2_sgemm.ausserhalb"),
    Opt("STRATA_HIP_WMMA", "entwickler", "option.strata_hip_wmma.text",
        "enum", "engine", werte=("1", "0"), familien=QWEN, backends=("hip",), antwort="quality",
        standard="option.strata_hip_wmma.standard",
        ergebnis="option.strata_hip_wmma.ergebnis",
        ergebnis_lang="option.strata_hip_wmma.ergebnis_lang",
        ausserhalb="option.strata_hip_wmma.ausserhalb"),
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
        "option.reasoning_effort.allgemein.text",
        typ, klasse, werte=werte,
        min=0.0 if typ == "reasoning" else None,
        max=0.99 if typ == "reasoning" else None,
        schritt="0.1" if typ == "reasoning" else "",
        standard="option.reasoning_effort.allgemein.standard", antwort="laenger", familien=familien,
        ergebnis="option.reasoning_effort.allgemein.ergebnis",
        herkunft="option.reasoning_effort.allgemein.herkunft",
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
