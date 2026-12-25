# Strata Tuner

Ein eigenes Tuning-Werkzeug für [Strata](https://github.com/Niko1221/Strata): alle Einstellungen,
die Strata kennt, automatisch durchlaufene Wertebereiche, Messung gegen den laufenden Server und
eine deutliche Trennung dessen, was **ohne Neustart** geht, von dem, was einen **Engine-Neustart**
braucht.

![Strata Tuner: das Strata-Wortzeichen über dem Tuner-Icon (ein Tacho) und den Worten Strata Tuner](social-preview.png)

## Direkt installieren

Voraussetzung ist eine installierte [Strata](https://github.com/Niko1221/Strata)-Umgebung und Python 3.
Der Installer kopiert nur den Tuner; Engine und Modelle werden nicht mitgeliefert.

Auf Linux mit grafischer Ordnerauswahl (KDE oder Zenity):

```sh
curl -fsSL https://raw.githubusercontent.com/Huppat/Strata_Tuner/main/install.py | python3 -
```

Das Skript lädt das Paket von GitHub, öffnet ein Ordner-Auswahlfenster und kopiert den Tuner in den
gewählten Ordner unter `strata-tuner`. Anschließend wird ein Desktop-Starter mit Icon installiert.
Der Starter öffnet die Weboberfläche auf `http://127.0.0.1:8790`.

Alternativ nach dem Entpacken des ZIP-Pakets:

```sh
python3 install.py
```

Für eine Installation ohne Dialog ist `--directory /gewuenschter/ordner` möglich;
`--no-desktop` lässt den Desktop-Starter weg. Die Installation fragt nichts mehr: Ein vorhandener
Ordner wird einfach überschrieben (die Laufzeitdaten bleiben am Platz), und die letzte Zeile sagt,
was geschehen ist.

**Ein Update einer vorhandenen Installation geht immer so: den Installer noch einmal über denselben
Ordner laufen lassen.** Er tauscht die Dateien direkt an Ort und Stelle **ohne Sicherungsordner** —
ein beiseite geschobenes Backup würde dem laufenden Helfer seinen Ordner wegnehmen, und das
Start-Icon könnte ihn nicht mehr erkennen und beenden; der alte Server bliebe stehen und die neue
Fassung käme nie an. Messläufe (`laeufe/`), Inventur (`data/`) und Sitzungen bleiben genau dort,
wo sie sind. Nach dem Austausch das Start-Icon klicken (oder `start.sh` laufen lassen): Es beendet
den alten Helfer und startet die neue Fassung.

## Starten

```sh
sh start.sh            # Oberfläche auf http://127.0.0.1:8790
sh start.sh 8123       # anderer Port
```

Ein Skript genügt: `start.sh` startet den Helfer im Hintergrund, wartet, bis er erreichbar ist, und öffnet die Oberfläche im Browser. Mit `install.py` installiert ist dazu ein Desktop-Icon **Strata Tuner**, das per Doppelklick dasselbe tut — ohne Terminal. Nur Python 3 (Standardbibliothek). Standardmäßig sitzt der Helfer ausschließlich auf `127.0.0.1`; Strata selbst verwendet standardmäßig `127.0.0.1:8080`.

`start.sh` erkennt einen bereits laufenden Helfer dieses Installationsordners. Vor dem Neustart wird nur dieser verifizierte Helfer auf dem gewählten Port beendet; danach wartet das Skript auf einen freien Port. Ein fremder Server bleibt unverändert und führt zu einer klaren Fehlermeldung statt zu „Address already in use“. Der Strata-Modellserver auf Port 8080 wird dabei nicht beendet.

## Engine starten und anhalten

Zwei Knöpfe oben auf der Optionsseite:

- **Start engine** startet die offene Config.
- **Stop engine** beendet jede Strata-Instanz, die hier dient — Modell und Engine, jeden benutzten Port. Ein erster Klick fragt nach, der zweite hält an.

Der zweite Knopf ist nötig, weil das Terminal nicht alles sieht: Ein Modell, das der Tuner gestartet hat (ein Neustart nach dem Anwenden oder Messen), kennt das Terminal nicht. `strata launch --stop` meldet dann „Nothing from `strata launch` is running“, obwohl das Modell weiter dient. Der Tuner fragt jeden bekannten Port direkt und beendet nur Prozesse, die er als Strata-Server erkennt — ein fremder Prozess auf einem Port wird gemeldet, nicht beendet. Der Helfer auf Port 8790 wird nie beendet; derselbe Weg funktioniert in der reduzierten LAN-Seite (`aktion: „alle_stoppen“`).

## Modelle verwalten

Der Knopf **Modelle verwalten** (Adresse `/models.html`) öffnet die Modellseite. Sie zeigt alle
Familien, die die installierte Strata-Steuerung einrichten kann, gruppiert nach dem Hersteller
der Baugrößen (Unsloth, Kujirachan, ISTA-DASLab, …):

- **Install-Knopf da, wo Strata herunterlädt** — auch bei den zusätzlichen Quants außerhalb von
  Stratas eigenem Menü (Badge „not in the menu — Strata downloads it on name“). Bei
  **your own file / community files** gibt es keinen Knopf: Die zugehörigen Online-Ordner
  (Hugging Face) stehen verlinkt an der Familie.
- **Installierte Modelle** tragen ein grünes Badge, den Platz auf der Platte und einen
  Lösch-Knopf.
- **Defekt / unvollständig:** Der Helfer fragt Strata selbst (`strata models inspect`) und
  sammelt unten alle Installationen, bei denen Dateien oder Teile fehlen. **Reparieren** lädt
  genau das Fehlende nach — Vorhandenes bleibt heil; angeboten nur, wo Strata die Baugröße
  holen kann.
- **Ein Lauf pro Mal:** Der Kopf beider Seiten zeigt den laufenden Download mit Prozentangabe.
- Familien und Anbieter-Gruppen sind einklappbar, Gruppen mit Installiertem oder Defektem offen.
  **Liste auffrischen** holt Menü, Stand und Gesundheitsprüfung ohne den 15-Minuten-Zwang neu.
- **Modellordner:** Der grüne Knopf **Modellordner hinzufügen** öffnet das Ordner-Fenster des
  Systems. Jeder Klick legt einen Ordner in den Helfer-Einstellungen ab (mehrere gehen, sie
  bleiben über den Neuststart erhalten) — auf einem frischen System weiß Strata oft nicht, wo
  die Dateien liegen. Der Helfer liest die Modelldateien dort: einen Ordner unter dem
  gewählten, zwei Ordner darüber je eine Ebene, falls dort weitere Ordner liegen. Passt eine
  Datei zu einer Baugröße einer Familie, erscheint dort wie in der Karte **Auf der Platte
  gefunden (nicht installiert)** ein grünes Badge „found on disk“; mmproj-, MTP- und
  Zieher-Dateien werden mitbenannt. Der Knopf **Aufbau (nutzt deine Dateien)** startet
  `strata install … --gguf-dir` für den Fund: Strata prüft die Dateien an ihren Pins, lädt
  nichts nach, wenn sie passen, und schreibt die Start-Config — die lässt sich danach auf der
  Optionsseite prüfen und testen wie jede andere. Ordner, die die Installationsdatensätze
  nennen, werden still miterfasst; der freie Platz rechnet über die gewählten Modellordner.
   Auch Pakete, die nur aus einer einzelnen `.strata`-Datei bestehen (NemoChonk), findet
   der Fund auf diesem Weg.

![Anfang der Modellseite: der grüne Knopf „Add Model Folder“ mit dem gewählten Ordner daneben,
rechts der freie Modell-Platz; darunter Familien mit grünen (installiert) und roten
(defekt) Zeilen.](https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp4.png)

![Die Karte „Found on disk (not installed)“: Modelldateien aus den gewählten Ordnern mit grünem
Badge („found on disk“ oder „found, unassigned“), dem Ordner, der Platz und der grüne Knopf
**Aufbau (nutzt deine Dateien)**; darunter die Karte **Defekt / unvollständig** mit
Reparieren und Löschen.](https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp3.png)

## Die Teile

| Datei | Was sie tut |
| --- | --- |
| `extract_flags.py` | Holt die Options-Inventur: `--help` der installierten Engines, der Parse-Block im Strata-Quelltext und die Schalterwörter der installierten Control-Fassung. Was ein früherer Lauf schon wußte, bleibt stehen (`data/inventur.json` wird zusammengeführt, nicht neu gebaut). Schreibt `data/inventur.json`. |
| `catalog.py` | Die Wissensbasis: 263 Optionen mit deutschem Text, Typ, harter Grenze (`regel`), Messvorschlag (`vorschlag`), Vorgabe, eigenem Satz für die Ergebnis-Spalte und den Bedingungen, unter denen sie gelten. |
| `usage.py` | Entscheidet pro Option, ob sie hier überhaupt gilt, und nennt den Grund für eine Ausgrauung. |
| `strata_io.py` | Konfigurationen finden (eine pro gespeicherter Startvorgang, siehe unten), lesen, schreiben (Engine-Flags in `user_args`, Config-Schlüssel oben in der Config, mit Sicherung `.vor-tuner`), Engine anhalten und neu starten, dem laufenden Server Befehle schicken, und vor dem Start auf den freien Grafikspeicher warten. |
| `measure.py` / `sweep.py` | Messung über `/v1/chat/completions` mit Strom: der dreistufige Messblock (kurz, mittel, lang, jede Runde mit frischem Promptanfang) und die drei Testanfragen mit Denk-Platz; der Messlauf stellt die geänderten Werte als Gruppe zusammen und wendet Engine-Flags wie Config-Schlüssel an. |
| `tuner.py` + `ui/` | Der Helfer auf `127.0.0.1` und zwei Seiten: `index.html` (Optionen, Messlauf) und `ergebnis.html` (Ergebnis, lädt für sich neu). |
| `start.sh` / `start_helper.py` | Startet den Helfer im Hintergrund und beendet vor einem Neustart nur den verifizierten eigenen Helfer auf dem gewählten Port. Fremde Server und der Strata-Modellserver bleiben unangetastet. |
| `check_auto_options.py` | Prüft die Beschriftungen im Automatis-Tuning: Sprachschlüssel werden vor der Anzeige aufgelöst und bleiben nie als roher Schlüssel sichtbar. |
| `check_ergebnis_flow.py` | Führt die Ergebnisseite mit Node und Bildschirm-Attrat aus: „in die Config schreiben“, „zusammen messen“ und „delete visible runs“ müssen name/wert/klasse/aktion in pfad/aenderungen schicken, fürs Löschen die ids. Ohne Node wird der Prüfauftrag übersprungen. |
| `check_run_delete.py` | Löscht Läufe in einem eigenen Tempordner der Ablage: ein Lauf allein, mehrere auf einmal, der zuletzt gezeigte Stand fällt mit weg, ein laufender Messlauf bleibt. Es wird kein echter Lauf und kein Modell angefasst. |
| `check_install.py` | Prüft den Desktop-Starter und einen echten Update-Lauf: der `Exec`-Wert nennt den Pfad ohne Anführungszeichen (Leerzeichen mit Rückstrich), der Installer überschreibt ohne Sicherungsordner, und `data/`, `daten/`, `laeufe/` und `sessions/` bleiben unverändert am Platz. Der Prüfer arbeitet in Tempordordordordnerordnern. |
| `check_start.py` | Prüft den kontrollierten Helfer-Neustart mit Mock-Prozessen: eigener Helfer, fremder Server und freier Port. Es wird kein echter Prozess beendet. |
| `check_catalog_gaps.py` | Liest nur und meldet Lücken im Katalog: fehlender Satz, unpassender Typ, kein Bereich, keine Vorgabe. |
| `check_families.py` | Liest nur und prüft die Familien selbst: jede Startdatei, die die installierte Steuerung nennt, hat eine Vorlage; jedes Engine-Programm, das sie nennt, gehört zu einer Katalogfamilie; jede Katalogfamilie hat einen Inventur-Eintrag und eigene Optionen; und jede Reasoning-Stufe einer Vorlage steht wörtlich in einem Modul dieser Familie. Vier absichtlich falsche Proben laufen dagegen an. Startet nichts, schreibt nichts. |
| `check_measurement.py` | Liest nur und prüft die Messung: bestehen die Testanfragen gegen Musterantworten, sind die Stufen gestaffelt, stimmt die Kandidatenzahl, vergleicht sie Median und beste Runde, verbietet die Reaktion nicht mehr das Urteil, schreibt die
   Gruppe beide Arten von Änderungen, und trennt die Vergleichsregel „nicht gemessen“ von „falsch“? |
| `options_extract.py` | Holt die **gemessenen Tempo-Optionen** des mitgelieferten Tuners (`ARMS` in `strata_control/tune_knobs.py` der installierten Fassung) und legt sie als `data/optionen-<Fassung>.json` ab. 16 Einträge, 12 für flash-next, 4 für qwen36, keiner für DeepSeek V4.1 (Stand 21.12.2026, Fassung 0.1.87). Für eine neue Fassung ohne eigene Tabelle nimmt der Tuner die neueste vorhandene und sagt das — die meisten Optionen sind durchgängig gültig. |
| `compare_versions.py` | Liest nur und vergleicht zwei Tabellen desselben Ordners: welche Optionen weggefallen, dazugekommen oder in einem Feld unterschiedlich sind. Ohne Argumente die beiden neuesten. |
| `auto_tune.py` | Der automatische Tuning-Lauf: entscheidet, welche Optionen zu diesem Modell und dieser Karte passen, übersetzt sie in Änderungen und misst sie über den vorhandenen Messlauf einzeln; am Ende wird die Gewinnergruppe nachgemessen. Dazu zwei eigene Optionen, die in Strata-Tabelle fehlen: Kontextgröße und Spekulation (`zusatz_option`). |
| `auto_check.py` | Liest nur und zeigt genau diese Entscheidung für eine echte Config: welche Optionen angeboten werden, welche nicht und warum, und wie viele Kandidaten daraus werden. |
| `check_ids.py` | Liest nur und vergleicht die Bildschirm-IDs beider Seiten: `ui/app.js` gegen `ui/index.html` und `ui/ergebnis.js` gegen `ui/ergebnis.html`. |
| `check_names.py` | Liest nur und prüft, dass die Bildschirm-Dateien keine Namen doppelt vergeben. Ein doppelter Name überschreibt im JavaScript den früheren: die Options-Tabelle blieb leer, als die Auto-Karte dieselbe Funktion bekam (20.12.2026, 19:55 Uhr). Und dass die Sprachschicht keine alten Argument-Wörter mehr benutzt: ein `language.t(…, werte=…)` läuft still durch, weil `values` erwartet wird, und die Platzhalter des Textes bleiben auf dem Bildschirm stehen (22.12.2026, sieben Stellen). |
| `check_http.py` | Liest nur und prüft den Verkehr zwischen Bildschirm, Helfer und Sprachdatei: die Schlüssel der `send()`-Körper und der Fragezeichen müssen zu dem passen, was der Helfer liest; die Werte jedes `t()`-Aufrufs stehen in Deckung mit den Platzhaltern der Sprachdatei (auch `language.t` in den Python-Dateien), alle gerufenen Schlüssel — bis auf die `data-key`-Attribute — stehen in der Datei. Und: die Bildschirm-Dateien tragen keine deutschen Namen ohne Definition — ein `zustand` oder `vorhanden` aus einem halben Umbau lief sonst als `ReferenceError` mit, und die Options-Tabelle blieb leer. Der englische Schirmumbau fand am 22.12.2026 genau diese Lücke: der Bildschirm schickte `path`, der Helfer las `pfad` — die Config-Ladung brach ab, und „{grund}“ blieb auf dem Bildschirm stehen. |
| `check_draft.py` | Liest nur und prüft die Spekulation: `--draft` liest den Config-Schlüssel `drafting`, die DFlash2-Flags richten sich nach ihm, geschrieben wird in den Schlüssel, und die Auto-Liste bietet aus/MTP/DFlash2 an. Startet nichts, schreibt nichts in die echte Config. |
| `check_apply_changes.py` | Liest nur und prüft das Anwenden: eine Option, die nicht in der Config steht (die Klassen „sofort“ und „pro Anfrage“), wird abgelehnt und nennt den Grund; die Optionsliste sagt zu jeder Option, ob sie in die Config geschrieben werden kann; ein Wert aus der festen Werteliste (`drafting=dflash2`, `--rope-scaling=linear`) wird aktiert. Geschrieben wird nur in eine Abschrift. (20.12.2026: jeder Textwert einer Werteliste scheiterte an der Zahlumrechnung, `reasoning_effort` ging als Config-Schlüssel durch.) |
| `check_test_requests.py` | Liest nur und prüft die Messanfrage: die Chat-Vorgaben neben der Config werden gelesen, Temperatur und Reasoning-Grund stehen in der Anfrage, die Anzeige der aktuellen Einstellung kommt daraus, und die Testanfragen bleiben bei Temperatur 0. Startet nichts, schreibt nichts in die echte Datei. |
| `check_run.py` | Liest nur und prüft das Aufräumen am Laufende (Config zurück, Modell wieder hoch, auch in der Betriebsart „laufender Server“), dass die Gewinner des Automatiklaufes die Gruppe füllen und dass eine Options­tabelle einer anderen Fassung weiter Hebel anbietet. Dazu die zwei Kopplungen der englischen Umbenennung: die Stände eines Laufes müssen in Helfer und Ergebnisseite gleich heißen, und die Hebeltabelle muss in denselben Feldern lesen wie der Übersetzer (`environment` gegen das alte `umgebung`). Der Engine-Start ist nur aufgezeichnet. |
| `check_restart.py` | Liest nur und prüft den Neustart: Worker und Engine werden sofort beendet, danach wird der Port vor dem Start geprüft, der Start nimmt die Config-Datei statt der Startvorgabe, und ein fehlgeschlagener Neustart lässt das Schreibergebnis auf dem Bildschirm. **Kein Prüfstück darf ein laufendes Modell anhalten:** `strata_io.stop` und `worker_stop` verweigern das, solange `STRATA_TUNER_PRUEFUNG` gesetzt ist (21.12.2026, 00:47 Uhr: ein Prüfstück hatte das laufende Modell beendet). |
| `check_update.py` | Liest nur und prüft den Update-Thread ohne ein echtes Update oder einen Modellstopp: der Thread erhält den richtigen Parameternamen, Fehler im Update-Lauf oder beim Threadstart beenden den „laufend“-Status, und ein nach dem Update bereits laufender Server mit derselben Config wird nicht noch einmal beendet. Fremde Server bleiben unangetastet; bei freiem Port startet die ursprüngliche Config. Nach einem erfolgreichen Update werden alte Protokollzeilen auch im Helfer gelöscht, Fehlermeldungen bleiben sichtbar. |

## Welche Familien der Tuner kennt

Eine Option gehört zu der Familie, deren **Engine** das Modell startet. Welche Startdatei zu
welcher Familie gehört, steht in `catalog.py::START_TEMPLATES`; `check_families.py` prüft das gegen
die Control-Fassung auf der Platte (0.1.92, Stand 23.12.2026). Der Schalterstand in der Tabelle ist
die Zahl der Einträge in `data/inventur.json`, „abgelehnt“ sind die Schalter, die die Steuerung
einer Familie ausdrücklich nicht nennt (`not_taken`).

| Familie | Startdatei | Schalterstand | Stufen der einzelnen Anfrage |
| --- | --- | --- | --- |
| qwen | `component:strata-engine` | 194: 150 aus `--help` (Engine 0.1.91), 180 aus Parse-Block und Steuerung | none, low, medium, high, xhigh |
| qwen4 | `component:strata-q4-lite` | 205: 156 aus `--help` der Form-Engine 0.1.89 | none, low, high, xhigh |
| inkling2 | `component:strata-inkling` | 39: 11 aus `--help`, 30 aus der Steuerung | Zahlen von 0 bis 0,99 |
| nemochonk | `component:strata-nemochonk` | 55, davon 53 gelesen, 2 abgelehnt (die Engine schreibt keine Hilfe) | none, low, high, max |
| dsv41 | `component:strata-dsv41` | 48, alle gelesen, **nicht gemessen** | none, low, medium, high, max |
| glimmer | `component:strata-muse`, `component:strata-glimmer` | 21, davon 18 gelesen, 3 abgelehnt, **nicht gemessen** | none, low, medium, high, xhigh |
| ling32 | `component:strata-ling32` | 37, davon 34 gelesen, 3 abgelehnt, **nicht gemessen** | jede Stufe macht Denken an, nur none und off machen aus |
| hy4 | `component:strata-hy4` | 52, davon 48 gelesen, 4 abgelehnt, **nicht gemessen** | low und medium landen bei high, xhigh bei max |

„Gelesen, nicht gemessen“ heißt: Diese Engine ist auf diesem Rechner nicht installiert, ihr
`--help` ist also nie gelesen worden. Die Namen stehen wörtlich in den Modulen der Control-Fassung
0.1.92 (`serve/*_kind.py`, `serve/*_dialect.py`, `strata_control/*_fit.py`, `strata_control/*_family.py`).
Ein Satz, der bei diesen Familien eine Zahl nennt, ist eine Quellenangabe und kein Messwert — die
Spalte „Aktuelle Einstellung“ und die Messläufe bleiben bei den Familien, die gemessen sind.

Muse-Glimmer tritt unter zwei Startdateien auf (`strata-muse` und `strata-glimmer`,
`serve/muse_kind.py::EXE_PREFIXES`). Beide gehören zur selben Familie, beide haben dieselbe Vorlage.

## Eine Konfiguration, ein Eintrag im Dropdown

Strata legt eine Konfiguration auf bis zu fünf Dateien in vier Ordnern ab. Am Slug sind sie alle
gleich: `iq3_s-324k-dflash2` heißt die Startvorgabe in `~/.config/strata/launch-presets/`, die
Lauf-Config in `~/.local/state/strata/launch/`, die gewählten Werte, und das Serving-Profil in
`~/.config/strata/profiles/` heißt `launch-iq3_s-324k-dflash2`. Das Dropdown zeigt **eine** Zeile
daraus: den Anzeigenamen aus Strata (z. B. „IQ3_S 324K DFlash2"), die zugehörigen Dateien im
Tooltip. Geladen wird die Lauf-Config, denn nur sie enthält `args` und `user_args`.

Drei Quellen tragen die Zuordnung: die gespeicherten Startvorgaben selbst, `strata models list`
(weißt jeder Modellinstallation ihre `source_config` zu) und `strata launch --status` (was läuft).
Die Modell-Registry entscheidet über die Installationsdatei, nicht ein Vergleich der Modellpfade:
bei `iq3_xxs` zeigen zwei Installationsdateien auf verschiedene Mounts.

Was nicht zur Standardkonfiguration gehört, bleibt weg: Backups (`.bak`, `.vor-*`), Kopien,
Nebendateien (`.choices.json`, `.tune.json`, Logs), Fremdordner (`install/moe-mtp/`), die
Tuning-Vorlagen aus `~/.config/strata/presets/` und Läufe ohne gespeicherte Startvorgabe
(`iq3_s-200k`, `iq3_xxs`, `ud-iq4_xs-v31-314k`). Modelle ohne Startvorgang kommen als eigene Zeile
dazu, Startvorgaben ohne Lauf-Config werden angezeigt, aber nicht anwählbar gemacht.

## Die Spalten des Bildschirms

| Spalte | Was dort steht | Woher es kommt |
| --- | --- | --- |
| Option | der Name, wie Strata ihn schreibt | `--flag`, Schlüssel in der Laufzeit-Konfiguration, Request-Schlüssel oder Umgebungsvariable |
| Erklärung | ein Satz in einfachen Worten, darunter die möglichen Werte | Hilfetext und Quelltext der Engine |
| Aktuelle Einstellung | was diese Konfiguration und der laufende Server gerade setzen; nennt die Config nichts, steht dort der **Grundwert** | Laufzeit-Konfiguration, `GET /config`, sonst die Quelle in `catalog.py` |
| Vorgabe | der Wert ohne Angabe; bei Schaltern „aus“, bei nichts Belegtem „nicht belegt“ | `serve/runconfig.py`, die Initialisierungen der Engine, `data/inventur.json` |
| Testwert | das Feld für einen Kandidaten des Messlaufs, **vorbelegt mit der aktuellen Einstellung** (sonst der Vorgabe); in den Messplan kommt nur, was geändert wurde | Bereich und Prüfgrenze stehen in `catalog.py` |
| Änderung | was dafür neu gestartet werden muss: sofort, pro Anfrage, Arbeiter-Neustart, Engine-Neustart | `usage.py` |
| Ergebnis | **ein Satz je Option**, was diese Option mit den Antworten macht | aus Hilfetext und Quelltext gelesen, nicht gemessen |

Die Ergebnis-Spalte nennt für jede Option selbst, was passiert — „Antworten bleiben Bit für Bit
gleich“, „knappe Abweichungen möglich“, „die Antwort wird eine andere“, „längere, gründlichere
Antwort, mehr Zeit“, „nur Verwaltung“. Die Klassen in `catalog.py` (`ANTWORT`) sind nur die Ordnung
dahinter und stehen im Tooltip, wenn eine Option keinen eigenen Langtext hat.

Die Leiste oben — Titel, Konfiguration, Modell-Anzeige und die Spaltenköpfe — bleibt beim Scrollen
stehen; die Optionen laufen unter ihr durch. Ihre Höhe misst `ui/app.js` und setzt sie als
`--leistenhoehe`, damit der Spaltenkopf direkt darunter klebt.

Steht in keiner Config ein Wert zu einer Option, zeigt die Spalte „Aktuelle Einstellung" den
**Grundwert** — den Wert, der ohne jede Angabe zählt — samt der Stelle im Quelltext im Tooltip. Bei
`sampling.top_p` ist das zum Beispiel 1,0 (`src/program/generate.cpp:13680`), bei `sampling.top_k`
20. Die Kette für eine Anfrage ist: Wert in der Anfrage → sonst der `sampling`-Block der
Laufzeit-Konfiguration → sonst der Grundwert der Engine. Der Server schickt die Sampling-Werte nur,
wenn der Block sie hat (`serve/server.py:1266`). Die Engine-Schalter `--top-p`, `--top-k` und
`--temperature` gehören zu einem einzelnen Durchlauf ohne Server und werden hier nicht gemessen.

Die Spekulation macht davon eine Ausnahme: `--draft` steht in einer Lauf-Config selten als Flag, weil
Control den Entwurf aus dem Config-Schlüssel `drafting` baut (`serve/qwen4_kind.py`). Der Tuner liest
für `--draft` deshalb den Schlüssel mit und schreibt eine Änderung immer in ihn — ein Flag daneben
wäre beim nächsten Start wieder vom Schlüssel verdrängt. Die Modi-Wörter sind `auto`, `mtp`,
`dflash2` und `off` (`MODES` in `strata_control/drafting.py`); `off` meint dabei nur die
Entwurfs-Ebene, das Nachschauen im Text mit `--spec` bleibt an.

Die Felder der Spalte „Testwert“ sind mit der aktuellen Einstellung vorbelegt: steht der Wert in der
Config, steht er im Feld; nennt die Config nichts, gilt die Vorgabe des Katalogs (Zahl, „an“/„aus“
oder ein Wert der Liste). Die Schrittweite der Pfeiltasten folgt der Spannweite: 0,1 bei der
Temperatur, 0,05 bei top_p. 36 der 151 Felder dieser Konfiguration bleiben frei, weil Strata für sie
keinen einzelnen Wert nennt (Pfade, Karten-abhängige Aufzählungen).

Zwei Bereiche sind getrennt geschrieben: `regel` ist wörtlich das, was Strata prüft
(`serve/runconfig.py::EDITABLE`), `vorschlag` ist der Messbereich, den der Tuner für einen
Wertebereich einträgt. Beides ist keine Zusicherung über die Qualität einer Antwort.

Die Prüfung darüber liegt im Projekt: `python3 check_catalog_gaps.py` (liest nur) meldet, ob jede Option
einen eigenen Satz, einen passenden Typ, einen Bereich, eine Vorgabe und eine Quelle hat. Der Typ wird
gegen den Hilfetext der **eigenen** Familie verglichen, denn derselbe Name kann bei einer andern Engine
etwas anderes sein (`--draft` ist bei Qwen eine Stufe, bei Muse-Glimmer ein Dateipfad).
`python3 check_families.py` (liest nur) prüft die Familien selbst: jede Startdatei, die die installierte
Steuerung nennt, hat eine Vorlage; jedes Engine-Programm, das sie nennt, gehört zu einer Katalogfamilie;
jede Katalogfamilie hat einen Eintrag in der Inventur und eigene Optionen; und jede Reasoning-Stufe, die
eine Vorlage zuläßt, steht wörtlich in einem Modul dieser Familie. Dagegen stehen vier absichtlich
falsche Proben — alle vier müssen melden.


## Was sich wann ändern lässt

| Klasse im Bildschirm | Option | Wirkung |
| --- | --- | --- |
| **sofort** | Sampling (`temperature`, `top_p`, `top_k`, `min_p`), `reasoning_effort`, `reasoning_budget_tokens`, `seed`, `max_tokens`, Speed-Projection | `POST /settings` auf den laufenden Server, Engine läuft weiter |
| **sofort (ein Kommando)** | Grafikspeicher an andere Programme zurückgeben | stdin-Zeile `VRAM <MiB>` → `POST /v1/vram`. **Setzt `--vram-elastic` beim Start voraus** — ohne diesen Startschalter gibt es diese Option nicht. Im Bildschirm hängt das Feld an der Zeile von `--vram-elastic` |
| **pro Anfrage** | Penalties, `logit_bias`, `draft=mtp\|dflash2`, `cvec=0\|1` | im Request-Body, kein Eingriff |
| **Engine-Neustart** | alles in `args`/`user_args`/`env`: `--expert-cache`, `--kv`, `--spec`, `--prefill`, `--pcie-frac`, `--adapt-*`, `--pool-*`, `--max-context`, `--rope-*` | Laufzeit-Konfiguration schreiben, Engine neu starten |
| **Arbeiter-Neustart** | `idle_unload_s`, `lazy_load`, `aliases`, `min_free_vram_mib`, … | `POST /config` bzw. Config-Key, gilt ab dem nächsten Start |

Das ist keine Auslegung, sondern der Stand der Engine: sie hat genau **eine** Laufzeitstelle
(das `VRAM`-Kommando in `src/program/generate.cpp:13364`). Alles andere wird beim Start festgelegt;
bei `--rope-scaling` sagt der Hilfetext das ausdrücklich („Fixed at startup“).

Die Klassen „sofort“ und „pro Anfrage“ stehen nicht in der Config-Datei. „sofort“ meint die
**Chat-Vorgaben**, die `POST /settings` neben die Config schreibt — `<Name>.shared-settings.json`
(`serve/server_parts/http_api.py::load_shared_settings`) — und die der Server beim nächsten Start wieder
liest; „pro Anfrage“ steht nur in der Anfrage selbst. `reasoning_effort` kann beides sein: oben in der
Config liest es `serve/server.py:10529` beim Start (ein `--reasoning-effort` in `args` räumt Control in
`http_api.py::lift_reasoning_effort_arg` in genau diesen Schlüssel hoch), und als Chat-Vorgabe im
laufenden Betrieb. Control selbst nennt die Denkschlüssel der Start-Config in
`strata_control/model_reset.py:106`: `effort`, `thinking` und `reasoning_effort`. Nur in der Liste der
veränderbaren Schlüssel (`serve/runconfig.py::EDITABLE`) steht das Wort nicht, deshalb lehnt `POST /config`
es ab.

Der Tuner liest dieselben Chat-Vorgaben auch für die Spalte „Aktuelle Einstellung“: ohne den Blick
in die Datei blieb sie bei solchen Optionen leer, obwohl die Einstellung bekannt war (20.12.2026:
`reasoning_effort` auf `low`, gezeigt wurde „ohne Wert“).

Geschrieben werden die „sofort“-Optionen trotzdem in die Config-Datei — `reasoning_effort` und
`reasoning_budget_tokens` als Schlüssel oben in der Datei, die Wort-Auswahl in den `sampling`-Block.
Beides gilt ab dem nächsten Start; das Häkchen „mit Neustart“ gehört deshalb dazu. Einzig die Klasse
**pro Anfrage** hat keinen Platz in der Datei (Penalties, `logit_bias`, `cvec`): sie bleibt in der
Messanfrage, und in der Messplan-Zeile steht dann statt „übernehmen“ der Vermerk
„nur zum Messen“.

## Der Messlauf

Jede Messanfrage nennt ihre Wort-Auswahl und den Reasoning-Grund selbst, so wie sie eingestellt sind —
aus den Chat-Vorgaben neben der Config (`<Name>.shared-settings.json`). Ohne diese Angabe hinge die
Messung bei der Engine-Vorgabe und nicht bei dem, was eingestellt ist (20.12.2026: stand in jeder
Anfrage `temperature: 0`, und die Temperatur der Chat-Vorgaben wurde nie gemessen). Stratas eigener
Benchmark macht es genauso: `strata_cli/bench_standard.py:55` setzt `temperature 1,0`, `top_p 0,95`,
`top_k 20`, `min_p 0,0` und `reasoning_effort xhigh` in die Anfrage. Die drei Testanfragen bleiben bei
Temperatur 0, damit ihr Vergleich mit Musterantworten nicht an einer freien Wortwahl scheitert. Ein
Prüfwert einer „sofort“-Option kommt in die Anfrage und nicht über `POST /settings` auf den Server:
sonst bliebe der letzte Prüfwert als Vorgabe in den Chat-Vorgaben stehen. Die Messanfrage nennt außerdem `reasoning_budget_tokens`, wenn die Config-Datei oder die
Chat-Vorgaben es nennen (serve/server.py:5187 `reasoning_budget`: die Anfrage gewinnt gegen beide, 0 heißt
kein Limit). Damit ist auch die Denkgrenze gemessen, ohne die Chat-Vorgaben anzufassen.

1. Die Basis wird gemessen: erst eine weggeworfene Warmlaufrunde, dann die drei Stufen. Je Stufe
   steht der **Median** der Runden und die **beste Runde**; daraus folgt der **Messrauschen-Wert**
   dieser Sitzung, der wird aber nicht mehr als Grenze benutzt.
2. Gemessen wird die **Gruppe**: alle geänderten Werte sitzen gemeinsam in der Konfiguration. Ein
   eingetragener Wertebereich variiert dabei genau diese eine Option, die übrigen Änderungen bleiben
   in jedem Kandidaten stehen. Ohne Wertebereich gibt es genau einen Kandidaten. Übersteigt die Zahl
   der Kombinationen 24, bricht der Tuner mit der Meldung ab.
3. Der Messblock läuft in drei festen Stufen, ohne Auswahl im Bildschirm:
   **kurz** (24 Antwortwörter, Hauptzahl ist die Reaktion) → **mittel** (rund 1 150 Prompt-Wörter,
   Hauptzahl sind Wörter/s beim Antworten) → **lang** (rund 2 400 Prompt-Wörter, Hauptzahl sind
   Wörter/s beim Lesen). Eine Stufe gilt nicht, wenn ihre Promptzahl mehr als 20 % vom Ziel abweicht,
   weniger als zwei Runden brauchbar sind oder die Hauptzahl mehr als 25 % streut.
   In der Mittel- und der Langtextstufe beginnt **jede Runde mit einem anderen Wort** („Vorwort 1“,
   „Vorwort 2“ …): ohne das liegt der zweite Durchlauf desselben Promptes komplett im
   Zwischenspeicher des Servers. Gemessen am 20. Dezember 2026 waren das 1 750 ms Reaktion gegen
   58 ms und 1 378 gegen 41 633 Wörter/s in ein und derselben Stufe — die Lesezahl wäre ein
   Zwischenspeicher-Treffer gewesen, kein Lesen.
4. Danach kommen drei **Testanfragen auf die Antwortqualität**:
   **Zähltest** (die Zahlen von 40 bis 1 rückwärts, lückenlos — rückwärts, weil ein denkendes Modell
   vorwärts gern 0 bis 39 zählt und die Aufgabe dann nichts prüft),
   **Rechentest** (drei Schritte: 17 Kisten à 23 Flaschen, 118 verkauft, 6 Kisten à 9 dazu — gesucht
   ist 327), und **Geschichttest** (rund zwei DIN-A4-Seiten, also etwa 1 000 Wörter, über drei
   genannte Personen; geprüft sind die Länge, das Erscheinen der drei Namen und dass die Antwort nicht
   in einer Wiederholung endet). Der Geschichttest ist zugleich ein Tempotest über eine lange Antwort:
   er meldet seine Wörter/s an der Länge. Die Anfragen bekommen zusätzlich 900 Wörter Platz für das
   Denken: ohne diesen Platz frisst das Denken das Antwortlimit, und die Prüfung sieht die Antwort nie
   (gemessen am 20. Dezember 2026: alles 220 / 24 / 120 Wörter waren Denken, die Antwort blieb leer).
   Gefragt wird die **sichtbare Antwort**, nicht das Denken davor. Ein Test hat drei Zustände:
   bestanden, nicht bestanden und **nicht gemessen** (wenn keine Antwort einlief). Besteht der Kandidat
   eine Anfrage nicht, die die Basis beantwortet, **verbietet das das „nehmen“** — eine schnellere
   Konfiguration mit falscher Antwort ist kein Gewinn. Fehlt die Antwort bei beiden, ist der Vergleich
   neutral und wird genannt.
5. Die Basis wird **einmal** gemessen — gegen den Server, der gerade läuft, ohne ihn vorher
   anzuhalten. Gestartet wird die Engine erst für die Kandidaten. Ein zweiter Basistest mitten im
   Lauf entfällt; dass die Basis trotzdem die richtige ist, prüft der Lauf vor dem Start: die
   Config-Datei darf seit dem Start des laufenden Arbeiters nicht geschrieben worden sein.
6. genommen wird nur, was über der **wirksamen Schwelle** liegt: der größere Wert aus eingetragenem
   Ausschlag (Voreinstellung 3 %) und dem **gemessenen Rauschen der Basis in demselben Lauf**
   (`messung.schwelle_wirksam`). Der Lauf vom 20.12.2026, 23:46 Uhr zeigte +11,1 % bei 36,5 % Rauschen
   der Basis — dieselbe Gruppe ein zweites Mal gemessen bei −2,8 %. Was unter dem Rauschen liegt, ist
   kein Gewinn; die Bewertung sagt, gegen welche Zahl deshalb verglichen wurde. Und in den
   Antworten nicht schlechter sein. Verglichen werden zwei Zahlen: der Median und die **beste Runde**
   (beste Runde gegen beste Runde). Zeigen beide über die Schwelle, meldet das Urteil `beide`. Die
   Reaktion entscheidet nicht mehr über „nehmen“, weil die kurze Stufe am stärksten schwankt — sie
   wird angezeigt. Die Streuung der Runden wird berichtet, sperrt aber nichts mehr: auf einem voll
   ausgelasteten Rechner schwankt dieselbe Konfiguration von Haus aus (der Nutzer am 20.12.2026,
   Lauf von 17:24 Uhr mit 27,6 % Messrauschen).
7. **Vorgabe sind 5 Runden je Kandidat** (`sweep.RUNDEN_VORGABE`, die Seite holt die Zahl vom
   Helfer): weil das Rauschen der Basis die Vergleichsschwelle ist, hilft mitzählen mehr als alles
   andere. Ab **10 % Rauschen** (`messung.RAUSCHEN_WARNUNG`) meldet der Lauf eine Warnung — auf der
   Ergebnisseite und in der Messlauf-Anzeige —, weil bei einer wirksamen Schwelle in dieser Größe
   kleine Gewinne nicht mehr nachweisbar sind. Der Lauf von 20.12.2026, 23:46 Uhr lief mit 36,5 %.
7. Am Laufende steht eine **Gesamtbewertung** (`messung.gesamturteil`): die drei Zahlen des besten
   Kandidaten (Antworten, Prompt lesen, Reaktion) in Prozent, die Antwortqualität gegen die Basis,
   die Empfehlung („übernehmen“ oder „nichts übernehmen“) und ein Warnsatz, wenn die Basis selbst zu
   stark streute. Sie steht oben auf der Ergebnisseite und in der Liste der Läufe.
8. Jeder Messlauf bleibt erhalten: `laeufe/lauf-<Kennung>.json` kommt unter die früheren Läufe dazu
   und lässt sich auf der Ergebnisseite einzeln mit dem X wieder löschen (zweites Klicken fragt nach).
   Die Stände eines Laufes (`waiting`, `running`, `aborted`, `done`) und der Störungsgrund
   (`status_code`) sind Datenwerte in dieser Datei — übersetzt wird nur, was auf dem Bildschirm steht.
   Läufe, die noch mit den deutschen Werten (`fertig`, `übernehmen`) eingespeichert sind, stellt der
   Helfer beim Lesen um; die Dateien auf der Platte bleiben, wie sie gemessen wurden.
9. Angewendet wird erst auf Knopfdruck: Der Sieger-Knopf heißt **„Gruppe speichern“** und schreibt
   alle Änderungen zusammen in die Config. Engine-Flags laufen in `user_args`, die Schlüssel der
   Laufzeit-Konfiguration (`effort_position`, `mtp`, `idle_unload_s` und die übrigen aus
   `serve/runconfig.py`) nach oben in die Config — beides zusammen braucht einen Arbeiter-Neustart.
   Das Schreiben legt vorher `.vor-tuner` als Sicherung ab.

Die breiten Zahlen (Prompt-Wörter, erzeugte Wörter, Antwort-Wörter und Denk-Wörter je Stufe, die
Streuung in Prozent und die Antworttexte der Testanfragen) stehen nicht in der Tabelle, sondern auf
der **Ergebnis-Seite** — das ist eine eigene Seite `ergebnis.html` (erreichbar über den Knopf
„Ergebnis-Seite öffnen“ oder direkt auf `127.0.0.1:8790/ergebnis`). Sie fragt denselben Lauf ab und
lädt alle zwei Sekunden neu. Der Messlauf läuft derweil im Helfer: **ein Neuladen der Options-Seite
oder der Ergebnis-Seite unterbricht ihn nicht**, und ein Mesellauf auf einer zweiten Bildschirmseite
ist damit kein Problem: die Ergebnis-Seite in einem zweiten Bildschirmfenster zu öffnen stört den
laufenden Messlauf nicht. Jede Stufe steht dort mit Median und bester Runde da; ein Hinweis bleibt
nur, wenn eine Runde fehlgeschlagen ist oder die Promptzahl nicht zum Ziel passt. Gespeichert wird die Siegergruppe weiterhin auf der
Options-Seite (dort liegt die Config).

Gemessen wird über dieselbe Schnittstelle, die die Programme benutzen (Warteschlange, Prompt-Behandlung
und Strom sind also dabei). Die internen Zahlen der Engine (`tok_s_mean`, `prefill_tok_s_mean` aus
`/status`) werden daneben gestellt, nicht vermischt. Die Prompttexte sind hart gesetzt; die letzte
Messung zählte in der Langtextstufe 2 413 Prompt-Wörter (20. Dezember 2026, derselbe Rechner).

Gemessen wird gegen das laufende Modell auf seinem Port; eine Auswahl gibt es nicht mehr. Die Basis
braucht keinen Neustart — die Engine hält der Tuner erst für die Kandidaten an.
  Angehalten wird auch dann, wenn das Modell aus einem früheren Tuner-Lauf stammt — `strata launch
  --stop` kennt es nicht. Ist der Port von einem Server belegt, den der Tuner nicht selbst gestartet
  hat, bricht der Lauf mit einer Meldung ab, statt gegen diesen Server zu messen.
  Misst denselben Weg wie im normalen Betrieb, kostet eine Zwangspause. Am Laufende setzt der Tuner
  die Konfiguration auf den Stand zu Beginn zurück und fährt das Modell damit wieder hoch — **in
  jedem Lauf**, auch dann, wenn die Engine-Neustarts nur aus den Kandidaten kamen (der Automatiklauf
  vom 20.12.2026, 19:17 Uhr ließ beides aus: das Modell blieb unten, und `--kv-grow` stand danach in
  der Datei). Hochgefahren wird es vom Tuner und auf der Adresse, die die Config nennt, nicht von
  `strata launch`. Wer die Aufsicht von `strata launch` zurückwill: `strata launch --stop` und danach
  die Vorgabe normal starten.

## Automatisches Tunen

Der Knopf **„Einzeln messen“** auf der Benchmark-Karte misst die Tempo-Optionen von selbst durch: erst jede Option allein
gegen die Basis, dann die Gruppe aller gewonnenen Optionen noch einmal. Ausgewählt wird über die
Bench-Häkchen in der Optionsliste; die Vorschläge aus Stratas **Optionstabelle des
mitgelieferten Tuners** stehen dort als eigene Zeilen — geholt hat sie der Tuner aus
`ARMS` in `strata_control/tune_knobs.py` der installierten Fassung
(`options_extract.py` legt sie nach `data/optionen-<Fassung>.json` ab, Stand 21.12.2026: 16 Optionen,
12 für flash-next, 4 für qwen36, **keiner für DeepSeek V4.1**). Was für dieses Modell, dieses
Backend und diese Rechnerbedingungen nicht passt, steht in der Liste mit Grund dabei.

Stellt Strata auf eine neue Control-Fassung um (21.12.2026, 00:17 Uhr: 0.1.85 → 0.1.87), gibt es für
diese Fassung zunächst keine Tabelle. Der Tuner bleibt nicht ohne Angebot: `options_extract.laden()`
nimmt die neueste vorhandene Tabelle und meldet `tabelle_unpassend`. Die Karte sagt dann, aus welcher
Fassung die Liste stammt und auf welcher Fassung Strata läuft, und nennt den Befehl zum Neuauslesen.
Der Vergleich zweier Tabellen zeigt, was sich an den Optionen tatsächlich geändert hat:
`python3 compare_versions.py` — für 0.1.85 gegen 0.1.87 waren es **keine** Unterschiede.

- **Eine Option, eine Messung.** Gewinnt die Option, müssen **beide** Zahlen über dem eingetragenen
  Ausschlag liegen (Median der Runden und beste Runde) **und** alle drei Testanfragen weiter bestehen.
  Das ist dieselbe Regel wie im Messlauf; die drei Testanfragen verhindern, dass ein Antwortwechsel
  als Tempo-Gewinn durchgeht.
- **Die Zeit ist das Maß, nicht die Kandidatenzahl.** Im Feld „Zeit in Minuten“ steht, wie lange der
  Lauf brauchen darf. Gerechnet wird mit der mittleren Dauer der bisherigen Kandidaten; reicht die
  Zeit für den nächsten nicht mehr, wird er ausgelassen und im Protokoll genannt. Ein Kandidat
  kostet einen Engine-Neustart plus einen Messblock, auf diesem Rechner rund **95 Sekunden**
  (Neustart 22 s, Messblock 70 s, gemessen am 20.12.2026).
- **Die Kontextgröße ist ankreuzbar, aber ausdrücklich nicht gemessen.** Für `--max-context` gibt es
  in der Optionstabelle keinen Eintrag: sie ist keine Tempo-Option, sondern Speicher und Inhalt. Die
  Option heißt „Kontextgröße (Speicher und Inhalt, keine Tempo-Option)“, misst drei Größen durch
  (halb, aktuell, doppelt) und trägt den Vermerk „nicht gemessen“; größer braucht mehr Grafikspeicher
  und kann das Modell zum Kippen bringen.
- **Die Spekulation ist eine eigene ankreuzbare Option: aus, MTP oder DFlash2.** In der Tabelle fehlt
  dafür der Eintrag. Gemessen wird über den Config-Schlüssel `drafting`, denn das ist der Schalter:
  Control baut daraus beim Start `--draft`, `--draft-model` und `--draft-fallback`
  (`serve/qwen4_kind.py`). „aus“ meint nur die Entwurfs-Ebene — das Nachschauen im Text mit `--spec`
  bleibt an (`strata_control/drafting.py:15`). Der Entwurf kostet Grafikspeicher: 715 MiB bei
  DFlash2 (selq4), 890 MiB bei DFlash2, 1082 MiB bei MTP und 0 MiB bei aus (`DRAFTER_MIB` ebenda).
  `strata drafting plan` sagt für diese Config zu allen drei Modi „Nothing to download“ — MTP-Datei
  und DFlash2-Pack sind da (geprüft am 20.12.2026).
- **Übernommen wird nichts von selbst.** Der Lauf legt Messwerte und Urteil ab. Während des Laufes
  stehen die Werte des jeweiligen Kandidaten in der Config-Datei; am Laufende setzt der Tuner sie auf
  den Stand zu Beginn zurück und fährt das Modell damit wieder hoch. Die gewonnenen Optionen sind die
  Gruppe, die „Gruppe speichern“ auf der Options-Seite anbietet. Ein automatisches Preset wie
  `strata tune auto` gibt es hier nicht.
- **Vorsicht bei zwei Schaltern:** „Aufteilungs-Optionen erlauben“ und „nicht wiederholbare
  Optionen erlauben“ entsprechen dem `--allow-small-differences` des mitgelieferten Tuners. Sie können knappe
  Antworten verschieben; deshalb läuft der Tuner sonst nur mit den Optionen, deren Antworten
  Zeile für Zeile gleich sind.

Nachzulesen, bevor ein Lauf startet: `python3 auto_check.py` nennt die Optionen dieser Config, die
Auslassungen mit Grund und die Zahl der Kandidaten.

## Auswertung und Empfehlung

Die Karte oben rechts liest die gespeicherten Läufe dieser Config und sagt zu jeder Option, was sie
hier getan hat: schneller, langsamer, Qualität verloren oder nichts. Gerechnet hat das `score.py`,
der Helfer bietet es unter `/api/auswertung` an — rein lesend, kein neuer Messschritt.

- **Jede Option bekommt eigene Zahlen.** Kandidaten mit genau einer Änderung zählen direkt für
  diese eine Option — so macht es das automatische Tunen. Kandidaten mit mehreren Änderungen
  zusammen zählen für keine davon als Beweis; die Karte notiert „zusammen gemessen mit …“. Sonst
  schriebe ein Gruppengewinn einer Option einen Erfolg zu, die nie jemand allein gemessen hat.
- **Eine einzige gültige Messung empfiehlt schon**, ohne jeden Bestätigungszusatz. Ab zwei gültigen,
  guten Läufen heißt die Einstufung **„gesichert schneller“**, und die Option steht weiter oben.
  Oben oder unter der Schwelle entscheidet jeweils die rauschangepasste Schwelle des Laufes
  („Ausschlag in %“ und das Rauschen der Basis zusammen, wie im Lauf).
- **Qualität schlägt Geschwindigkeit.** Sobald ein Rätsel in der Basis bestand und der Kandidat
  macht es falsch, wird die Option rot — egal, wie schnell der Kandidat war. In die Empfehlung
  kommen rote Optionen nie.
- **Es zählen nur die Läufe derselben Config.** Einträge aus anderen Dropdown-Dateien rechnen nie
  mit, auch nicht am Rand.
- **Die Empfehlung wandert mit dem Häkchen in den Korb** — pro Zeile oder mit „Empfehlung in den
  Korb legen“. Der Knopf „Empfehlung als Messgruppe vormerken“ setzt dieselben Optionen in den
  Messplan oben, damit der nächste Lauf sie zusammen misst. Geschrieben wird von allein nichts:
  Angewendet bleibt es erst beim eigenen Klick.

## Ausgegraute Optionen

Eine Option verschwindet nicht still, sie steht mit Grund da:

- `diese Option gehört zu dsv41, nicht zur Engine dieses Modells` — DeepSeek-Flags auf einer Qwen-Engine
  und umgekehrt (`--dspark`, `--ssd-cache`, `--tp` …)
- `dafür sind zwei oder mehr Grafikkarten nötig` — `--pipeline-windows`, `--peer-*`, `--layer-split`, `--tp`
- `dafür muss --draft dflash2 oder auto sein` — `--draft-conf`, `--draft-cap`, `--draft-model`
- `diese Flag kommt in der Engine 0.1.84-… nicht vor` — die Engine selbst wurde befragt
- `nur auf hip-Grafikkarten, dieser Rechner läuft mit cuda` — `STRATA_RDNA2_SGEMM`, `STRATA_SH_STREAM`

Hinweise sind als Hinweise geschrieben, nicht als Verbote: Die Zahlen aus Stratas eigener Studie
(`--spec ≥ 6`: 4-16 % langsamer; `--kv-resident` unterhalb des Kontextes: 22-34 % langsamer) stehen
dabei, weil sie an bestimmter Hardware gemessen wurden — sie entscheiden nicht über deinen Rechner.

## Was ein Lauf auf diesem Rechner gezeigt hat

Gemessen am 20. Dezember 2026 an `iq3_s-256k-tuned` (Qwen3.8-Flash-Next IQ3_S, Engine 0.1.84,
eine CUDA-Karte, 256K Kontext). Nichts davon ist eine allgemeine Aussage über Strata — es ist ein
Beispiel dafür, was die Läufe zeigen.

| | Basis | Kandidat | Gewinn |
| --- | ---: | ---: | ---: |
| `reasoning_effort = none` | 64,5 Wörter/s | 101,9 Wörter/s | **+58,1 %** |
| `reasoning_effort = low` | 64,5 | 59,6 | −7,5 % (abgelehnt) |
| `reasoning_effort = medium` | 64,5 | 61,2 | −5,1 % (abgelehnt) |
| `reasoning_effort = high` | 64,5 | 63,0 | −0,3 % (zu wenig) |

Dazu die Messtechnik, die sich dabei als nötig erwiesen hat:

- **Eine Vorweg-Runde ist Pflicht.** Ohne sie betrug die Streuung der Basis **21,5 %** (kalter
  Seiten-Cache und noch kalte Experten-Tabelle direkt nach dem Start); mit ihr **3,3 %**, und die
  Kontrollmessung der Basis mitten im Lauf wich nur noch **1,0 %** ab statt 5,3 %.
- **Ein kaputtes Einzelfeld darf nicht urteilen.** Die erste Fassung ließ eine Prompt-Messung von
  0,9 Wörtern/s gegen 61 Wörter/s laufen und meldete „+6756 %, nehmen“. Jetzt zählt ein Feld nur,
  wenn beide Messungen es als gültig markieren (Prompt-Runde ab 500 Wörtern, kein Fehler), und eine
  Antwort-Verbesserung gegen eine Verschlechterung der Antwortgeschwindigkeit wird nicht mehr
  aufgerechnet.
- **Ein denkendes Modell schickt seine Wörter als `reasoning_content`.** Wer nur `delta.content` zählt,
  bekommt „der Server hat kein einziges Wort geschickt“ und mißt gar nichts. Beide Ströme zählen,
  Denk-Wörter zusätzlich getrennt ausweisen.
- **Der Zwischenspeicher des Servers misst sonst beim Lesen mit.** Derselbe Prompt, zweite Runde:
  Reaktion **58 ms** statt 1 750 ms, Lesen **41 633** Wörter/s statt 1 378 — die Streuung der Stufe
  betrug 40 254 bei einem Mittel von 20 792. Deshalb beginnt in der Mittel- und Langtextstufe jede
  Runde mit einem anderen Wort.
- **Testanfragen ohne Denk-Platz bekommen keine Antwort ab.** Das Denken füllte das Antwortlimit
  (220 / 24 / 120 Wörter, alles Denken), die Antwort blieb leer und die Prüfung fand nur das Denk-
  Protokoll. Seitdem sind die Tests großzügig (900 Wörter zusätzlich fürs Denken), prüfen die
  **sichtbare** Antwort und kennen den dritten Zustand „nicht gemessen“.
- **Vor dem Engine-Start muss der letzte Prozess fertig sein.** Ein noch sterbender Engine-Prozess
  hielt 9 804 MiB Grafikspeicher, das erste `cudaMalloc` (1 538 MiB) scheiterte mit 980 MiB frei.
  Der Tuner wartet jetzt bis zu 45 Sekunden, bis kein Engine-Prozess mehr läuft.
- **Vor dem Start muss der Port frei sein.** Ein Lauf im Modus „übernehmen“ wollte am 20. Dezember
  ab 17:04 Uhr einen Modellstart, der von vornherein mit „port 8080 is already in use“ endete. Das
  alte Modell antwortete weiter auf `/health`, also hielt der Tuner den Start für gelungen und maß
  drei Läufe lang gegen die alte Engine mit den alten Werten — ein Neustart fand nie statt, weil
  `strata launch --stop` ein Modell nicht kennt, das der Tuner selbst hochgeladen hat. Seitdem prüft
  der Tuner vor jedem Start den Port, hält seinen eigenen Arbeiter auf diesem Port an (und danach
  eine hängende Engine), und bricht mit einer Meldung ab, wenn ein **fremder** Server den Port hält.

## Die drei Stände: rein deutsch, internationalisiert, rein englisch

Es gibt **drei Stände**, hintereinander auf einer Linie — keine drei Nebenbäume:

| Marke | Stand | Was dort steht | Prüfskripte |
| --- | --- | --- | --- |
| `stand1-deutsch` (`deutsch-vor-i18n`) | `c37188c` | Stand 1, rein deutsch: alle Texte hart im Quelltext, keine Sprachschicht | grün |
| `stand2-i18n` (`deutsch-mit-sprachdateien`, Zweig `archiv/deutsch`, `main`) | `f99a19d` | Stand 2, internationalisiert: `sprache.py` mit `sprachen/de-DE.json` **und** `en-US.json` (je 1027 Schlüssel), Deutsch als Rückfall | grün |
| `stand3-englisch` | `f-english-code` | Stand 3, rein englisch: `language.py` mit `locales/en-US.json`; Quelltext, Bezeichner, API-Felder und Schirm-Namen (CSS-Klassen, HTML-IDs, `data-`-Attribute, JS-Namen) englisch (22.12.2026) | neun von zehn ohne Fund; `check_catalog_gaps` meldet die Kataloglücken |

**Gearbeitet wird nur auf Stand 3** (`f-english-code`). Stand 1 und Stand 2 sind eingefrorene
Haltepunkte; Fehler werden nicht dorthin zurückgeholt. Ein Fix, der trotzdem in den i18n-Stand soll,
wird von Hand zurückgeholt: `git cherry-pick`. Die englische Marke `stand3-englisch` steht auf dem
Stand nach der englischen Umstellung: Prüfskripte geschlossen (neun von zehn ohne Fund, `check_catalog_gaps`
meldet weiterhin die Kataloglücken (39 Optionen ohne Vorgabe, zwei Bereiche ohne Bereich — wie vor
der Umbenennung)), der Prüfer `tools/english_names.py` meldet null deutsche Stellen bei
Python-Bezeichnern, Sprachschlüsseln, API-Feldern und Schirm-Namen; Kommentare und Doku bleiben
deutsch. Die Schirm-Namen sind die letzte Stufe: Klassen, IDs, `data-`-Attribute, CSS-Variable und
die JS-Namen heißen englisch, die Felder in den JSON-Vorlagen (`opt.klasse`, `g.titel`) nicht — die
schickt der Helfer so. Die Rückfalltexte in `ui/index.html` und `ui/ergebnis.html` stehen jetzt schon
englisch in der Datei; die Sprachdatei `locales/en-US.json` setzt sie nur noch nach der ersten
Ansicht um.

Herausholen und nebenher ansehen:

```sh
git worktree add ../strata-tuner-i18n archiv/deutsch    # Stand 2, zweisprachig
git worktree add ../strata-tuner-deutsch stand1-deutsch # Stand 1, rein deutsch
```

Geprüft am 22.12.2026 im ausgecheckten Stand 2: `python3 check_measurement.py` läuft dort fehlerfrei
(`Funde: 0`), Stand 1 ebenso. Auf dem englischen Zweig bricht dasselbe Prüfstück mit
`KeyError: 'Reaktion'` ab — dort stehen die Anzeigenamen schon in der Sprachdatei, das Prüfstück nennt
sie aber weiter deutsch. Stand 1 und Stand 2 sind damit die letzten Fassungen, in denen alle
Prüfskripte geschlossen laufen.

Dieses Projekt hat keinen `origin`. Die zweite Kopie auf derselben Platte ist das Bündel
`../sicherungen/strata-tuner-alle-stande-20261222.bundle` (alle Zweige und alle Marken von Stand 1
und Stand 2, `git bundle verify` bestanden).

## Änderungen früherer Fassungen

Die neueste Fassung ist 0.1.4. Jede veröffentlichte Fassung steht auf der
[Veröffentlichungs-Seite](https://github.com/Huppat/Strata_Tuner/releases) mit ihrem Paket; hier stehen
nur die größten Änderungen, zuerst die älteste.

### v0.1.1

Beim Update erzeugte der Installer zusätzlich `strata-tuner.backup-<Datum>.desktop` auf dem Desktop.
Diese Datei wurde als neues Icon angezeigt — das war ein Fehler. [Version v0.1.1](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.1)
überschreibt stattdessen nur `strata-tuner.desktop` und erzeugt keine weiteren Desktop-Starter.
Bereits vorhandene Backup-Icons werden nicht automatisch gelöscht.

### v0.1.2

Das Update über die Seite blieb wegen eines falschen Parameternamens im Update-Thread bei
„update is running“ hängen. [Version v0.1.2](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.2)
korrigiert den Parameter und setzt den Update-Status auch nach einem Fehler zurück. Ein bereits
laufender Helfer muss neu gestartet werden, damit die korrigierte Fassung geladen wird; dabei wird
kein Modell gestoppt.

### v0.1.3

Vier Korrekturen vom 23.12.2026. [Version v0.1.3](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.3):

- Das Automatis-Tuning zeigte rohe Sprachschlüssel wie `option.vram_elastic.text` statt des Satzes
  dahinter. Die Schlüssel werden jetzt vor der Anzeige aufgelöst; `check_auto_options.py` sichert das.
- Neue Optionen aus Strata 0.2.40 nachgetragen: `--batch` / `--batch-mtp` / `--batch-groups` /
  `--prefill-yield-tokens`, `--lookup-max-t` / `--lookup-sizes`, `--pcie-frac` / `--pcie-mode`,
  `--ram-keep-gib` und der Sprungübersprung für Inkling-2-Mini (`STRATA_INK_TAIL_SKIP`).
- Der Knopf „getestete Kandidaten zusammen messen“ auf der Ergebnisseite schickte die verkehrten
  Schlüssel und hing an einer doppelt gelernten Variable; „in die Config schreiben“ schickte
  ebenfalls verkehrte Schlüssel. Beide Knöpfe schicken jetzt, was der Helfer liest;
  `check_ergebnis_flow.py` führt die Seite in Node aus und prüft beide Wege.
- Nur ein Startskript: `anlassen.sh` ist entfallen, `start.sh` startet allein — der Desktop-Starter
  von `install.py` zeigt darauf.
- Die Ergebnisseite ist aufgeräumt: jeder Kandidat und die Basis sind zu- und aufklappbar.
  Geschlossen stehen Name und Tempo-Gewinn — zum Vergleichen muss man nichts öffnen; Messtabelle,
  Testantworten, Bewertungs-Geschichte und Ereignisse sind eingeklappt und bleiben es auch beim
  automatischen Neuladen.

### v0.1.4

Drei Korrekturen vom 23.12.2026. [Version v0.1.4](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.4)

- Neu auf der Ergebnisseite: jedes Ergebnis hat ein eigenes Lösch-Feld (das einzelne X), und oben
  steht der Knopf „delete visible runs“ — er löscht alle Läufe, die die Seite gerade zeigt. Ein
  Messlauf, der gerade läuft, bleibt stehen.
- Die Installation hatte zwei Fehler. Ihr Desktop-Starter setzte den Pfad in Anführungszeichen
  (`Exec="/pfad/start.sh"`) — keine Desktop-Umgebung startet so etwas, das Icon tat nichts mehr.
  Beim Austausch wanderte der Programmordner in eine Sicherung, die Laufzeitdaten blieben dort:
  frühere Messläufe waren nach einer neuen Installation weg. Beides ist korrigiert; `check_install.py`
  hält beides fest. `data/`, `daten/`, `laeufe/` und `sessions/` gehen jetzt mit in die neue
  Installation.
- Jede Seite nennt die Fassung des Helfers unten im Fuß — ohne Terminal sieht man so, welche
  Fassung läuft.

### v0.1.5

Ein neuer Knopf und eine aufgeräumte Readme: [Version v0.1.5](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.5)

- Ein Knopf „Stop engine“ oben auf der Optionsseite beendet jede Strata-Instanz, die hier dient —
  Modell und Engine, jeden benutzten Port. Ein erster Klick fragt nach, der zweite hält an. Nötig
  ist das, weil das Terminal nur die eigenen Startvorgänge kennt: Ein Modell, das der Tuner gestartet
  hat (ein Neustart nach dem Anwenden oder Messlauf), bleibt ihm unbekannt, und `strata launch --stop`
  meldet „Nothing from `strata launch` is running“, obwohl das Modell weiter dient. Angehalten wird
  nur, was als Strata-Server erkannt wird; ein fremder Prozess auf dem Port wird gemeldet, aber nicht
  beendet, und der Helfer auf Port 8790 bleibt stehen.
- Die Readmen nennen die früheren Fassungen nicht mehr einzeln oben: Die Hinweise stehen jetzt
  gesammelt in einem Bereich nahe am Ende („Changes in past versions“ bzw. „Änderungen früherer
  Fassungen“).

### v0.1.18

Der Benchmark wurde umgebaut und zwei Felder im Katalog waren falsch. [Version v0.1.18](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.18)

- Die Optionsliste hat eine neue Spalte **Bench**: Ein Häkchen dort setzt die Option in den
  Messplan — die rechte Karte zeigt nur noch, was gehakt ist, mit den Feldern, die zur Option
  passen: Schalter als Auswahlliste, Zahlen mit Pfeiltasten, bekannte Werte als Liste, und bis zu
  zehn Testwerte pro Option über „Wert hinzufügen“. Stratas eigene Vorschläge (die 16 Hebel,
  Sätze mit mehreren Flaggen) stehen jetzt ebenfalls als Zeilen in der Liste, mit Häkchen wie
  jede Option. Die Suche steht oben über der Liste und nennt nur die Optionsnamen.
- Neuer Feldtyp „auto oder Zahl“: `--expert-cache` bekommt ein Zahlenfeld mit Pfeilen und ein
  Häkchen für `auto`. Der Text sagt jetzt, was die Zahl bedeutet: ein Slot ist ein Experte einer
  Layer, Qwen3.8-Flash-Next hat 24.576 Slots, und ein Slot ist 1,3 bis 2,4 MiB groß.
- Zwei Felder im Katalog waren falsch und sind berichtigt: `--pool-affinity` bot `none`, das die
  Engine ablehnt — jetzt `all`, `auto`, `p-cores`; `--aux-cpus` verlangte eine Zahl, wo die Engine
  nur `off`, `auto` oder eine CPU-Liste annimmt.
- Die Heilung nach dem Update geht jetzt alle Startordner durch: alte Läufe ohne gespeicherten
  Startvorgang, Kopien und Nebendateien wandern ebenfalls auf die installierten Pakete — vier
  Configs standen noch auf Engine-Bauten aus November 2026.
- Jedes Skript hat wieder seinen Ausführbarkeits-Recht (755): `start.sh` ließ sich aus kopierten
  Installationen nicht direkt starten.
- Die Installation fragt nichts mehr: Ein vorhandener Ordner wird ohne Nachfrage überschrieben,
  der Desktop-Starter ohne gleiche Frage ersetzt. Die einzige Meldung steht jetzt am Ende —
  „Installation complete. The icon is on the desktop.“


Der Installer ohne Sicherung: Der Programmordner wird einfach überschrieben (Laufdaten wie `laeufe/`
bleiben stehen), und ein neues `--yes` nimmt Skripten die Rückfragen ab. Die Heilung verdoppelter
Flaggen hält jetzt auch die gespeicherte Vergleichsliste von Strata Control nach — vorher konnte Control eine
geheilte
Flagge als „von Hand entfernt“ lesen und die eigene Argumentgruppe des Benutzers verlieren. Und die
Options-Seite hat eine neue Karte **Auswertung und Empfehlung**: Sie liest die gespeicherten Läufe
dieser Config, sagt zu jeder Option, was sie hier getan hat (schneller, langsamer, Qualität
verloren), empfiehlt die besten Optionen, und die Empfehlung kann per Häkchen in den Korb — siehe
„Auswertung und Empfehlung“: [Version v0.1.17](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.17)

### v0.1.16

Eine Runde Verbesserungen rund um Modellseite und Config-Liste: Die Seite findet die
`.strata`-Pakete der NemoChonk-Bauer jetzt auch auf der Platte; eine fehlende Formen-Engine
wird nachgefragt und geholt, und das geholte Paket stellt die Pfade in den Configs um; eine
Flag, die zweimal in einer Config stand, steht jetzt nur noch einmal; tote Engine-Pfade
wandern zur neuesten Fassung und werden schon beim Helfer-Start geprüft; Hauspfade heißen
auf den Bildschirmen `~/.…` (nie in den Config-Dateien); der Prüfbericht nennt zuerst, was
blockiert, und klappt den Rest ein; Config-Liste und Modellseite prüfen sich beim Laden
selbst; die Engine-Sonden schreiben keine Kernel-Dateien mehr; und das Update startet das
Modell nicht mehr doppelt: [Version v0.1.16](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.16)

### v0.1.15

Die Modellseite kennt jetzt die eigenen Modellordner: grüner Knopf **Modellordner hinzufügen**
(mehrere gehen), Modelldateien werden einen Ordner tief und zwei Ordner hoch gelesen, passende
Funde bekommen ein grünes Badge „found on disk“, und **Aufbau (nutzt deine Dateien)** baut die
Config aus den Dateien, die schon dastehen — siehe „Modelle verwalten“: [Version v0.1.15](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.15)

### v0.1.14

Die Modellseite: alle Familien, die Strata einrichten kann, nach Herstellern gruppiert;
Installieren, Löschen und Reparieren; Karte **Defekt / unvollständig** über
`strata models inspect`; einklappbare Familien und Anbieter-Gruppen — siehe
„Modelle verwalten“: [Version v0.1.14](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.14)

### v0.1.13

Inkling-2-Mini bekommt neue Optionen: ein Kontextfeld (`256K` wird beim Drücken von Enter von
allein zu 262144) und ein Reasoning-Feld mit Zahlen von 0 bis 1 (Pfeiltasten schalten die Stufe
weiter). Auf der Optionsseite steht jeder Wert jetzt nur noch einmal. Und nach dem Anwenden zeigt
vier Sekunden ein grünes Feld „Config written“: [Version v0.1.13](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.13)

### v0.1.12

Inkling 2 config debugged: [Version v0.1.12](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.12)

### v0.1.11

Die Konfigurationsliste trennt die Modellfamilien: [Version v0.1.11](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.11)

- Konfigurationen stehen jetzt nach ihrem Modell: `Qwen3.6 35B A3B`, `Qwen3.8 Flash Next` und
  `Qwen4 35B A3B` sind eigene Gruppen; die alten Gruppen kamen vom Engine-Namen und warfen alles
  zusammen. Jede Auswahl nennt jetzt auch Modellname und Port, z. B. `UD-Q6_K_XL 128K ·
  qwen4-35b-a3b-ud-q6_k_xl · port 8080`. Die Gruppenköpfe sind sortiert. (Ein zweites, unsichtbares
  `_family` im Modul zog bisher die Engine-Familie in die Config-Liste.)
- Neues Prüfstück `check_config_gruppen.py` (liest nur): die drei Qwen-Zweige müssen getrennte
  Gruppen sein, jeder Eintrag muß eine Familie tragen.

### v0.1.10

Startdateien, die keinem Update mehr davonlaufen: [Version v0.1.10](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.10)

- Nach einem Update schreibt der Helfer jetzt alle bekannten Startdateien um: Jeder Verweis auf
  `components/control`, `components/engine` oder eine Formen-Engine, der auf ein gelöschtes Paket
  zeigt, bekommt das installierte (bei control den Ordner aus dessen active.json, bei Bauten den
  neuesten mit derselben Bau-Endung). Vor jedem Start — Messlauf wie Knopf — ebenso; die alte
  Datei bleibt als `.vor-tuner` erhalten. (23.12.2026: eine Nemochonk-Datei mit gelöschtem
  `control/0.1.90` endete im FileNotFoundError.)
- Neues Prüfstück `check_paths.py` (liest nur): tote Verweisungen müssen umgeschrieben werden,
  lebendige bleiben, die Bau-Endung muß erhalten bleiben.

### v0.1.9

Wieder übersetzte Überschriften: [Version v0.1.9](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.9)

- Die Gruppenüberschriften auf der Optionsseite standen auf `group.server.title` und ähnliches:
  Seit der Englischen Umbenennung trägt `catalog.GROUPS` Sprachschlüssel, `groups_text` gab sie
  aber unverändert weiter, und der Schirm zeigt sie wörtlich. Die Antwortklassen-Texte hatten
  denselben Mangel in `beginning()`.
- Der Wächter `check_http.py` prüft jetzt mit, dass die Gruppen übersetzt zurückkommen.

### v0.1.8

Derselbe Umbau-Fehler, diesmal auf der Sende-Seite: [Version v0.1.8](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.8)

- Ein eingetragener Testwert startet den Messlauf wieder. `sweepStart` schickte jeden Eintrag des
  Laufs im Schlüssel `values`, der Helfer liest aber `werte` — jeder Lauf meldete
  „reasoning_effort: ungültiger Bereich (’von‘)“ und begann nicht.
- Der Wächter `check_http.py` prüft jetzt auch die Schlüssel in den Einträgen des Messlaufs: gegen
  das, was der Helfer dort liest. Gegen ihn meldet die alte Verwechslung wieder.

### v0.1.7

Eine Reparatur am Messplan: [Version v0.1.7](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.7)

- Ein Testwert, den du links bei einer Option einträgst, steht wieder rechts im Messlauf und wird
  wieder gemessen: Die Englische Umbenennung (22.12.2026) schrieb den Wert im Schlüssel `values`,
  der Messplan, der Messlauf und „Übernehmen im Korb“ lasen aber weiter `werte` — der Wert fiel
  dadurch still heraus. Beim Laden eines gespeicherten Plans wird ein altes `values` jetzt auf
  `werte` gesetzt.

### v0.1.6

Options-Vorlagen für jede Modellfamilie, die Strata kennt: [Version v0.1.6](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.6)

- Der Katalog kennt vier Familien mit eigener Vorlage, eigenen Sätzen und eigenen Optionen mehr:
  Muse-Glimmer 1.5 30B (beide Startdateien, `component:strata-muse` und `component:strata-glimmer`),
  DeepSeek-V4.1-Flash-1214, inclusionAI Ling-3.2-Air und Tencent Hy4-Flash. Der Katalog wächst von 202
  auf 263 Optionen; 53 davon sind neue Engine-Reihen für diese Familien. Welche Startdatei zu welcher
  Familie gehört, sagt die Tabelle „Welche Familien der Tuner kennt“.
- Die Schalter dieser Engines sind **gelesen, nicht gemessen**: Keine ist auf diesem Rechner installiert,
  `extract_flags.py` nimmt die Namen deshalb aus der installierten Control-Fassung 0.1.92, und jeder
  Optionssatz dieser Familien sagt „read from the Control package, not measured“. Ein Schalter, den die
  Steuerung einer Familie ausdrücklich **nicht** nennt (`--batch`, `--vram-reserve-mib`,
  `--resident-budget-gib`, `--pool-workers`), steht in der Inventur als `not_taken` und wird nicht
  angeboten.
- `data/inventur.json` wird jetzt zusammengeführt statt neu gebaut: Was ein früherer Lauf schon wußte,
  bleibt erhalten. Ohne das wären 42 der 194 Qwen-Schalter verloren gewesen — sie stammen aus einem
  Quelltext-Checkout, der nicht mehr hier liegt.
- Reasoning je Familie: Ling 3.2 entscheidet nur an oder aus, Hy4-Flash hält drei Zustände hinter seinen
  fünf Namen, und Muse-Glimmer hat kein „aus“.
- Neue Prüfstück `check_families.py` (liest nur): jede Startdatei, jedes Engine-Programm, jede Familie
  und jede Reasoning-Stufe wird mit der Control-Fassung auf der Platte verglichen; dagegen laufen vier
  absichtlich falsche Tabellen — alle vier müssen melden.
- Das automatische Tunen wählt den Kontextschalter je Familie (`--ctx` bei NemoChonk und Ling 3.2,
  `--max-context` bei den andern) und bietet bei Hy4-Flash nur `off` und `dfly2` als Entwurf an.

## Grenzen, die ich kenne

- Der Hilfetext der Qwen-Engine bricht nach 203 Zeilen mit einem **Segfault** ab (Rückgabewert 139)
  und nennt 76 von 192 Flags nicht — darunter `--expert-cache`, `--adapt-*`, `--pool-*`, `--pcie-frac`,
  `--layer-split`. Deshalb wird die Inventur aus dem Quelltext-Parse-Block ergänzt. Der Hilfetext allein
  wäre eine unvollständige Grundlage.
- Die **DeepSeek-Engine (`strata-dsv41`) ist auf diesem Rechner nicht installiert**. Ihre 48 Flags stammen
  aus `src/dsv41/ds4_main.cpp` und aus der Control-Fassung 0.1.92. Sobald sie installiert ist, kommen ihre
  Flags zusätzlich aus ihrem eigenen Hilfetext.
- Die Engines von **Muse-Glimmer, Ling 3.2 und Hy4-Flash sind hier auch nicht installiert**: ihre Schalter
  sind aus der Control-Fassung 0.1.92 **gelesen**, und ihre Optionstexte sagen das („read from the Control
  package, not measured“). Ihre Vorgaben sind unbestätigt, und ein Messlauf auf einer dieser Familien steht
  aus. Die **NemoChonk**-Engine ist installiert, schreibt aber bei `--help` nur zwei Zeilen und hört dann
  auf; ihre 55 Schalter sind deshalb ebenfalls gelesen.
- Der Tuner schreibt nur in die **aktive Installation** (`~/.local/share/strata/install`,
  `~/.local/state/strata/launch`) und, über das Dateiauswahlfenster, an den Pfad, den du angibst.
- Ein Messlauf startet Engines. Das ist Arbeit am Rechner; jeder Lauf ist absichtlich knapp gehalten
  und lässt sich abbrechen.
