#!/usr/bin/env python3
"""Prüft die Ergebnisseite im echten Ablauf: Node führt ergebnis.js mit einem Bildschirm-Attrat
aus, und die Knöpfe „in die Config schreiben“, „zusammen messen“ und „delete visible runs“ müssen
dem Helfer die Schlüssel schicken, die er liest (pfad/aenderungen mit name/wert/klasse/aktion,
ids für das Löschen).

Der Fehler vom 23.12.2026: in combinationStart lief eine Variable über demselben Namen mit — die
gemeinsame Liste blieb leer und der Anhängeschritt wiederholte sich selbst ins Unendliche. Dazu
schickte die Seite „value" statt „wert" und „path" statt „pfad". Kein Prüfer merkte das, weil die
Seite die Anfragen mit eigenem fetch (nicht send() ) schickt.

Ohne Node auf dem Rechner gilt der Prüfauftrag als nicht gelaufen (er zählt nicht als Fehler).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent

KNOTEN = r"""
const fs = require("fs");
const vm = require("vm");

const quelle = fs.readFileSync(process.argv[1], "utf8");
const posted = [];

function element(id) {
  return { id, textContent: "", innerHTML: "", checked: false,
           dataset: {}, classList: { toggle() {} },
           addEventListener() {}, querySelector() { return null; } };
}
const feldter = {};
const atrat = {
  getElementById(id) { if (!feldter[id]) feldter[id] = element(id); return feldter[id]; },
  querySelectorAll() { return atrat._boxes || []; },
  querySelector() { return null; },
  documentElement: { lang: "" },
};
const netz = async (pfad, anfrage) => {
  if (anfrage && anfrage.body) posted.push({ pfad, body: JSON.parse(anfrage.body) });
  const antworten = {
    "/api/lexicon": { woerter: {
      "ui.watch.min_max": "min {kleinste} · max {groesste}",
      "ui.watch.words_s": "{wert} t/s",
      "ui.watch.in_out": "{eingang} in · {ausgang} out",
      "ui.watch.sub": "{kontext}K context · engine v{fassung}",
      "ui.watch.requests": "{anzahl} requests",
      "ui.watch.no_serving": "nothing served in this window",
      "ui.result.engine_own": "the server's own numbers for its last request: {antworten} words/s"
                              + " answers, {lesen} words/s read",
    }, fehlend: [] },
    "/api/sweep": {},                       // kein Stand: die Seite bleibt beim frühen Rückweg
    "/api/runs": {},
  };
  return { ok: true, status: 200, json: async () => antworten[pfad] || {} };
};
const bereich = vm.createContext({ console, setTimeout, setInterval, clearInterval,
                                   fetch: netz, document: atrat,
                                   window: { addEventListener() {} } });
vm.runInContext(quelle, bereich);

const lauf = {
  pfad: "/home/test/.config/strata/launch/test.json",
  lauf_id: "lauf-1",
  ergebnisse: [
    { knopf: "--prefill auto:32768",
      anderungen: [{ name: "--prefill", wert: "auto:32768", klasse: "engine", aktion: "" }],
      aenderungen: ["--prefill auto:32768"] },
    { knopf: "--expert-cache 4096",
      anderungen: [{ name: "--expert-cache", wert: "4096", klasse: "engine", aktion: "" }],
      aenderungen: ["--expert-cache 4096"] },
  ],
};

(async () => {
  const funde = [];

  // 1. „in die Config schreiben": der Helfer liest pfad und aenderungen mit wert/klasse.
  try {
    await vm.runInContext("last_state = " + JSON.stringify(lauf), bereich);
    await vm.runInContext("groupSave(0, { textContent: \"\" })", bereich);
  } catch (fehler) {
    funde.push("beim Schreiben laufenlassen: " + String(fehler));
  }
  const anwendPfad = posted.find((p) => p.pfad === "/api/apply");
  if (!anwendPfad) {
    funde.push("„in die Config schreiben“ schickt keine Anfrage an /api/apply");
  } else {
    const leib = anwendPfad.body;
    if (leib.pfad !== lauf.pfad)
      funde.push("/api/apply: pfad fehlt oder falsch: " + JSON.stringify(leib).slice(0, 120));
    if (!Array.isArray(leib.aenderungen) || !leib.aenderungen.length)
      funde.push("/api/apply: aenderungen fehlt oder leer");
    else for (const a of leib.aenderungen) {
      if (a.wert === undefined || !a.name || !a.klasse)
        funde.push("/api/apply: Eintrag ohne name/wert/klasse: " + JSON.stringify(a));
    }
  }

  // 2. „zusammen messen": beide Kandidaten müssen zusammen in einer Anfrage stehen.
  atrat._boxes = [0, 1].map((i) => ({ checked: true, dataset: { combo: String(i) } }));
  try {
    await Promise.race([
      vm.runInContext("combinationStart(" + JSON.stringify(lauf) + ", { textContent: \"\" })",
                      bereich),
      new Promise((done) => setTimeout(done, 1500)),
    ]);
  } catch (fehler) {
    funde.push("beim Zusammenmessen laufenlassen: " + String(fehler));
  }
  const neu = posted.find((p) => p.pfad === "/api/recheck");
  if (!neu) {
    funde.push("„zusammen messen“ schickt keine Anfrage an /api/recheck");
  } else {
    const leib = neu.body;
    if (leib.id !== lauf.lauf_id) funde.push("/api/recheck: lauf_id fehlt");
    if (!Array.isArray(leib.aenderungen) || leib.aenderungen.length !== 2)
      funde.push("/api/recheck: es fehlen die Änderungen beider Kandidaten: " +
                 JSON.stringify(leib).slice(0, 160));
    else for (const a of leib.aenderungen) {
      if (a.wert === undefined || !a.name || !a.klasse)
        funde.push("/api/recheck: Eintrag ohne name/wert/klasse: " + JSON.stringify(a));
    }
  }
  // 3. Jedes Ergebnis einzeln löschbar: der einzelne Lauf und der gerade angezeigte Lauf tragen
  //    ein eigenest Lösch-Feld; der Sammel-Knopf schickt die sichtbaren Kennungen an /api/runs/delete.
  const earlier = { lauf_id: "alt-1", zeitpunkt: "2026-12-23 10:00", name: "test", status: "done",
                    ergebnisse: 2 };
  const liste = vm.runInContext("historyListing(" + JSON.stringify([earlier]) + ")", bereich);
  if (!liste.includes('data-remove="alt-1"'))
    funde.push("ein früherer Lauf hat kein eigenes Lösch-Feld");
  const kopf = vm.runInContext("head(" + JSON.stringify(
    { lauf_id: "aktuell-1", status: "done", gruppe: [], variere: [] }) + ")", bereich);
  if (!kopf.includes('data-remove="aktuell-1"'))
    funde.push("der angezeigte Lauf hat kein eigenes Lösch-Feld");

  await vm.runInContext("visible_runs = [\"aktuell-1\", \"alt-1\"]", bereich);
  const vorher = posted.filter((p) => p.pfad === "/api/runs/delete").length;
  try {
    await vm.runInContext("visibleDelete({ dataset: {}, textContent: \"\", isConnected: true })",
                         bereich);
  } catch (fehler) {
    funde.push("beim Löschen aller sichtbaren Läufe: " + String(fehler));
  }
  if (posted.filter((p) => p.pfad === "/api/runs/delete").length !== vorher)
    funde.push("der erste Klick auf „delete visible runs“ löscht schon — er soll erst fragen");
  try {
    await vm.runInContext("visibleDelete({ dataset: { safe: \"1\" }, textContent: \"\"," +
                          " isConnected: true })", bereich);
  } catch (fehler) {
    funde.push("der zweite Klick läuft nicht durch: " + String(fehler));
  }
  const loesch = posted.find((p) => p.pfad === "/api/runs/delete");
  if (!loesch) {
    funde.push("„delete visible runs“ schickt keine Anfrage an /api/runs/delete");
  } else if (!Array.isArray(loesch.body.ids) || loesch.body.ids.length !== 2) {
    funde.push("/api/runs/delete: ids fehlen oder falsch: " + JSON.stringify(loesch.body).slice(0, 120));
  }
  // 5. Die Beobachtung: der Helfer-Bericht wird in zwei Karten geschrieben (Tempo und Modell), mit
  //    min, max und Mittel, den Wortzahlen pro Anfrage und einer Spinnlinie. Ein Fehlerbericht des
  //    Helfers und ein leeren Zeitraum bleiben Hinweise statt leerer Karten.
  const sprung = { port: 8080, modell: "probe-modell", engine: "0.1.97", kontext: 307200,
    antworten: { folgen: [65.9, 122.7, 90.5], mittel: 93, kleinste: 65.9, groesste: 122.7, jetzt: 90.5 },
    lesen: { folgen: [120, 1775, 1000], mittel: 965, kleinste: 120, groesste: 1775, jetzt: 1000 },
    worte_gefragt: 59128, worte_geantwortet: 789, prompt_wiederverwendet: 0.96, anfragen: 28 };
  try {
    vm.runInContext("watchShow(" + JSON.stringify(sprung) + ", new Date(\"2026-12-30T04:30:00\"))", bereich);
  } catch (fehler) {
    funde.push("die Beobzeichnung läuft nicht: " + String(fehler));
  }
  const karten = feldter["watch-karten"] ? feldter["watch-karten"].innerHTML : "";
  if (!karten.includes("90.5")) funde.push("die aktuelle Antwortzahl fehlt in der Karte: " + karten.slice(0, 120));
  if (!karten.includes("min 65.9 · max 122.7")) funde.push("min und max der Antworten fehlen");
  if (!karten.includes("1,000")) funde.push("die aktuelle Lesezahl fehlt oder ist nicht gruppiert");
  if (!karten.includes("min 120 · max 1,775")) funde.push("min und max des Lesens fehlen");
  if (!karten.includes("59,128 in · 789 out")) funde.push("die Wortzahlen pro Anfrage fehlen");
  if (!karten.includes("96%")) funde.push("die Prompt-Wiederverwendung fehlt");
  if (!karten.includes("300K context · engine v0.1.97")) funde.push("Modellzeile ohne Kontext und Fassung");
  if (!karten.includes("28 requests")) funde.push("die Anfragezahl fehlt");
  if (!karten.includes("<polyline")) funde.push("die Zahlenreihe wird nicht als Spinnlinie gezeichnet");
  vm.runInContext("watchShow(" + JSON.stringify({ fehler: "nichts auf Port 8080" }) + ")", bereich);
  if (!(feldter["watch-karten"].innerHTML || "").includes("nichts auf Port 8080"))
    funde.push("ein Fehler des Beobachters wird nicht gezeigt");
  vm.runInContext("watchShow(" + JSON.stringify({ antworten: { jetzt: null, folgen: [] },
                                                  lesen: { jetzt: null, folgen: [] } }) + ")", bereich);
  if (!(feldter["watch-karten"].innerHTML || "").includes("nothing served in this window"))
    funde.push("ein leerer Zeitraum wird nicht als Hinweis gezeigt");

  // 6. Der Knopf der Beobachtung schickt dem Helfer den Zeitraum — der Helfer liest „zeit“.
  try {
    await Promise.race([vm.runInContext("watchRun()", bereich),
                        new Promise((done) => setTimeout(done, 1500))]);
  } catch (fehler) {
    funde.push("die Beobachtung läuft nicht durch: " + String(fehler));
  }
  const beobachtung = posted.find((p) => p.pfad === "/api/measure");
  if (!beobachtung) {
    funde.push("die Beobachtung schickt keine Anfrage an /api/measure");
  } else if (!Number(beobachtung.body.zeit)) {
    funde.push("die Beobachtung schickt keinen Zeitraum: " + JSON.stringify(beobachtung.body));
  }

  // 7. Die eignen Zahlen des Servers stehen unter der Stufentabelle, aber nur, wenn es sie gibt.
  const stufen = vm.runInContext("stagesTable(" + JSON.stringify(
    { stufen: { kurz: { anzeige: "short", prompt_woerter: 11, generiert_woerter: 40,
                        streuung_prozent: 3 } },
      server_tok_s: 72.9, server_prefill_tok_s: 978.2 }) + ")", bereich);
  if (!stufen.includes("72.9")) funde.push("die eigne Antwortzahl des Servers fehlt unter der Tabelle");
  if (!stufen.includes("978.2")) funde.push("die eigne Lesezahl des Servers fehlt unter der Tabelle");
  const ohne = vm.runInContext("stagesTable(" + JSON.stringify(
    { stufen: { kurz: { anzeige: "short", prompt_woerter: 11, generiert_woerter: 40,
                        streuung_prozent: 3 } } }) + ")", bereich);
  if (ohne.includes("last request")) funde.push("ohne Serverzahlen wird die Zeile trotzdem gezeigt");
  const mit = vm.runInContext("stagesTable(" + JSON.stringify(
    { stufen: { kurz: { anzeige: "short", prompt_woerter: 11, generiert_woerter: 40,
                        streuung_prozent: 3 } },
      server_tok_s: 72.9, server_prefill_tok_s: 978.2 }) + ")", bereich);
  if (!mit.includes("last request"))
    funde.push("die Zeile nennt nicht, dass sie die letzte Anfrage ist");

  console.log(JSON.stringify(funde));
})();
"""


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("  Prüfauftrag ohne Node: übersprungen (Node wird zum Ausführen der Seite gebraucht)")
        return 0
    script = PROJEKT / "ui" / "ergebnis.js"
    try:
        probe = subprocess.run([node, "-e", KNOTEN, str(script)],
                               capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        print("  Fund: Die Seite hängt — ein Klickpfad läuft ins Unendliche "
              "(verdächtig: zusammengesetzte Änderungen)")
        return 1
    if probe.returncode != 0:
        print(f"  Node-Ablauf fehlgeschlagen: {probe.stderr.strip()[:400]}")
        return 1
    try:
        funde = json.loads(probe.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        print(f"  kein Bericht vom Node-Ablauf: {probe.stdout[:200]}")
        return 1
    if funde:
        for grund in funde:
            print(f"  Fund: {grund}")
        return 1
    print("  Ergebnisseite: schreiben, zusammen messen und Löschen schicken die richtigen Schlüssel")
    return 0


if __name__ == "__main__":
    sys.exit(main())
