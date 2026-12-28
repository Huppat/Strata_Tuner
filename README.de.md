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

**Schon Modelle vorhanden?** Einmal Strata installieren und in Strata ein vorhandenes
Modell installieren — dabei den Modellordner angeben. Mehr nicht: Der Tuner durchsucht den
Ordner jedes installierten Modells von selbst, alle anderen Modelle im selben Ordner
erscheinen also auf der Modellseite — ohne zusätzlichen Pfad. Modelle, die woanders
liegen, fügst du über die Modellseite hinzu: ein Klick, keine Config-Dateien.

## Was kann es

**Optionen, die deine Engine wirklich hat.** Der Tuner zeigt jede Einstellung, die deine
Modellfamilie wirklich kann — gelesen aus der Hilfe der eigenen Engine, nicht aus einem
Handbuch. Über 320 Optionen, in Tabellen, die zu Glimmer, Inkling, NemoChonk, DeepSeek und
den anderen genau passen. Ein leeres Feld entfernt die Option aus der Startdatei — sauber,
nachvollziehbar, mit Sicherheitsnetz für die Schalter, die drinbleiben müssen. Die Zeile oben
auf der Seite zeigt, was läuft: Modell, Engine, Familie, Backend, Karten und Port.

<img src="docs/promo/img/main-page.png"
     alt="Die Hauptseite des Tuners: oben die Config-Auswahl, dazu die Optionsliste mit Suche, die Auswertungs-Karte und der Übernehmen-Knopf" width="430">

**15 Familien, ein Werkzeug.** Qwen3.8-Flash-Next (dazu Coder, Unsloth, Gyro, NVFP4),
Swift 1.5, Qwen3.6/35B, Qwen4-35B, Ornith, Hy4.1-Flash, Inkling-2-Mini, Ling-3.2-Air,
NemoChonk-Nano-95B, Muse-Glimmer 30B, DeepSeek-V4.1-Flash — installieren, starten und tunen
aus einem Fenster. Die Modell-Seite fügt oben Modellordner hinzu und liest die Platte neu;
jede Familie listet ihre Bauten mit Status, Größen und den Knöpfen für Install, Start, Check
und Delete. Bauten, die schon auf der Platte stehen, werden aus diesen Dateien eingerichtet —
ganz ohne Download.

<img src="docs/promo/img/models-top.png"
     alt="Anfang der Modell-Seite: der grüne Knopf „Add Model Folder“, dazu „Rescan model folders“ und die Ordnerleiste mit ihrem remove-Knopf" width="430">

<img src="docs/promo/img/models-families.png"
     alt="Modellfamilien mit ihren Bauten: eingezeichnet, kaputt und laufend als Status, dazu Größen und die Knöpfe für Install, Start, Check und Delete" width="430">

**Messen statt raten.** Der Benchmark läuft am echten Modell: Wert setzen, messen, schauen,
was passiert ist. Auto-Tune nimmt dir die Arbeit an einem Klick ab — jede passende Tempo-
Option wird allein gegen den Stand davor gemessen, danach wird die Gruppe aller Gewinner noch
einmal zusammen gemessen, und jeder Kandidat muss drei Testrätsel beantworten (Zählen,
Rechnen, eine kurze Geschichte): wer falsch antwortet, fällt raus. Der Tuner stellt Tempo
gegen Antwortqualität, und jede Einstellung ist markiert mit „confirmed faster here“,
„slower here“, „quality lost“ oder „not measured“. Am Ende steht eine Empfehlung, und ein
Klick legt sie in den Korb.

<img src="docs/promo/img/evaluation.png"
     alt="Die Auswertungs-Karte mit ihren Status-Marken und der Empfehlungs-Zeile" width="430">

**Eine Option, viele Werte, ein Lauf.** Mehrere Testwerte eintragen (Semikolon, neue Zeile
oder ein Bereich mit Schritten) — der Tuner bencht sie einzeln der Reihe nach und zeigt sie
nebeneinander in der Ergebnisspalte. Mehrere Optionen zusammen bencht er als Kombination.
Stratas eigene Vorschläge stehen schon in der Liste, und die Suche findet jede Option beim
Namen.

<img src="docs/promo/img/bench-plan.png"
     alt="Der Messplan: die angehakte Option mit ihren Kandidaten-Werten, Runden und Zeit, dazu die Knöpfe „Measure one by one“ und „Measure together“" width="430">

Zwei Dinge bleiben nur einen Klick entfernt: **Strata-Updates von der Seite** — der Tuner
prüft, ob es ein neues Strata für diese Grafikkarte und dieses Modell gibt, und wechselt erst,
wenn der neue Build den Teststart bestanden hat — und die **LAN-Seite** (optional): Mit
`sh start.sh --lan` steuert ein anderer Rechner im Netz den Tuner.

**Ein übernommener Wert ersetzt den alten.** Wenn du eine Option übernimmst, schreibt der Tuner
den neuen Wert in die Startdatei und läßt den alten fallen — die Flag steht dort genau einmal.
Behoben: vorher konnte der alte Wert neben dem neuen in der Startzeile stehen bleiben, und der
Check meldete „the same flag stands twice with different values".

Übernommen wird nichts ohne deinen Klick, und jeder Lauf bleibt zum späteren Vergleichen
gespeichert.
