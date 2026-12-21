"use strict";

const zustand = { anfang: {}, config: null, optionen: [], korb: new Map(), messplan: new Map(),
                  bereiche: new Map(), port: null, schluessel: null };

const $ = (id) => document.getElementById(id);
const text = (wert) => (wert === null || wert === undefined || wert === "" ? "—" : String(wert));

async function frage(pfad, option = {}) {
  const antwort = await fetch(pfad, option);
  const daten = await antwort.json().catch(() => ({ fehler: "keine Antwort" }));
  if (!antwort.ok || daten.fehler) throw new Error(daten.fehler || ("HTTP " + antwort.status));
  return daten;
}

function melde(nachricht) {
  const feld = $("ergebnis");
  if (feld) { feld.classList.remove("verborgen"); feld.textContent = nachricht; }
  const steck = $("steckbrief");
  if (steck) steck.innerHTML = `<span style="color:var(--zu)">${nachricht}</span>`;
  const optionen = $("optionen");
  if (optionen) optionen.innerHTML = "";
}

async function senden(pfad, daten) {
  return frage(pfad, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(daten) });
}

// --------------------------------------------------------------------------- die feste Leiste

// Die Leiste oben (Konfiguration, Modell-Anzeige, Spaltenköpfe) bleibt stehen. Der Spaltenkopf
// klebt direkt unter ihr, deshalb wird ihre Höhe gemessen und als Variable gesetzt.
function leistenhoeheAnpassen() {
  const leiste = $("leiste");
  if (!leiste) return;
  document.documentElement.style.setProperty("--leistenhoehe", leiste.offsetHeight + "px");
}

if (typeof ResizeObserver === "function") {
  const beobachten = () => {
    const leiste = $("leiste");
    if (leiste) new ResizeObserver(leistenhoeheAnpassen).observe(leiste);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", beobachten);
  else beobachten();
}
window.addEventListener("resize", leistenhoeheAnpassen);

// --------------------------------------------------------------------------- Anfang

async function anfangLaden() {
  if (location.protocol === "file:") {
    melde("Die Seite braucht den Helfer. Ihn starten (`sh anlassen.sh`) und dann " +
          "http://127.0.0.1:8790 im Browser öffnen — nicht die Datei direkt.");
    return;
  }
  try {
    zustand.anfang = await frage("/api/anfang");
  } catch (fehler) {
    melde("Der Helfer antwortet nicht: " + fehler.message);
    return;
  }
  konfigAuswahlBauen();
  const gruppen = $("gruppe");
  gruppen.innerHTML = '<option value="">alle Gruppen</option>';
  for (const g of zustand.anfang.gruppen) {
    const option = document.createElement("option");
    option.value = g.id;
    option.textContent = g.titel;
    gruppen.append(option);
  }
  $("runden").value = zustand.anfang.runden_vorgabe || 5;
  laufZeigen(zustand.anfang.laufende);
  sweepZeigen(zustand.anfang.sweep);
  if (zustand.anfang.configs.length) await configOeffnen(zustand.anfang.configs[0].pfad);
}

// Eine Zeile pro Konfiguration im Dropdown: der Anzeiname aus Strata, die Familie als Gruppenkopf,
// im Tooltip die Dateien, die zu dieser einen Konfiguration gehören. Was keine Lauf-Config hat,
// ist nicht anwählbar — ohne sie kann der Tuner nichts schreiben.
function konfigAuswahlBauen() {
  const auswahl = $("config");
  auswahl.innerHTML = "";
  const gruppen = new Map();
  for (const k of zustand.anfang.configs || []) {
    const titel = k.familie || "ohne Familie";
    if (!gruppen.has(titel)) gruppen.set(titel, []);
    gruppen.get(titel).push(k);
  }
  for (const [titel, konfigurationen] of gruppen) {
    const block = document.createElement("optgroup");
    block.label = titel;
    for (const k of konfigurationen) block.append(konfigOptionBauen(k));
    auswahl.append(block);
  }
}

function konfigOptionBauen(k) {
  const option = document.createElement("option");
  option.value = k.pfad;
  const zusatz = [];
  if (k.laeuft) zusatz.push("läuft auf " + k.port);
  if (k.art === "lauf") zusatz.push("nicht gespeichert");
  if (k.art === "modell") zusatz.push("Modell ohne Startvorgang");
  if (k.art === "zusatz") zusatz.push("hinzugewählt");
  if (!k.schreibbar) zusatz.push("ohne Lauf-Config nicht ladinbar");
  option.textContent = k.anzeige + (zusatz.length ? " · " + zusatz.join(" · ") : "");
  option.title = [k.hinweis,
    ...(k.tuning && k.tuning.name ? ["Tuning: " + k.tuning.name + (k.tuning.seit ? " seit " + k.tuning.seit : "")] : []),
    ...Object.entries(k.dateien || {}).map(([rolle, pfad]) => rolle + ": " + String(pfad).split("/").pop()),
  ].filter(Boolean).join("\n");
  if (!k.schreibbar) option.disabled = true;
  return option;
}

function laufZeigen(laufende, modellName) {
  const feld = $("lauf");
  if (!laufende || !laufende.length) {
    feld.textContent = "dient gerade nichts";
    feld.classList.remove("an");
    zustand.port = null;
    return;
  }
  const l = laufende[0];
  // Der Name kommt aus der geöffneten Config: mehrere Configs teilen sich den Port, und der
  // Helfer kennt dann nur „die erste Config auf diesem Port“. Der Port steht hier genau einmal.
  const name = modellName || l.name || l.profile || `Port ${l.port}`;
  feld.textContent = `${name} · ${l.state} · Port ${l.port}`;
  feld.classList.add("an");
  zustand.port = l.port;
}

// --------------------------------------------------------------------------- Config öffnen

// Der Messplan gehört zur Config und liegt beim Helfer (daten/merke/): ohne das wäre nach einem
// Neuladen der Seite alles weg, was eingetragen ist — und niemand kann sich 90 Werte merken.
async function planLaden(pfad) {
  try {
    const antwort = await frage("/api/plan?pfad=" + encodeURIComponent(pfad));
    const plan = antwort.plan || {};
    // Ein gespeicherter Plan darf nicht entscheiden, was übernommen werden kann: die Option
    // sagt das heute. Sonst bleibt ein alter Stand (20.12.2026: uebernehmbar false für die
    // „sofort"-Optionen) für immer in den Einträgen stehen.
    const eintraege = (eintrag) => { delete eintrag.uebernehmbar; return eintrag; };
    zustand.messplan = new Map(Object.entries(plan.messplan || {}).map(([k, v]) => [k, eintraege(v)]));
    zustand.bereiche = new Map(Object.entries(plan.bereiche || {}).map(([k, v]) => [k, eintraege(v)]));
    if (!zustand.korb.size) zustand.korb = new Map(Object.entries(plan.korb || {}));
  } catch (fehler) {
    // Ein leerer Plan ist der Normalfall; die Fehlermeldung bringt sonst nur durcheinander.
  }
}

let sicherer = null;
function planSichern() {
  if (!zustand.config || !zustand.config.pfad) return;
  if (sicherer) clearTimeout(sicherer);
  sicherer = setTimeout(async () => {
    try {
      await senden("/api/plan", { pfad: zustand.config.pfad, plan: {
        messplan: Object.fromEntries(zustand.messplan),
        bereiche: Object.fromEntries(zustand.bereiche),
        korb: Object.fromEntries(zustand.korb),
      } });
    } catch (fehler) {
      // Beim nächsten Öffnen der Seite steht der Plan wieder; hier nicht stören.
    }
  }, 400);
}

async function configOeffnen(pfad) {
  if (!pfad) { melde("erst eine Config auswählen oder einen Pfad eingeben"); return; }
  let daten;
  try {
    daten = await frage("/api/config?pfad=" + encodeURIComponent(pfad));
  } catch (fehler) {
    melde("Diese Config lädt nicht: " + fehler.message);
    return;
  }
  if (zustand.config && zustand.config.pfad !== pfad) {
    // Andere Config = andere Optionen: der Messplan passt dann nicht mehr.
    zustand.messplan.clear();
    zustand.bereiche.clear();
  }
  zustand.config = daten;
  autoOptionenLaden();
  zustand.optionen = daten.optionen;
  zustand.korb.clear();
  laufZeigen(daten.laufende, (daten.config || {}).model_name);
  await planLaden(pfad);

  const e = daten.engine;
  $("steckbrief").innerHTML = [
    [`Modell`, daten.config.model_name || daten.config.model || "—"],
    [`Engine`, e.version || "—"],
    [`Familie`, e.familie === "dsv41" ? "DeepSeek (strata-dsv41)" : "Qwen (strata)"],
    [`Backend`, e.backend || "unbekannt"],
    [`Karten`, daten.karten],
    [`Port`, daten.config.port || "—"],
    [`Bilder`, e.vision_programm ? "ja" : "nein"],
  ].map(([k, v]) => `<span>${k}: <b>${text(v)}</b></span>`).join("");

  optionenZeigen();
  planZeigen();
  koerbZeigen();
  $("pfad").value = daten.pfad;
}

const KLASSEN_REIHENFOLGE = ["live", "server", "engine"];
const KLASSEN_TITEL = {
  live: "Sofort, ohne jeden Neustart",
  server: "Beim nächsten Start des Arbeiters",
  engine: "Nur mit Neustart der Engine",
};

// Was in der Spalte „Vorgabe" steht: der Wert aus dem Katalog, bei Schaltern die Regel „ohne
// Angabe aus“, und „nicht belegt“, wenn Strata an keiner Stelle einen Wert nennt.
function vorgabeText(opt) {
  if (opt.standard) return opt.standard;
  if (opt.typ === "bool") return "aus";
  return "nicht belegt";
}

function werteMoeglich(opt) {
  if (opt.typ === "bool") return "an · aus";
  if (opt.werte && opt.werte.length) return opt.werte.join(" · ");
  const grenze = bereichText(opt);
  if (grenze) return grenze;
  if (opt.typ === "pfad") return "Pfad zu einer Datei oder einem Ordner";
  if (opt.typ === "pfadliste") return "Kommagetrennte Liste";
  if (opt.typ === "text") return "Text oder Zahl nach Angabe der Engine";
  if (opt.typ === "int" || opt.typ === "zahl") return "Bereich unbekannt: Wert von Hand eintragen";
  return "";
}

// Was die Spalte „möglich" über den Zahlenbereich sagt: die harte Grenze der Engine, dazu die
// Prüfung, die Strata selbst anstellt, und der Messvorschlag des Tuners.
function bereichText(opt) {
  let grund = "";
  if (opt.min !== null && opt.max !== null) grund = `Zahl von ${opt.min} bis ${opt.max}`;
  else if (opt.min !== null) grund = `Zahl ab ${opt.min}`;
  else if (opt.max !== null) grund = `Zahl bis ${opt.max}`;
  if (!grund && !(opt.vorschlag && opt.vorschlag.length === 2)) return "";
  const teile = [grund || "kein fester Bereich"];
  if (opt.regel) teile.push("Strata prüft „" + opt.regel + "“");
  if (opt.vorschlag && opt.vorschlag.length === 2) teile.push("Messvorschlag " + opt.vorschlag[0] + " bis " + opt.vorschlag[1]);
  return teile.join(" · ");
}

function optionenZeigen() {
  const gruppenFilter = $("gruppe").value;
  const nurMoeglich = $("nur-moeglich").checked;
  const auchDiagnose = $("auch-diagnose").checked;
  const nurTempo = $("nur-tempo").checked;
  const behaelter = $("optionen");
  behaelter.innerHTML = "";
  let sichtbar = 0;

  const gruppenTitel = {};
  for (const g of zustand.anfang.gruppen) gruppenTitel[g.id] = g.titel;

  const vorhanden = new Set(zustand.optionen.map((z) => z.opt.klasse));
  const klassen = KLASSEN_REIHENFOLGE.filter((k) => vorhanden.has(k));
  klassen.push(...[...vorhanden].filter((k) => !klassen.includes(k)));

  for (const klasse of klassen) {
    behaelter.append(trenner(KLASSEN_TITEL[klasse] || klasse, "klasse " + klasse, "klasse"));
    const inKlasse = zustand.optionen.filter((z) => z.opt.klasse === klasse);
    const gruppen = new Set(inKlasse.map((z) => z.opt.gruppe));
    const gruppenReihenfolge = zustand.anfang.gruppen.map((g) => g.id).filter((g) => gruppen.has(g));
    gruppenReihenfolge.push(...[...gruppen].filter((g) => !gruppenReihenfolge.includes(g)));

    for (const gruppeId of gruppenReihenfolge) {
      if (gruppenFilter && gruppeId !== gruppenFilter) continue;
      if (!auchDiagnose && gruppeId === "entwickler") continue;
      const zeilen = inKlasse.filter((z) => z.opt.gruppe === gruppeId)
        .filter((z) => !nurTempo || z.opt.tempo);
      const gangbar = zeilen.filter((z) => z.urteil.anwendbar)
        .sort((a, b) => a.opt.name.localeCompare(b.opt.name));
      const nichtGangbar = zeilen.filter((z) => !z.urteil.anwendbar)
        .sort((a, b) => a.opt.name.localeCompare(b.opt.name));
      const gezeigt = nurMoeglich ? gangbar : [...gangbar, ...nichtGangbar];
      if (!gezeigt.length) continue;
      behaelter.append(trenner(gruppenTitel[gruppeId] || gruppeId, "gruppe", "gruppe"));
      for (const zeile of gezeigt) { behaelter.append(zeileBauen(zeile)); sichtbar += 1; }
    }
  }
  if (!sichtbar) behaelter.innerHTML = '<p class="leer">Keine Option passt zu dieser Auswahl.</p>';
}

function trenner(titel, klassenName, art) {
  const knoten = document.createElement("div");
  knoten.className = "trenner " + art;
  knoten.textContent = titel;
  return knoten;
}

function zeileBauen(zeile) {
  const opt = zeile.opt, urteil = zeile.urteil;
  const knoten = document.createElement("div");
  knoten.className = "zeile" + (urteil.anwendbar ? "" : " nicht");

  const name = document.createElement("div");
  name.className = "name";
  name.textContent = opt.name;
  knoten.append(name);

  const tun = document.createElement("div");
  tun.className = "tun";
  const textKnoten = document.createElement("span");
  textKnoten.className = "erklaerung";
  textKnoten.textContent = opt.deutsch;
  tun.append(textKnoten);
  const moeglich = werteMoeglich(opt);
  if (moeglich) {
    const werte = document.createElement("small");
    werte.className = "werte";
    werte.textContent = "möglich: " + moeglich;
    tun.append(werte);
  }
  if (opt.schalter) {
    const schalter = document.createElement("small");
    schalter.className = "schalter";
    schalter.textContent = "Schalter in der Strata-App: " + opt.schalter;
    tun.append(schalter);
  }
  knoten.append(tun);

  const heute = document.createElement("div");
  heute.className = "heute";
  if (zeile.aktuell === null || zeile.aktuell === undefined || zeile.aktuell === "") {
    if (opt.grundwert) {
      // Die Config nennt die Option nicht; was trotzdem zählt, nennt der Katalog mit der Quellstelle.
      heute.innerHTML = `<span class="basis">Grundwert</span><span class="bwert">${opt.grundwert}</span>`;
      heute.title = "In der Konfiguration steht nichts zu dieser Option. Ohne Angabe gilt der in Strata notierte Grundwert — " +
                    (opt.herkunft || "nach der Quelle von Strata.");
    } else {
      heute.textContent = "—";
      heute.title = "In der Konfiguration steht nichts zu dieser Option.";
    }
  } else {
    heute.textContent = text(zeile.aktuell);
    heute.title = "steht so in der Konfiguration.";
  }
  knoten.append(heute);

  const vorgabe = document.createElement("div");
  vorgabe.className = "vorgabe";
  vorgabe.textContent = vorgabeText(opt);
  const graenden = [];
  if (opt.regel) graenden.push("Strata prüft: " + opt.regel);
  if (opt.herkunft) graenden.push(opt.herkunft);
  if (!opt.standard && opt.typ === "bool") graenden.push("Der Schalter steht ohne Angabe aus.");
  if (!opt.standard && opt.typ !== "bool") graenden.push("Strata nennt an keiner Stelle einen Wert für diese Option.");
  graenden.push("Was die Engine tut, wenn diese Option nicht gesetzt ist.");
  vorgabe.title = graenden.join(" — ");
  knoten.append(vorgabe);

  const neu = document.createElement("div");
  neu.className = "neu";
  neu.title = "der Wert, der im Messlauf gegen die Basis gemessen wird" +
              (opt.regel ? " — Strata prüft: " + opt.regel : "");
  if (urteil.anwendbar) neu.append(eingabeBauen(opt, zeile.aktuell));
  // Die Grafikspeicher-Rückgabe ist eine Einzelaktion auf den laufenden Server: sie hängt an dieser
  // Zeile, weil sie ohne jeden Neustart passiert und sonst nirgends im Weg steht.
  if (opt.name === "--vram-elastic" && urteil.anwendbar && zustand.port) neu.append(vramZeileBauen());
  knoten.append(neu);

  const klasse = document.createElement("div");
  klasse.className = "klasse " + opt.klasse;
  klasse.textContent = { live: "sofort", anfrage: "pro Anfrage", server: "Arbeiter-Neustart", engine: "Engine-Neustart" }[opt.klasse];
  klasse.title = zustand.anfang.klassen[opt.klasse] || "";
  knoten.append(klasse);

  const urteilKnoten = document.createElement("div");
  urteilKnoten.className = "urteil";
  if (!urteil.anwendbar) urteilKnoten.innerHTML = `<span class="grund">geht hier nicht: ${urteil.grund}</span>`;
  else if (urteil.warnung) urteilKnoten.innerHTML = `<span class="warn">Hinweis: ${urteil.warnung}</span>`;
  else {
    // Kein Vorwort und keine Klasse: die Spalte sagt je Option selbst, was sie mit den Antworten macht.
    urteilKnoten.innerHTML = `<span class="ok">${opt.ergebnis || antwortText(opt.antwort)}</span>`;
    urteilKnoten.title = opt.ergebnis_lang || ((zustand.anfang.antwortklassen || {})[opt.antwort] || {}).text || "";
  }
  knoten.append(urteilKnoten);
  return knoten;
}

function antwortText(antwort) {
  const klasse = zustand.anfang.antwortklassen[antwort];
  return klasse ? klasse.titel : antwort;
}

// Die Schrittweite für Zahlenfelder. „step = any“ lässt jede Kommazahl zu, doch die Pfeiltasten
// und die Pfeiltasten des Browsers zählen damit in Ganzzahlschritten — deshalb hier eine echte
// Schrittweite nach der Spannweite, die der Katalog nennt.
function schrittweite(opt) {
  if (opt.typ === "int") return "1";
  if (opt.typ !== "zahl") return undefined;
  const von = (opt.min === null || opt.min === undefined) ? null : Number(opt.min);
  const bis = (opt.max === null || opt.max === undefined) ? null : Number(opt.max);
  let spanne = (von !== null && bis !== null) ? bis - von : null;
  if (spanne === null && opt.vorschlag && opt.vorschlag.length === 2)
    spanne = Number(opt.vorschlag[1]) - Number(opt.vorschlag[0]);
  if (spanne === null || !(spanne > 0)) return "any";
  if (spanne <= 0.5) return "0.05";
  if (spanne <= 2) return "0.1";
  if (spanne <= 10) return "0.5";
  if (spanne <= 100) return "5";
  return "10";
}

// Die Felder der Spalte „Testwert“ sind mit der aktuellen Einstellung vorbelegt: man sieht, was
// gerade gilt, und in den Messplan kommt erst dann etwas, wenn der Wert tatsächlich geändert wird.
// nennt die Config nichts, gilt die Vorgabe der Engine — übernommen wird sie nur, wenn der Katalog
// sie als Zahl, als „an“/„aus“ oder als Wert der Liste angeben kann.
function vorgabeWert(opt, aktuell) {
  if (aktuell !== null && aktuell !== undefined && aktuell !== "") return aktuell;
  const texte = [opt.grundwert, opt.standard].map((t) => String(t || "").trim()).filter((t) => t !== "");
  if (opt.typ === "bool") {
    for (const t of texte) if (t === "an" || t === "aus") return t;
    return "aus";              // wie die Spalte Vorgabe: ein Schalter, den die Engine nicht nennt, steht aus
  }
  for (const t of texte) {
    if (opt.typ === "int" || opt.typ === "zahl") {
      const zahl = t.match(/^(-?\d+(?:[.,]\d+)?)/);
      if (zahl) {
        const n = Number(zahl[1].replace(",", "."));
        if (!Number.isFinite(n)) continue;
        if (opt.min !== null && opt.min !== undefined && n < Number(opt.min)) continue;
        if (opt.max !== null && opt.max !== undefined && n > Number(opt.max)) continue;
        return n;
      }
    }
    if (opt.werte && opt.werte.length && opt.werte.map(String).includes(t)) return t;
  }
  return null;
}

function eingabeBauen(opt, aktuell) {
  if (opt.typ === "bool") {
    const feld = document.createElement("select");
    feld.innerHTML = `<option value="">ohne Angabe</option><option value="an">an</option><option value="aus">aus</option>`;
    const vor = vorgabeWert(opt, aktuell) || "";
    feld.value = vor;
    feld.dataset.name = opt.name;
    feld.title = "vorbelegt mit der aktuellen Einstellung" +
                 (vor ? ": " + vor : ", die Vorgabe steht in der Spalte Vorgabe");
    feld.addEventListener("change", () => merke(opt, feld.value === "an" ? true : feld.value === "aus" ? null : undefined));
    return feld;
  }
  if (opt.werte.length) {
    const feld = document.createElement("select");
    feld.innerHTML = `<option value="">ohne Angabe</option>` + opt.werte.map((w) => `<option value="${w}">${w}</option>`).join("");
    const vor = vorgabeWert(opt, aktuell) || "";
    feld.value = vor;
    feld.dataset.name = opt.name;
    feld.title = "vorbelegt mit der aktuellen Einstellung" + (vor ? ": " + vor : " — die Vorgabe steht in der Spalte Vorgabe");
    feld.addEventListener("change", () => merke(opt, feld.value || undefined));
    return feld;
  }
  const feld = document.createElement("input");
  feld.type = opt.typ === "zahl" ? "number" : opt.typ === "int" ? "number" : "text";
  if (opt.min !== null) feld.min = opt.min;
  if (opt.max !== null) feld.max = opt.max;
  const schritt = schrittweite(opt);
  if (schritt) feld.step = schritt;
  if (opt.typ === "zahl") feld.setAttribute("inputmode", "decimal");
  const vor = vorgabeWert(opt, aktuell);
  if (vor !== null) feld.value = vor;
  feld.placeholder = "Testwert";
  feld.title = (bereichText(opt) || "Wert nach Angabe der Engine") +
                (schritt && schritt !== "any" && schritt !== "1" ? " — in Schritten von " + schritt : "") +
                (vor === null ? "" : (aktuell === null || aktuell === undefined || aktuell === ""
                    ? " — vorbelegt mit dem Grundwert " + vor : " — vorbelegt mit der aktuellen Einstellung"));
  feld.dataset.name = opt.name;
  feld.addEventListener("change", () => merke(opt, feld.value === "" ? undefined : feld.value));
  return feld;
}

// --------------------------------------------------------------------------- Sammelkorb

function merke(opt, wert) {
  // Ein eingetragener Wert ist ein Kandidat für den Messlauf, noch keine Änderung an der Config.
  if (wert === undefined) { zustand.messplan.delete(opt.name); planZeigen(); return; }
  const einheit = wert === true ? "an" : (wert === null || wert === "aus") ? "aus" : String(wert);
  zustand.bereiche.delete(opt.name);   // dieselbe Option: entweder Testwert oder Bereich
  zustand.messplan.set(opt.name, {
    name: opt.name, klasse: opt.klasse, typ: opt.typ, aktion: liveAktion(opt), werte: [einheit],
  });
  planZeigen();
}

function liveAktion(opt) {
  if (opt.klasse === "live") return "settings";
  return "";
}

function direktUebernehmen(name, wert) {
  const fund = zustand.optionen.find((z) => z.opt.name === name);
  const klasse = fund ? fund.opt.klasse : "engine";
  zustand.korb.set(name, { name, wert, klasse, aktion: fund ? liveAktion(fund.opt) : "" });
  koerbZeigen();
}

function koerbZeigen() {
  const behaelter = $("koerb");
  behaelter.innerHTML = "";
  planSichern();
  if (!zustand.korb.size) {
    behaelter.innerHTML = '<p class="leer">Nichts vorgemerkt.</p>';
    $("anwenden").disabled = true;
    return;
  }
  $("anwenden").disabled = false;
  for (const [name, aenderung] of zustand.korb) {
    const zeile = document.createElement("div");
    zeile.className = "stueck";
    zeile.innerHTML = `<span>${name}<br><span class="wert">→ ${aenderung.wert === true ? "an" : aenderung.wert === null ? "aus" : text(aenderung.wert)}</span></span>`;
    const weg = document.createElement("button");
    weg.className = "sekundaer";
    weg.textContent = "weg";
    weg.addEventListener("click", () => { zustand.korb.delete(name); koerbZeigen(); });
    zeile.append(weg);
    behaelter.append(zeile);
  }
}

async function anwenden() {
  const aenderungen = [...zustand.korb.values()];
  if (!aenderungen.length) return;
  const feld = $("ergebnis");
  let ergebnis;
  try {
    ergebnis = await senden("/api/anwenden", {
      pfad: zustand.config.pfad,
      aenderungen,
      neu_starten: $("mit-neustart").checked,
    });
  } catch (fehler) {
    // Ohne diesen Zweig blieb der Bildschirm leer: der Helfer meldete den Fehler nur als
    // HTTP-Fehler, und der Korb stand weiter da (21.12.2026, 00:36 Uhr).
    feld.classList.remove("verborgen");
    feld.textContent = "Anwenden fehlgeschlagen: " + fehler.message +
                       "\nDie Config-Datei wurde nicht geändert.";
    return;
  }
  feld.classList.remove("verborgen");
  feld.textContent = "geschrieben in: " + (ergebnis.pfad || zustand.config.pfad) + "\n"
    + (ergebnis.protokoll || [])
      .map((p) => `${p.name}: ${p.erg}${p.warnung ? " — Hinweis: " + p.warnung : ""}`).join("\n")
    + (ergebnis.neustart
        ? `\n\nNeustart: ${ergebnis.neustart.ok ? "angestoßen" : "fehlgeschlagen"}\n` +
          (ergebnis.neustart.ausgabe || ergebnis.neustart.fehler || "")
        : "");
  zustand.korb.clear();
  koerbZeigen();
  await configOeffnen(zustand.config.pfad);
}

// --------------------------------------------------------------------------- sofort ohne Neustart

// Die Optionen, die ohne Neustart gehen, stehen in der Liste der Optionen (Spalte Testwert) und gehen
// von dort in den Messplan. Nur die Grafikspeicher-Rückgabe ist eine Einzelaktion: sie hängt an der
// Zeile von --vram-elastic.

function vramZeileBauen() {
  const reihe = document.createElement("div");
  reihe.className = "vram-zeile";
  reihe.title = "gibt Grafikspeicher während des Laufes zurück (nur mit --vram-elastic); " +
                "leer lassen und „jetzt“: die Rückgabe wird wieder abgegeben";
  const feld = document.createElement("input");
  feld.type = "number";
  feld.placeholder = "MiB frei halten";
  reihe.append(feld);
  const knopf = document.createElement("button");
  knopf.textContent = "jetzt";
  knopf.addEventListener("click", async () => {
    const antwort = await senden("/api/leben", {
      port: zustand.port, aktion: "vram",
      reserve_mib: feld.value === "" ? null : Number(feld.value), schluessel: zustand.schluessel,
    });
    const r = $("ergebnis");
    r.classList.remove("verborgen");
    r.textContent = `Grafikspeicher: HTTP ${antwort.code} ${JSON.stringify(antwort.antwort).slice(0, 300)}`;
  });
  reihe.append(knopf);
  return reihe;
}

// --------------------------------------------------------------------------- Messlauf

// Der Messplan ist Zustand: Testwerte und Wertebereiche bleiben einen Neuaufbau
// über erhalten. Beide Karten werden aus dem Zustand neu aufgebaut.
//   zustand.messplan  Name -> {name, klasse, typ, aktion, werte: […]}
//   zustand.bereiche  Name -> {name, klasse, typ, aktion, text} oder {von, bis, schritte}

function planZeigen() {
  const behaelter = $("plan");
  behaelter.innerHTML = "";
  planSichern();
  const hinweis = document.createElement("p");
  hinweis.className = "hinweis";
  hinweis.textContent = "Testwerte aus der Liste stehen hier als Kandidaten. Wertebereiche kommen aus dem Auswahlfeld darunter.";
  behaelter.append(hinweis);

  for (const eintrag of zustand.messplan.values()) behaelter.append(planZeileTest(eintrag));
  for (const eintrag of zustand.bereiche.values()) behaelter.append(planZeileBereich(eintrag));
  if (!zustand.messplan.size && !zustand.bereiche.size) {
    const leer = document.createElement("p");
    leer.className = "leer";
    leer.textContent = "Noch kein Testwert und kein Wertebereich im Messplan.";
    behaelter.append(leer);
  }

  const tauglich = zustand.optionen.filter((z) =>
    z.urteil.anwendbar && ["int", "zahl", "enum"].includes(z.opt.typ) && z.opt.klasse !== "anfrage");
  const auswahl = document.createElement("select");
  auswahl.id = "plan-auswahl";
  auswahl.disabled = !tauglich.length;
  auswahl.innerHTML = '<option value="">Wertebereich zum Durchlaufen wählen …</option>' +
    tauglich.map((z) => `<option value="${z.opt.name}">${z.opt.name} — ${z.opt.deutsch.slice(0, 60)}</option>`).join("");
  auswahl.addEventListener("change", () => {
    if (!auswahl.value) return;
    bereichAnlegen(auswahl.value);
    auswahl.value = "";
  });
  behaelter.append(auswahl);
}

const nameSpan = (name) => `<span class="name">${name}</span>`;

function wegKnopf(eintrag, sammlung) {
  const weg = document.createElement("button");
  weg.className = "sekundaer";
  weg.textContent = "✕";
  weg.title = "aus dem Messplan nehmen";
  weg.addEventListener("click", () => { sammlung.delete(eintrag.name); planZeigen(); });
  return weg;
}

function planZeileTest(eintrag) {
  const reihe = document.createElement("div");
  reihe.className = "plan-zeile test";
  reihe.innerHTML = nameSpan(eintrag.name);
  const werte = document.createElement("span");
  werte.className = "werte";
  werte.textContent = "= " + eintrag.werte.join(", ");
  reihe.append(werte, wegKnopf(eintrag, zustand.messplan));
  const fund = zustand.optionen.find((z) => z.opt.name === eintrag.name);
  const uebernehmbar = fund ? fund.opt.uebernehmbar !== false : true;
  if (!uebernehmbar) {
    // Diese Option steht nicht in der Config: sie kommt vom laufenden Server oder aus der Anfrage.
    // Zum Messen taugt sie, zum Hinschreiben nicht.
    const merk = document.createElement("small");
    merk.className = "werte";
    merk.textContent = "nur zum Messen";
    merk.title = "Diese Einstellung steht nicht in der Config-Datei, sondern in den Chat-Vorgaben " +
                 "neben ihr (POST /settings schreibt dorthin) oder in der einzelnen Anfrage. Der Tuner " +
                 "prüft sie an der Messanfrage; in die Config schreibt er sie nicht.";
    reihe.append(merk);
    return reihe;
  }
  const direkt = document.createElement("button");
  direkt.className = "sekundaer";
  direkt.textContent = "direkt übernehmen";
  direkt.title = "ohne Messlauf in die Config schreiben" + (eintrag.klasse === "engine" ? " (Engine-Neustart nötig)" : "");
  direkt.addEventListener("click", () => {
    const wert = eintrag.werte[0];
    direktUebernehmen(eintrag.name, wert === "an" ? true : wert === "aus" ? null : wert);
  });
  reihe.append(direkt);
  return reihe;
}

function bereichAnlegen(name) {
  if (zustand.bereiche.has(name)) { planZeigen(); return; }
  const fund = zustand.optionen.find((z) => z.opt.name === name);
  if (!fund) return;
  const opt = fund.opt;
  const eintrag = { name, klasse: opt.klasse, typ: opt.typ, aktion: liveAktion(opt) };
  // Der Tuner nimmt den Messvorschlag des Katalogs, sonst die harte Grenze der Engine.
  const spanne = (opt.vorschlag && opt.vorschlag.length === 2) ? opt.vorschlag : null;
  const von = spanne ? spanne[0] : opt.min;
  const bis = spanne ? spanne[1] : opt.max;
  const ohneBereich = von === null || von === undefined || bis === null || bis === undefined;
  if (opt.typ === "enum" || ohneBereich) {
    // Aufzählung oder kein bekannter Bereich: die Werte stehen als Liste da.
    eintrag.text = opt.typ === "enum" ? (opt.werte || []).join(", ") : "";
    eintrag.tipp = opt.typ === "enum" ? "die Werte, getrennt durch Komma"
        : (bereichText(opt) || "kein Bereich bekannt") + " — die Werte getrennt durch Komma eintragen";
  } else {
    eintrag.von = von;
    eintrag.bis = bis;
    eintrag.schritte = 4;
    eintrag.schritt = schrittweite(opt) || "any";
    eintrag.tipp = bereichText(opt) || "";
  }
  zustand.messplan.delete(name);   // dieselbe Option: entweder Testwert oder Bereich
  zustand.bereiche.set(name, eintrag);
  planZeigen();
}

function planZeileBereich(eintrag) {
  const reihe = document.createElement("div");
  reihe.className = "plan-zeile bereich";
  reihe.innerHTML = nameSpan(eintrag.name);
  if (eintrag.text !== undefined) {
    const feld = document.createElement("input");
    feld.type = "text";
    feld.value = eintrag.text;
    feld.title = eintrag.tipp || "die Werte, getrennt durch Komma";
    feld.placeholder = "Wert, Wert, Wert";
    feld.style.gridColumn = "2 / 5";
    feld.addEventListener("change", () => { eintrag.text = feld.value; });
    reihe.append(feld);
  } else {
    for (const titel of ["von", "bis", "schritte"]) {
      const feld = document.createElement("input");
      feld.type = "number";
      feld.value = eintrag[titel];
      feld.title = titel === "schritte" ? "Schritte zwischen von und bis" : (eintrag.tipp || titel);
      if (titel === "schritte") { feld.min = 2; feld.max = 24; feld.step = "1"; }
      else if (eintrag.typ === "int") feld.step = "1";
      else { feld.step = eintrag.schritt || "any"; feld.setAttribute("inputmode", "decimal"); }
      feld.addEventListener("change", () => { eintrag[titel] = feld.value; });
      reihe.append(feld);
    }
  }
  reihe.append(wegKnopf(eintrag, zustand.bereiche));
  return reihe;
}

async function sweepStarten() {
  const knopfe = [];
  for (const eintrag of zustand.messplan.values()) {
    if ((eintrag.werte || []).length) {
      knopfe.push({ name: eintrag.name, klasse: eintrag.klasse, typ: eintrag.typ,
                    aktion: eintrag.aktion || "", werte: eintrag.werte });
    }
  }
  for (const eintrag of zustand.bereiche.values()) {
    const grundlage = { name: eintrag.name, klasse: eintrag.klasse, typ: eintrag.typ, aktion: eintrag.aktion || "" };
    if (eintrag.text !== undefined) {
      grundlage.werte = String(eintrag.text || "").split(",").map((w) => w.trim()).filter(Boolean);
    } else {
      grundlage.von = eintrag.von;
      grundlage.bis = eintrag.bis;
      grundlage.schritte = eintrag.schritte;
    }
    knopfe.push(grundlage);
  }
  if (!knopfe.length) { $("sweep").textContent = "Erst einen Testwert eintragen oder einen Wertebereich wählen."; return; }
  if (!zustand.config) { $("sweep").textContent = "Erst eine Config laden."; return; }
  $("sweep-start").disabled = true;
  try {
    const antwort = await senden("/api/sweep", {
      pfad: zustand.config.pfad,
      knopfe,
      runden: Number($("runden").value || zustand.anfang.runden_vorgabe || 5),
      schwelle: Number($("schwelle").value || 3),
      schluessel: zustand.schluessel,
    });
    if (antwort.fehler) { $("sweep").textContent = "Der Messlauf startet nicht: " + antwort.fehler; return; }
    const gruppenText = (antwort.gruppe || []).join(", ") || "nichts Festes geändert";
    $("sweep").textContent = `Messlauf gestartet: ${antwort.kandidaten || 1} Kandidat(en), Gruppe ${gruppenText}` +
      ((antwort.variiere || []).length ? `, variiert ${(antwort.variiere || []).join(", ")}` : "");
    pollingStarten();
  } catch (fehler) {
    $("sweep").textContent = "Der Messlauf startet nicht: " + fehler.message;
  } finally {
    $("sweep-start").disabled = false;
  }
}

// --------------------------------------------------------------- das automatische Tunen

const autoOptionen = { markiert: new Set() };

function autoOptionenZeigen(vorlagen) {
  const feld = $("optionen-liste");
  if (vorlagen.fehler) { feld.textContent = "Die Optionen stehen nicht bereit: " + vorlagen.fehler; return; }
  const zeile = (eintrag) => {
    const kandidaten = (eintrag.kandidaten || []).join(", ");
    const klein = (text) => `<span class="klein">${text}</span>`;
    return `<label class="option">
      <input type="checkbox" data-optionen="${eintrag.id}" ${autoOptionen.markiert.has(eintrag.id) ? "checked" : ""}>
      <span class="optionkopf"><b>${eintrag.etikett}</b> <span class="klein">(${eintrag.antwort})</span></span>
      ${klein((eintrag.aenderungen || []).map((a) => a.name + " = " + a.wert).join(", "))}
      ${kandidaten ? klein("Messwerte: " + kandidaten) : ""}
      ${(eintrag.ungeprueft || []).length ? klein("Bedingung ungeprüft: " + eintrag.ungeprueft.join(", ")) : ""}
      ${klein(eintrag.herkunft || "")}
    </label>`;
  };
  const reihen = (vorlagen.optionen || []).map(zeile).join("");
  const ausgelassen = (vorlagen.ausgelassen || []).length
    ? `<p class="klein">Nicht im Angebot: ${vorlagen.ausgelassen
        .map((a) => a.id + " — " + a.grund).join(", ")}</p>` : "";
  feld.innerHTML = reihen + ausgelassen;
  $("auto-hinweis").textContent = `${(vorlagen.optionen || []).length} Optionen für ` +
    `${vorlagen.familie || "?"}${vorlagen.backend ? " / " + vorlagen.backend : ""}` +
    ` (Tabelle ${vorlagen.fassung || "?"})` +
    (vorlagen.tabelle_unpassend
      ? ` — die Tabelle ist von ${vorlagen.fassung}, Strata läuft auf ${vorlagen.control_fassung || "?"}. ` +
        "Die meisten Optionen gelten durchgängig; neu auslesen mit: python3 optionen_extract.py"
      : "");
}

async function autoOptionenLaden() {
  if (!zustand.config) { $("optionen-liste").textContent = "Erst eine Config laden."; return; }
  try {
    autoOptionenZeigen(await frage("/api/optionen?pfad=" + encodeURIComponent(zustand.config.pfad)));
  } catch (fehler) {
    $("optionen-liste").textContent = "Die Optionen stehen nicht bereit: " + fehler.message;
  }
}

async function autoStarten() {
  const angekreuzt = [...document.querySelectorAll("#optionen-liste input[data-optionen]:checked")]
    .map((knopf) => knopf.dataset.optionen);
  if (!angekreuzt.length) { $("auto-hinweis").textContent = "Erst eine Option ankreuzen."; return; }
  if (!zustand.config) { $("auto-hinweis").textContent = "Erst eine Config laden."; return; }
  $("auto-start").disabled = true;
  try {
    const antwort = await senden("/api/auto", {
      pfad: zustand.config.pfad, optionen: angekreuzt,
      zeit_min: Number($("auto-zeit").value || 60),
      runden: Number($("runden").value || zustand.anfang.runden_vorgabe || 5),
      schwelle: Number($("schwelle").value || 3),
      erlaubt_platzierung: $("auto-platzierung").checked,
      erlaubt_nicht_wiederholbar: $("auto-nichtwiederholbar").checked,
      schluessel: zustand.schluessel,
    });
    if (antwort.fehler) { $("auto-hinweis").textContent = "Der Lauf startet nicht: " + antwort.fehler; return; }
    $("auto-hinweis").textContent = `Auto-Tuning läuft: ${antwort.optionen.length} Optionen, ` +
      `${antwort.kandidaten} Kandidaten in ${antwort.zeit_min} Minuten`;
    pollingStarten();
  } catch (fehler) {
    $("auto-hinweis").textContent = "Der Lauf startet nicht: " + fehler.message;
  } finally {
    $("auto-start").disabled = false;
  }
}

document.getElementById("optionen-liste").addEventListener("change", (ereignis) => {
  const knopf = ereignis.target.closest("input[data-optionen]");
  if (!knopf) return;
  if (knopf.checked) autoOptionen.markiert.add(knopf.dataset.optionen);
  else autoOptionen.markiert.delete(kopf.dataset.optionen);
});
document.getElementById("auto-neu").addEventListener("click", autoOptionenLaden);
document.getElementById("auto-start").addEventListener("click", autoStarten);


let poller = null;
// Wie oft die Options-Seite den Stand des Messlaufes holt — derselbe Wert wie auf der
// Ergebnisseite (10 Sekunden).
const AKTUAL_INTERVALL_S = 10;
function pollingStarten() {
  if (poller) clearInterval(poller);
  poller = setInterval(async () => {
    const stand = await frage("/api/sweep");
    sweepZeigen(stand);
    if (["fertig", "abgebrochen"].some((w) => String(stand.status).includes(w)) || String(stand.status).startsWith("Fehler")) {
      clearInterval(poller);
      poller = null;
    }
  }, AKTUAL_INTERVALL_S * 1000);
}

function sweepZeigen(stand) {
  const behaelter = $("sweep");
  if (!stand || !stand.status) { behaelter.innerHTML = '<p class="leer">Noch kein Messlauf gelaufen.</p>'; return; }
  const basis = stand.basis || {};
  const zeilen = (stand.ergebnisse || []).map((e) => {
    const urteil = e.urteil || {};
    const gewinn = urteil.gewinn;
    const klasse = gewinn === null || gewinn === undefined ? "" : gewinn >= 0 ? "plus" : "minus";
    const mess = e.messung || {};
    return `<tr><td>${e.knopf}</td><td>${text(mess.decode_tok_s)}</td><td>${text(mess.prompt_tok_s)}</td>` +
      `<td>${text(mess.ttft_ms)}</td><td class="gewinn ${klasse}">${gewinn === null || gewinn === undefined ? "—" : gewinn + " %"}</td>` +
      `<td>${urteil.nimmt ? "nehmen" : ((urteil.gruende || []).join("; ") || "bleibt aussen vor")}</td></tr>`;
  }).join("");
  const laufende_ereignisse = (stand.ereignisse || []).slice(-4);
  behaelter.innerHTML = `
    <p><b>${stand.status}</b>${stand.schritt ? " · " + stand.schritt : ""} · ${stand.laufzeit_s || 0} s</p>
    <div class="fortschritt"><div style="width:${Math.round((stand.fortschritt || 0) * 100)}%"></div></div>
    <p class="hinweis">Was der Lauf gerade tut: <b>${laufende_ereignisse.length
      ? laufende_ereignisse[laufende_ereignisse.length - 1].replace(/^\d\d:\d\d:\d\d /, "")
      : "er beginnt"}</b></p>
    <details class="ereignisse klein"${stand.status === "läuft" ? " offen" : ""}>
      <summary>Was bisher geschah</summary>
      ${(laufende_ereignisse.join("\n") || "noch nichts")}</details>
    <p>Basis ${text(basis.decode_tok_s)} Wörter/s beim Antworten, ${text(basis.prompt_tok_s)} Wörter/s beim Lesen,
       Reaktion ${text(basis.ttft_ms)} ms. Messrauschen ${text(stand.rauschen_prozent)} %.
       Kandidaten ${text(stand.kandidaten)}.</p>
    ${stand.rauschen_warnt ? `<p class="warnung">Warnung: ${text(stand.rauschen_prozent)} % Rauschen der Basis —
       verglichen wird gegen ${text(stand.schwelle_wirksam)} %. Ein kleinerer Gewinn ist in diesem Lauf
       nicht nachweisbar; mehr Runden oder ein ruhigerer Rechner senken das Rauschen.</p>` : ""}
    <table class="tabelle"><thead><tr><th>Kandidat</th><th>Antworten</th><th>lesen</th><th>Reaktion</th><th>Gewinn</th><th>Ergebnis</th></tr></thead>
    <tbody>${zeilen}</tbody></table>
    <button class="sekundaer" id="einzelheiten">Einzelheiten auf der Ergebnis-Seite</button>`;
  $("einzelheiten").addEventListener("click", () => {
    window.open("/ergebnis.html", "ergebnis");
  });
  const beste = (stand.ergebnisse || []).filter((e) => e.urteil && e.urteil.nimmt)
    .sort((a, b) => (b.urteil.gewinn || 0) - (a.urteil.gewinn || 0))[0];
  if (!beste) return;
  const knopf = document.createElement("button");
  knopf.className = "primary";
  knopf.textContent = `Gruppe speichern: ${beste.knopf}`;
  knopf.title = (beste.klasse === "live" || beste.klasse === "anfrage")
    ? "die Einstellung ohne Neustart am laufenden Server einstellen"
    : "die ganze Gruppe in die Config schreiben" +
      (beste.klasse === "engine" || beste.klasse === "server" ? " und die Engine neu starten" : "");
  knopf.addEventListener("click", () => gruppeSpeichern(beste));
  behaelter.append(knopf);
}

const anzeige = (wert) => (wert === true ? "an" : wert === false ? "aus" :
                           wert === null || wert === undefined ? "—" : String(wert));

// Die breite Ergebnisseite liegt für sich in ergebnis.html + ergebnis.js: sie fragt denselben Lauf ab
// und ein Neuladen dort unterbricht den Messlauf nicht. Hier bleibt nur die schmale Tabelle oben.

// Die beste Gruppe aus dem Messlauf kommt in die Config: alle Änderungen zusammen, geschrieben
// wie über den Button "anwenden". Optionen, die nicht in der Config stehen (der laufende Server
// oder die einzelne Anfrage entscheiden), gehen stattdessen ohne Neustart an den Server.
async function gruppeSpeichern(beste) {
  const aenderungen = (beste.anderungen || []).length ? beste.anderungen
      : [{ name: beste.knopf, wert: beste.wert, klasse: beste.klasse, aktion: "" }];
  const sofort = [];
  for (const aenderung of aenderungen) {
    const fund = zustand.optionen.find((z) => z.opt.name === aenderung.name);
    const opt = fund ? fund.opt : { name: aenderung.name, klasse: aenderung.klasse, typ: "text" };
    merke(opt, aenderung.wert);
    if (opt.uebernehmbar === false) { sofort.push({ name: aenderung.name, wert: aenderung.wert }); continue; }
    direktUebernehmen(aenderung.name, aenderung.wert);
  }
  if (sofort.length) await sofortEinstellen(sofort);
  if (!zustand.korb.size) return;
  $("mit-neustart").checked = beste.klasse === "engine" || beste.klasse === "server";
  try {
    await anwenden();
  } catch (fehler) {
    $("sweep").textContent = "Speichern fehlgeschlagen: " + fehler.message;
  }
}

// Eine Einstellung, die nicht in der Config steht, wird über /settings am laufenden Server gesetzt.
const zahlOderText = (wert) => {
  if (wert === "an") return true;
  if (wert === "aus") return false;
  if (typeof wert === "string" && wert !== "" && !Number.isNaN(Number(wert))) return Number(wert);
  return wert;
};

async function sofortEinstellen(aenderungen) {
  const zeile = $("sweep");
  if (!zustand.port) {
    zeile.textContent = "Ohne laufendes Modell ist nichts einzustellen: " +
                        aenderungen.map((a) => a.name).join(", ") + " bleibt unverändert.";
    return;
  }
  try {
    const antwort = await senden("/api/leben", {
      port: zustand.port, aktion: "settings", schluessel: zustand.schluessel,
      daten: Object.fromEntries(aenderungen.map((a) => [a.name, zahlOderText(a.wert)])),
    });
    zeile.textContent = `ohne Neustart eingestellt: ${aenderungen.map((a) => a.name).join(", ")} — HTTP ${antwort.code}`;
  } catch (fehler) {
    zeile.textContent = "Einstellen fehlgeschlagen: " + fehler.message;
  }
}

// --------------------------------------------------------------------------- Engine neu starten

// Der Knopf in der Leiste oben: derselbe Neustart, den das Anwenden macht — nur von Hand. Der Helfer
// startet dabei die geöffnete Config-Datei selbst, nicht die Startvorgabe: in der stehen die
// abgestimmten Flags nicht, und sie würde die Datei beim Start neu schreiben.
async function engineNeuStarten() {
  const zeile = $("sweep"), knopf = $("engine-neu");
  if (!zustand.config) { zeile.textContent = "Erst eine Config laden."; return; }
  knopf.disabled = true;
  knopf.textContent = "Engine startet neu …";
  zeile.textContent = "Die Engine startet mit „" + String(zustand.config.pfad).split("/").pop() +
                      "“ neu; das Laden des Modells dauert einen Moment.";
  try {
    const antwort = await senden("/api/engine", { aktion: "neu_starten", pfad: zustand.config.pfad });
    zeile.textContent = antwort.ok ? "Die Engine startet mit dieser Config neu."
                                   : "Neustart fehlgeschlagen: " + (antwort.fehler || "unbekannter Grund");
  } catch (fehler) {
    zeile.textContent = "Neustart fehlgeschlagen: " + fehler.message;
  } finally {
    knopf.disabled = false;
    knopf.textContent = "Engine neu starten mit aktueller Config";
  }
  try {
    const daten = await frage("/api/anfang");
    laufZeigen(daten.laufende, (zustand.config.config || {}).model_name);
  } catch (fehler) { /* die Anzeige bleibt stehen, bis die Seite neu lädt */ }
}

// --------------------------------------------------------------------------- los geht es

async function schnellMessen() {
  if (!zustand.port) { $("ergebnis").textContent = "Es dient kein Modell; Messlauf mit eigener Engine-Kopie starten."; return; }
  $("sweep").textContent = "Schnellmessung läuft …";
  const messung = await senden("/api/messen", { port: zustand.port, runden: 2, schluessel: zustand.schluessel });
  $("sweep").innerHTML = `<p>Schnellmessung auf Port ${zustand.port}</p>
    <table class="tabelle"><tbody>
    <tr><td>Antworten</td><td>${text(messung.decode_tok_s)} Wörter/s</td></tr>
    <tr><td>Prompt lesen</td><td>${text(messung.prompt_tok_s)} Wörter/s</td></tr>
    <tr><td>erste Antwort nach</td><td>${text(messung.ttft_ms)} ms</td></tr>
    <tr><td>Messrauschen</td><td>${text(messung.decode_streuung)} Wörter/s</td></tr>
    </tbody></table>`;
}

$("config").addEventListener("change", (e) => configOeffnen(e.target.value));
$("gruppe").addEventListener("change", optionenZeigen);
$("nur-moeglich").addEventListener("change", optionenZeigen);
$("nur-tempo").addEventListener("change", optionenZeigen);
$("auch-diagnose").addEventListener("change", optionenZeigen);
$("oeffnen").addEventListener("click", async () => {
  const pfad = $("pfad").value.trim();
  if (!pfad) { melde("Pfad zu einer strata-*.json eingeben"); return; }
  try {
    await senden("/api/ordner", { pfade: [pfad.replace(/\/[^/]*$/, "")] });
  } catch (fehler) { melde("Der Ordner konnte nicht ergänzt werden: " + fehler.message); }
  await configOeffnen(pfad);
});
$("waehlen").addEventListener("click", async () => {
  $("waehlen").textContent = "Dialog offen …";
  try {
    const antwort = await senden("/api/auswaehlen", { anfang: $("pfad").value || "" });
    if (antwort.pfad) { $("pfad").value = antwort.pfad; await configOeffnen(antwort.pfad); }
    else if (antwort.fehler) $("ergebnis").textContent = antwort.fehler;
  } finally {
    $("waehlen").textContent = "Datei wählen …";
  }
});
$("anwenden").addEventListener("click", anwenden);
$("leeren").addEventListener("click", () => { zustand.korb.clear(); koerbZeigen(); });
$("sweep-start").addEventListener("click", sweepStarten);
$("sweep-abbruch").addEventListener("click", async () => { await senden("/api/sweep/abbruch", {}); });
$("schnell").addEventListener("click", schnellMessen);
$("engine-neu").addEventListener("click", engineNeuStarten);

// Die Ergebnisseite liegt als eigene Seite in ergebnis.html: sie lädt für sich neu, und der Messlauf
// läuft dabei im Helfer weiter. Diese Seite hier ist davon unabhängig neu ladbar.

anfangLaden().then(() => {
  $("fuss-links").textContent = "Helfer: " + (zustand.anfang.terminal || "") + " · Strata-Tuner";
});
