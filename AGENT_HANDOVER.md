# AGENT_HANDOVER — Strata-Tuner

Erstellt: 25.12.2026. Auftrag: vollständige Übergabe an einen neuen Agenten.
Diese Datei ist die einzige neue Datei des Projekts; alle anderen Dateien sind
unverändert geblieben.

**Wichtigster Grundsatz zuerst: Es gibt Unstimmigkeiten im Git-Zustand. Lies
Abschnitt 2 und 7 zuerst, bevor du irgendetwas commst, mergst oder pushst.
Nichts ohne ausdrückliche Zustimmung des Benutzers tun (Regel des Benutzers).**

---

## 1. Projektübersicht

**Zweck.** Der Strata-Tuner ist ein Einstellungs-Werkzeug für die lokale
KI-Modell-Software „Strata“ (Strata Control + Engines). Er misst jede Option
am laufenden Modell, zeigt Ergebnisse, schreibt gute Werte in Configs und
verwaltet Modelle: Installieren, Löschen, Reparieren, Modelle von der Platte
finden und daraus ein Setup bauen. Alles über einen kleinen lokalen Helfer.

**Architektur (alles reine Python-stdlib + HTML/JS/CSS, nichts Kompiliertes).**

| Teil | Datei | Aufgabe |
| --- | --- | --- |
| Helfer/Server | `tuner.py` + `ui/` | HTTP-Helfer auf `127.0.0.1`, zwei Seiten: `index.html` (Optionen, Messlauf) und `ergebnis.html` (Ergebnisse); außerdem Modellseite `models.html`/`ui/models.js` |
| Wissensbasis | `catalog.py` | 263 Optionen mit Texten, Typ, harter Grenze, Vorgabe, Ergebnis-Spalte, Bedingungen |
| Inventur | `extract_flags.py` | holt Schalter aus `--help`, Quell-Parse-Block und Control-Paket; schreibt `data/inventur.json` (wird **gemerged**, nicht neu gebaut) |
| Geltung | `usage.py` | prüft je Option, ob sie hier gilt (Grau-Markierung + Grund) |
| Strata-Anbindung | `strata_io.py` | Configs finden/lesen/schreiben (Sicherung `.vor-tuner`), Engine anhalten/neu starten, `strata`-Kommandos, Ordner-Dialog, Modell-Fund (`model_funde()`) |
| Messung | `measure.py`, `sweep.py` | Messblock (kurz/mittel/lang) über `/v1/chat/completions`, Gruppenläufe |
| Automatik | `auto_tune.py`, `auto_check.py` | automatisches Tunen: passende Optionen auswählen und messen |
| Start | `start.sh`, `start_helper.py` | startet den Helfer im Hintergrund; beendet vor neuem Start **nur** den verifizierten eigenen Helfer auf dem Port — niemals den Modellserver |
| Prüfer | `check_*` | viele reine Prüfläufe (Namen/IDs, HTTP-Schlüssel, Familien, Pfade, Draft, LAN, apply_changes, Messung, Neustart, Update, Modellfunde u. a.) |

**Sprachen/Versionen.** Python 3 (hier 3.14, auf Mint 3.12, beide okay),
HTML/JS/CSS für die Seiten, `node` nur für `check_ergebnis_flow.py`.
Keine Pip-Pakete; nur stdlib.

**Wichtige Dateien/Ordner (Projekt).** `README.md` (englisch, maßgebliche
Doku) und `README.de.md` (deutsch, inhaltlich gleich), `locales/en-US.json`
(alle UI-Texte; Schlüssel deutsch, Werte englisch), `data/`
(`inventur.json`, `optionen-*.json` der Control-Fassungen), `ui/`
(Seiten, `style.css`, `models.js`), `AGENTS.md` im **Home**
`/home/hubi/AGENTS.md` (Regeln des Hauses Strata, **nicht** dieses Projekt).

## 2. Aktueller Entwicklungsstand — ACHTUNG: drei Stände!

1. **Veröffentlicht und bei GitHub (origin/main): v0.1.15** (Tag `v0.1.15`,
   GitHub-Release „Fassung 0.1.15“ mit `strata-tuner.zip`). Stand `4130932`.
   Modelle-Seite mit Modellordner-Wahl, Funden auf der Platte, „Setup (uses
   your files)“, Installieren/Löschen/Reparieren, Defekt-Karte.
2. **23 weitere, fertige Commits NUR auf System „Hubix“**
   (`/run/media/hubi/c7604aab-44bb-48c4-b828-bf46cba28b92/home/hubi/projekte/strata-tuner`,
   HEAD `7ef2835`, Arbeitsverzeichnis sauber, **nichts gepusht**).
   Von 4130932 aus gezählt, unten in Abschnitt 7 aufgelistet:
   Fehlerbehebungen an Modellseite, Config-Liste, Prüfbericht,
   Engine-Nachholen, Dopplungen, `~`-Anzeige, `.strata`-Modelle u. a.
   **Diese Arbeit ist bei GitHub nicht enthalten** — das ist der wichtigste
   Grund für diese Übergabe.
3. **Uncomittierter Arbeitsstand (WIP) auf diesem System hier**
   (`/home/hubi/projekte/strata-tuner`, 5 Dateien, Stand des Arbeitsbaums vom
   Abend des 25.12.2026, 14:21–16:32 Uhr): `catalog.py` (Grenzen für
   `--max-ckpts`, `--eos`), `check_nemochonk_pack.py` (Control-Fassung
   dynamisch aus `active.json` statt starr 0.1.90), `check_update.py`
   (`config_on_port`-Antwortvorrat + `update_fix_config` ausgemimt),
   `extract_flags.py` (Metavar-Fehler bei „A/B arm“-Texten),
   `locales/en-US.json` (einmal neu sortiert + neue Schlüssel).
   **Herkunft unbestätigt (nicht überprüfbar):** tauchte nach
   Server-Neustarts dieser Sitzung hier auf; vermutlich ein anderer
   OpenCode-Lauf auf diesem Rechner. Nicht als abgeschlossen ansehen, erst
   gegen Prüfläufe bestätigen.

**Was funktioniert (bestätigt gemessen/genutzt):**
- v0.1.15: alles aus dem README-Abschnitt „Manage models“ (Modellordner
  hinzufügen, Fundkarte, Setup aus eigenen Dateien via `strata install
  --gguf-dir`, Installieren/Löschen/Reparieren).
- Auf Hubix: die 23 Commits sind durch, alle Prüfer grün (Ausnahmen siehe 4/6),
  Helfer lief, Modellserver auf 8080 lief durchgehend unverändert (Protokoll
  in Abschnitt 8).

**Was teilweise/fehlerhaft ist:** siehe Abschnitt 6 (offene Liste).
Die WIP-Dateien sind **nicht** verifiziert.

**Nächste Aufgabe (vorrangig):** Git-Lage klären und die 23 Hubix-Commits
sicher ans Ziel bringen — siehe Abschnitt 9, Schritt für Schritt. Danach die
offenen Punkte aus Abschnitt 6.

## 3. Technische Details

**Start/Deployment.**
- Entwickler-/Arbeitskopie: `~/projekte/strata-tuner` (gleicher Pfad auf den
  anderen Systemen, damit OpenCode-Sessions ihn finden).
- Live-Deployment hier: `~/Programme/strata-tuner` (Port 8790); auf Hubix
  analog `~/programme/strata-tuner`.
- Start: `cd ~/projekte/strata-tuner && ./start.sh --port 8790`;
  Stop: nur über die PID-Regel von `start_helper.py` (stoppt nur den
  eigenen Helfer auf dem Port, PID-verifiziert).
- Seiten: `http://127.0.0.1:8790` (Optionen) und `/models.html`.
- Build/Paket: `git archive --format=zip -o strata-tuner.zip <tag>` →
  Release-Asset via `gh release upload -R Huppat/Strata_Tuner <tag> …`.

**Konfiguration/Dateiformate (alles JSON).**
- Helfer-Einstellungen: `~/.config/strata-tuner/einstellungen.json`
  (`modell_ordner` = Liste der gewählten Modellordner; ohne diese Datei startet
  der Helfer sauber von vorn). **Auf den anderen Systemen bewusst nicht
  mitkopiert** (frische Testsysteme).
- Strata-Config-Sätze pro Start: `~/.local/state/strata/launch/*.json`
  (`args` = generiert, `user_args` = die eigenen Werte, `user_args` gewinnt);
  Presets `~/.config/strata/launch-presets/`, Profile `~/.config/strata/profiles/`.
- Inventur: `data/inventur.json` (gemerged).
- UI-Texte: `locales/en-US.json` — Schlüssel deutsch/englisch gemappt,
  Platzhalter `{…}`.
- **Regel:** Payload-Schlüssel zwischen UI und Helfer bleiben deutsch
  (`send()`-Namen wie `pfad`, `werte`), angezeigte Texte englisch.

**Umgebungsvariablen/Ports.**
- Modellserver Strata auf **8080** — niemals anhalten/umkonfigurieren
  (Benutzerregel, mehrfach bestätigt).
- Helfer-Port 8790. Beim Prüfen schützt die Umgebungsvariable
  `STRATA_TUNER_PRUEFUNG` (definiert in `strata_io.py`, genutzt in
  `check_restart.py`, `check_run.py`, `check_update.py`, `check_lan.py`) das
  laufende Modell vor dem Anhalten.
- API-Schlüssel: nie ausgeben; Strata-Key ggf. via `strata launch --show-key`
  (nicht Teil dieses Projekts).

**Systeme/Mounts (fürs Debuggen wichtig).** Vier Zielsysteme, alle User
`hubi` (uid 1000), gleicher Heim-Pfad:
- Dieses System: CachyOS/Arch, `nvme0n1p10` („System“).
- mint-a (Mint 22.3) = `/mnt/media/mint-a`, mint-b (Mint 22.3) =
  `/mnt/media/mint-b`, linux3 (Zorin 18.2) = `/mnt/media/linux3`.
- Hubix (Arch-Abkömmling, ext4 UUID c7604aab …) = `sdd2`, hier meist unter
  `/run/media/hubi/c7604aab-44bb-48c4-b828-bf46cba28b92` eingebunden
  (am 25.12. per `udisksctl mount` gemountet).
- Modelldateien auf Partition „HiSpeed“ (nvme0n1p6). **Mount-Namen
  unterscheiden sich:** Mint `/mnt/media/HiSpeed/...`, Hubix
  `/run/media/hubi/HiSpeed/...` — deshalb können Pfade auf Hubix dort
  anders heißen (das ist kein Fehler des Tuners).

**OpenCode/Session-Kontext der Systeme.** Am 24.12. wurden OpenCode
(v2.6.7), die Sessions-Datenbank (10 Sessions) und das Projekt auf alle vier
Systeme geklont (identische Pfade `~/projekte/strata-tuner`).
Die Arbeitssitzung auf Hubix war `ses_d56230d10ffeAQDTplWlwb94YS`
(22:02 bis 04:11, 141 Textteile) — ihr **vollständiger Wortlaut** liegt hier
als Datei `/tmp/opencode/hubix-sitzung.txt` (das Verzeichnis ist flüchtig:
erneuter Export aus der Hubix-DB ist unten in 9 erklärt).

**GitHub.** Repo `https://github.com/Huppat/Strata_Tuner`. Branch lokal
`f-english-code`, er zeigt auf `origin/main` (Push mit
`git push origin HEAD:main`). Zweig `bilder` enthält nur Bildschirmbilder
(`bsp1.png`–`bsp4.png`, rohe URL
`https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/…`). Tag `v0.1.15`
+ Release (Asset `strata-tuner.zip`). `gh` mit `-R Huppat/Strata_Tuner`
verwenden, wenn das aktuelle Verzeichnis kein Git-Ordner ist.

## 4. Bisherige Entscheidungen

**Aus dieser Sitzung (Modellordner, v0.1.15):**
- Grüner Knopf „Add Model Folder“ (System-Dialog zenity/kdialog/osascript/powershell);
  jeder Klick legt einen Ordner fest; Liste in `einstellungen.json`, Pillen
  entfernbar. Grund: Auf frischen Systemen weiß Strata oft nicht, wo die
  Dateien liegen.
- **Keine Auto-Anzeige erkannter Ordner** (Benutzer: „zu viele Ordner“);
  Installationsdatensätze nennen Ordner, die werden **still** mitgescannt.
- Scan-Tiefe: gewählter Ordner 1 Ebene abwärts; Eltern/Großeltern je 1 Ebene,
  wenn dort Ordner liegen; Obergrenze 4000 Ordner / 25 s je Wurzel, Hinweis
  „the scan stopped early“.
- Familien-/Baugrößen-Zuordnung über Namensstamm mit Rand-Regex +
  Titelwort-Zählung; mmproj/mtp/dflash/dspark/ple-… werden nie zugeordnet,
  <1 MB übersprungen; Scherbengruppen je Ordner+Stamm.
- „Setup (uses your files)“ = `strata install --family F --model M --yes
  --gguf-dir <fundordner>` — Strata schreibt echte Config, **keine**
  Minimum-Configs (alte Entscheidung fiel).
- Knopffarben: blau = Standard, Stop/Löschen rot, neue Knöpfe grün.
- Readme muss neue Funktionen je Fassung zeigen (Vorstellung im
  „Manage models“-Teil, nicht nur Changelog).
- Bildschirmbilder: dunkles Theme per echtem `prefers-color-scheme`
  (CDP-emuliert gegen `chrome-headless-shell`; `--force-dark-mode` tut es
  nicht), und **Ordnernamen/Pfade werden im Bild unlesbar gemacht**
  (Mosaik-Streifen über der Textspalte; Seiten-URL `http://127.0.0.1:8790/models`).

**Aus der Hubix-Sitzung (23 Commits, Details im Log-Abschnitt 8):**
- Startdatei-Heilung: Tote Paketpfade wandern zur neuesten Fassung
  (`a29c1a3`), jetzt für **alle** Dateien einer Config (`37ef647`), Prüfung
  schon beim Helfer-Start (`2e95540`).
- Engine-Sonden schreiben keine Kerne mehr: `--help`-Absturz der Engine 0.1.73
  füllte `/var/lib/coredump` (128 MB je Sonde) — `77945d6`.
- Update startet das Modell nicht mehr doppelt: Nach dem Update wartet der
  Tuner auf Strata eigenen Neustart — `d1e551c`.
- `--resident-cpu-experts` braucht mmap; Engine lehnt ab — Katalog gab sie
  vorher frei (`941c6fb`).
- Config-Liste nimmt eine ganze Datei auf („Datei wählen“), doppelte
  Dateiwahl ohne „-2“, Portzahl raus (steht bei allen da, sagt nichts),
  Selbst-Prüfung beim Laden (`e192a77`, `961c7f2`, `b5981dc`, `cbcafd1`).
- Feed-Grund genannt, wenn es für diese Form nichts gibt (`59f943b`);
  fehlende Formen-Engine wird nachgefragt und nachgeholt (`77a525b`, `2294e87`),
  das geholte Paket zieht die Pfade (`vision.exe`/`cwd`) automatisch nach
  (`ea0a259`); Bildprogramm (`strata-vision`) gehört zum Engine-Paket, nicht
  zum Modellordner — also kein zweiter eigener Fehler.
- Dopplung: Eine Flag mit anderem Wert in `args` und `user_args` — die Gruppe
  in `args` fällt weg, wirksam bleibt `user_args` (`heal_dopplungen()`,
  läuft vor jedem Start und im Update; `0b9390e`).
- Hauspfade auf dem Bildschirm als `~/.…`, **nie** in den Config-Dateien
  (Strata liest `args`/`cwd` wortwörtlich ohne `expanduser`; `~` würde den
  Start killen) (`816c43f`, `7a29a45`).
- Prüfbericht: blockierende Funde offen, Rest eingeklappt (`6c5031a`).
- `--kv-resid…`-Regel nennt jetzt beide Engine-Bauten der Familie (`6b85812`).
- NemoChonk-Pakete sind eine einzelne `.strata`-Datei (+ Tokenizer-Ordner);
  der Fund-Scan kannte nur `.gguf`/`.safetensors` — jetzt `.strata` dabei und
  neuer Prüfer `check_model_funde.py` (`7ef2835`).

**Verworfen/umgebaut:** Alte Minimum-Config-Idee; Pillen-Automatik (s. o.);
helle Bildschirmaufnahmen und erste Mosaik-Versuche (zu unruhig, zu viel
fehlerhaft lesbar) → jetzt fester Mosaik-Streifen über der Pfadspalte;
`--force-dark-mode` (geht am Helfer-Design vorbei) → echtes dunkles Schema per CDP.

## 5. Arbeitsregeln und Benutzerpräferenzen

- **Sprache:** Antworten an den Benutzer deutsch; UI-Texte und Code-Kommentare
  englisch (`locales/en-US.json`); Doku-Texte schlicht und kurz, Zahlen nur
  mit Messung („womit gemessen“).
- **Nichts committen/pushen ohne ausdrückliches Wort des Benutzers** —
  auch kein GitHub-Release, kein Löschen, kein Umziehen fremder Dateien.
- **Modellserver auf 8080 niemals an- oder abstellen**; Helfer beenden nur
  seinen eigenen verifizierten PID (Regel in `start_helper.py`; der
  Prüfmodus `STRATA_TUNER_PRUEFUNG` verbietet echtes Stoppen ganz).
- `pkill -f 'python3 tuner.py'` gefährlich (trifft die eigene Shell):
  Helfer nur über exakte PID oder `start.sh`-Regel neu starten.
- Readme-Zweisprachigkeit immer zusammen pflegen (`README.md` + `README.de.md`).
- Bei GitHub-Bildfehlern: Die Link-Zeile mit `](url)` muss erhalten bleiben —
  jemand hat schon mal im Web-Editor die URL-Zeile entfernt und das Bild war weg.
- Auf den Testsystemen bleibt der Tuner bewusst jungfräulich (keine
  `~/.config/strata-tuner`, kein Deployment) — so sollen Fehler frisch
  auftreten; dort nichts „reparieren“, indem man Konfigs hierher kopiert.
- **Besonders kritisch:** `tuner.py` (Routen, Beendigungsregeln),
  `strata_io.py` (schreibt echte Configs), `locales/en-US.json`
  (Schlüssel-Reihen), `start.sh`/`start_helper.py`, `README*`.

## 6. Offene Aufgaben und Roadmap (priorisiert)

1. **Git-Lage klären + Hubix-Arbeit sichern (pushen):** 23 Commits sind nur auf
   Hubix, die WIP-Dateien hier sind ungeklärt — Ablauf in Abschnitt 9, und
   dafür **erst** das Benutzerwort abwarten.
2. **WIP-Herkunft klären:** die 5 Dateien von hier (Abschnitt 2.3) stammen
   wahrscheinlich aus einem anderen OpenCode-Lauf dieses Rechners — erst
   gegen die Prüfer laufen lassen und dem Benutzer nennen, dann entscheiden
   (weiter so oder verwerfen). Nicht als fertig annehmen (nicht überprüft).
3. Hubix offen (dort angesagt, Umsetzung bisher **nicht** beauftragt):
   - „in use“-Markierung auf der Modellseite (welches Modell dient gerade,
   Port/Config) — angeboten, offen.
   - Neustart nach Update öffnet weiter die Port-Config statt der offenen Config.
   - 4 Installations-Sicherungen auf Hubix `~/programme/strata-tuner.backup-20261224-200017` …
   `…-20261225-014911` — Löschen bisher nicht erlaubt (nur nach Wort).
4. **Bekannte Prüfausnahmen:** `check_catalog_gaps.py` meldet Katalog-Lücken
   der Familien qwen/dsv41 (seit älterem Stand, nicht neu);
  `check_nemochonk_pack.py` suchte 0.1.90 statt der aktiven Fassung — der
   WIP-Fix hier (dynamisch über `active.json`) wäre die Lösung, aber
   **unbestätigt** (siehe 2.3).
5. Fassung entscheiden: Die 23 Commits brauchen eine Version/Release
   (z. B. 0.1.16) — Vorgehen Release: Tag, `git archive` → `strata-tuner.zip`,
   `gh release create … -R …`, Readme-Changelog + Vorstellung, immer deutsch/englisch.
6. Wenn Hubix-Arbeit gesichert ist: Auf den Test-Systemen weiter am
   Modell-Verwalten debuggen (Fehlerbilder dort entstehen lassen).

## 7. Git und Projektzustand (Stand 25.12.2026, dieses System)

- Branch lokal: `f-english-code` @ `4130932` == `origin/main` == v0.1.15 +
  Readme-Bild-Fix („Bild-Links wieder einsetzen“).
- Arbeitsverzeichnis hier: **nicht committet, 5 Dateien** (`catalog.py`,
  `check_nemochonk_pack.py`, `check_update.py`, `extract_flags.py`,
  `locales/en-US.json`) — Inhalt siehe Abschnitt 2.3; **nicht** committen,
  bis Herkunft/Geprüft geklärt ist.
- Hubix: `f-english-code` @ `7ef2835`, **23 Commits voraus** (gegenüber 4130932),
  Arbeitsverzeichnis sauber, nichts gepusht. Commits (älteste zuerst):
  `a29c1a3` Startdatei-Heilung Paketpfade, `37ef647` alle Dateien einer Config,
  `d1e551c` Doppel-Start nach Update, `941c6fb` mmap-Regel,
  `2e95540` Prüfkopf je Startdatei/Modell, `816c43f` `~`-Anzeige,
  `e192a77` Datei-wählen nimmt Config, `b5981dc` Portzahl raus,
  `961c7f2` doppelte Dateiwahl ohne „-2“, `ee95474` Config-Liste selbst nach,
  `d256ce7` Port-Hinweis weg, `2294e87` fehlende Engine nennt Grund,
  `77a525b` Engine wird angefragt und geholt, `88c7261` Knopf + Pack-Prüfer,
  `59f943b` Feed-Grund, `cbcafd1` Config-Liste sieht fehlende Engine + Seitenprüfung,
  `6c5031a` Prüfbericht blockierend/eingeklappt, `6b85812` kv-resid-Regel beider Bauten,
  `ea0a259` Paket zieht Pfade + Bildprogramm nicht doppelt,
  `0b9390e` Dopplung args/user_args, `7a29a45` `~/.…`-Anzeige alle,
  `7ef2835` `.strata`-Pakete finden (+`check_model_funde.py`).
- Besondere Hinweise: Die Historie wurde einmal umgebaut (Filter-Branch,
  frühere Adapter-Commits sind verloren — nichts zurückerwarten). Einmal
  fielen uncomittete Dateien eines Worktrees einfach weg — `git ls-tree HEAD`
  prüfen, bevor du Vermutungen aufstellst.

## 8. Wichtige Informationen aus den Gesprächen

- **Diese Sitzung** (hier): Modellordner-Funktion gebaut und v0.1.15
  veröffentlicht; Readme-Bilder dunkel + Pfade unlesbar gemacht; Web-Edit
  des Benutzers löschte die `](url)`-Zeile der Bilder (Grund für „kein Bild“),
  mit Commit 4130932 gefixt; Projekt/OpenCode/Sessions auf die 4 Zielsysteme
  geklont (Auftrag, ohne Tuner-Konfig — Testsysteme sollen jungfräulich bleiben).
- **Hubix-Sitzung `ses_d56230d10ffeAQDTplWlwb94YS`** (24.12 22:02 → 25.12
  04:11) — vollständiger Wortlaut in `/tmp/opencode/hubix-sitzung.txt`.
  Kurzfassung: Suche der Sessions auf den Laufwerken; 23 Fehlerbehebungen der
  obigen Liste; Protokoll-Beweise, dass auf Hubix der Helfer neu anlief und
  der Modellserver 8080 durchlief (`qwen4-35b-a3b-ukisai…`, später
  `nemoc…` `max_context 204800`; `strata-vision` CPU-Lader, 27 Schichten).
  Die UkisAI-Config gilt seither als „startbar“ ohne blockierende Zeile
  (Protokoll-Auszug, nicht unabhängig verifiziert). Die Prüfung
  `check_nemochonk_pack` war auf Hubix **die bekannte Ausnahme** wegen Control 0.1.90;
  der Feed stellte q4_lite 0.1.94 bereit und installierte sie dort (Protokoll,
  0,95 GB / 1,63 GB).
- **Session-DB-Kopie auf dem Laufwerk „System“:** enthielt dieselben
  Sessions — die dortige Suche ergab nichts Neues.

## 9. Übergabe-Anweisungen

**So fängst du an (in dieser Reihenfolge):**

1. **Nur lesen:** `git status` und `git diff` in
   `~/projekte/strata-tuner` (dieses System: 5 WIP-Dateien), dann
   `git -C /run/media/hubi/c7604aab-44bb-48c4-b828-bf46cba28b92/home/hubi/projekte/strata-tuner log --oneline -30`.
   Die 23 Commits sind die neue Arbeit, nicht dein Ziel zum Anfassen.
2. `README.md` (und `README.de.md`) lesen für Verhalten der Modellseite und
   der Prüfregeln; `/home/hubi/AGENTS.md` für die Hausregeln (Strata-Seite,
   NICHT dieses Projekt).
3. `/tmp/opencode/hubix-sitzung.txt` vollständig lesen (lückenloser Wortlaut
   der Hubix-Arbeit). Wenn `/tmp/opencode` flüchtig ist: DB erneut lesen über
   `sqlite3 "file:/run/media/…/.local/share/opencode/opencode.db?mode=ro"` →
   Tabellen `session_message`, `session_part` (Spalte `type='text'`, `data` = JSON),
   `session_id = 'ses_d56230d10ffeAQDTplWlwb94YS'`. (Rollen stehen dort nicht
   im Rollen-Feld; die Textteile enthalten die Aussagen beider Seiten.)
4. **Lage dem Benutzer nennen und erst dessen Wort abwarten:**
   a) Wohin sollen die 5 WIP-Dateien hier (Herkunft unklar)?
   b) Darfst du die 23 Hubix-Commits nach GitHub pushen? (Wenn ja:
   `git fetch /run/media/…/projekte/strata-tuner f-english-code` →
   `git merge --ff-only FETCH_HEAD` klappt erst, wenn die WIP-Dateien geordnet
   sind (stash/commit/verwerfen — nur mit Benutzerentscheidung), und dann
   `git push origin HEAD:main`.)
   c) Fassung 0.1.16 freigeben lassen.
5. **Erst wenn die Git-Lage geklärt ist:** Hubix-Commits lokal prüfen lassen
   (`./check*`-Aufrufe siehe README „The components“) und die offenen Punkte
   aus Abschnitt 6 angehen (zuerst: „in use“-Markierung;
   Neustart-nach-Update-Problem).

**Unbedingt ungeprüft lassen (lieber nicht anfassen ohne Wort:**
1. Alles unter `~/Programme/strata-tuner` und `~/programme/…` auf allen
   Systemen (Live-Deployment, Backups); nichts löschen ohne Zustimmung.
2. Die Strata-Installationen `~/.local/share/strata`, Launch-Config-Sätze
   `~/.local/state/strata/launch/*.json` (werden vom Tuner geschrieben — nur
   wenn der Auftrag ausdrücklich eine Config-Änderung will).
3. `einstellungen.json` auf den Testsystemen (bewusst jungfräulich halten).
4. Alle Readme-Bild-Linkzeilen `…](…)` — die URL-Zeile ist heilbar (siehe Abschnitt 8).

**Stand, wo die Arbeit steht:** Entwicklung ist auf Hubix beim Stand
`7ef2835` (sauber) und soll von dort geholt und gepusht werden, sobald die
Git-Lage hier geklärt ist (siehe 9/4). Die WIP-Dateien auf diesem Rechner sind
derweil ungeklärt — bitte nicht als fertige Arbeit betrachten.

**Konkrete Fortsetzung nach der Klärung:** Hubix-Commits übernehmen, grünen
Prüflauf auf diesem Rechner zeigen, Version 0.1.16 beschließen und als Release
bringen, dann auf den Testsystemen das Modell-Verwalten weiter testen und
Fehler von dort sammeln.

---

**Ehrliche Klarstellung:** Diese Datei wurde rein lesend erstellt. Die Angaben
zu Hubix-Vorgängen stammen aus Protokollen des laufenden Tuners/Servers und
sind teils nicht unabhängig verifiziert (als solche gekennzeichnet). Der volle
Wortlaut der Hubix-Sitzung liegt nur in `/tmp` bzw. in der Hubix-Datenbank
vor — siehe Punkt 9/3.
