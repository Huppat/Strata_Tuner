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
    antwort: str
    aenderungen: list[sweep.Aenderung]
    mehrere: list[list[sweep.Aenderung]] = field(default_factory=list)
    familie: str = ""
    backends: tuple[str, ...] = ()
    bedingungen: tuple[str, ...] = ()
    ungeprueft: tuple[str, ...] = ()
    herkunft: str = "gemessen (Strata-eigene Optionstabelle)"

    def kandidaten(self) -> list[list[sweep.Aenderung]]:
        """Die Messungen, die diese Option erzeugt: normalerweise eine, bei einem Wertebereich pro
        Wert eine (zum Beispiel die Kontextgröße)."""
        return self.mehrere or [list(self.aenderungen)]

    def beschreibung(self) -> str:
        texte = ", ".join(f"{a.name} = {a.wert}" for a in self.aenderungen)
        return f"{self.options_id}: {self.etikett} ({texte})"


def familie_der_config(daten: dict[str, Any]) -> str:
    """Die Modellfamilie dieser Config für die automatische Optionsauswahl."""
    fein = strata_io.modellfamilie(daten)
    if fein in ("qwen4", "inkling2", "nemochonk", "dsv41"):
        return fein
    texte = " ".join(str(daten.get(feld) or "") for feld in
                     ("model_name", "model", "exe", "pack", "profil", "arch")).lower()
    if "nemochonk" in texte or "mistral 5 nano" in texte:
        return "nemochonk"
    if "deepseek" in texte or "dsv" in texte or "ds4" in texte:
        return "dsv41"
    if re.search(r"3[._-]?6|35b|a3b", texte):
        return "qwen36"
    return "flash-next"


def backend_der_config(daten: dict[str, Any]) -> str:
    """Das Backend, auf dem die Engine läuft — so, wie der Tuner es aus der Config abliest."""
    info = strata_io.engine_info(daten) if daten else {}
    # Das Backend steht in dieser Config nicht als Wort da; es steckt im Pfad der Engine-Datei
    # (components/engine/0.1.84-linux-x86_64-cuda-cuda13/strata) — gemessen am 20.12.2026.
    text = " ".join(str(info.get(schluessel) or "") for schluessel in
                    ("backend", "exe", "engine")).lower()
    text += " " + " ".join(str(daten.get(schluessel) or "") for schluessel in
                           ("exe", "engine", "args")).lower()
    for bekannte in ("cuda", "hip", "sycl", "metal"):
        if bekannte in text:
            return bekannte
    return ""


def _wert(args: dict[str, str], flag: str) -> str | None:
    wert = args.get(flag)
    return str(wert) if wert not in (None, "") else None


def bedingungen_pruefen(bedingungen: tuple[str, ...], args: dict[str, str]
                        ) -> tuple[list[str], list[str]]:
    """(erfuelt, ungeprueft oder unverletzt) fuer die Bedingungen einer Option, aus der Config gelesen.

    Nichts hier ist gemessen; es ist der Versuch, einer Config anzusehen, was sie an Karten und
    Speicher mitbringt. Was nicht abzulesen ist, bleibt ungeprueft und wird in der Oberfleche genannt."""
    erfuelt, ungeprueft, unverletzt = [], [], []
    for bedingung in bedingungen:
        if bedingung == "ctx_ge_128k":
            kontext = _wert(args, "--max-context")
            try:
                zahl = int(float(str(kontext).split()[0])) if kontext else 0
            except (ValueError, IndexError):
                zahl = 0
            (erfuelt if zahl >= 131072 else unverletzt).append(bedingung)
        elif bedingung == "one_gpu":
            geraete = (_wert(args, "--split-device") or _wert(args, "--gpu") or "").split()
            if geraete:
                (erfuelt if len(geraete) == 1 else unverletzt).append(bedingung)
            else:
                ungeprueft.append(bedingung)
        elif bedingung in PRUEFBARE_BEDINGUNGEN:
            kennt = {"hybrid_experts": ("--expert-cache", "--expert-profile"),
                     "hybrid_cpu": ("--cpu-threads", "--pool-workers"),
                     "resident_ram": ("--resident-budget-gib", "--resident-experts")}[bedingung]
            if any(flag in args for flag in kennt):
                erfuelt.append(bedingung)
            else:
                ungeprueft.append(bedingung)
        else:
            ungeprueft.append(bedingung)
    return erfuelt, ungeprueft + unverletzt


def aenderungen_aus(eintrag: dict[str, Any], args: dict[str, str]) -> tuple[list[sweep.Aenderung], str]:
    """Die Änderungen, die eine Option setzt; ein Grund sagt, warum er nicht zu setzen ist."""
    aenderungen: list[sweep.Aenderung] = []
    for flag, wert in (eintrag.get("flags") or {}).items():
        aenderungen.append(sweep.Aenderung(name=flag, klasse="engine", wert=wert, aktion=""))
    for name, wert in (eintrag.get("environment") or {}).items():
        aenderungen.append(sweep.Aenderung(name=name, klasse="engine",
                                            wert=wert, aktion="environment"))

    for flag, rechnung in (eintrag.get("dynamic") or {}).items():
        quelle = _wert(args, flag)
        if quelle is None:
            for hilfs in ("--threads", "--cpu-threads"):
                if _wert(args, hilfs) is not None:
                    quelle = _wert(args, hilfs)
                    break
        if quelle is None:
            return [], language.t("helper.count_unreadable",
                                  werte={"rechnung": rechnung, "flag": flag})
        try:
            zahl = int(float(str(quelle).split()[0]))
        except (ValueError, IndexError):
            return [], language.t("helper.value_no_number", values={"flag": flag, "quelle": repr(quelle)})
        if str(rechnung).endswith("-1"):
            zahl -= 1
        aenderungen.append(sweep.Aenderung(name=flag, klasse="engine", wert=zahl, aktion=""))
    return aenderungen, ""


def vorschlaege(konfiguration: dict[str, Any], *, erlaubt_platzierung: bool = True,
                erlaubt_nicht_wiederholbar: bool = True,
                zusaetze: list[Optionsvorschlag] | None = None
                ) -> tuple[list[Optionsvorschlag], list[tuple[str, str]]]:
    """Welche Optionen für diese Config in Frage kommen, und welche nicht — mit Grund.

    `zusaetze` sind von Hand vorgegebene Optionen (zum Beispiel die Kontextgröße), die in der
    Optionstabelle fehlen; sie tragen den ausdrücklichen Vermerk „nicht gemessen“."""
    daten = optionen_extract.laden()
    familie = familie_der_config(konfiguration)
    backend = backend_der_config(konfiguration)
    args = strata_io.argumente(konfiguration)

    gewaehlte: list[Optionsvorschlag] = []
    ausgelassen: list[tuple[str, str]] = []
    for eintrag in daten.get("optionen") or []:
        kennung = str(eintrag.get("id") or eintrag.get("options_id") or "")
        if familie not in tuple(eintrag.get("familien") or ()):
            continue
        if backend and backend not in tuple(eintrag.get("backends") or ()):
            ausgelassen.append((kennung, language.t("helper.backend_setting", values={"backend": backend})))
            continue
        antwort = str(eintrag.get("antwort") or "")
        if antwort == "quality":
            ausgelassen.append((kennung, language.t("auto.exception.quality")))
            continue
        if antwort == "placement" and not erlaubt_platzierung:
            ausgelassen.append((kennung, language.t("auto.exception.placement")))
            continue
        if antwort == "nonrepeatable" and not erlaubt_nicht_wiederholbar:
            ausgelassen.append((kennung, language.t("auto.exception.nonrepeatable")))
            continue
        aenderungen, grund = aenderungen_aus(eintrag, args)
        if not aenderungen:
            ausgelassen.append((kennung, grund or language.t("helper.option_without_change")))
            continue
        _, ungeprueft = bedingungen_pruefen(tuple(eintrag.get("bedingungen") or ()), args)
        gewaehlte.append(Optionsvorschlag(
            options_id=kennung, etikett=str(eintrag.get("etikett") or eintrag.get("label") or kennung),
            antwort=antwort, aenderungen=aenderungen, familie=familie,
            backends=tuple(eintrag.get("backends") or ()),
            bedingungen=tuple(eintrag.get("bedingungen") or ()), ungeprueft=tuple(ungeprueft)))

    for zusatz in (zusaetze or []):              # von Hand vorgegeben: keine Umrechnung, keine Übersetzung
        gewaehlte.append(zusatz)
    return gewaehlte, ausgelassen


def kontext_option(daten: dict[str, Any]) -> Optionsvorschlag | None:
    """Die Kontextgröße als ankreuzbare Option — ausdrücklich ohne eigene Messung.

    Die Optionstabelle des mitgelieferten Tuners kennt für die Kontextgröße keinen Eintrag: sie ist
    keine Tempo-Option, sondern Speicher und Inhalt. Größer heißt mehr Speicher und mehr Nachladen,
    kleiner heißt weniger. Die Option wird mit dem Vermerk „nicht gemessen“ angeboten und misst
    dieselbe Gruppe mit drei verschiedenen Größen durch."""
    args = strata_io.argumente(daten)
    aktuelle = args.get("--max-context")
    try:
        zahl = int(float(str(aktuelle).split()[0]))
    except (ValueError, IndexError, AttributeError):
        return None
    opt = next((o for o in katalog.ALLE_OPTS if o.name == "--max-context"), None)
    unten = int(opt.min) if opt and opt.min else 1024
    oben = int(opt.max) if opt and opt.max else 1048576
    werte: list[int] = []
    for v in (zahl // 2, zahl, zahl * 2):
        v = int(max(unten, min(oben, round(v / 1024) * 1024)))
        if v not in werte:
            werte.append(v)
    aenderungen = [sweep.Aenderung(name="--max-context", klasse="engine", wert=zahl, aktion="")]
    mehrere = [[sweep.Aenderung(name="--max-context", klasse="engine", wert=v, aktion="")]
               for v in werte]
    return Optionsvorschlag(options_id="kontext_groesse",
                          etikett="Kontextgröße (Speicher und Inhalt, keine Tempo-Option)",
                          antwort="exact", aenderungen=aenderungen, mehrere=mehrere,
                          familie=familie_der_config(daten), backends=(),
                          herkunft="nicht gemessen: für die Kontextgröße liegt keine "
                                 "Tempo-Messung vor; größer braucht mehr Grafikspeicher")


def spekulation_option(daten: dict[str, Any]) -> Optionsvorschlag:
    """Die Entwurfs-Ebene als ankreuzbare Option: aus, die Modellebene (MTP) und DFlash2.

    Der Schalter ist der Config-Schlüssel „drafting“, nicht das Engine-Flag --draft: Control baut aus
    dem Schlüssel beim Start --draft, --draft-model und --draft-fallback (serve/qwen4_kind.py).
    „aus“ meint nur die Entwurfs-Ebene — das Nachschauen im Text mit --spec bleibt an, wie
    strata_control/drafting.py:15 sagt. Die Zahl des Speichers steht in DRAFTER_MIB ebenda."""
    aenderungen = [sweep.Aenderung(name="drafting", klasse="server", wert=daten.get("drafting"), aktion="")]
    # NemoChonk zieht mit dem Modell-eigenen Vorrat (mtp); einen anderen Entwerfer hat es nicht.
    worter = ("off", "mtp") if familie_der_config(daten) == "nemochonk" else ("off", "mtp", "dflash2")
    mehrere = [[sweep.Aenderung(name="drafting", klasse="server", wert=w, aktion="")]
               for w in worter]
    return Optionsvorschlag(options_id="spekulation",
                            etikett="Spekulation: Entwurfs-Ebene aus, MTP oder DFlash2",
                            antwort="exact", aenderungen=aenderungen, mehrere=mehrere,
                            familie=familie_der_config(daten), backends=(),
                            herkunft="nicht gemessen: Stratas Optionstabelle nennt die Spekulation "
                                     "nicht; der Entwurf kostet 715 bis 1082 MiB Grafikspeicher "
                                     "(DRAFTER_MIB in strata_control/drafting.py)")


def katalog_optionen(daten: dict[str, Any]) -> list[Optionsvorschlag]:
    """Die Optionen des eigenen Katalogs, die zu dieser Familie hoeren — fuer Familien, deren
    Tempo-Optionen in Stratas eigener Tabelle gar nicht vorkommen.

    Der Katalog (katalog.py) kennt die Schalter, die jedes Modell hat: Kontext, Ziehung,
    Geschwindigkeitsspeicher, Bildpaket. Zu ihnen liegt keine Tempo-Messung von Strata vor, deshalb
    tragen sie den ausdruecklichen Vermerk. Eine boese Ausnahme: die Familie darf nichts bekommen,
    was ihre Engine nicht annimmt — das prueft der Katalog beim Anlegen der Liste."""
    familie = familie_der_config(daten)
    info = strata_io.engine_info(daten)
    args = strata_io.argumente(daten)
    vorschlaege: list[Optionsvorschlag] = []
    for opt in katalog.ALLE_OPTS:
        if opt.klasse == "anfrage" or not opt.uebernehmbar:
            continue
        if not katalog.familie_passt(opt.familien, info["familie"], info.get("modellfamilie", "")):
            continue
        if opt.legacy and info.get("modellfamilie") in katalog.DETAIL_FAMILIEN:
            continue
        if opt.name == "reasoning_effort":
            passende = katalog.option_fuer(opt.name, opt.klasse, familie=info["familie"],
                                           modellfamilie=info.get("modellfamilie", ""))
            if passende is not opt:
                continue
        if opt.name in ("drafting", "--draft"):       # die Ziehung nennt zusatz_option selbst
            continue
        werte = list(opt.werte) or (["on", "aus"] if opt.typ == "bool" else [])
        mehrere = [[sweep.Aenderung(name=opt.name, klasse=opt.klasse, wert=w, aktion="")] for w in werte]
        vorschlaege.append(Optionsvorschlag(
            options_id=opt.name.lstrip("-").replace("-", "_"),
            etikett=f"{opt.deutsch} ({opt.name})",
            antwort="exact",
            aenderungen=[sweep.Aenderung(name=opt.name, klasse=opt.klasse,
                                         wert=args.get(opt.name) or (werte[0] if werte else "on"),
                                         aktion="")],
            mehrere=mehrere, familie=familie, backends=opt.backends, bedingungen=opt.braucht,
            herkunft="nicht gemessen: diese Option nennt der eigene Katalog; eine "
                     "Tempo-Messung von Strata liegt nicht vor"))
    return vorschlaege


def zusatz_option(daten: dict[str, Any]) -> list[Optionsvorschlag]:
    """Die Optionen, die Stratas Optionstabelle nicht kennt, die sich aber messen lassen.

    Fuer Familien ohne eigene Eintraege in Stratas Tabelle (NemoChonk) springt der Katalog ein:
    er kennt die Schalter, die jedes Modell hat."""
    zusatz: list[Optionsvorschlag] = []
    kontext = kontext_option(daten)
    if kontext:
        zusatz.append(kontext)
    if "drafting" in daten or "mtp" in daten:      # nur hier ist drafting der eigentliche Schalter
        zusatz.append(spekulation_option(daten))
    if not auto_tabelle_fuer(daten):
        zusatz += katalog_optionen(daten)
    return zusatz


def auto_tabelle_fuer(daten: dict[str, Any]) -> list[dict]:
    """Die Eintraege von Stratas Optionstabelle, die zu dieser Familie hoeren (leere Liste =
    die Tabelle kennt diese Familie nicht)."""
    familie = familie_der_config(daten)
    return [eintrag for eintrag in (optionen_extract.laden().get("optionen") or [])
            if familie in tuple(eintrag.get("familien") or ())]


# --------------------------------------------------------------------------- der Automatiklauf

class AutoLauf(sweep.Lauf):
    """Ein Messlauf, der die angekreuzten Optionen einzeln durchmisst und am Ende die Gewinne zusammen."""

    def __init__(self, *, optionen: list[Optionsvorschlag], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.optionen = optionen
        self.kandidaten_gesamt = sum(len(v.kandidaten()) for v in optionen) + 1
        self.gewinner: list[sweep.Aenderung] = []
        self.kombination: list[sweep.Aenderung] = []
        self.auto_gewinner: list[str] = []
        self._aktuelle_option: Optionsvorschlag | None = None
        self._gruppe_nachgemessen = False

    def _eigene_neustarts(self) -> bool:
        """Jede Option, die Flags setzt, braucht eine neue Engine: die Basis wird noch gegen das
        laufende Modell gemessen, jeder Kandidat danach bekommt seine eigene."""
        for vorschlag in self.optionen:
            geaendert = list(vorschlag.aenderungen) + [a for variante in vorschlag.kandidaten()
                                                       for a in variante]
            if any(a.klasse in ("engine", "server") for a in geaendert):
                return True
        return False

    def _kandidaten(self):
        """Erst jede Option allein, danach die Combination der Kandidaten mit Gewinn."""
        for vorschlag in self.optionen:
            self._aktuelle_option = vorschlag
            for varianten in vorschlag.kandidaten():
                yield list(varianten)
        if self.kombination:
            self._gruppe_nachgemessen = True
            yield list(self.kombination)

    def _kandidat_bewertet(self, varianten: list[sweep.Aenderung], urteil: dict) -> None:
        """Für die Combination zählt der eingetragene Ausschlag, nicht die wirksame Schwelle.

        Die wirksame Schwelle ist das größere aus Ausschlag und Basisrauschen: bei dem Rauschen
        des Laufes vom 22.12.2026, 01:57 Uhr (38,5 %) galt kein Kandidat als „genommen", und die
        Combination fiel ganz aus — der Nutzer bekam nie gemessen, was zusammen wirkt."""
        if self._gruppe_nachgemessen or self._aktuelle_option is None:
            return
        gewinn = urteil.get("gewinn")
        if gewinn is None or gewinn < self.ausschlag:
            return
        for aenderung in varianten:
            if not any(a.name == aenderung.name and a.klasse == aenderung.klasse
                       for a in self.kombination):
                self.kombination.append(aenderung)

    def _aendern_am_gewinn(self, varianten: list[sweep.Aenderung]) -> None:
        """Ein Kandidat, der genommen wird, ist ein Gewinner der Gruppe.

        Die Gruppennachmessung am Schluss ist kein eigener Gewinner: sie enthält die Gewinner schon,
        und ein zweiter Eintrag derselben Option wäre ein Zählfehler ( Lauf vom 20.12.2026, 19:25 Uhr,
        der `kontext_groesse` doppelt nannte)."""
        if self._gruppe_nachgemessen or self._aktuelle_option is None:
            return
        self.gewinner.extend(varianten)
        self.auto_gewinner.append(self._aktuelle_option.options_id)
        # Die Gewinner sind zugleich die Gruppe, die der Knopf „Gruppe speichern“ übernimmt.
        self.gruppe = list(self.gewinner)

    def stand(self) -> dict[str, Any]:
        d = super().stand()
        d["auto_optionen"] = [v.options_id for v in self.optionen]
        d["auto_gewinner"] = list(self.auto_gewinner)
        return d
