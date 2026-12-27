# Strata Tuner

**Alle Strata-Einstellungen auf einer Webseite — und ein Klick, der zeigt, was auf diesem
Rechner wirklich schneller wird.** Das Tuning-Werkzeug für
[Strata](https://github.com/Niko1221/Strata). Die englische Version steht in
[README.md](README.md).

<img src="social-preview.png" alt="Strata Tuner: das Strata-Wortzeichen über dem Tuner-Symbol (ein Tacho)" width="430">

## Direkt installieren

Ein installiertes [Strata](https://github.com/Niko1221/Strata) und Python 3, dann:

```sh
curl -fsSL https://raw.githubusercontent.com/Huppat/Strata_Tuner/main/install.py | python3 -
```

Der Installer sucht mit dir den Zielordner aus, kopiert den Tuner hin und legt das Icon
**„Strata Tuner“** auf den Desktop. Ein Doppelklick öffnet den Browser auf
`http://127.0.0.1:8790` — kein Terminal nötig. Das ZIP-Paket von der [Release-
Seite](https://github.com/Huppat/Strata_Tuner/releases) geht genauso offline:
`python3 install.py`. Updates: den Installer einfach noch mal über denselben Ordner laufen
lassen — Läufe und Einstellungen bleiben stehen, der Installer fragt nichts.

## Was kann es

- **Auto-Tune.** Ein Klick: Jede passende Tempo-Option wird allein gegen den Stand davor
  gemessen, danach wird die Gruppe aller Gewinner noch einmal zusammen gemessen. Jeder
  Kandidat muss dabei drei Testrätsel beantworten (Zählen, Rechnen, eine kurze Geschichte):
  Wer falsch antwortet, fällt raus.
- **Bench-Plan.** Optionen anhäkeln — bis zu zehn Testwerte pro Option — und ein einziger
  Lauf misst alles. Stratas eigene Vorschläge stehen schon in der Liste; die Suche findet
  jede Option beim Namen.
- **Auswertung.** Die Seite weiß, was frühere Läufe zu dieser Config gezeigt haben, und
  empfiehlt die besten Optionen; ein Klick, und sie stehen in der Testgruppe.

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp1.png"
     alt="Configs nach Familien sortiert, Optionen mit der Bench-Spalte, rechts der Messplan" width="430">

- **Jedes Modell, auch aus eigenen Dateien.** Die Modell-Seite installiert alles, was Strata
  anbietet, repariert kaputte Einrichtungen und baut die Config aus Modelldateien, die schon
  auf der Platte stehen — ganz ohne Download. **„Start engine“** und **„Stop engine“** sind
  je ein Knopf. **„Rescan model folders“** liest die Platte neu, nachdem man selbst Dateien
  hinkopiert hat, und prüft jedes eingerichtete Modell gegen seine Config. Wenn ein Ordner
  mehr als ein Modell enthält — solche Ordner lehnt Strata ab — bietet die Seite an, sie zu
  sortieren: ein Ordner je Modell, nach dem Herausgeber benannt.
- **Strata-Updates von der Seite.** Der Tuner prüft, ob es ein neues Strata für diese
  Grafikkarte und dieses Modell gibt, und wechselt erst, wenn der neue Build den Teststart
  bestanden hat.
- **LAN-Seite (optional).** Mit `sh start.sh --lan` steuert ein anderer Rechner im Netz den
  Tuner.

Die Zeile oben zeigt, was läuft — Modell, Engine, Familie, Backend, Karten, Port — und die
Update-Prüfung für diese Karte und dieses Modell:

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp2.png"
     alt="Die Engine-Zeile (Modell, Engine, Familie, Backend, Karten, Port, Bilder) und die Update-Zeile" width="430">

Die Modell-Seite mit ihren Ordnern und den gefundenen Dateien:

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp4.png"
     alt="Anfang der Modell-Seite: der grüne Knopf „Add Model Folder“, der freie Modell-Platz, Familien mit installierten (grün) und kaputten (rot) Zeilen" width="430">

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp3.png"
     alt="Modelldateien aus eigenen Ordnern mit dem grünen Knopf „Setup (uses your files)“" width="430">

Der Tuner arbeitet mit jeder Modellfamilie, die Strata hat — die Optionsliste wird vom Strata
auf dem eigenen Rechner gelesen, nicht aus einer festen Tabelle. übernommen wird nichts ohne
deinen Klick, und jeder Lauf bleibt zum späteren Vergleichen gespeichert.
