"""Das automatische Tunen: die gemessenen Tempo-Optionen einer nach der anderen durchmessen.

Der Nutzer kreuzt Optionen an (Karte „Automatisches Tunen“ in der Oberfläche). Dieses Modul entscheidet,
welche Optionen für dieses Modell und diese Graphikkarte überhaupt in Frage kommen, übersetzt jede Option
in die Änderungen, die er setzen soll, und misst sie mit dem vorhandenen Messlauf (`sweep.Lauf`) einzeln.

Grundlage der Optionen ist die Tabelle `ARMS` des mitgelieferten Tuners in
`strata_control/tune_knobs.py` der installierten Fassung; `options_extract.py` legt sie nach
`data/optionen-<Fassung>.json`. Stand dieser Annahmen: 20.12.2026, Fassung 0.1.85. Für DeepSeek
V4.1-Flash enthält jene Tabelle keine einzige Option — was hier für diese Familie angeboten wird,
steht ausdrücklich mit dem Vermerk „nicht gemessen“ da.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

import options_extract
import catalog
import strata_io
import sweep
import usage
import language

#: Die Antwortklassen der Optionstabelle in kurzen Worten.
ANSWER_TXT = {
    "exact": language.t("ui.answer.exact"),
    "placement": language.t("ui.answer.placement"),
    "nonrepeatable": language.t("ui.answer.nonrepeatable"),
    "quality": language.t("ui.answer.quality"),
}

#: Bedingungen, die der Tuner aus der Config selbst liest; der Rest heißt „nicht geprüft“.
CHECKABLE_CONDITIONS = ("ctx_ge_128k", "one_gpu", "hybrid_experts", "hybrid_cpu", "resident_ram")

#: Options aus der Strata-Tabelle, die wir hier bewusst nicht anbieten.
AUTO_SKIP = {
    "kv_resident_64k",   # braucht einen großen KV-Cache-Aufbau; im Tuner nicht sinnvoll messbar
}


@dataclass
class Optionsvorschlag:
    """Eine Option aus der Meßtabelle, übersetzt in das, was der Messlauf braucht."""
    options_id: str
    etikett: str
    answer: str
    changes: list[sweep.Change]
    mehrere: list[list[sweep.Change]] = field(default_factory=list)
    family: str = ""
    backends: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    unchecked: tuple[str, ...] = ()
    origin: str = language.t("auto.answer.measured")

    def candidates(self) -> list[list[sweep.Change]]:
        """Die Messungen, die diese Option erzeugt: normalerweise eine, bei einem Wertebereich pro
        Wert eine (zum Beispiel die Kontextgröße)."""
        return self.mehrere or [list(self.changes)]

    def description(self) -> str:
        texte = ", ".join(f"{a.name} = {a.value}" for a in self.changes)
        return f"{self.options_id}: {self.etikett} ({texte})"


def family_of_config(data: dict[str, Any]) -> str:
    """Die Modellfamilie dieser Config für die automatische Optionsauswahl.

    Die Formen-Engine entscheidet: eine Glimmer-Config darf nie die Flash-Next-Reihen der
    Strata-Tabelle bekommen (28.12.2026: ohne diesen Zweig fiel sie auf „flash-next“ zurück und
    die Optionsseite zeigte `--prefill` und `--adapt-async`, die strata-glimmer nicht annimmt).
    Stratas Tabelle kennt die Formen nicht: für sie springt auto_tune.extra_option ein.
    """
    fine = strata_io.model_family(data)
    if fine in ("qwen4", "inkling2", "nemochonk", "dsv41", "glimmer", "ling32", "hy4", "qwen36"):
        return fine
    texte = " ".join(str(data.get(field) or "") for field in
                     ("model_name", "model", "exe", "pack", "profil", "arch")).lower()
    if "nemochonk" in texte or "mistral 5 nano" in texte:
        return "nemochonk"
    if "deepseek" in texte or "dsv" in texte or "ds4" in texte:
        return "dsv41"
    if re.search(r"3[._-]?6|35b|a3b", texte):
        return "qwen36"
    return "flash-next"


def backend_of_config(data: dict[str, Any]) -> str:
    """Das Backend, auf dem die Engine läuft — so, wie der Tuner es aus der Config abliest."""
    info = strata_io.engine_info(data) if data else {}
    # Das Backend steht in dieser Config nicht als Wort da; es steckt im Pfad der Engine-Datei
    # (components/engine/0.1.84-linux-x86_64-cuda-cuda13/strata) — gemessen am 20.12.2026.
    text = " ".join(str(info.get(keys) or "") for keys in
                    ("backend", "exe", "engine")).lower()
    text += " " + " ".join(str(data.get(keys) or "") for keys in
                           ("backend", "exe", "engine", "args")).lower()
    for known_names in ("cuda", "hip", "sycl", "metal"):
        if known_names in text:
            return known_names
    return ""


def _value(args: dict[str, str], flag: str) -> str | None:
    value = args.get(flag)
    return str(value) if value not in (None, "") else None


def unsupported_pack_changes(data: dict[str, Any], changes: list[sweep.Change]) -> list[str]:
    """Flags, die ncx für ein .strata-Pack stillschweigend ignorieren würde."""
    if not strata_io.is_nemochonk_pack(data):
        return []
    allowed = strata_io.pack_engine_flags(data, backend_of_config(data))
    return [change.name for change in changes
            if change.class_name == "engine" and change.action != "environment"
            and change.name.startswith("--") and change.name not in allowed]


def conditions_check(conditions: tuple[str, ...], args: dict[str, str]
                        ) -> tuple[list[str], list[str]]:
    """(erfuelt, ungeprueft oder unverletzt) fuer die Bedingungen einer Option, aus der Config gelesen.

    Nichts hier ist gemessen; es ist der Versuch, einer Config anzusehen, was sie an Karten und
    Speicher mitbringt. Was nicht abzulesen ist, bleibt ungeprueft und wird in der Oberfleche genannt."""
    erfuelt, unchecked, intact = [], [], []
    for condition in conditions:
        if condition == "ctx_ge_128k":
            context = _value(args, "--max-context") or _value(args, "--ctx")
            try:
                number = int(float(str(context).split()[0])) if context else 0
            except (ValueError, IndexError):
                number = 0
            (erfuelt if number >= 131072 else intact).append(condition)
        elif condition == "one_gpu":
            devices = (_value(args, "--split-device") or _value(args, "--gpu") or "").split()
            if devices:
                (erfuelt if len(devices) == 1 else intact).append(condition)
            else:
                unchecked.append(condition)
        elif condition in CHECKABLE_CONDITIONS:
            knows = {"hybrid_experts": ("--expert-cache", "--expert-profile"),
                     "hybrid_cpu": ("--cpu-threads", "--pool-workers"),
                     "resident_ram": ("--resident-budget-gib", "--resident-experts")}[condition]
            if any(flag in args for flag in knows):
                erfuelt.append(condition)
            else:
                unchecked.append(condition)
        else:
            unchecked.append(condition)
    return erfuelt, unchecked + intact


def changes_off(entry: dict[str, Any], args: dict[str, str]) -> tuple[list[sweep.Change], str]:
    """Die Änderungen, die eine Option setzt; ein Grund sagt, warum er nicht zu setzen ist."""
    changes: list[sweep.Change] = []
    for flag, value in (entry.get("flags") or {}).items():
        changes.append(sweep.Change(name=flag, class_name="engine", value=value, action=""))
    for name, value in options_extract.umgebungswerte(entry).items():
        changes.append(sweep.Change(name=name, class_name="engine",
                                            value=value, action="environment"))

    for flag, calculation in (entry.get("dynamic") or {}).items():
        source = _value(args, flag)
        if source is None:
            for hilfs in ("--threads", "--cpu-threads"):
                if _value(args, hilfs) is not None:
                    source = _value(args, hilfs)
                    break
        if source is None:
            return [], language.t("helper.count_unreadable",
                                  values={"rechnung": calculation, "flag": flag})
        try:
            number = int(float(str(source).split()[0]))
        except (ValueError, IndexError):
            return [], language.t("helper.value_no_number", values={"flag": flag, "quelle": repr(source)})
        if str(calculation).endswith("-1"):
            number -= 1
        changes.append(sweep.Change(name=flag, class_name="engine", value=number, action=""))
    return changes, ""


def _catalog_label(opt: catalog.Opt) -> str:
    """Der angezeigte Name einer Katalogoption — ohne rohen Sprachschlüssel."""
    text = language.t(opt.deutsch) if opt.deutsch else opt.name
    return f"{text} ({opt.name})"


def tips(config: dict[str, Any], *, allowed_placement: bool = True,
                allowed_not_repeatable: bool = True,
                extras: list[Optionsvorschlag] | None = None
                ) -> tuple[list[Optionsvorschlag], list[tuple[str, str]]]:
    """Welche Optionen für diese Config in Frage kommen, und welche nicht — mit Grund.

    `zusaetze` sind von Hand vorgegebene Optionen (zum Beispiel die Kontextgröße), die in der
    Optionstabelle fehlen; sie tragen den ausdrücklichen Vermerk „nicht gemessen“."""
    data = options_extract.load()
    family = family_of_config(config)
    backend = backend_of_config(config)
    args = strata_io.arguments(config)

    chosen: list[Optionsvorschlag] = []
    left_out: list[tuple[str, str]] = []
    for entry in data.get("optionen") or []:
        identifier = str(entry.get("id") or entry.get("options_id") or "")
        if identifier in AUTO_SKIP:
            left_out.append((identifier, language.t("auto.exception.kv_cache_too_small")))
            continue
        if family not in tuple(entry.get("familien") or ()):
            continue
        if backend and backend not in tuple(entry.get("backends") or ()):
            left_out.append((identifier, language.t("helper.backend_setting", values={"backend": backend})))
            continue
        answer = str(entry.get("antwort") or "")
        if answer == "quality":
            left_out.append((identifier, language.t("auto.exception.quality")))
            continue
        if answer == "placement" and not allowed_placement:
            left_out.append((identifier, language.t("auto.exception.placement")))
            continue
        if answer == "nonrepeatable" and not allowed_not_repeatable:
            left_out.append((identifier, language.t("auto.exception.nonrepeatable")))
            continue
        changes, reason = changes_off(entry, args)
        if not changes:
            left_out.append((identifier, reason or language.t("helper.option_without_change")))
            continue
        unsupported = unsupported_pack_changes(config, changes)
        if unsupported:
            left_out.append((identifier, language.t("apply.pack_flag_unsupported",
                                                    values={"flag": ", ".join(unsupported)})))
            continue
        _, unchecked = conditions_check(tuple(entry.get("bedingungen") or ()), args)
        chosen.append(Optionsvorschlag(
            options_id=identifier,
            etikett=language.t(str(entry.get("etikett") or entry.get("label") or identifier)),
            answer=answer, changes=changes, family=family,
            backends=tuple(entry.get("backends") or ()),
            conditions=tuple(entry.get("bedingungen") or ()), unchecked=tuple(unchecked)))

    for extra in (extras or []):              # von Hand vorgegeben: keine Umrechnung, keine Übersetzung
        chosen.append(extra)
    return chosen, left_out


#: Wie das Schalterwort der Kontextgröße bei dieser Engine heißt. NemoChonk und Ling 3.2 sagen
#: `--ctx`, Hy4-Flash und Muse-Glimmer `--max-context` (serve/hy4_kind.py:105, serve/muse_kind.py);
#: die Namen stehen wörtlich in der Inventur dieser Familien.
CONTEXT_FLAG = {"nemochonk": "--ctx", "ling32": "--ctx",
                # strata-glimmer 0.1.94 auf diesem Rechner: `[--capacity|--ctx N]` in der Aufrufzeile
                "glimmer": "--ctx"}


def context_flag(familie: str) -> str:
    """Das Kontext-Schalterwort dieser Engine-Familie — mit `--max-context` als häufigstem Fall."""
    return CONTEXT_FLAG.get(familie, "--max-context")


def context_option(data: dict[str, Any]) -> Optionsvorschlag | None:
    """Die Kontextgröße als ankreuzbare Option — ausdrücklich ohne eigene Messung.

    Die Optionstabelle des mitgelieferten Tuners kennt für die Kontextgröße keinen Eintrag: sie ist
    keine Tempo-Option, sondern Speicher und Inhalt. Größer heißt mehr Speicher und mehr Nachladen,
    kleiner heißt weniger. NemoChonk und Ling 3.2 heißen das Flag --ctx, die anderen Familien
    --max-context (context_flag). Die Option wird mit dem Vermerk „nicht gemessen“ angeboten und
    misst mehrere Größen durch."""
    args = strata_io.arguments(data)
    flag = context_flag(family_of_config(data))
    current_value = args.get(flag) or (data.get("ctx") if flag == "--ctx" else None)
    try:
        number = int(float(str(current_value).split()[0]))
    except (ValueError, IndexError, AttributeError):
        return None
    info = strata_io.engine_info(data or {})
    # Die Grenzen holt die Familie, nicht die erste Katalogzeile dieses Namens: q36 hat eine eigene
    # Kontextzeile (256 bis 262144 Zellen), die allgemeine Qwen-Zeile wäre daran vorbei.
    opt = (catalog.option_for(flag, "engine", info["familie"], info.get("modellfamilie", ""))
           or next((o for o in catalog.ALL_ITEMS_OPTS if o.name == flag), None))
    below = int(opt.min) if opt and opt.min else 1024
    oben = int(opt.max) if opt and opt.max else 1048576
    values: list[int] = []
    # Das trainierte Fenster des Modells ist ein eigener Messwert, wenn die Datei es hergibt:
    # 0.1.71, Benutzer mit Ornith — die Config lief mit 40960 und bot nie das Fenster an, das die
    # GGUF-Datei nennt (qwen35moe.context_length = 262144). Der Start-Check sagt dazu, was der
    # Kontext an Grafikspeicher holt; das q36-Fenster ist damit nach oben offen, nicht geraten.
    gelernt = [number]
    if strata_io.q36_pfad(data):
        maß = strata_io.q36_kontext_speicher(data) or {}
        if maß.get("trainiert"):
            gelernt.append(int(maß["trainiert"]))
    for v in (32768, number // 2, number * 2, *gelernt):
        v = int(max(below, min(oben, round(v / 1024) * 1024)))
        if v not in values:
            values.append(v)
    changes = [sweep.Change(name=flag, class_name="engine", value=number, action="")]
    mehrere = [[sweep.Change(name=flag, class_name="engine", value=v, action="")]
               for v in values]
    return Optionsvorschlag(options_id="kontext_groesse",
                          etikett=language.t("auto.option.context.label"),
                          answer="exact", changes=changes, mehrere=mehrere,
                          family=family_of_config(data), backends=(),
                          origin=language.t("auto.option.context.origin"))


def spekulation_option(data: dict[str, Any]) -> Optionsvorschlag:
    """Die Entwurfs-Ebene als ankreuzbare Option: aus, die Modellebene (MTP) und DFlash2.

    Der Schalter ist der Config-Schlüssel „drafting“, nicht das Engine-Flag --draft: Control baut aus
    dem Schlüssel beim Start --draft, --draft-model und --draft-fallback (serve/qwen4_kind.py).
    „aus“ meint nur die Entwurfs-Ebene — das Nachschauen im Text mit --spec bleibt an, wie
    strata_control/drafting.py:15 sagt. Die Zahl des Speichers steht in DRAFTER_MIB ebenda."""
    current = strata_io.nemo_drafting_mode(data) if strata_io.is_nemochonk_pack(data) else data.get("drafting")
    changes = [sweep.Change(name="drafting", class_name="server", value=current, action="")]
    # NemoChonk zieht mit dem Modell-eigenen Vorrat (mtp); einen anderen Entwerfer hat es nicht.
    # Hy4-Flash hat nur den eingebauten DFly2: `off` und `dfly2` (serve/hy4_kind.py::wants_drafter
    # und strata_control/hy4_family.py::DRAFTERS), die Qwen-Worte mtp/dflash2 sind dort das Default.
    familie = family_of_config(data)
    if familie == "nemochonk":
        words = ("off", "mtp")
    elif familie == "hy4":
        words = ("off", "dfly2")
    else:
        words = ("off", "mtp", "dflash2")
    if strata_io.is_nemochonk_pack(data) and not strata_io.nemo_dmtp5_path(data):
        words = ("off",)                 # ohne Shard kann mtp nicht tatsächlich gestartet werden
    mehrere = [[sweep.Change(name="drafting", class_name="server", value=w, action="")]
               for w in words]
    return Optionsvorschlag(options_id="spekulation",
                            etikett=language.t("auto.option.speculation.label"),
                            answer="exact", changes=changes, mehrere=mehrere,
                            family=family_of_config(data), backends=(),
                            origin=language.t("auto.option.speculation.origin"))


def catalog_options(data: dict[str, Any]) -> list[Optionsvorschlag]:
    """Die Optionen des eigenen Katalogs, die zu dieser Familie hoeren — fuer Familien, deren
    Tempo-Optionen in Stratas eigener Tabelle gar nicht vorkommen.

    Der Katalog (catalog.py) kennt die Schalter, die jedes Modell hat: Kontext, Ziehung,
    Geschwindigkeitsspeicher, Bildpaket. Zu ihnen liegt keine Tempo-Messung von Strata vor, deshalb
    tragen sie den ausdruecklichen Vermerk. Eine boese Ausnahme: die Familie darf nichts bekommen,
    was ihre Engine nicht annimmt — das prueft der Katalog beim Anlegen der Liste."""
    family = family_of_config(data)
    info = strata_io.engine_info(data)
    args = strata_io.arguments(data)
    environment = usage.Environment(family=info["familie"], model_family=info.get("modellfamilie", ""),
                                    backend=info["backend"], args=args, env=info["env"], konfig=data,
                                    flags_of_engine=strata_io.akzeptierte_flags(data),
                                    umgebung_of_engine=strata_io.akzeptierte_umgebung(data))
    context = context_option(data)
    kontext_flag = context_flag(family)
    tips: list[Optionsvorschlag] = []
    for opt in catalog.ALL_ITEMS_OPTS:
        if opt.class_name == "anfrage" or not opt.can_apply:
            continue
        if context is not None and opt.name == kontext_flag:
            continue                 # context_option liefert dieselbe Messung mit dynamischen Werten
        if not catalog.family_fits(opt.families, info["familie"], info.get("modellfamilie", "")):
            continue
        if not usage.check(opt, environment).applicable:
            continue                 # auch im Automatiklauf keine wirkungslosen Pack-Flags
        if opt.legacy and info.get("modellfamilie") in catalog.DETAIL_FAMILIES:
            continue
        if opt.name == "reasoning_effort":
            passende = catalog.option_for(opt.name, opt.class_name, family=info["familie"],
                                           model_family=info.get("modellfamilie", ""))
            if passende is not opt:
                continue
        if opt.name in ("drafting", "--draft"):       # die Ziehung nennt zusatz_option selbst
            continue
        values = list(opt.values) or (["on", "off"] if opt.typ == "bool" else [])
        # Ein einzelner aktueller Wert ist keine Messung: ohne feste Werte würde der Kandidat
        # die Startzeile oder Messanfrage unverändert lassen.
        if not values:
            continue
        current = args.get(opt.name)
        action = "settings" if opt.class_name == "live" else ""
        mehrere = [[sweep.Change(name=opt.name, class_name=opt.class_name, value=w, action=action)]
                   for w in values]
        tips.append(Optionsvorschlag(
            options_id=opt.name.lstrip("-").replace("-", "_"),
            etikett=_catalog_label(opt),
            answer="exact",
            changes=[sweep.Change(name=opt.name, class_name=opt.class_name,
                                         value=current or values[0], action=action)],
            mehrere=mehrere, family=family, backends=opt.backends, conditions=opt.needs,
            origin=language.t("auto.option.catalog.origin")))
    return tips


def extra_option(data: dict[str, Any]) -> list[Optionsvorschlag]:
    """Die Optionen, die Stratas Optionstabelle nicht kennt, die sich aber messen lassen.

    Fuer Familien ohne eigene Eintraege in Stratas Tabelle (NemoChonk) springt der Katalog ein:
    er kennt die Schalter, die jedes Modell hat."""
    extra: list[Optionsvorschlag] = []
    context = context_option(data)
    if context:
        extra.append(context)
    if strata_io.is_nemochonk_pack(data) or "drafting" in data or "mtp" in data:
        # Bei Packs ist drafting die logische UI-Option, auch wenn die Config den alten Schlüssel
        # noch nicht enthält; der Shard-Schlüssel ist die tatsächliche Startquelle.
        extra.append(spekulation_option(data))
    if not auto_table_for(data):
        extra += catalog_options(data)
    return extra


def auto_table_for(data: dict[str, Any]) -> list[dict]:
    """Die Eintraege von Stratas Optionstabelle, die zu dieser Familie hoeren (leere Liste =
    die Tabelle kennt diese Familie nicht)."""
    family = family_of_config(data)
    return [entry for entry in (options_extract.load().get("optionen") or [])
            if family in tuple(entry.get("familien") or ())]


# --------------------------------------------------------------------------- der Automatiklauf

class AutoRun(sweep.Run):
    """Ein Messlauf, der die angekreuzten Optionen einzeln durchmisst und am Ende die Gewinne zusammen."""

    def __init__(self, *, options: list[Optionsvorschlag], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.options = options
        self.candidates_whole = sum(len(v.candidates()) for v in options) + 1
        self.winners: list[sweep.Change] = []
        self.kombination: list[sweep.Change] = []
        self.auto_winners: list[str] = []
        self._current_option: Optionsvorschlag | None = None
        self._group_after_measured = False

    def _own_restart(self) -> bool:
        """Jede Option, die Flags setzt, braucht eine neue Engine: die Basis wird noch gegen das
        laufende Modell gemessen, jeder Kandidat danach bekommt seine eigene."""
        for tip in self.options:
            changed = list(tip.changes) + [a for variant in tip.candidates()
                                                       for a in variant]
            if any(a.class_name in ("engine", "server") for a in changed):
                return True
        return False

    def _candidates(self):
        """Erst jede Option allein, danach die Combination der Kandidaten mit Gewinn."""
        for tip in self.options:
            self._current_option = tip
            for variants in tip.candidates():
                yield list(variants)
        if self.kombination:
            self._group_after_measured = True
            yield list(self.kombination)

    def _candidate_scored(self, variants: list[sweep.Change], verdict: dict) -> None:
        """Nur ein positiver, qualitaetlich unbedenklicher Gewinn kommt in die Combination.

        Es gibt keine Mindestschwelle und kein Rauschen als Sperre. Die manuelle Auswahl
        und die spätere Uebernahme bleiben ausdrueckliche Entscheidungen des Nutzers."""
        if self._group_after_measured or self._current_option is None:
            return
        if not isinstance(verdict, dict) or not verdict.get("nimmt"):
            return
        gain = verdict.get("gewinn")
        if not isinstance(gain, (int, float)) or isinstance(gain, bool):
            return
        try:
            finite = math.isfinite(gain)
        except (TypeError, ValueError, OverflowError):
            return
        if not finite or gain <= 0:
            return
        for change in variants:
            if not any(a.name == change.name and a.class_name == change.class_name
                       for a in self.kombination):
                self.kombination.append(change)

    def _change_at_the_gain(self, variants: list[sweep.Change]) -> None:
        """Ein Kandidat, der genommen wird, ist ein Gewinner der Gruppe.

        Die Gruppennachmessung am Schluss ist kein eigener Gewinner: sie enthält die Gewinner schon,
        und ein zweiter Eintrag derselben Option wäre ein Zählfehler ( Lauf vom 20.12.2026, 19:25 Uhr,
        der `kontext_groesse` doppelt nannte)."""
        if self._group_after_measured or self._current_option is None:
            return
        self.winners.extend(variants)
        self.auto_winners.append(self._current_option.options_id)
        # Die Gewinner sind zugleich die Gruppe, die der Knopf „Gruppe speichern“ übernimmt.
        self.group = list(self.winners)

    def state(self) -> dict[str, Any]:
        d = super().state()
        d["auto_optionen"] = [v.options_id for v in self.options]
        d["auto_gewinner"] = list(self.auto_winners)
        return d
