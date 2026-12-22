"""Das automatische Tunen: die gemessenen Tempo-Optionen einer nach der anderen durchmessen.

Der Nutzer kreuzt Optionen an (Karte „Automatisches Tunen“ in der Oberfläche). Dieses Modul entscheidet,
welche Optionen für dieses Modell und diese Graphikkarte überhaupt in Frage kommen, übersetzt jede Option
in die Änderungen, die er setzen soll, und misst sie mit dem vorhandenen Messlauf (`sweep.Lauf`) einzeln.

Grundlage der Optionen ist die Tabelle `ARMS` des mitgelieferten Tuners in
`strata_control/tune_knobs.py` der installierten Fassung; `optionen_extract.py` legt sie nach
`data/optionen-<Fassung>.json`. Stand dieser Annahmen: 20.12.2026, Fassung 0.1.85. Für DeepSeek
V4.1-Flash enthält jene Tabelle keine einzige Option — was hier für diese Familie angeboten wird,
steht ausdrücklich mit dem Vermerk „nicht gemessen“ da.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import optionen_extract
import katalog
import strata_io
import sweep
import language

#: Die Antwortklassen der Optionstabelle in kurzen Worten.
ANTWORT_TXT = {
    "exact": language.t("ui.answer.exact"),
    "placement": language.t("ui.answer.placement"),
    "nonrepeatable": language.t("ui.answer.nonrepeatable"),
    "quality": language.t("ui.answer.quality"),
}

#: Bedingungen, die der Tuner aus der Config selbst liest; der Rest heißt „nicht geprüft“.
PRUEFBARE_BEDINGUNGEN = ("ctx_ge_128k", "one_gpu", "hybrid_experts", "hybrid_cpu", "resident_ram")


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


def familie_der_config(data: dict[str, Any]) -> str:
    """Die Modellfamilie dieser Config für die automatische Optionsauswahl."""
    fine = strata_io.model_family(data)
    if fine in ("qwen4", "inkling2", "nemochonk", "dsv41"):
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


def backend_der_config(data: dict[str, Any]) -> str:
    """Das Backend, auf dem die Engine läuft — so, wie der Tuner es aus der Config abliest."""
    info = strata_io.engine_info(data) if data else {}
    # Das Backend steht in dieser Config nicht als Wort da; es steckt im Pfad der Engine-Datei
    # (components/engine/0.1.84-linux-x86_64-cuda-cuda13/strata) — gemessen am 20.12.2026.
    text = " ".join(str(info.get(keys) or "") for keys in
                    ("backend", "exe", "engine")).lower()
    text += " " + " ".join(str(data.get(keys) or "") for keys in
                           ("exe", "engine", "args")).lower()
    for known_names in ("cuda", "hip", "sycl", "metal"):
        if known_names in text:
            return known_names
    return ""


def _value(args: dict[str, str], flag: str) -> str | None:
    value = args.get(flag)
    return str(value) if value not in (None, "") else None


def conditions_check(conditions: tuple[str, ...], args: dict[str, str]
                        ) -> tuple[list[str], list[str]]:
    """(erfuelt, ungeprueft oder unverletzt) fuer die Bedingungen einer Option, aus der Config gelesen.

    Nichts hier ist gemessen; es ist der Versuch, einer Config anzusehen, was sie an Karten und
    Speicher mitbringt. Was nicht abzulesen ist, bleibt ungeprueft und wird in der Oberfleche genannt."""
    erfuelt, unchecked, intact = [], [], []
    for condition in conditions:
        if condition == "ctx_ge_128k":
            context = _value(args, "--max-context")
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
        elif condition in PRUEFBARE_BEDINGUNGEN:
            kennt = {"hybrid_experts": ("--expert-cache", "--expert-profile"),
                     "hybrid_cpu": ("--cpu-threads", "--pool-workers"),
                     "resident_ram": ("--resident-budget-gib", "--resident-experts")}[condition]
            if any(flag in args for flag in kennt):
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
    for name, value in optionen_extract.umgebungswerte(entry).items():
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


def tips(config: dict[str, Any], *, allowed_placement: bool = True,
                allowed_not_repeatable: bool = True,
                extras: list[Optionsvorschlag] | None = None
                ) -> tuple[list[Optionsvorschlag], list[tuple[str, str]]]:
    """Welche Optionen für diese Config in Frage kommen, und welche nicht — mit Grund.

    `zusaetze` sind von Hand vorgegebene Optionen (zum Beispiel die Kontextgröße), die in der
    Optionstabelle fehlen; sie tragen den ausdrücklichen Vermerk „nicht gemessen“."""
    data = optionen_extract.load()
    family = familie_der_config(config)
    backend = backend_der_config(config)
    args = strata_io.argumente(config)

    chosen: list[Optionsvorschlag] = []
    left_out: list[tuple[str, str]] = []
    for entry in data.get("optionen") or []:
        identifier = str(entry.get("id") or entry.get("options_id") or "")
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
        _, unchecked = conditions_check(tuple(entry.get("bedingungen") or ()), args)
        chosen.append(Optionsvorschlag(
            options_id=identifier, etikett=str(entry.get("etikett") or entry.get("label") or identifier),
            answer=answer, changes=changes, family=family,
            backends=tuple(entry.get("backends") or ()),
            conditions=tuple(entry.get("bedingungen") or ()), unchecked=tuple(unchecked)))

    for extra in (extras or []):              # von Hand vorgegeben: keine Umrechnung, keine Übersetzung
        chosen.append(extra)
    return chosen, left_out


def kontext_option(data: dict[str, Any]) -> Optionsvorschlag | None:
    """Die Kontextgröße als ankreuzbare Option — ausdrücklich ohne eigene Messung.

    Die Optionstabelle des mitgelieferten Tuners kennt für die Kontextgröße keinen Eintrag: sie ist
    keine Tempo-Option, sondern Speicher und Inhalt. Größer heißt mehr Speicher und mehr Nachladen,
    kleiner heißt weniger. Die Option wird mit dem Vermerk „nicht gemessen“ angeboten und misst
    dieselbe Gruppe mit drei verschiedenen Größen durch."""
    args = strata_io.argumente(data)
    current_value = args.get("--max-context")
    try:
        number = int(float(str(current_value).split()[0]))
    except (ValueError, IndexError, AttributeError):
        return None
    opt = next((o for o in katalog.ALLE_OPTS if o.name == "--max-context"), None)
    below = int(opt.min) if opt and opt.min else 1024
    oben = int(opt.max) if opt and opt.max else 1048576
    values: list[int] = []
    for v in (number // 2, number, number * 2):
        v = int(max(below, min(oben, round(v / 1024) * 1024)))
        if v not in values:
            values.append(v)
    changes = [sweep.Change(name="--max-context", class_name="engine", value=number, action="")]
    mehrere = [[sweep.Change(name="--max-context", class_name="engine", value=v, action="")]
               for v in values]
    return Optionsvorschlag(options_id="kontext_groesse",
                          etikett=language.t("auto.option.context.label"),
                          answer="exact", changes=changes, mehrere=mehrere,
                          family=familie_der_config(data), backends=(),
                          origin=language.t("auto.option.context.origin"))


def spekulation_option(data: dict[str, Any]) -> Optionsvorschlag:
    """Die Entwurfs-Ebene als ankreuzbare Option: aus, die Modellebene (MTP) und DFlash2.

    Der Schalter ist der Config-Schlüssel „drafting“, nicht das Engine-Flag --draft: Control baut aus
    dem Schlüssel beim Start --draft, --draft-model und --draft-fallback (serve/qwen4_kind.py).
    „aus“ meint nur die Entwurfs-Ebene — das Nachschauen im Text mit --spec bleibt an, wie
    strata_control/drafting.py:15 sagt. Die Zahl des Speichers steht in DRAFTER_MIB ebenda."""
    changes = [sweep.Change(name="drafting", class_name="server", value=data.get("drafting"), action="")]
    # NemoChonk zieht mit dem Modell-eigenen Vorrat (mtp); einen anderen Entwerfer hat es nicht.
    words = ("off", "mtp") if familie_der_config(data) == "nemochonk" else ("off", "mtp", "dflash2")
    mehrere = [[sweep.Change(name="drafting", class_name="server", value=w, action="")]
               for w in words]
    return Optionsvorschlag(options_id="spekulation",
                            etikett=language.t("auto.option.speculation.label"),
                            answer="exact", changes=changes, mehrere=mehrere,
                            family=familie_der_config(data), backends=(),
                            origin=language.t("auto.option.speculation.origin"))


def katalog_optionen(data: dict[str, Any]) -> list[Optionsvorschlag]:
    """Die Optionen des eigenen Katalogs, die zu dieser Familie hoeren — fuer Familien, deren
    Tempo-Optionen in Stratas eigener Tabelle gar nicht vorkommen.

    Der Katalog (katalog.py) kennt die Schalter, die jedes Modell hat: Kontext, Ziehung,
    Geschwindigkeitsspeicher, Bildpaket. Zu ihnen liegt keine Tempo-Messung von Strata vor, deshalb
    tragen sie den ausdruecklichen Vermerk. Eine boese Ausnahme: die Familie darf nichts bekommen,
    was ihre Engine nicht annimmt — das prueft der Katalog beim Anlegen der Liste."""
    family = familie_der_config(data)
    info = strata_io.engine_info(data)
    args = strata_io.argumente(data)
    tips: list[Optionsvorschlag] = []
    for opt in katalog.ALLE_OPTS:
        if opt.class_name == "anfrage" or not opt.adoptable:
            continue
        if not katalog.family_fits(opt.families, info["familie"], info.get("modellfamilie", "")):
            continue
        if opt.legacy and info.get("modellfamilie") in katalog.DETAIL_FAMILIEN:
            continue
        if opt.name == "reasoning_effort":
            passende = katalog.option_fuer(opt.name, opt.class_name, family=info["familie"],
                                           model_family=info.get("modellfamilie", ""))
            if passende is not opt:
                continue
        if opt.name in ("drafting", "--draft"):       # die Ziehung nennt zusatz_option selbst
            continue
        values = list(opt.values) or (["on", "off"] if opt.typ == "bool" else [])
        mehrere = [[sweep.Change(name=opt.name, class_name=opt.class_name, value=w, action="")] for w in values]
        tips.append(Optionsvorschlag(
            options_id=opt.name.lstrip("-").replace("-", "_"),
            etikett=f"{opt.deutsch} ({opt.name})",
            answer="exact",
            changes=[sweep.Change(name=opt.name, class_name=opt.class_name,
                                         value=args.get(opt.name) or (values[0] if values else "on"),
                                         action="")],
            mehrere=mehrere, family=family, backends=opt.backends, conditions=opt.needs,
            origin=language.t("auto.option.catalog.origin")))
    return tips


def zusatz_option(data: dict[str, Any]) -> list[Optionsvorschlag]:
    """Die Optionen, die Stratas Optionstabelle nicht kennt, die sich aber messen lassen.

    Fuer Familien ohne eigene Eintraege in Stratas Tabelle (NemoChonk) springt der Katalog ein:
    er kennt die Schalter, die jedes Modell hat."""
    extra: list[Optionsvorschlag] = []
    context = kontext_option(data)
    if context:
        extra.append(context)
    if "drafting" in data or "mtp" in data:      # nur hier ist drafting der eigentliche Schalter
        extra.append(spekulation_option(data))
    if not auto_tabelle_fuer(data):
        extra += katalog_optionen(data)
    return extra


def auto_tabelle_fuer(data: dict[str, Any]) -> list[dict]:
    """Die Eintraege von Stratas Optionstabelle, die zu dieser Familie hoeren (leere Liste =
    die Tabelle kennt diese Familie nicht)."""
    family = familie_der_config(data)
    return [entry for entry in (optionen_extract.load().get("optionen") or [])
            if family in tuple(entry.get("familien") or ())]


# --------------------------------------------------------------------------- der Automatiklauf

class AutoLauf(sweep.Run):
    """Ein Messlauf, der die angekreuzten Optionen einzeln durchmisst und am Ende die Gewinne zusammen."""

    def __init__(self, *, options: list[Optionsvorschlag], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.options = options
        self.candidates_whole = sum(len(v.candidates()) for v in options) + 1
        self.winners: list[sweep.Change] = []
        self.kombination: list[sweep.Change] = []
        self.auto_gewinner: list[str] = []
        self._aktuelle_option: Optionsvorschlag | None = None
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
            self._aktuelle_option = tip
            for variants in tip.candidates():
                yield list(variants)
        if self.kombination:
            self._group_after_measured = True
            yield list(self.kombination)

    def _candidate_scored(self, variants: list[sweep.Change], verdict: dict) -> None:
        """Für die Combination zählt der eingetragene Ausschlag, nicht die wirksame Schwelle.

        Die wirksame Schwelle ist das größere aus Ausschlag und Basisrauschen: bei dem Rauschen
        des Laufes vom 22.12.2026, 01:57 Uhr (38,5 %) galt kein Kandidat als „genommen", und die
        Combination fiel ganz aus — der Nutzer bekam nie gemessen, was zusammen wirkt."""
        if self._group_after_measured or self._aktuelle_option is None:
            return
        gain = verdict.get("gewinn")
        if gain is None or gain < self.swing:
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
        if self._group_after_measured or self._aktuelle_option is None:
            return
        self.winners.extend(variants)
        self.auto_gewinner.append(self._aktuelle_option.options_id)
        # Die Gewinner sind zugleich die Gruppe, die der Knopf „Gruppe speichern“ übernimmt.
        self.group = list(self.winners)

    def state(self) -> dict[str, Any]:
        d = super().state()
        d["auto_optionen"] = [v.options_id for v in self.options]
        d["auto_gewinner"] = list(self.auto_gewinner)
        return d
