"use strict";
// Die Ergebnis-Seite für sich: sie fragt denselben Lauf ab wie die Options-Seite (/api/sweep) und
// zeichnet ihn hier breit. Ein Neuladen dieser Seite unterbricht den Messlauf nicht — der läuft im
// Helfer, nicht im Bildschirm.

// Wie oft die Seite sich aktualisiert, während ein Messlauf läuft.
const AKTUAL_INTERVALL_S = 10;

const text = (wert) => (wert === null || wert === undefined || wert === "" ? "—" : String(wert));
const anzeige = (wert) => (wert === true ? t("oberflaeche.eingabe.an") : wert === false ? t("oberflaeche.eingabe.aus") :
                           wert === null || wert === undefined ? "—" : String(wert));

// Der Stand des Laufes kommt als Datenwert aus dem Helfer („läuft“, „fertig“, …). Verglichen wird
// gegen diesen Datenwert, angezeigt der Text der gewählten Sprache. Zusammengesetzte Stände wie
// „Port belegt: …“ bleiben stehen, wie der Helfer sie gespeichert hat.
const LAUF_STATUS = "läuft";
const STATUS_KUERZEL = {
  wartet: "oberflaeche.ergebnis.status.wartet",
  "läuft": "oberflaeche.ergebnis.status.laeuft",
  abgebrochen: "oberflaeche.ergebnis.status.abgebrochen",
  fertig: "oberflaeche.ergebnis.status.fertig",
};
const statusText = (wert) => {
  const schluessel = STATUS_KUERZEL[String(wert)];
  return schluessel ? t(schluessel) : text(wert);
};

// --------------------------------------------------------------------------- die Sprache

// Die Texte stehen in den Sprachdateien des Helfers; die Seite holt sie sich in der Sprache,
// die sie dem Helfer nennt: erst die gespeicherte Wahl, sonst die Sprache des Browsers.
const SPRACHWAHL = "strata-tuner-sprache";
const WOERTERBUCH = { sprache: "de-DE", woerter: {}, fehlend: [] };

function sprachwaehlerLesen() {
  try { return localStorage.getItem(SPRACHWAHL) || ""; } catch (fehler) { return ""; }
}

function sprachepaar() {
  return sprachwaehlerLesen();
}

function sprachKopf() {
  const gewaehlt = sprachepaar();
  return gewaehlt ? { "x-strata-sprache": gewaehlt } : {};
}

// t("schluessel", {name: wert}) — der Text der gewählten Sprache, Platzhalter eingesetzt.
function t(schluessel, werte) {
  const vorlage = WOERTERBUCH.woerter[schluessel];
  if (!vorlage) return schluessel;
  if (!werte) return vorlage;
  return vorlage.replace(/\{(\w+)\}/g,
    (kasten, name) => (Object.prototype.hasOwnProperty.call(werte, name) ? String(werte[name]) : kasten));
}

// Setzt alle Beschriftungen der Seite, die einen Schlüssel im Attribut tragen.
function seitenTexteAnpassen() {
  document.querySelectorAll("[data-schluessel]").forEach((element) => {
    element.textContent = t(element.dataset.schluessel);
  });
  document.querySelectorAll("[data-title-schluessel]").forEach((element) => {
    element.title = t(element.dataset.titleSchluessel);
  });
  document.querySelectorAll("[data-placeholder-schluessel]").forEach((element) => {
    element.placeholder = t(element.dataset.placeholderSchluessel);
  });
  document.documentElement.lang = WOERTERBUCH.sprache;
}

async function wortschatzLaden() {
  try {
    const bericht = await fetch("/api/wortschatz", { headers: sprachKopf() }).then((antwort) => antwort.json());
    WOERTERBUCH.sprache = bericht.sprache || "de-DE";
    WOERTERBUCH.woerter = bericht.woerter || {};
    WOERTERBUCH.fehlend = bericht.fehlend || [];
    if (!sprachepaar()) {
      try { localStorage.setItem(SPRACHWAHL, WOERTERBUCH.sprache); } catch (fehler) { /* bleibt offen */ }
    }
    const feld = document.getElementById("sprache");
    if (feld) feld.value = WOERTERBUCH.sprache;
  } catch (fehler) {
    WOERTERBUCH.woerter = {};
  }
}

// --------------------------------------------------------------------------- die Anfragen

async function frage(pfad) {
  const antwort = await fetch(pfad, { headers: sprachKopf() });
  if (!antwort.ok) throw new Error(pfad + ": " + antwort.status);
  return antwort.json();
}

async function frageOptional(pfad) {
  try {
    const antwort = await fetch(pfad, { headers: sprachKopf() });
    return antwort.ok ? antwort.json() : [];
  } catch (fehler) {
    return [];
  }
}

// Die Schwelle, gegen die der Lauf wirklich verglichen hat: der größere Wert aus eingetragenem
// Ausschlag und gemessenem Rauschen der Basis. Ältere Läufe kennen das Feld noch nicht.
const schwelle_von = (stand) => (stand.bewertung || {}).schwelle ?? stand.schwelle_wirksam
                                ?? stand.rauschen_prozent ?? "—";

function stufenTabelle(mess) {
  const stufen = mess.stufen || {};
  // Zwei Zahlen pro Stufe: der Median der Runden und die beste Runde. Die Spanne der Runden wird
  // nur berichtet; gesperrt wird wegen ihr nichts mehr.
  const zahl = (median, best) => `${text(median)}` +
    (best === null || best === undefined ? "" : ` <span class="best">${t("oberflaeche.ergebnis.beste_runde", { wert: best })}</span>`);
  const reihen = ["kurz", "mittel", "lang"].filter((name) => stufen[name]).map((name) => {
    const s = stufen[name];
    return `<tr><td>${s.anzeige || name}</td><td>${text(s.prompt_woerter)}</td><td>${text(s.generiert_woerter)}</td>` +
      `<td>${text(s.antwort_woerter)}</td><td>${text(s.denken_woerter)}</td>` +
      `<td>${zahl(s.ttft_ms, s.bestwert)}</td>` +
      `<td>${zahl(s.decode_tok_s, s.hauptfeld === "decode_tok_s" ? s.bestwert : null)}</td>` +
      `<td>${zahl(s.prompt_tok_s, s.hauptfeld === "prompt_tok_s" ? s.bestwert : null)}</td>` +
      `<td>${text(s.streuung_prozent !== undefined ? s.streuung_prozent + " %" : s.streuung)}</td>` +
      `<td>${s.grund ? `<span class="grund">${s.grund}</span>` : ""}</td></tr>`;
  }).join("");
  return `<table class="tabelle"><thead><tr><th>${t("oberflaeche.ergebnis.kopf.stufe")}</th><th>${t("oberflaeche.ergebnis.kopf.prompt_woerter")}</th><th>${t("oberflaeche.ergebnis.kopf.erzeugt")}</th>` +
    `<th>${t("oberflaeche.ergebnis.kopf.antwort_woerter")}</th><th>${t("oberflaeche.ergebnis.kopf.denk_woerter")}</th><th>${t("oberflaeche.ergebnis.kopf.reaktion_ms")}</th><th>${t("oberflaeche.ergebnis.kopf.antworten")}</th>` +
    `<th>${t("oberflaeche.ergebnis.kopf.lesen")}</th><th>${t("oberflaeche.ergebnis.kopf.spanne")}</th><th>${t("oberflaeche.ergebnis.kopf.hinweis")}</th></tr></thead><tbody>${reihen}</tbody></table>`;
}

function qualitaetsListe(mess) {
  const tests = (mess && mess.qualitaet) || [];
  if (!tests.length) return `<p class="leer">${t("oberflaeche.ergebnis.keine_testanfragen")}</p>`;
  return `<ul class="tests">${tests.map((pruefung) => {
    const kle = pruefung.bestanden === true ? "bestanden" : pruefung.bestanden === false ? "falsch" : "ungetestet";
    const sprache = pruefung.bestanden === true ? t("oberflaeche.ergebnis.bestanden")
      : pruefung.bestanden === false ? t("oberflaeche.ergebnis.nicht_bestanden")
      : t("oberflaeche.ergebnis.nicht_gemessen");
    return `
    <li class="test ${kle}">
      <b>${pruefung.name}</b> — ${sprache} ·
      ${t("oberflaeche.ergebnis.antwort_woerter_zahl", { wert: text(pruefung.antwort_woerter) })}, ${t("oberflaeche.ergebnis.denk_woerter_zahl", { wert: text(pruefung.denken_woerter) })}
      ${pruefung.decode_tok_s ? `, ${t("oberflaeche.ergebnis.woerter_bei_der_laenge", { wert: text(pruefung.decode_tok_s) })}` : ""}
      ${pruefung.grund ? ` · <span class="grund">${pruefung.grund}</span>` : ""}
      <pre class="antworttext">${pruefung.antwort || t("oberflaeche.ergebnis.keine_sichtbare_antwort")}</pre>
      ${pruefung.antwort ? "" : `<pre class="antworttext gedacht">${t("oberflaeche.ergebnis.nur_gedacht", { wert: pruefung.gedacht || t("oberflaeche.ergebnis.nichts") })}</pre>`}
    </li>`;
  }).join("")}</ul>`;
}

function bewertungsBlock(stand) {
  const bw = stand.bewertung || {};
  if (!bw.punkte) return "";
  // Die Feldnamen in der Bewertung kommen vom Helfer; die Anzeige stammt aus der Sprachdatei.
  const felder = [["Antworten", "antworten"], ["Prompt lesen", "prompt_lesen"], ["Reaktion", "reaktion"]].map(([daten, schluessel]) => {
    const wert = (bw.felder || {})[daten];
    const best = (bw.felder || {})[daten + " best"];
    const ohne = (wert === null || wert === undefined);
    const anzeige = ohne ? "—" : (wert > 0 ? "+" : "") + wert + " %";
    const zweite = (best === null || best === undefined) ? "" : (best > 0 ? "+" : "") + best + " %" + " " + t("oberflaeche.ergebnis.beste_runde_kurz");
    const kelas = ohne ? "" : (wert > 0 ? "zu" : wert < 0 ? "ab" : "");
    return `<div class="zahl ${kelas}"><b>${anzeige}</b>` +
      `${zweite ? `<i>${zweite}</i>` : ""}<span>${t("oberflaeche.ergebnis.feld." + schluessel)}</span></div>`;
  }).join("");
  const schnellster = schnellsterKandidat(stand);
  const knopf = schnellster === null ? "" :
    `<p class="uebernehmen"><button class="primary" data-speichern="${schnellster}"
        title="${t("oberflaeche.ergebnis.speichern_titel", { neustart: brauchtNeustart(stand.ergebnisse[schnellster]) ? t("oberflaeche.ergebnis.speichern_neustart") : "" })}">
        ${t("oberflaeche.ergebnis.gruppe_speichern", { knopf: text((stand.ergebnisse[schnellster] || {}).knopf) })}</button>
       <span class="klein" data-meldung></span></p>`;
  return `<section class="bewertung">
    <h2>${t("oberflaeche.ergebnis.gesamtbewertung")}${bw.bester ? " — " + t("oberflaeche.ergebnis.bester_kandidat", { name: bw.bester }) : ""}</h2>
    <div class="zahlen">${felder}</div>
    <ul class="punkte">${bw.punkte.map((s) => "<li>" + s + "</li>").join("")}</ul>${knopf}
  </section>`;
}

// Der schnellste Kandidat, der genommen werden will: die Reihenfolge folgt dem Tempo, denn das
// ist der Zweck des Tuners. Ein Kandidat ohne „nehmen"-Urteil kommt nicht in die engste Wahl.
function schnellsterKandidat(stand) {
  let besteStelle = null, besterGewinn = null;
  (stand.ergebnisse || []).forEach((e, stelle) => {
    if (!(e.urteil && e.urteil.nimmt)) return;
    if (besterGewinn === null || (e.urteil.gewinn || 0) > besterGewinn) {
      besterGewinn = e.urteil.gewinn || 0;
      besteStelle = stelle;
    }
  });
  return besteStelle;
}

function brauchtNeustart(e) {
  return ((e || {}).anderungen || (e || {}).aenderungen || [])
    .some((a) => a.klasse === "engine" || a.klasse === "server");
}

async function gruppeSpeichern(stelle, meldung) {
  const kandidat = (letzter_stand.ergebnisse || [])[stelle];
  if (!kandidat || !letzter_stand.pfad) { meldung.textContent = t("oberflaeche.ergebnis.kein_lauf"); return; }
  const aenderungen = (kandidat.anderungen || kandidat.aenderungen || [])
    .map((a) => ({ name: a.name, wert: a.wert, klasse: a.klasse }));
  if (!aenderungen.length) { meldung.textContent = t("oberflaeche.ergebnis.kandidat_aendert_nichts"); return; }
  meldung.textContent = t("oberflaeche.ergebnis.wird_geschrieben");
  try {
    const antwort = await fetch("/api/anwenden", {
      method: "POST", headers: { "content-type": "application/json", ...sprachKopf() },
      body: JSON.stringify({ pfad: letzter_stand.pfad, aenderungen,
                             neu_starten: brauchtNeustart(kandidat) }),
    });
    const ergebnis = await antwort.json();
    if (ergebnis.fehler) { meldung.textContent = t("oberflaeche.ergebnis.geht_nicht", { grund: ergebnis.fehler }); return; }
    const protokoll = (ergebnis.protokoll || []).map((p) => `${p.name}: ${p.erg}`).join(", ");
    meldung.textContent = t("oberflaeche.ergebnis.geschrieben", { pfad: ergebnis.pfad, protokoll }) +
      (ergebnis.neustart ? (ergebnis.neustart.ok ? t("oberflaeche.ergebnis.neu_gestartet") : t("oberflaeche.ergebnis.neustart_geht_nicht")) : "");
  } catch (fehler) {
    meldung.textContent = t("oberflaeche.ergebnis.geht_nicht", { grund: fehler });
  }
}

function urteilsZeile(e) {
  const urteil = e.urteil || {};
  const felder = Object.entries(urteil.felder || {}).map(([name, w]) => {
    if (w.gewinn_prozent === null || w.gewinn_prozent === undefined) {
      return t("oberflaeche.ergebnis.feld_kein_wert", { name }) + (w.grund ? ` (${w.grund})` : "");
    }
    const zweite = (w.gewinn_best === null || w.gewinn_best === undefined) ? "" : t("oberflaeche.ergebnis.beste_runde_prozent", { wert: w.gewinn_best });
    return t("oberflaeche.ergebnis.feld_median", { name, wert: w.gewinn_prozent }) + zweite;
  }).join(" · ");
  return `<p class="urteilzeile">${t("oberflaeche.ergebnis.gewinn", { wert: text(urteil.gewinn) })}` +
    `${urteil.gewinn_best === null || urteil.gewinn_best === undefined ? "" : " (" + t("oberflaeche.ergebnis.beste_runde_kurz", { wert: urteil.gewinn_best }) + " %)"}${felder ? " — " + felder : ""}` +
    `${(urteil.gruende || []).length ? " — " + urteil.gruende.join("; ") : ""}</p>`;
}

function zeiger(stand) {
  const basis = stand.basis || {};
  const kandidaten = (stand.ergebnisse || []).map((e) => `
    <article class="karte kandidat">
      <h3>${e.knopf}</h3>
      ${e.messung && e.messung.fehler ? `<p class="grund">${t("oberflaeche.ergebnis.fehler", { grund: e.messung.fehler })}</p>` : ""}
      ${stufenTabelle(e.messung || {})}
      ${qualitaetsListe(e.messung)}
      ${urteilsZeile(e)}
    </article>`).join("");
  return `${bewertungsBlock(stand)}
    <article class="karte kandidat">
      <h3>${t("oberflaeche.ergebnis.basis")}</h3>
      ${stufenTabelle(basis)}
      ${qualitaetsListe(basis)}
      <p class="urteilzeile">${t("oberflaeche.ergebnis.verglichen", { schwelle: text(schwelle_von(stand)), rauschen: text(stand.rauschen_prozent) })}</p>
      ${stand.rauschen_warnt ? `<p class="warnung">${t("oberflaeche.sweep.rauschen_warnt", { rauschen: text(stand.rauschen_prozent), schwelle: text(schwelle_von(stand)) })}</p>` : ""}
    </article>
    ${kandidaten || `<p class="leer">${t("oberflaeche.ergebnis.kein_kandidat")}</p>`}
    <div class="ereignisse">${(stand.ereignisse || []).join("\n")}</div>`;
}

function laufZeile(lauf, inhalt) {
  const gewinn = (lauf.gewinn === null || lauf.gewinn === undefined) ? "" : t("oberflaeche.ergebnis.bester_gewinn", { wert: lauf.gewinn });
  return `<summary class="laufkopf">${text(lauf.zeitpunkt)} · ${text(lauf.name)} · ${text(lauf.status)}
      · ${t("oberflaeche.ergebnis.kandidaten_zahl", { anzahl: text(lauf.ergebnisse) })}
      · ${(lauf.gruppe || []).join(", ") || t("oberflaeche.ergebnis.ohne_feste_aenderung")}
      ${lauf.bewertung ? ` · <span class="bewertungskurz">${lauf.bewertung}</span>` : ""}
      <button class="loeschen" data-loeschen="${lauf.lauf_id}"
        title="${t("oberflaeche.ergebnis.loeschen_titel")}">X</button></summary>
    <div class="laufkorper" data-korper="${lauf.lauf_id}"${inhalt ? ' data-geladen="1"' : ""}>` +
    `${inhalt || t("oberflaeche.ergebnis.wird_geladen")}</div>`;
}

function verlaufsListe(laeufe) {
  if (!laeufe.length) return "";
  return `<h2 class="verlauf">${t("oberflaeche.ergebnis.fruehere")}</h2>` +
    laeufe.map((lauf) => {
      // Einmal geöffnete Läufe bleiben offen und behalten ihren Inhalt: die Seite zeichnet sich beim
      // Mitlaufen alle 10 Sekunden neu, und ohne dieses Merken fielen sie dabei wieder zu.
      const offen = geoeffnete.has(lauf.lauf_id) ? " open" : "";
      const geladen = korper_inhalt.get(lauf.lauf_id);
      return `<details class="lauf" data-lauf="${lauf.lauf_id}"${offen}>${laufZeile(lauf, geladen)}</details>`;
    }).join("");
}

async function korperNachlesen(knoten) {
  try {
    const voll = await frage("/api/lauf/" + knoten.dataset.korper);
    knoten.innerHTML = (voll && voll.status) ? zeiger(voll) : `<p class="leer">${t("oberflaeche.ergebnis.kein_inhalt")}</p>`;
    korper_inhalt.set(knoten.dataset.korper, knoten.innerHTML);
  } catch (fehler) {
    knoten.textContent = t("oberflaeche.ergebnis.laedt_nicht", { grund: fehler });
  }
}

async function loeschen(kennung, knopf) {
  if (knopf.dataset.sicher !== "1") {              // ein X fragt nach, das zweite löscht
    knopf.dataset.sicher = "1";
    knopf.textContent = "?";
    setTimeout(() => {
      if (knopf.isConnected) { knopf.dataset.sicher = ""; knopf.textContent = "X"; }
    }, 4000);
    return;
  }
  const antwort = await fetch("/api/lauf/loeschen", {
    method: "POST",
    headers: { "content-type": "application/json", ...sprachKopf() },
    body: JSON.stringify({ id: kennung })
  });
  if (!antwort.ok) return;
  geoeffnete.delete(kennung);
  korper_inhalt.delete(kennung);
  await neuZeichnen();
}

function kopf(stand) {
  const status = statusText(stand.status);
  const feld = document.getElementById("status");
  feld.textContent = stand.schritt ? `${status} · ${stand.schritt}` : status;
  feld.classList.toggle("läuft", String(stand.status).includes(LAUF_STATUS));
  document.getElementById("standzeit").textContent =
    t("oberflaeche.ergebnis.standzeit", { zeit: text(stand.laufzeit_s), anzahl: text(stand.kandidaten), modus: stand.modus || "?" });
  return `
    <p class="hinweis">${t("oberflaeche.ergebnis.gruppe", { werte: (stand.gruppe || []).join(", ") || t("oberflaeche.ergebnis.keine_feste_aenderung") })} ·
      ${t("oberflaeche.ergebnis.variiert", { werte: (stand.variiere || []).join(", ") || t("oberflaeche.ergebnis.kein_bereich") })}</p>`;
}

let letzter_stand = null;   // die Ergebnisseite speichert davon den gerade gezeigten Lauf
let poller = null;
// Was der Nutzer aufgemacht hat, soll das Neuzeichnen nicht zunehmen: die offenen früheren Läufe und
// ihr schon geladener Inhalt werden über ein Neuzeichnen hinweg behalten (Vorgabe: Neuladen alle
// 10 Sekunden, nicht alle 2).
const geoeffnete = new Set();
const korper_inhalt = new Map();
async function neuZeichnen() {
  let stand;
  try {
    stand = await frage("/api/sweep");
  } catch (fehler) {
    document.getElementById("ergebnis-seite").innerHTML =
      `<p class="grund">${t("oberflaeche.melde.helfer_antwortet_nicht", { grund: fehler })}</p>`;
    return;
  }
  if (!stand || !stand.status) {
    document.getElementById("ergebnis-seite").innerHTML = `<p class="leer">${t("oberflaeche.sweep.noch_kein_lauf")}</p>`;
    document.getElementById("status").textContent = t("oberflaeche.ergebnis.wartet");
    return;
  }
  const laeufe = await frageOptional("/api/laeufe");
  letzter_stand = stand;
  document.getElementById("ergebnis-seite").innerHTML =
    kopf(stand) + zeiger(stand) + verlaufsListe((laeufe || []).filter((lauf) => lauf.lauf_id !== stand.lauf_id));
  pollingAnpassen(stand);
}

function pollingAnpassen(stand) {
  const laufend = String(stand.status).includes(LAUF_STATUS);
  const wuenscht = document.getElementById("auto").checked;
  if (laufend && wuenscht && !poller) {
    poller = setInterval(neuZeichnen, AKTUAL_INTERVALL_S * 1000);
  } else if ((!laufend || !wuenscht) && poller) {
    clearInterval(poller);
    poller = null;
  }
}

document.getElementById("ergebnis-seite").addEventListener("click", (ereignis) => {
  const speicher = ereignis.target.closest ? ereignis.target.closest("[data-speichern]") : null;
  if (speicher) {
    gruppeSpeichern(Number(speicher.dataset.speichern),
                    document.querySelector("[data-meldung]") || speicher);
    return;
  }
  const knopf = ereignis.target.closest("button[data-loeschen]");
  if (knopf) loeschen(knopf.dataset.loeschen, knopf);
});
document.getElementById("ergebnis-seite").addEventListener("toggle", (ereignis) => {
  const knoten = ereignis.target;
  if (knoten.dataset && knoten.dataset.lauf) {           // geöffnet bleibt, bis der Nutzer zumacht
    if (knoten.open) geoeffnete.add(knoten.dataset.lauf);
    else geoeffnete.delete(knoten.dataset.lauf);
  }
  const korper = knoten.querySelector ? knoten.querySelector("[data-korper]") : null;
  if (korper && knoten.open && !korper.dataset.geladen) {
    korper.dataset.geladen = "1";
    korperNachlesen(korper);
  }
}, true);
document.getElementById("neu").addEventListener("click", neuZeichnen);
document.getElementById("auto").addEventListener("change", () => {
  if (poller) { clearInterval(poller); poller = null; }
  neuZeichnen();
});
window.addEventListener("pageshow", neuZeichnen);

// Der Umsteller auf dieser Seite: dieselbe Wahl wie auf der Options-Seite, gespeichert im Browser.
const sprachFeld = document.getElementById("sprache");
if (sprachFeld) {
  sprachFeld.addEventListener("change", async () => {
    try { localStorage.setItem(SPRACHWAHL, sprachFeld.value); } catch (fehler) { /* bleibt offen */ }
    await wortschatzLaden();
    seitenTexteAnpassen();
    neuZeichnen();
  });
}

wortschatzLaden().then(() => {
  seitenTexteAnpassen();
  frage("/api/anfang").then((anfang) => {
    document.getElementById("fuss-links").textContent = t("oberflaeche.fuss.helfer", { terminal: anfang.terminal || "" });
  }).catch(() => {});
  neuZeichnen();
});
