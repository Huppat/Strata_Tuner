#!/usr/bin/env python3
"""Prüft das Aufräumen am Laufende und die Gewinner des Automatiklaufes — ohne zu starten.

Zwei Tests. Beide gehen auf einen Fehler im Lauf vom 20.12.2026, 19:17 Uhr zurück:

  1. Ein Lauf, der die Config-Datei für seine Kandidaten geschrieben hat, setzt sie am Ende auf die
     Basis zurück und fährt das Modell wieder hoch — auch dann, wenn er in der Betriebsart
     „laufender Server“ gemessen hat. Vorher blieb die Datei mit den Kandidatenwerten stehen und
     das Modell blieb unten.
  2. Die Gewinner des Automatiklaufes stehen in der Gruppe, die „Gruppe speichern“ anbietet, und
     die Gruppennachmessung am Schluss zählt nicht noch einmal als Gewinner.

Der Engine-Start wird in diesem Prüfstück nur aufgezeichnet: es startet nichts. Geschrieben wird in
eine wegwerfbare Abschrift der Config, die echte Datei bleibt unberührt.

Dazu die Kopplungen, die bei der englischen Umbenennung (Stand 3) leicht zerbrechen: die Stände eines
Laufes müssen in Helfer und Ergebnisseite gleich heißen, und die Hebeltabelle muss in denselben Feldern
lesen wie der Übersetzer.

Aufruf:  python3 laufpruefung.py [mit_ordner]      (Vorgabe: der eigene Ordner)
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Kein Prüfstück darf ein laufendes Modell anhalten: es fährt es nicht wieder hoch.
os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

WURZEL = Path(__file__).parent
ECHTE_CONFIG = Path.home() / ".local/state/strata/launch/iq3_s-324k-dflash2.json"


def _Import_vorlegen(mit_ordner: str | None) -> None:
    wenn = Path(mit_ordner).resolve() if mit_ordner else WURZEL
    sys.path.insert(0, str(wenn))


def auraumen_gibt_die_Config_zurueck() -> None:
    """1. Nach einem Kandidaten-Lauf: Config zurück auf die Basis, Modell wieder hoch."""
    import strata_io
    import sweep

    ordner = Path(tempfile.mkdtemp(prefix="laufpruefung-"))
    versuche = ordner / "probe.json"
    shutil.copy(ECHTE_CONFIG, versuche)
    basis = strata_io.lies_config(str(versuche))

    gestartete = []

    class KeinStart:
        def __init__(self, config, port, **kwargs):
            self.port = port

        def starten(self, timeout=0.0, melder=None):
            gestartete.append(self.port)
            return True, ""

        def beenden(self):
            pass

    alt = getattr(strata_io, "Arbeiter", None)
    strata_io.Arbeiter = KeinStart
    try:
        laeufer = sweep.Lauf(config_pfad=str(versuche), gruppe=[], variiere=[], modus="laufender Server",
                             runden=3, schwelle=3.0)
        laeufer.konfiguration_basis = basis
        laeufer._port_uebernommen = int(basis.get("port") or 8080)
        laeufer._config_geschrieben = True
        laeufer._uebernommen_gewaehlt = True
        # Ein Kandidatenwert, der in der Datei stehen geblieben ist.
        daten = copy.deepcopy(basis)
        strata_io.setze(daten, "--kv-grow", True)
        strata_io.schreibe_config(daten, sicherung=False)
        laeufer._aufraeumen()
        zurueck = strata_io.lies_config(str(versuche))
    finally:
        if alt is not None:
            strata_io.Arbeiter = alt
        shutil.rmtree(ordner, ignore_errors=True)

    if "--kv-grow" in (zurueck.get("user_args") or []):
        raise AssertionError("--kv-grow aus dem Kandidaten steht noch in der Config")
    if (zurueck.get("user_args") or []) != (basis.get("user_args") or []):
        raise AssertionError("die user_args sind nicht auf der Basis")
    if not gestartete:
        raise AssertionError("das Modell wurde nach dem Lauf nicht wieder hochgefahren")
    if gestartete[-1] != int(basis.get("port") or 8080):
        raise AssertionError(f"auf Port {gestartete[-1]} gestartet, erwartet {basis.get('port')}")


def gewinner_stehen_in_der_Gruppe() -> None:
    """2. Gewonnene Hebel werden Gruppe; die Gruppennachmessung zählt nicht doppelt."""
    import auto_tune
    import sweep

    daten = strata_io_lies()
    angebote, _ = auto_tune.vorschlaege(daten)
    if not angebote:
        raise AssertionError("diese Config bietet keine Option an")
    lauf = auto_tune.AutoLauf(optionen=angebote[:1], config_pfad=str(ECHTE_CONFIG), gruppe=[],
                              variiere=[], modus="übernehmen", runden=3, schwelle=3.0)
    vorschlag = angebote[0]
    lauf._aktuelle_option = vorschlag
    lauf._aendern_am_gewinn(list(vorschlag.kandidaten()[0]))
    if not lauf.gruppe:
        raise AssertionError("„Gruppe speichern“ bekommt nach einem Gewinner nichts angeboten")
    if lauf.auto_gewinner != [vorschlag.options_id]:
        raise AssertionError(f"Gewinner-Liste ist {lauf.auto_gewinner}, erwartet [einmal]")
    lauf._gruppe_nachgemessen = True
    lauf._aendern_am_gewinn(list(lauf.gruppe))
    if lauf.auto_gewinner != [vorschlag.options_id]:
        raise AssertionError(f"doppelt gezählt: {lauf.auto_gewinner}")


def strata_io_lies():
    import strata_io
    return strata_io.lies_config(str(ECHTE_CONFIG))


def live_Kandidaten_gehen_in_die_Anfage() -> list[str]:
    """Ein Prüfwert einer „sofort"-Option gehört in die Messanfrage, nicht auf den Server: die
    Anfrage nennt ihre Auswahl immer selbst, und POST /settings ließe den letzten Prüfwert als
    Vorgabe zurück."""
    import sweep

    funde: list[str] = []
    probe = [sweep.Aenderung(name="reasoning_effort", klasse="live", wert="high", aktion="settings"),
             sweep.Aenderung(name="sampling.temperature", klasse="live", wert="0.3", aktion="settings"),
             sweep.Aenderung(name="presence_penalty", klasse="anfrage", wert="1.1", aktion="anfrage")]
    gemischt = sweep.anfrage_zusatz(probe)
    if gemischt.get("reasoning_effort") != "high":
        funde.append(f"reasoning_effort in der Anfrage: {gemischt.get('reasoning_effort')!r}")
    if gemischt.get("temperature") != 0.3:
        funde.append(f"sampling.temperature in der Anfrage: {gemischt.get('temperature')!r}")
    if gemischt.get("presence_penalty") != 1.1:
        funde.append(f"presence_penalty in der Anfrage: {gemischt.get('presence_penalty')!r}")
    return funde


def lauf_ohne_Pfad_nennt_die_Config() -> list[str]:
    """Ein gespeicherter Lauf nennt keinen Config-Pfad, wenn er vor diesem Feld geschrieben wurde.
    Über seinen Namen (der Datei-Stamm) muss die Datei nachgetragen werden, sonst kann die
    Ergebnisseite gewonnene Werte nicht übernehmen (21.12.2026, Lauf von 23:46 Uhr)."""
    import sweep

    funde: list[str] = []
    stand = sweep.pfad_nachtragen({"name": ECHTE_CONFIG.stem, "status": "fertig"})
    if not str(stand.get("pfad") or "").endswith(f"{ECHTE_CONFIG.stem}.json"):
        funde.append(f"der Config-Pfad wird nicht nachgetragen: {stand}")
    elif not Path(str(stand["pfad"])).is_file():
        funde.append(f"der nachgetragene Pfad existiert nicht: {stand['pfad']}")
    unbekannt = sweep.pfad_nachtragen({"name": "DieseConfigGibtEsNicht"})
    if unbekannt.get("pfad"):
        funde.append(f"ein unbekannter Name bekommt einen Pfad: {unbekannt}")
    vorhanden = sweep.pfad_nachtragen({"name": "anderer", "pfad": "/sonst/eine/Config.json"})
    if vorhanden.get("pfad") != "/sonst/eine/Config.json":
        funde.append(f"ein vorhandener Pfad wird überschrieben: {vorhanden}")
    return funde


def optionstabelle_einer_Anderen_Fassung() -> list[str]:
    """Die Hebeltabelle darf nicht an einer bestimmten Fassung hängen: die meisten Optionen sind
    durchgängig gültig. Am 21.12.2026, 00:17 Uhr stellte Strata sein Control-Paket auf 0.1.87 um —
    die Tabelle stammte von 0.1.85, und die Auto-Liste zeigte nur noch zwei von Hand gesetzte
    Optionen statt der 16 gemessenen Hebel."""
    import optionen_extract

    funde: list[str] = []
    fund = optionen_extract.tabelle_fuer("0.0.0")          # eine Fassung ohne eigene Tabelle
    if not (fund.get("optionen") or []):
        funde.append(f"für eine neue Fassung gibt es keine Hebel: {fund.get('fassung')!r}")
    if not str(fund.get("fassung") or ""):
        funde.append("die benutzte Tabelle nennt keine Fassung")
    if fund.get("tabelle_unpassend") is not True:
        funde.append(f"die Tabelle einer anderen Fassung wird nicht gemeldet: {fund}")

    aktive = optionen_extract.laden()
    if not (aktive.get("optionen") or []):
        funde.append(f"die laufende Fassung bekommt keine Hebel: {aktive.get('fassung')!r}")
    if aktive.get("tabelle_unpassend") is True:
        funde.append(f"die eigene Tabelle gilt als unpassend: {aktive.get('fassung')}")
    return funde


def runden_vorgabe_und_Rauschwarnung() -> list[str]:
    """Fünf Runden statt drei: das Rauschen der Basis ist die Vergleichsschwelle, also macht eine
    mittlere Basis den Lauf brauchbar. Die Vorgabe steht an einer Stelle im Programm
    (`sweep.RUNDEN_VORGABE`), die Seite holt sie sich vom Helfer — nicht noch einmal im Bildschirm.
    Dazu die Rauschwarnung im Lauf-stand, damit beide Seiten sie zeigen können."""
    import inspect

    import sweep
    import tuner

    funde: list[str] = []
    if sweep.RUNDEN_VORGABE != 5:
        funde.append(f"die Runden-Vorgabe ist {sweep.RUNDEN_VORGABE}, erwartet 5")
    vorgaben = inspect.signature(sweep.Lauf.__init__).parameters
    if vorgaben["runden"].default != sweep.RUNDEN_VORGABE:
        funde.append(f"der Messlauf nimmt als Vorgabe {vorgaben['runden'].default} Runden")
    if tuner.anfang().get("runden_vorgabe") != sweep.RUNDEN_VORGABE:
        funde.append(f"der Helfer meldet der Seite keine Runden-Vorgabe: {tuner.anfang().get('runden_vorgabe')!r}")

    lauf = sweep.Lauf(config_pfad=str(ECHTE_CONFIG), gruppe=[], variiere=[], modus="übernehmen")
    lauf.rauschen_prozent = 36.5
    stand = lauf.stand()
    if stand.get("rauschen_warnt") is not True:
        funde.append(f"36,5 % Rauschen warnen im Lauf-stand nicht: {stand.get('rauschen_warnt')}")
    lauf.rauschen_prozent = 4.0
    if lauf.stand().get("rauschen_warnt") is not False:
        funde.append("4 % Rauschen warnen im Lauf-stand")
    return funde


def lauf_stand_und_bildschirm_gleich_namig() -> list[str]:
    """Die Stände eines Laufes sind Daten: Python vergleicht sie, die Ergebnisseite vergleicht sie
    nach. Stimmt beides nicht überein, hält die Seite einen laufenden Lauf für beendet. Geprüft wird
    deshalb der Wortvorrat aus `sweep.Lauf` gegen das, was `ui/ergebnis.js` festschreibt — und dass
    ein alter Lauf mit dem deutschen Satz seinen Grund weiterhin nennt."""
    import re

    import sweep

    text = (WURZEL / "ui" / "ergebnis.js").read_text(encoding="utf-8")
    funde: list[str] = []
    laufend = re.search(r'const LAUF_STATUS = "([^"]+)"', text)
    kurzel = re.search(r"const STATUS_KUERZEL = \{(.*?)\};", text, re.S)
    if not laufend or not kurzel:
        return ["die Ergebnisseite nennt keinen klaren Lauf-Stand (LAUF_STATUS, STATUS_KUERZEL)"]
    namen = set(re.findall(r'"?([a-zäöüß]+)"?:', kurzel.group(1)))
    vorgaben = {sweep.Lauf.STATUS_WARTET, sweep.Lauf.STATUS_LAEUFT,
                sweep.Lauf.STATUS_ABBRUCH, sweep.Lauf.STATUS_FERTIG}
    if laufend.group(1) != sweep.Lauf.STATUS_LAEUFT:
        funde.append(f"die Seite hält {laufend.group(1)!r} für den laufenden Stand, "
                      f"der Helfer schreibt {sweep.Lauf.STATUS_LAEUFT!r}")
    if namen != vorgaben:
        funde.append(f"die Seite kennt diese Stände nicht: {sorted(namen)}")

    neu = sweep._lauf_kurz({"lauf_id": "1", "status": "port belegt: fremd",
                            "status_code": sweep.Lauf.GRUND_PORT})
    alt = sweep._lauf_kurz({"lauf_id": "2", "status": "Port belegt: ein fremder Server"})
    if not neu["grund"]:
        funde.append("ein Lauf mit dem Grund-Wort nennt der Ergebnisseite keinen Grund")
    if not alt["grund"]:
        funde.append("ein gespeicherter Lauf vor dem Grund-Wort nennt keine Ursache")
    return funde


def hebeltabelle_und_uebersetzer_gleich_feld() -> list[str]:
    """Die Hebeltabelle des mitgelieferten Tuners wird ausgelesen (`optionen_extract`) und in
    Änderungen übersetzt (`auto_tune`). Heißt ein Feld dort anders als hier, fällt eine Änderung still
    aus. Geprüft wird das Feld für Umgebungs-Variablen in beiden Schreibweisen — Tabellen vor der
    englischen Umbenennung schreiben `umgebung`, neue schreiben `environment`. (22.12.2026: gelesen
    wurde nur `environment`, die Tabelle auf der Platte schrieb `umgebung`.)"""
    import auto_tune
    import optionen_extract

    funde: list[str] = []
    grund = {"id": "probe", "flags": {}, "familien": ["flash-next"], "backends": ["cuda"],
             "antwort": "exact", "bedingungen": [], "klassen": ["B"], "dynamic": {}, "messgroesse": ""}
    for feld in ("environment", "umgebung"):
        eintrag = dict(grund, **{feld: {"STRATA_PIN_BY_NEED": "1"}})
        aenderungen, sag = auto_tune.aenderungen_aus(eintrag, {})
        if not any(a.aktion == "environment" for a in aenderungen):
            funde.append(f"eine Änderung aus dem Feld {feld!r} wird nicht gesetzt: {sag!r}")
        if optionen_extract.umgebungswerte(eintrag) != {"STRATA_PIN_BY_NEED": "1"}:
            funde.append(f"das Feld {feld!r} wird beim Auslesen nicht gefunden")

    import vergleich_fassungen
    if "environment" not in vergleich_fassungen.FELDER:
        funde.append("der Fassungs-Vergleich übersieht das Feld environment")
    for datei in (WURZEL / "data").glob("optionen-*.json"):
        daten = json.loads(datei.read_text(encoding="utf-8"))
        for eintrag in daten.get("optionen") or []:
            if optionen_extract.umgebungswerte(eintrag) and \
                    not any(a.aktion == "environment"
                            for a in auto_tune.aenderungen_aus(eintrag, {})[0]):
                funde.append(f"{datei.name}: die Umgebungs-Änderung von {eintrag.get('id')} kommt nicht an")
    return funde


def main() -> int:
    _Import_vorlegen(sys.argv[1] if len(sys.argv) > 1 else None)
    funde = 0
    for nam, probe in (("Prüfwerte in der Messanfrage", live_Kandidaten_gehen_in_die_Anfage),
                       ("Tabelle einer anderen Fassung", optionstabelle_einer_Anderen_Fassung),
                       ("Lauf ohne Pfad nennt die Config", lauf_ohne_Pfad_nennt_die_Config),
                       ("Runden-Vorgabe und Rauschwarnung", runden_vorgabe_und_Rauschwarnung),
                       ("Lauf-Stände wie auf der Ergebnisseite", lauf_stand_und_bildschirm_gleich_namig),
                       ("Hebeltabelle und Übersetzer gleich Feld", hebeltabelle_und_uebersetzer_gleich_feld),
                       ("Aufräumen: Config zurück, Modell hoch", auraumen_gibt_die_Config_zurueck),
                       ("Gewinner werden Gruppe", gewinner_stehen_in_der_Gruppe)):
        try:
            fehl = probe()
        except (ImportError, AttributeError, AssertionError, KeyError, TypeError) as exc:
            print(f"  {nam}: {exc}")
            funde += 1
            continue
        if fehl:
            for grund in fehl:
                print(f"  {nam}: {grund}")
            funde += 1
        else:
            print(f"  {nam}: in Ordnung")
    print(f"Funde: {funde}")
    return 1 if funde else 0


if __name__ == "__main__":
    raise SystemExit(main())
