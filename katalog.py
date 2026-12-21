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

# --------------------------------------------------------------------------- Gruppen des Bildschirms

GRUPPEN: tuple[tuple[str, str, str], ...] = (
    ("vram", "Grafikspeicher und Experten-Puffer",
     "Was von den Experten des Modells auf der Grafikkarten bleibt."),
    ("kontext", "Kontext und Gesprächsspeicher",
     "Wie viel Text das Modell auf einmal behalten kann und was das kostet."),
    ("prompt", "Prompt-Verarbeitung",
     "Wie schnell lange Eingaben gelesen werden."),
    ("entwurf", "Antworten beschleunigen (Entwurfsebene)",
     "Voraussagen, die zusammen mit dem echten Durchlauf geprüft werden."),
    ("cpu", "CPU-Arbeit",
     "Experten, die nicht auf der Karte stehen, rechnet der Prozessor."),
    ("dateien", "SSD und RAM-Schichten",
     "Woher die Modellteile geholt werden, wenn sie nicht im Speicher stehen."),
    ("cache", "Zwischenspeicher für Gespräche",
     "Was zwischen zwei Anfragen gemerkt bleibt."),
    ("karten", "Mehrere Grafikkarten",
     "Aufteilung über zwei Karten und alles, was davon abhängt."),
    ("modell", "Modelldateien und Pfade",
     "Welche Dateien gestartet werden. Meist nicht zu ändern."),
    ("sampling", "Sampling und Denken",
     "Temperatur, Auswahl und wie lange das Modell nachdenkt."),
    ("server", "Server-Verhalten",
     "Port, Ruhestand, Laden und Entlasten."),
    ("umgebung", "Umgebungsvariablen der Engine",
     "Schalter, die nicht als Flag, sondern als Umgebung gesetzt werden."),
    ("entwickler", "Diagnose und Experimente",
     "Werkzeuge für die Entwickler der Engine. Kein Tuning-Option."),
)

# --------------------------------------------------------------------------- die Antwortklassen

#: Die Klassen sind die **Ordnung hinter** den Sätzen der einzelnen Option, nicht ihr Text.
#: Jede Option sagt in `ergebnis` selbst, was sie mit den Antworten macht; diese Klasse steht im
#: Tooltip dabei, wenn eine Option keinen eigenen Langtext hat. Sie wird auch benutzt, um die
#: Sätze gleichmäßig zu halten.
ANTWORT: dict[str, tuple[str, str]] = {
    "exact": ("lässt die Antworten unverändert",
              "Ändert an den Rechenwerten nichts: die Antworten bleiben Bit für Bit dieselben. "
              "Ein gemessener Tempogewinn ist hier ein echter Gewinn."),
    "placement": ("lässt Antworten leicht abweichen",
                  "Rechnet genauso, teilt die Arbeit aber anders auf. Antworten können um knappe "
                  "Werte kippen, zum Beispiel eine Stelle nach dem Komma."),
    "quality": ("greift in die Antwortqualität ein: rechnet weniger genau",
                "Setzt Genauigkeit gegen Tempo: ändert Datenformate, rechnet Übergänge näherungsweise "
                "oder lässt Teile der Arbeit ganz weg. Die Antworten können messbar schlechter werden, "
                "deshalb ist ein gemessener Tempogewinn hier kein reiner Gewinn."),
    "nonrepeatable": ("lässt zwei Läufe unterschiedlich antworten",
                      "Zwei Läufe derselben Eingabe können verschiedene Antworten geben. "
                      "Ein Vergleich zweier Messungen braucht dann Wiederholungen."),
    "anders": ("ändert, welche Antwort gewählt wird",
               "Greift in die Auswahl der Wörter ein: die Antwort wird eine andere, besser oder "
               "schlechter ist damit nicht gesagt. Mit Zufall sind zwei Läufe verschieden."),
    "laenger": ("macht die Antwort länger und gründlicher",
                "Mehr Denken kostet Zeit und bringt meist eine genauere Antwort. Ein gemessener "
                "Tempogewinn ist hier ein Verlust an Antwortzeit."),
    "neutral": ("lässt die Antworten unberührt: nur Verwaltung",
                "Betrifft das Rechnen nicht: Laden, Anzeigen, Aufräumen, Zählen."),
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
    Opt("--expert-cache", "vram", "Wie viele Experten des Modells in den Grafikspeicher passen (auto nimmt die größte passende Zahl).",
        "text", "engine", standard="auto", antwort="placement", familien=ALLE,
        ergebnis="weniger Experten auf der Karte: knappe Abweichungen möglich",
        ergebnis_lang="Der Puffer ändert nur, welche Experten wo gerechnet werden. Die Rechenwerte bleiben dieselben, aber die Umschichtung läuft öfter: Antworten können um knappe Werte abweichen, das Tempo ändert sich deutlich.",
        ausserhalb="0 oder eine sehr kleine Zahl kostet Geschwindigkeit (Strata: gemessen)."),
    Opt("--expert-cache-per-layer", "vram", "Der Experten-Puffer arbeitet pro Lage statt über alle Lagen hinweg.",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="anderer Zuschnitt des Puffers: knappe Abweichungen möglich"),
    Opt("--vram-reserve-mib", "vram", "Wie viel Grafikspeicher (MiB) für andere Programme frei bleibt.",
        "int", "engine", min=0, max=24576, standard="700", antwort="placement", familien=ALLE,
        ergebnis="weniger Platz für die Engine: knappe Abweichungen möglich",
        herkunft="700 aus der Initialisierung der Engine (Quelltext).",
        ausserhalb="Auf einer Karte mit höchstens 8 GiB startet die Engine mit einer Rücklage nicht (Strata: gemessen)."),
    Opt("--vram-reserve-later-mib", "vram", "Eine andere Rücklage, nachdem die Engine fertig geladen hat.",
        "int", "engine", min=-1, standard="-1 = wie die erste Rücklage", antwort="placement", familien=QWEN,
        herkunft="die Initialisierung -1 in src/program/generate.cpp:694.",
        ergebnis="Rücklage erst nach dem Laden: knappe Abweichungen möglich",
        braucht=("vram_reserve",)),
    Opt("--vram-elastic", "vram", "Der Experten-Puffer wird in Stücken verwaltet, damit die Engine Grafikspeicher während des Laufes zurückgeben kann.",
        "bool", "engine", antwort="neutral", familien=QWEN, backends=("cuda",),
        ergebnis="nur die Speicherverwaltung: Antworten bleiben unverändert",
        herkunft="Nötig, damit die Option „Grafikspeicher zurückgeben“ überhaupt existiert."),
    Opt("--vram-segment-mib", "vram", "Wie groß ein Stück des elastischen Experten-Puffers ist.",
        "int", "engine", min=64, max=8192, standard="512", antwort="neutral", familien=QWEN,
        ergebnis="nur die Stückgröße des Puffers: Antworten bleiben unverändert",
        braucht=("vram_elastic",)),
    Opt("--expert-profile", "vram", "Tabelle, welche Experten am häufigsten gebraucht werden; entscheidet, was im Grafikspeicher bleibt.",
        "pfad", "engine", antwort="neutral", familien=ALLE,
        ergebnis="eine Lerntabelle als Datei: auf die Antworten ohne Einfluss"),
    Opt("--expert-profile-save", "vram", "Das Gelernte des laufenden Betriebes in dieser Datei speichern.",
        "pfad", "engine", antwort="neutral", familien=QWEN,
        ergebnis="schreibt nur eine Datei: auf die Antworten ohne Einfluss"),
    Opt("--expert-profile-save-every", "vram", "Alle so vielen Minuten speichern.",
        "int", "engine", min=0, max=1440, standard="0 = nie", antwort="neutral", familien=QWEN,
        ergebnis="nur der Rhythmus des Speicherns: auf die Antworten ohne Einfluss",
        braucht=("expert_profile_save",)),
    Opt("--adapt-every", "vram", "Wie oft die Engine neu auswählt, welche Experten im Grafikspeicher bleiben.",
        "int", "engine", min=1, max=100000, antwort="placement", familien=QWEN,
        standard="4", herkunft="die Initialisierung der Engine in src/program/generate.cpp:765.",
        ergebnis="seltener oder öfter umgeschichtet: knappe Abweichungen möglich",
        ausserhalb="Abstellbar ist es praktisch nicht: 100000 oder mehr kostete 3 % bis 44 % (Strata: gemessen)."),
    Opt("--adapt-swaps", "vram", "Wie viele Experten bei einer Umschichtung höchstens ausgetauscht werden.",
        "int", "engine", min=1, max=512, antwort="placement", familien=QWEN,
        standard="96", herkunft="die Initialisierung der Engine in src/program/generate.cpp:801.",
        ergebnis="mehr oder weniger Experten je Umschub: knappe Abweichungen möglich"),
    Opt("--adapt-decay", "vram", "Wie schnell alte Nutzungszahlen vergessen werden (kleiner = schneller vergessen).",
        "zahl", "engine", min=0.5, max=0.99, standard="0.7", antwort="placement", familien=QWEN,
        ergebnis="altes Nutzungswissen vergeht schneller: knappe Abweichungen möglich",
        herkunft="0,7 aus der Initialisierung der Engine (Quelltext)."),
    Opt("--adapt-min-gain", "vram", "Ein Tausch wird nur gemacht, wenn er den Ersatz um diesen Faktor schlägt.",
        "zahl", "engine", min=1.0, max=4.0, standard="1.5", antwort="placement", familien=QWEN,
        ergebnis="früher oder später wird getauscht: knappe Abweichungen möglich",
        herkunft="1,5 aus der Initialisierung der Engine (Quelltext)."),
    Opt("--adapt-async", "vram", "Die Umschichtung läuft zwischen den Prüffenstern im Hintergrund, statt dass ein Fenster auf eine Runde wartet.",
        "enum", "engine", werte=("0", "1"), antwort="nonrepeatable", familien=QWEN,
        standard="0", herkunft="die Initialisierung 0 mit dem Vermerk „0 = the blocking tier“ in src/program/generate.cpp:777.",
        ergebnis="zwei Läufe antworten verschieden",
        ergebnis_lang="Die Umschichttung läuft nebenbei: welche Experten wann stehen, hängt von der Zeit ab. Zwei Läufe derselben Eingabe können verschiedene Antworten geben, ein Vergleich braucht Wiederholungen.",
        braucht=("resident_oder_arena",),
        ausserhalb="Antworten sind nicht mehr wiederholbar (Strata: als „nonrepeatable“ eingestuft)."),
    Opt("--resident-experts", "vram", "Alle Experten, die nicht auf der Karte stehen, beim Start in den Arbeitsspeicher kopieren; von der SSD wird beim Antworten nichts gelesen.",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="kein SSD-Lesen beim Antworten: knappe Abweichungen möglich"),
    Opt("--resident-cpu-experts", "vram", "Die CPU-Experten bleiben dauerhaft im Arbeitsspeicher.",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="CPU-Experten bleiben im Speicher: knappe Abweichungen möglich"),
    Opt("--resident-budget-gib", "vram", "Nur die heißesten N GiB Experten in den Arbeitsspeicher holen, der Rest von der Datei.",
        "zahl", "engine", min=0, antwort="placement", familien=QWEN,
        ergebnis="weniger Experten im Arbeitsspeicher: knappe Abweichungen möglich",
        herkunft="Setzt --mmap-experts voraus und lässt 4 GiB frei (docs/DETAILS.md)."),

    # ---------------------------------------------------------------- Kontext und Gesprächsspeicher
    Opt("--max-context", "kontext", "Wie viel Text das Modell auf einmal behalten kann.",
        "int", "engine", min=1024, max=1048576, standard="4096", antwort="placement", familien=ALLE,
        ergebnis="mehr Platz für den Text: gleiche Rechnungen, mehr Speicher",
        ergebnis_lang="Die Rechenart bleibt, nur der Rahmen wird größer. Antworten können um knappe Werte abweichen, weil die Engine den Speicher anders baut; der Bedarf wächst mit dem Kontext.",
        herkunft="Mehr Kontext braucht mehr Speicher; der Wert wird beim Start festgelegt."),
    Opt("--kv", "kontext", "Das Format des Gesprächsspeichers (int8 braucht halb so viel wie fp16, q4_0 noch weniger).",
        "enum", "engine", werte=("fp16", "int8", "q4_0", "k8v4"), standard="int8 (Setup)", antwort="quality", familien=QWEN,
        ergebnis="knapper gespeicherter Gesprächsspeicher: Antworten werden feiner anders",
        ergebnis_lang="Das Datenformat des Gesprächsspeichers setzt Genauigkeit gegen Platz: q4_0 und k8v4 rechnen mit kleineren Zahlen, die Antworten können auf langen Dokumenten messbar schlechter werden. Ein gemessener Tempogewinn ist hier kein reiner Gewinn.",
        ausserhalb="q4_0: etwa 4 % schneller bei 128K, aber messbar ungenauer auf langen Dokumenten (Perplexität +8-12 %). k8v4: 23 % weniger Speicher als int8, genauer als q4_0, Prompt 2-5 % langsamer (docs/DETAILS.md)."),
    Opt("--kv-resident", "kontext", "Wie viel vom Gesprächsspeicher im Grafikspeicher bleibt, der Rest im festgelegten Arbeitsspeicher.",
        "int", "engine", min=20480, standard="0 = alles im Grafikspeicher", antwort="placement", familien=QWEN,
        ergebnis="Gesprächsspeicher teils im Arbeitsspeicher: knappe Abweichungen möglich",
        ausserhalb="Unterhalb des Kontextes: 22 % bis 34 % langsamer, außer bei 128K mit 49152 oder 65536 (Strata: gemessen)."),
    Opt("--kv-grow", "kontext", "Der Gesprächsspeicher belegt nur so viel Grafikspeicher, wie die Anfragen erreichen; der Experten-Puffer nimmt den Rest.",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="der Speicher wächst mit: Antworten bleiben Bit für Bit gleich",
        braucht=("eine_karte", "expert_profile"),
        ausserhalb="Lohnt auf Karten bis etwa 24 GiB bei Kontexten ab 128K (docs/DETAILS.md)."),
    Opt("--no-kv-grow", "kontext", "Den wachsenden Gesprächsspeicher ausdrücklich abschalten.",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="der Speicher wächst nicht mit: Antworten bleiben Bit für Bit gleich"),
    Opt("--rope-scaling", "kontext", "Den Kontext über den trainierten hinaus strecken: none, linear oder yarn.",
        "enum", "engine", werte=("none", "linear", "yarn"), standard="aus der Modelldatei", antwort="quality", familien=QWEN,
        ergebnis="der Kontext wird gedehnt: Antworten können deutlich anders werden",
        ergebnis_lang="Das Strecken der Schlüssel verschiebt, wo das Modell Text verortet. Auf Texten innerhalb des trainierten Kontexts kann das die Antworten sichtbar verändern; ein Tempogewinn ist dort kein Gewinn.",
        herkunft="Beim Start festgelegt: die Schlüssel im Speicher sind schon gedreht (Hilfetext der Engine)."),
    Opt("--rope-scale", "kontext", "Der Streckfaktor für linear und yarn.",
        "zahl", "engine", min=1.0, max=64.0, standard="aus der Modelldatei", antwort="quality", familien=QWEN,
        ergebnis="wie stark gedehnt wird: Antworten können deutlich anders werden",
        braucht=("rope_scaling",)),
    Opt("--yarn-orig-ctx", "kontext", "Der trainierte Kontext, auf den die YaRN-Korrektur zielt.",
        "int", "engine", min=0, standard="262144", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="das Ziel der YaRN-Korrektur: Antworten können deutlich anders werden",
        herkunft="262144 aus der Initialisierung der Engine (Quelltext)."),
    Opt("--yarn-ext-factor", "kontext", "YaRN: der äußere Streckfaktor.",
        "zahl", "engine", min=-1.0, max=64.0, standard="-1 = automatisch", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        herkunft="die Initialisierung -1,0 mit dem Vermerk „<0 = auto“ in src/program/generate.cpp:535.",
        ergebnis="der äußere Faktor der Korrektur: Antworten können deutlich anders werden"),
    Opt("--yarn-attn-factor", "kontext", "YaRN: wie stark die Aufmerksamkeits-Korrektur wirkt.",
        "zahl", "engine", min=0.0, max=64.0, standard="1", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="die Aufmerksamkeits-Korrektur: Antworten können deutlich anders werden"),
    Opt("--yarn-beta-fast", "kontext", "YaRN: Grenze für die schnellen Frequenzen.",
        "zahl", "engine", min=0.0, max=1024.0, standard="32", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="die Grenze der schnellen Frequenzen: Antworten können deutlich anders werden"),
    Opt("--yarn-beta-slow", "kontext", "YaRN: Grenze für die langsamen Frequenzen.",
        "zahl", "engine", min=0.0, max=1024.0, standard="1", antwort="quality", familien=QWEN, braucht=("rope_yarn",),
        ergebnis="die Grenze der langsamen Frequenzen: Antworten können deutlich anders werden"),

    # ---------------------------------------------------------------- Prompt-Verarbeitung
    Opt("--prefill", "prompt", "Wie viele Prompt-Wörter auf einmal gelesen werden (auto wählt für die Karte).",
        "text", "engine", standard="auto (bis 8192)", antwort="exact", familien=QWEN,
        ergebnis="nur die Blockgröße beim Lesen: Antworten bleiben Bit für Bit gleich",
        ausserhalb="Feste Blöcke kleiner als auto machten lange Prompts 11 % bis 75 % langsamer (Strata: gemessen). auto:16384 und auto:32768 erlauben größere Blöcke."),
    Opt("--prefill-pipe", "prompt", "Auf zwei Karten: die Prompt-Blöcke so teilen, dass beide gleichzeitig lesen. R ist das Verhältnis b/a in Wörtern.",
        "zahl", "engine", min=0.0, standard="0 = aus", antwort="placement", familien=QWEN, braucht=("layer_split",),
        ergebnis="Prompts über zwei Karten geteilt: knappe Abweichungen möglich",
        herkunft="--calibrate misst b/a auf dem eigenen Rechner."),
    Opt("--prefill-head-gguf", "prompt", "Den Ausgabekopf beim Lesen eines neuen Prompts entladen und vor dem Antworten wieder laden.",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="Kopf ent- und nachladen: Antworten bleiben Bit für Bit gleich"),
    Opt("--short-read", "prompt", "Frische Textteile bis zu dieser Wortzahl über die Decode-Fenster lesen statt über den Prompt-Pfad.",
        "int", "engine", min=0, max=1024, standard="64 (0 = aus)", antwort="placement", familien=QWEN,
        ergebnis="kürzere Teile über den Decode-Weg: knappe Abweichungen möglich"),
    Opt("--prefill-until", "prompt", "Beim Lesen eines Prompts auf einer Karte bis zu dieser Wortzahl in Blöcken arbeiten.",
        "int", "engine", min=0, familien=QWEN, antwort="placement",
        standard="0 = die Engine entscheidet selbst", herkunft="die Initialisierung der Engine in src/program/generate.cpp:721.",
        ergebnis="die Blockgrenze beim Lesen: knappe Abweichungen möglich"),
    Opt("--no-prefill-borrow", "prompt", "Dem Experten-Puffer keine Blöcke für den Prompt ausleihen.",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="der Puffer leiht nicht aus: knappe Abweichungen möglich"),

    # ---------------------------------------------------------------- Entwurfsebene
    Opt("--spec", "entwurf", "Wie viele Wörter der Entwurf pro Prüfung vorschlägt.",
        "int", "engine", min=1, max=8, standard="4 (Setup)", antwort="placement", familien=QWEN,
        ergebnis="mehr Vorschläge je Prüfung: gleiche Antwort, anderes Tempo",
        ergebnis_lang="Der Entwurf schlägt Wörter vor, die echte Prüfung entscheidet mit. Die Antwort bleibt in der Regel dieselbe, das Tempo ändert sich; knappe Abweichungen kommen von der Fenstergröße.",
        ausserhalb="6 oder mehr: 4 % bis 16 % langsamer. 2 bei Flash-Next: 4 % bis 11 % langsamer (Strata: gemessen)."),
    Opt("--spec-min-p", "entwurf", "Wie sicher der Entwurf sein muss, um ein weiteres Wort anzuhängen.",
        "zahl", "engine", min=0.0, max=1.0, standard="0.5 (Setup)", antwort="exact", familien=QWEN,
        ergebnis="wann ein Vorschlag angenommen wird: Antworten bleiben Bit für Bit gleich",
        ergebnis_lang="Der Wert entscheidet nur, wie lange der Vorschlag bleiben darf. Die angenommene Wortfolge wird trotzdem von der echten Prüfung bestätigt, die Antwort bleibt gleich; gemessen wird darüber das Tempo.",
        braucht=("entwurf_an",),
        herkunft="--calibrate misst den Wert auf dem eigenen Rechner."),
    Opt("--spec-long-ctx", "entwurf", "Ab dieser Prompt-Länge immer nur ein Wort pro Prüfung entwerfen.",
        "int", "engine", min=0, standard="0 = aus", antwort="placement", familien=QWEN,
        ergebnis="ab welcher Länge nur noch eins vorgeschlagen wird: knappe Abweichungen"),
    Opt("--mtp", "entwurf", "Die Entwurfs-Ebene des Modells benutzen (Pfad zum Entwurfspaket). Ohne sie geht der Grafikspeicher der Ebene an den Experten-Puffer.",
        "pfad", "engine", antwort="placement", familien=QWEN,
        ergebnis="die Ebene an oder aus: weniger Grafikspeicher, langsamere Wörter",
        herkunft="Ohne Ebene etwa 0,7-1 GiB weniger Grafikspeicher, aber weniger Wörter pro Sekunde (docs/DETAILS.md)."),
    Opt("--mtp-max-t", "entwurf", "Die Fenster der Entwurfs-Ebene auf höchstens M Wörter begrenzen.",
        "int", "engine", min=0, max=8, standard="0 = wie --spec", antwort="placement", familien=QWEN, braucht=("mtp",),
        ergebnis="die Fenster der Ebene begrenzt: knappe Abweichungen möglich"),
    Opt("--mtp-q4", "entwurf", "Teile der Entwurfs-Ebene in 4 Bit halten, um Speicher zu sparen.",
        "enum", "engine", werte=("all", "proj", "head"), antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="die Ebene in 4 Bit: knapper gerechnet, Antworten werden feiner anders",
        ergebnis_lang="4 Bit der Ebene sparen Grafikspeicher, rechnen aber mit knappen Zahlen. Die Vorschläge werden unsicherer; die Antwort bleibt zwar von der echten Prüfung bestätigt, kann aber an den Rändern anders ausfallen.",),
    Opt("--mtp-hnorm", "entwurf", "Die Norm der Entwurfs-Ebene über alle Stränge gemeinsam oder pro Strang rechnen.",
        "enum", "engine", werte=("pooled", "stream"), standard="pooled", antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="die Norm gemeinsam oder pro Strang: Antworten können knapper abweichen"),
    Opt("--mtp-draft-vocab", "entwurf", "Die Wort-Teilliste der Entwurfs-Ebene (eigene Datei).",
        "pfad", "engine", standard="<mtp>/draft_vocab.bin", antwort="quality", familien=QWEN, braucht=("mtp",),
        ergebnis="eine andere Teilliste der Ebene: Antworten können feiner anders werden"),
    Opt("--suffix-draft", "entwurf", "Aus einer Wiederholung im bisherigen Text die nächsten Wörter vorhersagen.",
        "int", "engine", min=0, max=64, standard="3 (0 = nur Entwurfs-Ebene)", antwort="placement", familien=QWEN,
        ergebnis="längere oder kürzere Vorhersage aus Wiederholungen: knappe Abweichungen"),
    Opt("--lookup-chain", "entwurf", "Nach den Entwürfen der Ebene bis zu K Prompt-Nachschlage-Entwürfen anhängen.",
        "int", "engine", min=0, max=8, standard="0 = aus", antwort="placement", familien=QWEN,
        ergebnis="Ketten von Vorschlägen angehängt: knappe Abweichungen, messbar langsamer",
        ausserhalb="3 % bis 8,5 % langsamer (Strata: gemessen)."),
    Opt("--lookup-chain-min", "entwurf", "Die kürzeste Text-Wiederholung, die eine Kette verlängert.",
        "int", "engine", min=1, max=16, standard="3", antwort="placement", familien=QWEN, braucht=("lookup_chain",),
        ergebnis="ab welcher Wiederholung verlängert wird: knappe Abweichungen",
        herkunft="3 aus dem Hilfetext der Engine."),
    Opt("--draft", "entwurf", "Welcher Entwurf benutzt wird: die Modellebene (mtp), DFlash2 oder keins (off). "
        "Galt vorher nur der Config-Schlüssel „drafting“, steht dort also auch diese Einstellung.",
        "enum", "engine", werte=("mtp", "dflash2", "auto", "off"), standard="mtp", antwort="placement", familien=QWEN,
        backends=("cuda", "hip"),
        ergebnis="ein anderer Entwurf: gleiche Antwort, anderes Prüffenster"),
    Opt("--draft-model", "entwurf", "Das vorbereitete Paket für DFlash2.",
        "pfad", "engine", familien=QWEN, antwort="placement", braucht=("draft_dflash2",),
        ergebnis="die Paketdatei des anderen Entwurfs: knappe Abweichungen möglich"),
    Opt("--draft-cap", "entwurf", "Das breiteste Prüffenster mit DFlash2.",
        "int", "engine", min=0, max=16, standard="0 = nach Karte (8 auf Strix Halo und Blackwell ab 15 GiB)",
        herkunft="die Initialisierung 0 mit dem Vermerk „0 = by card class“ in src/program/generate.cpp:873.",
        antwort="placement",
        familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="das breiteste Prüffenster: knappe Abweichungen möglich"),
    Opt("--draft-conf", "entwurf", "Das Fenster enden lassen, wenn das Produkt der Auswahlwahrscheinlichkeiten unter diese Zahl fällt.",
        "zahl", "engine", min=0.0, max=1.0, standard="0.35 auf manchen Karten, sonst wie --spec-min-p",
        antwort="placement", familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="wann das Fenster endet: knappe Abweichungen möglich"),
    Opt("--draft-fallback", "entwurf", "Mit DFlash2: die Modellebene trotzdem als Rückhalt laden oder ganz weglassen.",
        "enum", "engine", werte=("none", "mtp"), standard="none", antwort="placement", familien=QWEN, braucht=("draft_dflash2",),
        ergebnis="die Modellebene als Rückhalt oder nicht: knappe Abweichungen möglich"),

    # ---------------------------------------------------------------- CPU-Arbeit
    Opt("--pool-workers", "cpu", "Wie viele CPU-Fäden Experten rechnen, die nicht auf der Karte stehen.",
        "int", "engine", min=0, max=256, antwort="exact", familien=QWEN,
        standard="0 = alle physischen Kerne außer dem Wirtsfaden",
        herkunft="die Initialisierung 0 mit dem Vermerk „0 = all physical cores minus the host's“ in src/program/generate.cpp:593.",
        ergebnis="mehr oder weniger CPU-Fäden: Antworten bleiben Bit für Bit gleich",
        ausserhalb="Mehr Fäden als die Engine selbst wählt, machte es 36 % langsamer (Strata: gemessen). Auf CPUs mit Performance- und Effizientkernen sind weniger oft schneller."),
    Opt("--pool-affinity", "cpu", "Die CPU-Fäden auf bestimmte Kerne legen.",
        "enum", "engine", werte=("auto", "p-cores", "none"), antwort="exact", familien=QWEN,
        ergebnis="die Fäden auf Kerne gelegt: Antworten bleiben Bit für Bit gleich",
        ausserhalb="auto und p-cores machten auf einem CPU mit Performance- und Effizientkernen die Antworten 47 % langsamer (Strata: gemessen)."),
    Opt("--pool-cores", "cpu", "Die Fäden genau auf diese logischen Prozessoren legen, zum Beispiel 2,4,6,8 oder 2-14:2.",
        "text", "engine", antwort="exact", familien=QWEN,
        ergebnis="welche Kerne rechnen: Antworten bleiben Bit für Bit gleich"),
    Opt("--pool-tasks", "cpu", "Wie viele Aufgaben ein Faden auf einmal bearbeitet.",
        "int", "engine", min=0, max=64, antwort="exact", familien=QWEN,
        standard="0 = die bisherige Regel", herkunft="die Initialisierung 0 mit dem Vermerk „0 keeps the existing policy“ in src/program/generate.cpp:594.",
        ergebnis="mehr Arbeit je Faden: Antworten bleiben Bit für Bit gleich"),
    Opt("--aux-cpus", "cpu", "Wie viele freie CPU-Kerne für Hilfsfäden benutzt werden dürfen.",
        "int", "engine", min=0, max=64, antwort="exact", familien=QWEN,
        ergebnis="wie viele Kerne für Hilfsfäden: Antworten bleiben Bit für Bit gleich"),
    Opt("--no-pool", "cpu", "Den CPU-Experten-Pool ganz weglassen (nur Karte).",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="ohne CPU-Experten: gleiche Antwort, deutlich langsamer",
        herkunft="Diagnose des Untergrenzen-Laufs; im normalen Betrieb langsam."),
    Opt("--host-core", "cpu", "Den Steuerfaden auf den ersten, letzten oder Schwestkern legen.",
        "enum", "engine", werte=("first", "last", "sibling"), antwort="exact", familien=QWEN,
        ergebnis="wo der Steuerfaden sitzt: Antworten bleiben Bit für Bit gleich"),
    Opt("--no-host-worker", "cpu", "Den Hilfsarbeiter des Hosts weglassen.",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="ein Hilfsarbeiter weniger: knappe Abweichungen möglich"),

    # ---------------------------------------------------------------- SSD und RAM-Schichten
    Opt("--mmap-experts", "dateien", "Die Experten aus einer Datei im Modellordner abbilden; der Datei-Cache hält, was die Karte nicht fasst.",
        "bool", "engine", antwort="placement", familien=ALLE,
        ergebnis="Experten über die Datei-Abbildung: knappe Abweichungen, deutlich langsamer",
        ausserhalb="Auf einer kleinen Karte kommt dann der Großteil von der SSD: deutlich langsamer (docs/DETAILS.md)."),
    Opt("--ple-io", "dateien", "Wie die n-Gramm-Tabelle gelesen wird: direkt von der SSD, über mmap oder komplett im Arbeitsspeicher.",
        "enum", "engine", werte=("direct", "mmap", "ram"), standard="direct", antwort="placement", familien=QWEN,
        ergebnis="wie die n-Gramm-Tabelle gelesen wird: knappe Abweichungen möglich",
        ausserhalb="ram und mmap brauchen die Tabelle im Speicher: auf einem specherarmen Rechner -61 % (Strata: gemessen)."),
    Opt("--ple-row-cache", "dateien", "Wie viele geholte Zeilen der n-Gramm-Tabelle gepuffert werden (je 90 Byte).",
        "int", "engine", min=0, max=8388608, standard="1048576 (0 = aus)", antwort="exact", familien=QWEN,
        ergebnis="nur die Zeilenzahl des Lesepuffers: Antworten bleiben Bit für Bit gleich"),
    Opt("--ple-inflight", "dateien", "Wie viele SSD-Lesungen gleichzeitig laufen.",
        "int", "engine", min=1, max=4096, standard="256", antwort="exact", familien=QWEN,
        ergebnis="wie viele Lesungen gleichzeitig: Antworten bleiben Bit für Bit gleich"),
    Opt("--no-ple-prefetch", "dateien", "Das Vorlesen der n-Gramm-Tabelle abschalten.",
        "bool", "engine", antwort="placement", familien=QWEN,
        ergebnis="kein Vorlesen der Tabelle: knappe Abweichungen möglich"),

    # ---------------------------------------------------------------- Zwischenspeicher
    Opt("--prompt-cache", "cache", "Wie viele Gesprächs-Standpunkte zwischen Anfragen gemerkt werden (je etwa 118 MB Arbeitsspeicher).",
        "int", "engine", min=0, max=64, standard="6 (0 = Prompt jedes Mal ganz lesen)", antwort="exact", familien=QWEN,
        ergebnis="mehr gemerkte Standpunkte: Antworten bleiben Bit für Bit gleich",
        ergebnis_lang="Der Zwischenspeicher überspringt das Lesen, nicht das Rechnen. Die Antwort bleibt Bit für Bit gleich; gemessen wird, wie schnell ein langer Prompt ankommt."),
    Opt("--prompt-cache-every", "cache", "Auch alle so vielen neuen Prompt-Wörter einen Standpunkt sichern.",
        "int", "engine", min=0, max=262144, standard="16384 (0 = aus)", antwort="exact", familien=QWEN, braucht=("prompt_cache",),
        ergebnis="in welchem Abstand gesichert wird: Antworten bleiben Bit für Bit gleich"),
    Opt("--prompt-cache-tail", "cache", "Einen zusätzlichen Standpunkt nahe am Ende des Prompts sichern.",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("prompt_cache", "prompt_cache_every", "eine_karte"),
        ergebnis="ein Standpunkt am Prompt-Ende: Antworten bleiben Bit für Bit gleich"),
    Opt("--prompt-cache-spread", "cache", "Die Standpunkte vom Gesprächsende aus dichter werdend verteilen statt nach Benutzung.",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("prompt_cache",),
        ergebnis="welche Standpunkte bleiben: Antworten bleiben Bit für Bit gleich"),
    Opt("--conversation-cache-mib", "cache", "Arbeitsspeicher (MiB), der für geparkte Gespräche benutzt werden darf.",
        "int", "engine", min=0, max=262144, standard="aus dem freien Speicher, bis 8192 (0 = aus)", antwort="exact", familien=QWEN,
        ergebnis="mehr geparkte Gespräche: Antworten bleiben Bit für Bit gleich"),
    Opt("--conversation-cache-slots", "cache", "Höchstens so viele Gespräche dürfen geparkt werden.",
        "int", "engine", min=0, max=64, standard="4", antwort="exact", familien=QWEN,
        ergebnis="wie viele Gespräche geparkt werden: Antworten bleiben Bit für Bit gleich"),
    Opt("--conversation-cache-min-tokens", "cache", "Nur Gespräche ab dieser Wortzahl parken.",
        "int", "engine", min=0, max=1048576, standard="0 = jedes", antwort="exact", familien=QWEN,
        ergebnis="ab welcher Länge geparkt wird: Antworten bleiben Bit für Bit gleich"),
    Opt("--conversation-cache-min-free-mib", "cache", "Erst ab so viel freiem Arbeitsspeicher parken oder sichern.",
        "int", "engine", min=0, max=262144, standard="2560", antwort="exact", familien=QWEN,
        ergebnis="ab wie viel freiem Speicher geparkt wird: Antworten bleiben Bit für Bit gleich"),
    Opt("--conversation-cache-park-gain", "cache", "Ein Gespräch erst parken, wenn es um so viele Wörter gewachsen ist.",
        "int", "engine", min=0, max=262144, standard="0 = jeden Umschwung", antwort="exact", familien=QWEN,
        ergebnis="wann geparkt wird: Antworten bleiben Bit für Bit gleich"),
    Opt("--memory-limit-mib", "cache", "Der Arbeitsspeicher (MiB), den dieser Container nutzen darf, wenn er seine echte Grenze nicht sieht.",
        "int", "engine", min=0, standard="0 = keine", antwort="neutral", familien=QWEN,
        ergebnis="nur die Speicher Grenze des Containers: auf die Antworten ohne Einfluss"),
    Opt("--session-min-free-mib", "cache", "Wie viel Platz auf der Festplatte eine Sicherung frei lassen muss.",
        "int", "engine", min=0, standard="4096 (0 = keine Prüfung)", antwort="neutral", familien=QWEN,
        ergebnis="nur die Prüfung des Platzbedarfs: auf die Antworten ohne Einfluss"),

    # ---------------------------------------------------------------- Mehrere Karten
    Opt("--layer-split", "karten", "Die Lagen über die Karten aufteilen: K oder K1,K2,... oder auto.",
        "text", "engine", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="Lagen auf zwei Karten verteilt: knappe Abweichungen möglich"),
    Opt("--gpu-roles", "karten", "Eine Rolle pro Karte: main, helper oder off.",
        "text", "engine", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="die Rollen der Karten: knappe Abweichungen möglich"),
    Opt("--gpus", "karten", "Welche Karten zusammen benutzt werden.",
        "pfadliste", "engine", antwort="neutral", familien=ALLE,
        ergebnis="welche Karten rechnen: auf die Antworten ohne Einfluss"),
    Opt("--gpu", "karten", "Welche Karte benutzt wird (Nummern aus nvidia-smi oder PCI).",
        "pfadliste", "engine", antwort="neutral", familien=QWEN,
        ergebnis="welche Karte rechnet: auf die Antworten ohne Einfluss"),
    Opt("--pipeline-windows", "karten", "Auf zwei Karten: die Prüffenster eines Gesprächs überlappen lassen (1 = Prompt, 2 = auch Antworten).",
        "int", "engine", min=-1, max=2, standard="-1 = die Engine entscheidet, auf AMD gfx12 ab zwei Stufen an",
        herkunft="die Initialisierung -1 in src/program/generate.cpp:849.", antwort="placement",
        familien=QWEN, braucht=("zwei_karten",),
        ergebnis="Prüffenster überlappen lassen: knappe Abweichungen möglich"),
    Opt("--trim-stage-weights", "karten", "Jede Karte lädt nur die dichten Gewichte ihrer eigenen Lagen.",
        "bool", "engine", antwort="exact", familien=QWEN, braucht=("layer_split",),
        ergebnis="jede Karte lädt nur ihre Lagen: Antworten bleiben Bit für Bit gleich"),
    Opt("--peer-device", "karten", "Die zweite Karte, von der Experten geholt werden.",
        "int", "engine", min=-1, max=8, antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        standard="-1 = keine zweite Karte", herkunft="die Initialisierung -1 in src/program/generate.cpp:648.",
        ergebnis="Experten von der zweiten Karte: knappe Abweichungen möglich"),
    Opt("--peer-reserve-mib", "karten", "Wie viel Grafikspeicher auf der zweiten Karte frei bleiben soll.",
        "int", "engine", min=0, standard="600", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="Rücklage auf der zweiten Karte: knappe Abweichungen möglich",
        herkunft="600 aus der Initialisierung der Engine (Quelltext)."),
    Opt("--peer-slots", "karten", "Wie viele Experten-Plätze die zweite Karte bekommt.",
        "int", "engine", min=0, standard="0 = was passt", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        herkunft="die Initialisierung 0 in src/program/generate.cpp:650.",
        ergebnis="wie viele Plätze auf der zweiten Karte: knappe Abweichungen möglich"),
    Opt("--peer-adapt-swaps", "karten", "Wie viele Austausche die zweite Karte pro Runde macht.",
        "int", "engine", min=-1, max=512, standard="-1 = wie --adapt-swaps", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        herkunft="die Initialisierung -1 in src/program/generate.cpp:651.",
        ergebnis="wie viel auf der zweiten Karte umgeschichtet wird: knappe Abweichungen möglich"),
    Opt("--peer-prefill-rows", "karten", "Wie viele Zeilen die zweite Karte beim Prompt-Lesen übernimmt.",
        "int", "engine", min=-1, antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        standard="-1 = die Engine teilt selbst ein", herkunft="die Initialisierung -1 in src/program/generate.cpp:654.",
        ergebnis="wie viele Zeilen die zweite Karte liest: knappe Abweichungen möglich"),
    Opt("--split-device", "karten", "Die Karte, auf die umgeschichtet wird.",
        "int", "engine", min=0, max=8, antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="die Karte der Umschichtung: knappe Abweichungen möglich"),
    Opt("--split-skip-if-fits", "karten", "Die Aufteilung überspringen, wenn alles auf eine Karte passt.",
        "bool", "engine", antwort="placement", familien=QWEN, braucht=("zwei_karten",),
        ergebnis="Aufteilung nur bei Bedarf: knappe Abweichungen möglich"),

    # ---------------------------------------------------------------- Server-Verhalten
    Opt("--port", "server", "Der Netzwerk-Port, an dem der Server zuhört.", "int", "server", min=1, max=65535, standard="8080",
        familien=ALLE, antwort="neutral",
        ergebnis="nur der Port: auf die Antworten ohne Einfluss"),
    Opt("--serve", "server", "Die Engine nimmt Anfragen über die Standardeingabe an, statt einmal zu antworten.",
        "bool", "engine", antwort="neutral", familien=ALLE, standard="an",
        herkunft="Wird vom Strata-Arbeiter gesetzt; nicht von Hand ändern.",
        ergebnis="nur die Anfrage-Annahme: auf die Antworten ohne Einfluss"),

    # ---------------------------------------------------------------- Diagnose und Experimente
    Opt("--deterministic", "entwickler", "Gleiche Eingabe und Einstellungen geben immer dieselbe Antwort.",
        "bool", "engine", antwort="exact", familien=QWEN,
        ergebnis="gleiche Eingabe gibt immer dieselbe Antwort",
        ergebnis_lang="Die Engine nimmt dann keine zeitabhängige Arbeit mehr an (jeder verfehlte Experte wird auf der Karte gerechnet). Die Antwort ist wiederholbar, das Tempo aber oft langsamer.",
        herkunft="Dann wird jeder verfehlte Experte auf der Karte gerechnet (--pcie-frac 1) und der Prompt nutzt keine CPU-Experten."),
    Opt("--greedy", "entwickler", "Immer das wahrscheinlichste Wort nehmen (Standard).", "bool", "engine",
        standard="an", herkunft="der Hilfetext der Engine nennt es „(the default)“, gelesen aus src/program/generate.cpp:498 und 955. Der Schalter gilt nur für den einzelnen Durchlauf ohne Server (dort Zeile 7895); bei Anfragen entscheidet der sampling-Schlüssel, ohne ihn antwortet die Engine gierig (15450).",
        familien=QWEN, antwort="neutral",
        ergebnis="gilt nur für einen einzelnen Durchlauf ohne Server: bei Anfragen sagen es die sampling-Schlüssel"),
    Opt("--seed", "entwickler", "Mit dieser Zufallsgrundlage sampling starten.", "int", "engine", min=0, familien=QWEN, antwort="neutral",
        standard="0 = keine Grundlage gesetzt",
        grundwert="bei Anfragen nimmt die Engine die aktuelle Zeit",
        ergebnis="gilt nur für einen einzelnen Durchlauf ohne Server: bei Anfragen entscheidet der sampling-Schlüssel",
        ergebnis_lang="Ohne Grundlage wählt die Engine zufällig. Der Schalter wirkt im einzelnen Durchlauf (src/program/generate.cpp:7896); bei einer Anfrage steht er nicht zur Verfügung — dort nimmt die Engine ohne `seed` die aktuelle Zeit als Grundlage (15454).",
        herkunft="Der Schalter setzt zugleich die Gierigkeit ab (2996: „o.greedy = false“). Für Anfragen gilt der sampling-Schlüssel dieser Anfrage."),
    Opt("--stats", "entwickler", "Die Aufschlüsselung pro Stufe ausgeben.", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="nur Ausgeben von Zahlen: auf die Antworten ohne Einfluss"),
    Opt("--stage-timing", "entwickler", "Kernel-Anteile pro Stufe (kein Zeitprofil).", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="nur Ausgeben von Anteilen: auf die Antworten ohne Einfluss"),
    Opt("--gpu-only-full", "entwickler", "Nur die GPU-Arbeit aller Lagen messen: die Untergrenze pro Wort.",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="misst die Untergrenze: eine reguläre Antwort gibt es dabei nicht"),
    Opt("--graph-only", "entwickler", "Nur die vorderen Graphen aller Lagen abspielen (nicht die Untergrenze).",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="spielt nur Graphen ab: eine reguläre Antwort gibt es dabei nicht"),
    Opt("--sync-every-layer", "entwickler", "Nach jeder Lage synchronisieren (Fehlersuche).", "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="synchronisiert nach jeder Lage: Antworten bleiben gleich, viel langsamer"),
    Opt("--no-capture", "entwickler", "Die Lagen direkt ablaufen lassen statt Graphen wiederzuverwenden.",
        "bool", "engine", familien=QWEN, antwort="neutral",
        ergebnis="Lagen laufen direkt statt aus Graphen: Antworten bleiben gleich, langsamer"),

    # -------------------------------------------------- NemoChonk: die allgemein gueltigen Schalter
    # Die Namen stehen wörtlich in strata_control/nemochonk_fit.py (PACK_ENGINE_FLAGS und
    # ENGINE_FLAGS) und in nemochonk_family.py; die Zahlen sind dort abgelesen, nicht gemessen.
    Opt("--ctx", "kontext", "Wie viel Text auf einmal im Kopf steht.",
        "int", "engine", werte=("4096", "8192", "16384", "32768", "65536", "131072",
                                "262144", "524288", "1048576"),
        min=4096, max=1048576, standard="131072", antwort="neutral", familien=NEMO,
        ergebnis="mehr Text im Kopf: Antworten bleiben gleich, der Speicher wächst",
        herkunft="CONTEXTS und MAX_CONTEXT in strata_control/nemochonk_family.py:86-87."),
    Opt("drafting", "entwurf", "Die Ziehung der nächsten Wörter an oder aus.",
        "enums", "engine", werte=("auto", "mtp", "off"),
        standard="auto", antwort="neutral", familien=NEMO,
        ergebnis="die Ziehung prüft mit: Antworten bleiben Wort für Wort gleich",
        ergebnis_lang="Das Paket schreibt: die greedy Ausgabe bleibt Wort für Wort dieselbe, ob gezogen wird oder nicht. Gemessen ist sie auf dieser Karte nicht; Strata meldet für dieses Modell einen Verlust (RTX PRO 6000: 131,6 -> 109,6 tok/s).",
        grundwert="auto: an nur auf den Karten, die das Ziehen gewinnen (nemochonk_family.py:245-260), sonst aus",
        herkunft="Der Config-Schlüssel drafting mit den Wörtern auto|mtp|off (strata_control/drafting.py:6); die Familie nennt ihn in nemochonk_family.py:245-283."),
    Opt("--mtp-depth", "entwurf", "Wie viele Wörter die Ziehung auf einmal vorrät.",
        "int", "engine", min=1, max=5, standard="2", antwort="neutral", familien=NEMO,
        ergebnis="mehr Vorrat pro Zug: Antworten bleiben gleich",
        grundwert="2, wie das Control schreibt; die Engine selbst nimmt 3",
        herkunft="DEFAULT_MTP_DEPTH in strata_control/nemochonk_fit.py:34."),
    Opt("--kv", "kontext", "Wie der Gesprächsspeicher gerechnet wird.",
        "enums", "engine", werte=("bf16", "q8_0", "q4_0"), standard="bf16", antwort="placement",
        familien=NEMO, ergebnis="ein anderes Format des Gesprächsspeichers: knappe Abweichungen möglich",
        herkunft="KV_FORMATS in strata_control/nemochonk_family.py:124; die Bytes je Wort stehen in nemochonk_fit.py:60."),
    Opt("--elastic", "kontext", "Der Gesprächsspeicher wird in Stücken verwaltet und darf während des Laufes zurückgehen.",
        "bool", "engine", antwort="neutral", familien=NEMO,
        ergebnis="nur die Speicherverwaltung: Antworten bleiben unverändert",
        herkunft="der Schalter --elastic in strata_control/nemochonk_fit.py:80."),
    Opt("--prefix-cache", "cache", "Gelesene Prompt-Präfixe für den Prefix-Cache wiederverwenden.",
        "enums", "engine", werte=("0", "1"), standard="1", antwort="neutral", familien=NEMO,
        ergebnis="nur der Prefix-Cache wird konfiguriert; keine gemessene Tempo- oder Antwortwirkung",
        ergebnis_lang="Prefix-Cache wiederverwendet gelesene Prompt-Präfixe. Er ist kein frei dimensionierbarer RAM-Cache für mehrere vollständige Konversationen.",
        herkunft="vom Nutzer geliefertes Cache-Material: --prefix-cache 0|1; für diesen Lauf --prefix-cache 1."),
    Opt("--max-ckpts", "cache", "Die Checkpoint-Anzahl für den Prefix-Cache.",
        "int", "engine", standard="12", antwort="neutral", familien=NEMO,
        ergebnis="nur der Prefix-Cache wird konfiguriert; keine gemessene Tempo- oder Antwortwirkung",
        ergebnis_lang="Die Zahl wird aus dem Cache-Material übernommen. Ein Wertebereich ist nicht belegt und wird daher nicht erfunden.",
        herkunft="vom Nutzer geliefertes Cache-Material: --max-ckpts 12."),
    Opt("--vram-gib", "vram", "Wie viel Grafikspeicher die Engine für die Experten braucht.",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="mehr Experten auf der Karte: knappe Abweichungen möglich",
        herkunft="der Schalter --vram-gib in strata_control/nemochonk_fit.py:154."),
    Opt("--ram-gib", "dateien", "Wie viel Arbeitsspeicher die Engine für die Experten braucht.",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="mehr Experten im Arbeitsspeicher: knappe Abweichungen möglich",
        herkunft="der Schalter --ram-gib in strata_control/nemochonk_fit.py:154."),
    Opt("--cpu-threads", "cpu", "Wie viele Threads der Prozessor für die Arbeit der Engine bekommt.",
        "int", "engine", min=1, antwort="neutral", familien=NEMO,
        ergebnis="mehr Threads: Antworten bleiben gleich",
        herkunft="der Schalter --cpu-threads in strata_control/nemochonk_fit.py:82."),
    Opt("--vision", "modell", "Die Datei, die das Modell Bilder lesen lässt.",
        "pfad", "engine", antwort="neutral", familien=NEMO,
        ergebnis="ein Bildpaket dazu: Antworten bleiben gleich",
        herkunft="der Schalter --vision in strata_control/nemochonk_fit.py:153."),
    Opt("--vision-mode", "modell", "Auf welchem Rechner das Bildpaket arbeitet.",
        "enums", "engine", werte=("cpu", "gpu"), standard="gpu", antwort="neutral", familien=NEMO,
        ergebnis="das Bild arbeitet auf der Karte oder auf dem Rechner: Antworten bleiben gleich",
        herkunft="--vision gpu|cpu in strata_control/nemochonk_family.py:468; die Standvorgabe ist gpu."),
    Opt("--chunk", "kontext", "Wie viele Wörter auf einmal gelesen werden (Prefill-Schritt).",
        "int", "engine", min=1, antwort="neutral", familien=NEMO,
        ergebnis="ein anderer Schritt: Antworten bleiben gleich, Speicher und Tempo können sich ändern",
        ergebnis_lang="Ein größerer Schritt rechnet am Stück und braucht mehr Grafikspeicher, ein kleinerer lässt mehr Platz für den Experten-Puffer. Bei knappem Speicher klemmt die Engine den Schritt von selbst kleiner, um den Experten-Puffer zu halten (gemeldet als „clamping prefill chunk Tmax … to preserve expert pool headroom“).",
        grundwert="die Engine plant den Schritt selbst; große Kontexte werden automatisch geklemmt",
        herkunft="--chunk in der Flag-Zuordnung von strata_control/nemochonk_fit.py:80; usage-Zeile in serve/nemochonk_kind.py:10."),
    Opt("--promote", "vram", "Wie die Engine ihre Experten zwischen Grafik- und Arbeitsspeicher verschiebt (Promotion).",
        "int", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="mehr verschobene Experten: knappe Abweichungen möglich",
        ergebnis_lang="Die Engine hebt oft gebrauchte Experten auf die Karte und wirft selten gebrauchte zurück in den Arbeitsspeicher. Die Zahl steuert dieses Nachschieben; die genaue Bedeutung der Zahl ist im vorliegenden Quelltext nicht ausgeschrieben.",
        grundwert="3 (strata_control/nemochonk_fit.py:199; 0 auf Karten ohne getrennten Speicher: fit.py:605)",
        herkunft="--promote in der Flag-Zuordnung von strata_control/nemochonk_fit.py:80; Vorgabe in fit.py:199. "
                 "Die genaue Zahl-Bedeutung ist hier nicht belegt (nc_main.cpp liegt nicht als Quelltext vor)."),
    Opt("--kv-init", "kontext", "Der Gesprächsspeicher startet mit so vielen Wörtern und wächst bei Bedarf bis zum Kontext.",
        "int", "engine", min=0, antwort="neutral", familien=NEMO,
        ergebnis="nur die Anfangsgröße: Antworten bleiben unverändert",
        ergebnis_lang="Mit wachsendem Gesprächsspeicher (--elastic) holt sich die Engine erst diese Anfangsgröße und wächst dann bis zum Kontext. Eine kleinere Anfangsgröße lässt mehr Platz für den Experten-Puffer beim Start.",
        grundwert="16 384 (ELASTIC_KV_INIT_CTX in strata_control/nemochonk_fit.py:55)",
        herkunft="--kv-init in der Flag-Zuordnung von strata_control/nemochonk_fit.py:80; "
                 "ELASTIC_KV_INIT_CTX = 16_384 samt Kommentar in fit.py:55."),
    Opt("--lookup", "entwurf", "Wörter aus einer Wiederholung im Text direkt übernehmen (Lookup-Decoding).",
        "int", "engine", min=0, antwort="exact", familien=NEMO,
        ergebnis="Wiederholtes direkt genommen: Antworten bleiben Bit für Bit gleich",
        ergebnis_lang="Die Engine nimmt Teile, die schon genau so im Text standen, und prüft sie nur nach. Das spart Rechenzeit bei Wiederholungen. Die Zahl gibt an, ab wann bzw. wie weit gesucht wird; die genaue Bedeutung ist im vorliegenden Quelltext nicht ausgeschrieben.",
        grundwert="0 = aus (nur ein Wert > 0 wird gesetzt, strata_control/nemochonk_fit.py:229)",
        herkunft="--lookup in der Flag-Zuordnung von strata_control/nemochonk_fit.py:80; nur > 0 gesetzt in fit.py:229. "
                 "Die genaue Zahl-Bedeutung ist hier nicht belegt (nc_main.cpp liegt nicht als Quelltext vor)."),
    Opt("--overlap", "cpu", "Das Nachladen der Experten mit der Rechnung überlappen lassen (an) oder nicht (aus).",
        "bool", "engine", antwort="neutral", familien=NEMO,
        ergebnis="nur die Zeitplanung: Antworten bleiben unverändert",
        ergebnis_lang="Ein Modell auf einer Karte, das seine Experten aus dem Arbeitsspeicher nachlädt, kann das Nachladen mit der Rechnung überlappen. Antworten bleiben gleich; das Tempo kann steigen.",
        herkunft="„Single-GPU + Host RAM MoE overlap“ in strata_control/nemochonk_fit.py:263; "
                 "usage-Zeile --overlap 0|1 in serve/nemochonk_kind.py:11."),
    Opt("--cuda-graph", "entwurf", "CUDA Graphs verwenden (an) oder nicht (aus).",
        "bool", "engine", antwort="exact", familien=NEMO,
        ergebnis="nur der Rechenpfad: Antworten bleiben Bit für Bit gleich",
        ergebnis_lang="CUDA Graphs fassen Rechenschritte zu einem Ablauf zusammen und sparen Startkosten. Die Engine stellt für dieses Modell Graphen bis 8 gleichzeitigen Anfragen ein (im ARCH-Eintrag gemeldet).",
        herkunft="usage-Zeile --cuda-graph 0|1 in serve/nemochonk_kind.py:12; die Einstellung der Engine steht im ARCH-Eintrag der Engine-Protokolle."),
    Opt("--vram-experts-gb", "vram", "Wie viel Grafikspeicher die Experten höchstens bekommen dürfen.",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="mehr Experten auf der Karte: knappe Abweichungen möglich",
        ergebnis_lang="Diese Obergrenze teilt den Experten explizit zu, während --vram-gib den ganzen Rahmen vorgibt. Ein gemessener Tempogewinn ist hier an Speicher gebunden: zu wenig Platz lässt den Experten-Puffer klein werden, bis die Engine abbricht.",
        herkunft="--vram-experts-gb in der Flag-Zuordnung von strata_control/nemochonk_fit.py:82; "
                 "usage-Zeile --vram-experts-gb F in serve/nemochonk_kind.py:11."),
    Opt("--vram-reserve-gb", "vram", "Wie viel Grafikspeicher für andere Programme frei gehalten wird.",
        "zahl", "engine", min=0, antwort="placement", familien=NEMO,
        ergebnis="mehr Reserve für andere: knappe Abweichungen möglich",
        ergebnis_lang="Das ist die eigene Angabe „Grafikspeicher für andere Anwendungen“. Nur dieser Wert hält bei der Planung Grafikspeicher zurück; die Engine rechnet dann mit einem kleineren Rahmen (fit.py:457).",
        herkunft="--vram-reserve-gb in der Flag-Zuordnung von strata_control/nemochonk_fit.py:82; "
                 "Rückrechnung in strata_control/nemochonk_fit.py:457; ENGINE_FLAGS_GGUF_RESERVE in serve/nemochonk_kind.py:367."),
    Opt("--mtp-gguf", "entwurf", "Die Datei, die den Zieh-Kopf für die nächste Wortfolge liefert (GGUF).",
        "pfad", "engine", antwort="neutral", familien=NEMO,
        ergebnis="ein Ziehmodell dazu: Antworten bleiben gleich",
        ergebnis_lang="Das Ziehen der nächsten Wörter prüft greedy und spart Zeit. Diese Datei liefert den Kopf dafür; eine weitere Möglichkeit ist das DMTP5-Paket über --mtp-dir.",
        herkunft="„the file that supplies the MTP head: a GGUF (--mtp-gguf) or our DMTP5 pack shard (--mtp-dir)“ "
                 "in strata_control/nemochonk_fit.py:214; usage-Zeile --mtp-gguf PATH in serve/nemochonk_kind.py:11."),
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
    Opt("--max-context", "kontext", "Wie viel Text das Modell auf einmal behalten kann.", "int", "engine",
        min=1024, max=1048576, familien=("dsv41",), antwort="placement",
        ergebnis="mehr Platz für den Text: gleiche Rechnungen, mehr Speicher"),
    Opt("--dspark", "entwurf", "Der DSpark-Entwurf, der Wörter voraussagt (auto lädt ihn nur, wo er hilft).",
        "enum", "engine", werte=("auto", "on", "off", "none"), standard="auto", familien=("dsv41",), antwort="placement",
        ergebnis="der Entwurf an oder aus: gleiche Antwort, anderes Tempo"),
    Opt("--dspark-conf", "entwurf", "Wie sicher ein DSpark-Vorschlag sein muss, um benutzt zu werden.",
        "zahl", "engine", min=0.0, max=1.0, familien=("dsv41",), antwort="placement", braucht=("dspark_an",),
        ergebnis="wann ein Vorschlag bleibt: knappe Abweichungen möglich"),
    Opt("--dspark-block", "entwurf", "Wie viele Wörter DSpark in einem Durchgang höchstens rät.",
        "int", "engine", min=1, max=16, familien=("dsv41",), antwort="placement", braucht=("dspark_an",),
        ergebnis="mehr Wörter je Durchgang vorgeschlagen: knappe Abweichungen möglich"),
    Opt("--ssd-cache", "dateien", "Wie viel Arbeitsspeicher die meistgenutzten Experten hält, damit sie nicht von der SSD geholt werden.",
        "zahl", "engine", min=0, standard="teilt sich selbst ein", familien=("dsv41",), antwort="placement",
        ergebnis="weniger Experten im Arbeitsspeicher: knappe Abweichungen möglich"),
    Opt("--ssd-policy", "dateien", "Welche Experten der Arbeitsspeicher zuerst verdrängt.",
        "enum", "engine", werte=("lru", "lfu", "lfulru"), familien=("dsv41",), antwort="placement", braucht=("ssd_cache",),
        ergebnis="eine andere Verdrängungs-Regel: knappe Abweichungen möglich"),
    Opt("--prefill-chunk", "prompt", "Wie viele Prompt-Wörter auf einmal gelesen werden (der schnelle Prompt-Pfad).",
        "int", "engine", min=256, max=262144, familien=("dsv41",), antwort="placement",
        standard="ohne Angabe teilt die Engine die Blöcke selbst ein",
        herkunft="die Initialisierung 0 in src/program/generate.cpp:696; die Engine setzt den Wert danach je Lage neu.",
        ergebnis="die Blockgröße beim Lesen: knappe Abweichungen möglich"),
    Opt("--threads", "cpu", "Lange Prompts lagenweise über alle CPU-Fäden lesen.",
        "enum", "engine", werte=("on", "off"), familien=("dsv41",), antwort="placement",
        ergebnis="Prompts über alle Fäden gelesen: knappe Abweichungen möglich"),
    Opt("--cpu-threads", "cpu", "Wie viele CPU-Fäden die Experten rechnen, die die Karte nicht hält.",
        "int", "engine", min=0, max=256, familien=("dsv41",), antwort="exact",
        ergebnis="mehr oder weniger CPU-Fäden: Antworten bleiben Bit für Bit gleich"),
    Opt("--tp", "karten", "Jede Lage über so viele Karten teilen.",
        "int", "engine", min=1, max=8, familien=("dsv41",), antwort="placement", braucht=("zwei_karten",),
        ergebnis="Lagen über mehrere Karten geteilt: knappe Abweichungen möglich"),
    Opt("--reserve-mib", "vram", "Grafikspeicher (MiB), der für andere Programme frei bleibt.",
        "int", "engine", min=0, familien=("dsv41",), antwort="placement",
        ergebnis="weniger Platz für die Engine: knappe Abweichungen möglich"),
    Opt("--vram-experts", "vram", "Wie viele Experten im Grafikspeicher bleiben.",
        "zahl", "engine", min=0.0, max=1.0, familien=("dsv41",), antwort="placement",
        ergebnis="weniger Experten auf der Karte: knappe Abweichungen möglich"),
    Opt("--mmap-experts", "dateien", "Die Experten direkt aus den Modelldateien lesen.",
        "enum", "engine", werte=("auto", "on", "off"), standard="auto", familien=("dsv41",), antwort="placement",
        ergebnis="Experten aus der Datei gelesen: knappe Abweichungen möglich"),
    Opt("--no-expert-cache", "vram", "Die meistgenutzten Experten nicht im Grafikspeicher halten.",
        "bool", "engine", familien=("dsv41",), antwort="placement",
        ergebnis="kein Experten-Vorrat auf der Karte: knappe Abweichungen möglich"),
    Opt("--expert-profile", "vram", "Tabelle, welche Experten am häufigsten gebraucht werden.",
        "pfad", "engine", familien=("dsv41",), antwort="neutral",
        ergebnis="eine Lerntabelle als Datei: auf die Antworten ohne Einfluss"),
    Opt("--vision", "modell", "Das Modell darf Bilder lesen.", "bool", "engine", familien=ALLE, antwort="neutral",
        standard="nach Modellkarte", herkunft="das Setup setzt es aus der Modellkarte",
        braucht=("vision_programm",),
        ergebnis="nur das Bilder-Lesen an oder aus: auf Textantworten ohne Einfluss"),
    Opt("--verbose", "entwickler", "Mehr über das Tun der Engine ausgeben.", "bool", "engine", familien=ALLE, antwort="neutral",
        ergebnis="nur mehr Ausgabe: auf die Antworten ohne Einfluss"),
    Opt("--eos", "entwickler", "Das Token, das eine Antwort beendet (1 bei DeepSeek).", "int", "engine", familien=("dsv41",), antwort="neutral",
        ergebnis="nur das Ende-Token: auf die Antworten ohne Einfluss"),
)

# --------------------------------------------------------------------------- Laufzeit-Konfiguration (Keys)

CONFIG_OPTS: tuple[Opt, ...] = (
    # Die Regeln und Vorgaben dieser Gruppe stammen aus serve/runconfig.py (EDITABLE, Zeile 21 bis 43)
    # und serve/server.py. `regel` ist wörtlich übernommen, `vorschlag` ist der Messbereich des Tuners.
    Opt("sampling.temperature", "sampling", "Die Temperatur für Anfragen, die keine senden (0 = immer das wahrscheinlichste Wort).",
        "zahl", "live", min=0.0, max=2.0, regel="num>=0", vorschlag=(0.0, 1.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="ohne Angabe: 1,0 beim Denk-Modell, 0,7 sonst",
        grundwert="ohne Schlüssel im Server: gierig",
        ergebnis="macht die Wortwahl freier: zwei Anfragen können verschieden antworten",
        ergebnis_lang="Die Temperatur entscheidet mit, wie wahrscheinlich die gewählte Folge ist. Nahe 0 wird immer das wahrscheinlichste Wort genommen, höhere Werte wählen freier: zwei Anfragen können verschieden antworten, ein Tempogewinn sagt nichts über die Güte.",
        herkunft="Strata prüft nur „mindestens 0“; die Obergrenze 2 ist die übliche Spanne anderer Server. Vorgabe aus serve/runconfig.py. Der Server schickt die Sampling-Werte je Anfrage in der Anfragezeile (serve/server.py:1266); fehlt der Schlüssel, zählt der Engine-Grundwert (src/program/generate.cpp:13680, 15450)."),
    Opt("sampling.top_p", "sampling", "Die Wort-Auswahl für Anfragen ohne eigene Angabe.",
        "zahl", "live", max=1.0, regel="0<x<=1", vorschlag=(0.5, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="im Server nicht gesetzt",
        grundwert="1,0",
        ergebnis="die Auswahl wird enger oder weiter: die Antwort wird eine andere",
        ergebnis_lang="top_p kürzt die Wortliste nach Wahrscheinlichkeiten. Kleiner nimmt die Auswahl weniger Wörter in Frage, die Antwort fällt anders aus; ein Tempogewinn ist damit nicht bewertet.",
        herkunft="Regel „0<x<=1“ aus serve/runconfig.py: die Null ist dort nicht erlaubt. Der Grundwert 1,0 steht in src/program/generate.cpp:13680 (req_top_p); der Engine-Startwert 0,95 dort Zeile 501 gilt nur für einen einzelnen Durchlauf ohne Server."),
    Opt("sampling.top_k", "sampling", "Aus den so wahrscheinlichsten Wörtern wird ausgewählt.",
        "int", "live", min=1, max=64, regel="1..64", vorschlag=(5, 40), antwort="anders", familien=ALLE_FAMILIEN,
        standard="im Server nicht gesetzt",
        grundwert="20",
        ergebnis="weniger Wörter kommen in Frage: die Antwort wird eine andere",
        ergebnis_lang="top_k begrenzt die Zahl der Wörter, die überhaupt in Frage kommen. Kleiner macht die Auswahl enger, die Antwort fällt anders aus.",
        herkunft="Regel „1..64“ aus serve/runconfig.py. Der Grundwert 20 steht in src/program/generate.cpp:13681 (req_top_k, dazu der Vermerk „the sampled path REQUIRES top_k in 1..64“); der Engine-Startwert 20 dort Zeile 500 gilt nur für einen einzelnen Durchlauf ohne Server."),
    Opt("sampling.min_p", "sampling", "Wörter unter dieser relativen Wahrscheinlichkeit werden verworfen.",
        "zahl", "live", min=0.0, max=1.0, regel="0<=x<=1", vorschlag=(0.0, 0.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="im Server nicht gesetzt",
        grundwert="0,0",
        ergebnis="unwahrscheinliche Wörter werden verworfen: die Antwort wird eine andere",
        herkunft="Regel „0<=x<=1“ aus serve/runconfig.py. Der Grundwert 0,0 steht in src/program/generate.cpp:13683 (req_min_p)."),
    Opt("reasoning_budget_tokens", "sampling", "Das Denken jeder Anfrage auf so viele Wörter begrenzen (0 oder leer: kein Limit).",
        "int", "live", min=0, regel="int>=0", vorschlag=(0, 8192), antwort="laenger", familien=ALLE,
        standard="0 = kein Limit",
        ergebnis="mehr Denk-Wörter: längere Antwort, mehr Zeit",
        ergebnis_lang="Das Limit setzt eine Obergrenze fürs Nachdenken. Mehr Wörter kosten Zeit und bringen meist eine gründlichere Antwort; ein gemessener Tempogewinn ist hier ein Verlust an Antwortzeit.",
        herkunft="Regel „int>=0“ aus serve/runconfig.py; 0 oder weniger heißt „kein Limit“. Dieselbe Zahl darf die "
                     "Anfrage nennen, und die Anfrage gewinnt (serve/server.py:5187 `reasoning_budget`); die Messung "
                     "der Testanfragen nennt sie immer (messung.py)."),
    Opt("reasoning_effort", "sampling", "Wie viel das Modell nachdenkt, wenn die Anfrage nichts sagt.",
        "enum", "live", werte=("none", "low", "medium", "high", "xhigh"), antwort="laenger", familien=ALLE,
        legacy=True,
        standard="das Modell denkt, wie seine Karte es vorgibt",
        ergebnis="von none auf high: längere, gründlichere Antwort, mehr Zeit",
        ergebnis_lang="Mehr Aufwand lässt das Modell länger nachdenken. Die Antwort wird in der Regel genauer und sicherer, die Antwortzeit steigt deutlich. Ein gemessener Tempogewinn ist hier ein Verlust an Antwortzeit.",
        herkunft="Der Schlüssel steht oben in der Lauf-Config (serve/server.py:10529); dieselben Werte dürfen auch "
                     "in der Anfrage stehen, und die Anfrage gewinnt (serve/server_parts/http_api.py::clean_shared_defaults, "
                     "serve/qwen4_dialect.py). xhigh nimmt Strata im eigenen Benchmark dieser Familie "
                     "(strata_cli/bench_standard.py:55); für Qwen4-35B-A3B erlaubt der Server xhigh als Vorgabe."),
    Opt("effort_position", "sampling", "Wo ein nicht standardmäßiger Denk-Aufwand hintommt: an den Anfang (Standard) oder ans Ende (behält den Zwischenspeicher, wenn er wechselt).",
        "enum", "server", werte=("start", "end"), standard="start", antwort="laenger", familien=ALLE,
        ergebnis="die Antwort bleibt dieselbe: nur der Zwischenspeicher bleibt beim Wechsel erhalten",
        ergebnis_lang="Die Position ändert nur, wo der Aufwand im Gespräch steht. Die Antwort bleibt gleich; bei einem Wechsel des Aufwands bleibt der Zwischenspeicher erhalten, was den nächsten Prompt billiger macht.",
        herkunft="enum-Werte und Vorgabe „start“ aus serve/runconfig.py."),
    Opt("anthropic_thinking", "sampling", "Anthropic-Anfragen ohne Bitte ums Denken: denken wie das Modell oder nicht.",
        "enum", "server", werte=("model", "on_request"), standard="model", antwort="laenger", familien=ALLE,
        ergebnis="an oder aus denken: die Antwort wird länger oder kürzer",
        ergebnis_lang="Ohne Bitte ums Denken entscheidet dieser Schlüssel. `model` lässt das Modell denken wie sonst auch, `on_request` nicht: die Antwort wird kürzer und weniger gründlich.",
        herkunft="Die Vorgabe `model` steht in serve/server.py (anthropic_think_unasked = True)."),
    Opt("fit_max_tokens", "server", "Ein max_tokens, das nicht in den Kontext passt, verkürzen (an) statt mit Fehler antworten (aus).",
        "bool", "server", standard="an", antwort="neutral", familien=ALLE,
        ergebnis="nur die Antwortlänge wird angepasst: auf die Antwort selbst ohne Einfluss",
        herkunft="„on by default“ aus serve/runconfig.py."),
    Opt("idle_unload_s", "server", "Das Modell nach so vielen Sekunden ohne Anfragen entladen (0 oder leer: nie).",
        "zahl", "server", min=0, regel="num>=0", vorschlag=(0, 600), antwort="neutral", familien=ALLE,
        standard="0 = nie",
        ergebnis="nur Entladen und Neuladen: auf die Antworten ohne Einfluss",
        herkunft="0 in serve/server.py (idle_unload_s = 0)."),
    Opt("min_free_vram_mib", "server", "Ein entladenes Modell nur wieder laden, wenn so viel Grafikspeicher frei ist.",
        "int", "server", min=0, vorschlag=(0, 8192), antwort="neutral", familien=ALLE,
        standard="0 = keine Prüfung",
        ergebnis="nur die Lade-Bedingung: auf die Antworten ohne Einfluss",
        herkunft="0 in serve/server.py (min_free_vram_mib = 0); nicht in der EDITABLE-Liste."),
    Opt("mtp", "entwurf", "Die Entwurfs-Ebene benutzen; aus startet die Engine ohne sie (etwa 1 GiB weniger Grafikspeicher, langsamere Wörter pro Sekunde).",
        "bool", "server", standard="wie installiert", antwort="placement", familien=QWEN,
        ergebnis="die Ebene an oder aus: gleiche Antwort, anderes Tempo",
        ergebnis_lang="Die Entwurfs-Ebene schlägt Wörter vor, die echte Prüfung bestätigt. Aus spart etwa 1 GiB Grafikspeicher und kostet Wörter pro Sekunde; die Antwort bleibt in der Regel gleich.",
        herkunft="„empty or on: as installed“ aus serve/runconfig.py."),
    Opt("drafting", "entwurf", "Welche Entwurfs-Ebene die Engine beim Start bekommt: Auto, die Modellebene "
        "(MTP), DFlash2 oder aus. Das ist der Schalter, aus dem Control die Engine-Flags --draft, "
        "--draft-model und --draft-fallback baut.",
        "enum", "server", werte=("auto", "mtp", "dflash2", "off"), standard="auto", antwort="placement",
        familien=QWEN,
        ergebnis="ein anderer Entwurf: gleiche Antwort, anderes Tempo und anderer Grafikspeicher",
        ergebnis_lang="Aus meint nur die Entwurfs-Ebene: das Nachschauen im Text (--spec) bleibt. Der "
                      "Entwurf kostet Grafikspeicher — 715 MiB (DFlash2 selq4), 890 MiB (DFlash2), "
                      "1082 MiB (MTP), 0 MiB (aus).",
        herkunft="MODES, LABELS und DRAFTER_MIB in strata_control/drafting.py der installierten Fassung; "
                 "„off: no draft layer and no DFlash2 (the same as \\\"mtp\\\": false: the engine still looks "
                 "ahead in the text with --spec)“ ebenda, Zeile 15."),
    Opt("lazy_load", "server", "Starten, ohne das Modell zu laden; die erste Anfrage lädt es (nur Text).",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="aus",
        ergebnis="nur der Zeitpunkt des Ladens: auf die Antworten ohne Einfluss",
        herkunft="bool-Schlüssel in serve/runconfig.py; fehlt der Schlüssel in der Lauf-Config, ist er aus."),
    Opt("engine_silence_s", "server", "Eine Anfrage beenden, wenn die Engine so lange nichts sagt.",
        "zahl", "server", min=0, regel="num>=0", vorschlag=(60, 600), standard="300", antwort="neutral", familien=ALLE,
        ergebnis="nur die Frist für eine Antwort: auf die Antworten ohne Einfluss",
        herkunft="„default 300 s, 0 = wait“ aus serve/runconfig.py."),
    Opt("api_monitor", "server", "Die letzten 100 Anfragen im Speicher behalten, damit die Seite sie zeigt.",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="aus",
        ergebnis="nur das Merken der letzten Anfragen: auf die Antworten ohne Einfluss",
        herkunft="aus in serve/server.py (api_monitor = False)."),
    Opt("open_browser", "server", "Die Chat-Seite im Browser öffnen, wenn das Modell bereit ist.",
        "bool", "server", antwort="neutral", familien=ALLE,
        standard="aus",
        ergebnis="nur das Öffnen des Browsers: auf die Antworten ohne Einfluss",
        herkunft="bool-Schlüssel in serve/runconfig.py; fehlt der Schlüssel, ist er aus."),
    Opt("aliases", "server", "Weitere Modellnamen, die der Server nennt und beantwortet.",
        "text", "server", antwort="neutral", familien=ALLE,
        standard="keine",
        ergebnis="nur die Namen, die der Server nennt: auf die Antworten ohne Einfluss",
        herkunft="„names“ aus serve/runconfig.py: eine durch Kommer getrennte Liste."),
    Opt("vram_reserve_mib", "vram", "Grafikspeicher (MiB), den die Engine für andere Programme frei lässt.",
        "int", "server", min=0, standard="700", antwort="placement", familien=ALLE,
        ergebnis="weniger Platz für die Engine: knappe Abweichungen möglich",
        herkunft="Schreibt --vram-reserve-mib in die Engine-Argumente; Engine-Standard 700 (serve/runconfig.py)."),
)

# --------------------------------------------------------------------------- pro Anfrage

REQUEST_OPTS: tuple[Opt, ...] = (
    Opt("temperature", "sampling", "Wie frei die Wortwahl ist (0 = immer das wahrscheinlichste Wort).",
        "zahl", "anfrage", min=0.0, max=2.0, vorschlag=(0.0, 1.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="die Standtemperatur des Servers",
        grundwert="ohne Schlüssel im Server: gierig",
        ergebnis="macht die Wortwahl freier: zwei Anfragen können verschieden antworten",
        ergebnis_lang="Die Temperatur entscheidet mit, wie wahrscheinlich die gewählte Folge ist. Nahe 0 wird immer das wahrscheinlichste Wort genommen, höhere Werte wählen freier: zwei Anfragen antworten verschieden, ein Tempogewinn sagt nichts über die Güte.",
        herkunft="Fehlt die Angabe in der Anfrage, nimmt der Server die Temperatur aus der Laufzeit-Konfiguration (sampling.temperature), sonst die Standvorgabe der Modellkarte."),
    Opt("top_p", "sampling", "Kumulierte Wahrscheinlichkeitsschwelle der Auswahl.",
        "zahl", "anfrage", max=1.0, vorschlag=(0.5, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="die Standvorgabe des Servers",
        grundwert="sonst 1,0",
        ergebnis="die Auswahl wird enger oder weiter: die Antwort wird eine andere",
        herkunft="Fehlt die Angabe in der Anfrage, nimmt der Server den Wert aus der Laufzeit-Konfiguration (sampling.top_p), sonst den Engine-Grundwert 1,0 (src/program/generate.cpp:13680)."),
    Opt("top_k", "sampling", "Aus den wahrscheinlichsten k Wörtern auswählen.",
        "int", "anfrage", min=1, max=64, vorschlag=(5, 40), antwort="anders", familien=ALLE_FAMILIEN,
        standard="die Standvorgabe des Servers",
        grundwert="sonst 20",
        ergebnis="weniger Wörter kommen in Frage: die Antwort wird eine andere",
        herkunft="Fehlt die Angabe in der Anfrage, nimmt der Server den Wert aus der Laufzeit-Konfiguration (sampling.top_k), sonst den Engine-Grundwert 20 (src/program/generate.cpp:13681)."),
    Opt("min_p", "sampling", "Wörter unter dieser relativen Wahrscheinlichkeit verwerfen.",
        "zahl", "anfrage", min=0.0, max=1.0, vorschlag=(0.0, 0.5), antwort="anders", familien=ALLE_FAMILIEN,
        standard="die Standvorgabe des Servers",
        grundwert="sonst 0,0",
        ergebnis="unwahrscheinliche Wörter werden verworfen: die Antwort wird eine andere",
        herkunft="Fehlt die Angabe in der Anfrage, nimmt der Server den Wert aus der Laufzeit-Konfiguration (sampling.min_p), sonst den Engine-Grundwert 0,0 (src/program/generate.cpp:13683)."),
    Opt("seed", "sampling", "Zufallsgrundlage dieser Anfrage (gleiche Grundlage = gleiche Antwort).",
        "int", "anfrage", min=1, vorschlag=(1, 8), antwort="nonrepeatable", familien=ALLE_FAMILIEN,
        standard="die Engine wählt ohne Angabe zufällig",
        grundwert="die aktuelle Zeit (jede Anfrage eine andere Grundlage)",
        ergebnis="mit derselben Grundlage dieselbe Antwort",
        ergebnis_lang="Ohne Grundlage wählt die Engine zufällig, zwei Anfragen antworten verschieden. Mit Grundlage sind beide wiederholbar, und ein Vergleich zweier Einstellungen braucht keine Wiederholungen.",
        herkunft="Ohne `seed` nimmt die Engine die aktuelle Zeit der Anfrage (src/program/generate.cpp:15454). Der Engine-Schalter `--seed` wirkt nur im einzelnen Durchlauf ohne Server (7896)."),
    Opt("max_tokens", "server", "Höchstens so viele Wörter als Antwort.",
        "int", "anfrage", min=1, vorschlag=(64, 2048), antwort="laenger", familien=ALLE_FAMILIEN,
        standard="bis zum passenden Ende",
        ergebnis="eine Obergrenze der Antwortlänge: gleiche Antwort, kürzer abgeschnitten",
        ergebnis_lang="Das Limit schneidet lange Antworten ab, es ändert nichts an der Berechnung. Für eine Messung ist es nur sinnvoll, wenn die Antwort sonst gegen die Grenze läuft."),
    Opt("repetition_penalty", "sampling", "Wiederholungen bestrafen.",
        "zahl", "anfrage", min=0.0, max=3.0, vorschlag=(1.0, 1.3), antwort="anders", familien=ALLE_FAMILIEN,
        standard="1 = keine Bestrafung",
        ergebnis="Wiederholungen werden bestraft: die Antwort wird eine andere"),
    Opt("presence_penalty", "sampling", "Jedes bereits benutzte Wort bestrafen.",
        "zahl", "anfrage", min=-2.0, max=2.0, vorschlag=(0.0, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="0 = keine Bestrafung",
        ergebnis="benutzte Wörter werden bestraft: die Antwort wird eine andere"),
    Opt("frequency_penalty", "sampling", "Bestrafung nach der Häufigkeit der Benutzung.",
        "zahl", "anfrage", min=-2.0, max=2.0, vorschlag=(0.0, 1.0), antwort="anders", familien=ALLE_FAMILIEN,
        standard="0 = keine Bestrafung",
        ergebnis="nach Häufigkeit bestraft: die Antwort wird eine andere"),
    Opt("reasoning_effort", "sampling", "Wie viel diese Anfrage nachdenkt.",
        "enum", "anfrage", werte=("none", "low", "medium", "high"), antwort="laenger", familien=ALLE,
        legacy=True,
        standard="die Standvorgabe des Servers",
        ergebnis="von none auf high: längere, gründlichere Antwort, mehr Zeit",
        ergebnis_lang="Mehr Aufwand lässt die Anfrage länger nachdenken. Die Antwort wird in der Regel genauer, die Antwortzeit steigt deutlich. Ein gemessener Tempogewinn ist hier ein Verlust an Antwortzeit."),
    Opt("draft", "entwurf", "Für diese Anfrage den Entwurf wählen: mtp oder dflash2 (braucht --draft auto).",
        "enum", "anfrage", werte=("mtp", "dflash2"), familien=QWEN, antwort="placement", braucht=("draft_auto",),
        ergebnis="ein anderer Entwurf: gleiche Antwort, anderes Prüffenster"),
    Opt("cvec", "modell", "Für diese Anfrage den Regelungsvektor ein- oder ausschalten (braucht --control-vector).",
        "enum", "anfrage", werte=("0", "1"), familien=QWEN, antwort="anders", braucht=("control_vector",),
        ergebnis="der Regelungsvektor an oder aus: die Antwort wird eine andere",
        ergebnis_lang="Der Vektor greift in die Steuerung des Modells ein und verändert, was die Antwort sagt. Ob sie besser wird, sagt der Wert nicht; gemessen wird darüber der Unterschied."),
)

# --------------------------------------------------------------------------- Umgebungsvariablen

ENV_OPTS: tuple[Opt, ...] = (
    Opt("STRATA_KVA", "umgebung", "Lange Prompts schneller lesen, indem ein Teil der Arbeit angenähert wird. Antworten über lange Dokumente können Details verfehlen.",
        "enum", "engine", werte=("1", "off"), standard="aus", antwort="quality", familien=QWEN,
        ergebnis="ein Teil wird angenähert: schneller, Details können fehlen",
        ergebnis_lang="Das Annähern der Prompt-Arbeit setzt Genauigkeit gegen Tempo. Auf langen Dokumenten können Details der Antwort fehlen; ein gemessener Tempogewinn ist hier kein reiner Gewinn.",
        schalter="Faster long prompts"),
    Opt("STRATA_ROUTE_PRIOR", "umgebung", "Auf 12-GiB-NVIDIA-Karten die Teile des Modells bevorzugen, die schon auf der Karte liegen.",
        "enum", "engine", werte=("1", "0"), standard="an", antwort="placement", familien=QWEN, backends=("cuda",),
        ergebnis="eine andere Auswahl der Experten: knappe Abweichungen möglich",
        schalter="Faster answers on 12 GB NVIDIA cards"),
    Opt("STRATA_PCIE_FRAC_DEFAULT", "umgebung", "Die PCIe-Anteils-Einstellung für Radeon RX 9000 / AI PRO R9700.",
        "enum", "engine", werte=("new", "old"), standard="new", antwort="placement", familien=QWEN, backends=("hip",),
        ergebnis="ein anderer PCIe-Anteil: knappe Abweichungen möglich",
        schalter="Faster answers on Radeon RX 9000"),
    Opt("STRATA_DEFAULTS", "umgebung", "Jede in 0.2.7 neue Schnelligkeits-Einstellung wieder so wie in 0.2.6 starten (Fehlersuche).",
        "enum", "engine", werte=("026", "off"), standard="aus", antwort="placement", familien=QWEN,
        ergebnis="alle neuen Schalter zurück auf 0.2.6: knappe Abweichungen möglich"),
    Opt("STRATA_KV_GROW", "umgebung", "Der wachsende Gesprächsspeicher an (1) oder aus (0) — wie --kv-grow.",
        "enum", "engine", werte=("1", "0"), antwort="exact", familien=QWEN,
        standard="wie --kv-grow",
        ergebnis="der Speicher wächst mit oder nicht: Antworten bleiben Bit für Bit gleich"),
    Opt("STRATA_MEMORY_LIMIT_MIB", "cache", "Der Arbeitsspeicher (MiB), den dieser Container nutzen darf — wie --memory-limit-mib.",
        "int", "engine", min=0, familien=QWEN, antwort="neutral",
        standard="wie --memory-limit-mib",
        ergebnis="nur die Speicher Grenze: auf die Antworten ohne Einfluss"),
    Opt("STRATA_PIPELINE_AUTO", "karten", "Die Fenster-Überlappung auf zwei Karten: 0 aus, sonst die Zahl der Fenster.",
        "int", "engine", min=0, max=2, familien=QWEN, braucht=("zwei_karten",), antwort="placement",
        standard="die Zahl der Fenster nach Karte",
        ergebnis="Prüffenster überlappen: knappe Abweichungen möglich"),
    Opt("STRATA_COLD_OVERLAP", "dateien", "Experten, deren Seiten schon im Seiten-Cache liegen, direkt daraus rechnen (4 = an, 0 = aus).",
        "int", "engine", min=0, max=8, familien=QWEN, antwort="placement",
        standard="0 = aus",
        ergebnis="Seiten aus dem Cache gerechnet: knappe Abweichungen möglich",
        herkunft="docs/DETAILS.md, Linux-Datei-Schicht"),
    Opt("STRATA_IO_PREFETCH", "dateien", "Hilfsfäden lesen die noch nicht im Cache liegenden Experten und die vorhergesagten der nächsten Lagen vor (1 = an, 0 = aus).",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="placement",
        standard="an",
        ergebnis="Experten werden vorausgelesen: knappe Abweichungen möglich",
        herkunft="docs/DETAILS.md"),
    Opt("STRATA_IO_PREFETCH_DEPTH", "dateien", "Wie viele Lagen beim Vorlesen vorausgelesen werden.",
        "int", "engine", min=0, max=16, standard="2", familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        ergebnis="mehr Lagen vorausgelesen: knappe Abweichungen möglich",
        herkunft="2 aus der Initialisierung der Engine (Quelltext)."),
    Opt("STRATA_IO_PF_THREADS", "dateien", "Wie viele Fäden beim Vorlesen lesen.",
        "int", "engine", min=1, max=32, standard="8", familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        ergebnis="mehr Fäden beim Lesen: knappe Abweichungen möglich",
        herkunft="8 aus der Initialisierung der Engine (Quelltext)."),
    Opt("STRATA_IO_PF_GATE", "dateien", "Das Vorlesen alle 16 Decode-Fenster neu bewerten (1 = an, 0 = aus).",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="placement", braucht=("io_prefetch",),
        standard="an",
        ergebnis="das Vorlesen wird neu bewertet: knappe Abweichungen möglich"),
    Opt("STRATA_DETERMINISTIC", "entwickler", "Gleiche Eingabe gibt immer dieselbe Antwort (1 = an).",
        "enum", "engine", werte=("1", "0"), familien=QWEN, antwort="exact",
        standard="aus",
        ergebnis="gleiche Eingabe gibt immer dieselbe Antwort"),
    Opt("STRATA_SH_STREAM", "entwickler", "Strom-Verwaltung der geteilten Gewichte.",
        "enum", "engine", werte=("1", "0"), familien=QWEN, backends=("hip",), antwort="placement",
        standard="aus",
        ergebnis="eine andere Verwaltung der Gewichte: knappe Abweichungen möglich",
        ausserhalb="Halbiert die Antwortgeschwindigkeit auf gfx12-Karten; mit KV-Streaming unter Windows brachte es den Absturz der ersten Anfrage (#3895) (Strata: gemessen)."),
    Opt("STRATA_RDNA2_SGEMM", "entwickler", "Welche SGEMM-Variante auf älteren Radeon-Karten benutzt wird.",
        "enum", "engine", werte=("all", "off"), familien=QWEN, backends=("hip",), antwort="placement",
        standard="aus",
        ergebnis="eine andere SGEMM-Variante: knappe Abweichungen möglich",
        ausserhalb="all machte lange Prompts fünfmal langsamer (Strata: gemessen)."),
    Opt("STRATA_HIP_WMMA", "entwickler", "Andere Matrix-Kerne auf Radeon-Karten.",
        "enum", "engine", werte=("1", "0"), familien=QWEN, backends=("hip",), antwort="quality",
        standard="aus",
        ergebnis="andere Matrix-Kerne: die Zahlen ändern sich, Antworten können feiner anders werden",
        ergebnis_lang="Die anderen Kerne rechnen an anderer Stelle in anderer Reihenfolge: die Zahlen ändern sich, was die Engine selbst als Qualitäts-Einstellung einstuft. Ein gemessener Tempogewinn ist hier kein reiner Gewinn.",
        ausserhalb="Ändert die Zahlen (Qualitäts-Einstellung) (Strata: eingestuft)."),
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
        "Wie viel das Modell nachdenkt; die erlaubten Stufen hängen von der Modellfamilie ab.",
        typ, klasse, werte=werte,
        min=0.0 if typ == "reasoning" else None,
        max=0.99 if typ == "reasoning" else None,
        schritt="0.1" if typ == "reasoning" else "",
        standard="die Standvorgabe des Servers", antwort="laenger", familien=familien,
        ergebnis="ein anderer Denk-Aufwand: längere oder kürzere Antwort möglich",
        herkunft="Reasoning-Dialekt der installierten Control-Fassung 0.1.87; "
                 "Qwen4: qwen4_dialect.py, NemoChonk: nemochonk_dialect.py, "
                 "Inkling: inkling_dialect.py.",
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
