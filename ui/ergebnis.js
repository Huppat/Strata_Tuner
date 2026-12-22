"use strict";
// Die Ergebnis-Seite für sich: sie fragt denselben Lauf ab wie die Options-Seite (/api/sweep) und
// zeichnet ihn hier breit. Ein Neuladen dieser Seite unterbricht den Messlauf nicht — der läuft im
// Helfer, nicht im Bildschirm.

// Wie oft die Seite sich aktualisiert, während ein Messlauf läuft.
const AKTUAL_INTERVALL_S = 10;

const text = (wert) => (wert === null || wert === undefined || wert === "" ? "—" : String(wert));
const anzeige = (wert) => (wert === true ? t("ui.input.on") : wert === false ? t("ui.input.off") :
                           wert === null || wert === undefined ? "—" : String(wert));

// Der Stand des Laufes kommt als Datenwert aus dem Helfer („läuft“, „fertig“, …). Verglichen wird
// gegen diesen Datenwert, angezeigt der Text der gewählten Sprache. Zusammengesetzte Stände wie
// „Port belegt: …“ bleiben stehen, wie der Helfer sie gespeichert hat.
const LAUF_STATUS = "läuft";
const STATUS_KUERZEL = {
  wartet: "ui.result.status.waits",
  "läuft": "ui.result.status.running",
  abgebrochen: "ui.result.status.aborted",
  fertig: "ui.result.status.done",
};
const MODUS_KUERZEL = {
  "übernehmen": "ui.result.modus.takeover",
  "laufender Server": "ui.result.modus.live_server",
  "Nachmessung": "ui.result.modus.remeasure",
};
const modusText = (wert) => {
  const schluessel = MODUS_KUERZEL[String(wert)];
  return schluessel ? t(schluessel) : text(wert);
};
const statusText = (wert) => {
  const schluessel = STATUS_KUERZEL[String(wert)];
  return schluessel ? t(schluessel) : text(wert);
};

// --------------------------------------------------------------------------- die Texte

// Die Texte stehen in den Sprachdateien des Helfers; die Seite holt sie sich dort ab.
const WOERTERBUCH = { woerter: {}, fehlend: [] };

// t("schluessel", {name: wert}) — der Text der Sprache, Platzhalter eingesetzt.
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
  document.documentElement.lang = "en";
}

async function wortschatzLaden() {
  try {
    const bericht = await fetch("/api/wortschatz").then((antwort) => antwort.json());
    WOERTERBUCH.woerter = bericht.woerter || {};
    WOERTERBUCH.fehlend = bericht.fehlend || [];
  } catch (fehler) {
    WOERTERBUCH.woerter = {};
  }
}

// --------------------------------------------------------------------------- die Anfragen

async function frage(pfad) {
  const antwort = await fetch(pfad);
  if (!antwort.ok) throw new Error(pfad + ": " + antwort.status);
  return antwort.json();
}

async function senden(pfad, daten) {
  const antwort = await fetch(pfad, { method: "POST", headers: { "content-type": "application/json" },
                                      body: JSON.stringify(daten) });
  return antwort.json();
}

async function frageOptional(pfad) {
  try {
    const antwort = await fetch(pfad);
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
    (best === null || best === undefined ? "" : ` <span class="best">${t("ui.result.best_round", { wert: best })}</span>`);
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
  return `<table class="tabelle"><thead><tr><th>${t("ui.result.head.stage")}</th><th>${t("ui.result.head.prompt_words")}</th><th>${t("ui.result.head.produces")}</th>` +
    `<th>${t("ui.result.head.answer_words")}</th><th>${t("ui.result.head.think_words")}</th><th>${t("ui.result.head.reaction_ms")}</th><th>${t("ui.result.head.answers")}</th>` +
    `<th>${t("ui.result.head.read")}</th><th>${t("ui.result.head.spread")}</th><th>${t("ui.result.head.note")}</th></tr></thead><tbody>${reihen}</tbody></table>`;
}

function qualitaetsListe(mess) {
  const tests = (mess && mess.qualitaet) || [];
  if (!tests.length) return `<p class="leer">${t("ui.result.no_test_requests")}</p>`;
  return `<ul class="tests">${tests.map((pruefung) => {
    const kle = pruefung.bestanden === true ? "bestanden" : pruefung.bestanden === false ? "falsch" : "ungetestet";
    const sprache = pruefung.bestanden === true ? t("ui.result.passed")
      : pruefung.bestanden === false ? t("ui.result.not_passed")
      : t("ui.result.not_measured");
    return `
    <li class="test ${kle}">
      <b>${pruefung.name}</b> — ${sprache} ·
      ${t("ui.result.answer_words_number", { wert: text(pruefung.antwort_woerter) })}, ${t("ui.result.think_words_number", { wert: text(pruefung.denken_woerter) })}
      ${pruefung.decode_tok_s ? `, ${t("ui.result.words_at_the_length", { wert: text(pruefung.decode_tok_s) })}` : ""}
      ${pruefung.grund ? ` · <span class="grund">${pruefung.grund}</span>` : ""}
      <pre class="antworttext">${pruefung.antwort || t("ui.result.no_visible_answer")}</pre>
      ${pruefung.antwort ? "" : `<pre class="antworttext gedacht">${t("ui.result.only_thought", { wert: pruefung.gedacht || t("ui.result.nothing") })}</pre>`}
    </li>`;
  }).join("")}</ul>`;
}

// Die Bewertungsfelder werden nach dem Anzeigenamen gespeichert, und der kommt aus der Sprachdatei.
// Ein Lauf von vor der Sprachumstellung speichert sie noch deutsch, also sucht die Seite nach beiden.
const FELDER_SUCHE = () => [
  ["ui.result.field.answers", [t("measure.field.answers"), "Antworten"]],
  ["ui.result.field.prompt_read", [t("measure.field.read"), "Prompt lesen"]],
  ["ui.result.field.reaction", [t("measure.field.reaction"), "Reaktion"]],
];

function bewertungsBlock(stand) {
  const bw = stand.bewertung || {};
  if (!bw.punkte) return "";
  // Die Feldnamen in der Bewertung kommen vom Helfer; die Anzeige stammt aus der Sprachdatei.
  const felder = FELDER_SUCHE().map(([beschriftung, namen]) => {
    const daten = namen.find((name) => (bw.felder || {})[name] !== undefined) || namen[0];
    const wert = (bw.felder || {})[daten];
    const best = (bw.felder || {})[daten + " best"];
    const ohne = (wert === null || wert === undefined);
    const anzeige = ohne ? "—" : (wert > 0 ? "+" : "") + wert + " %";
    const zweite = (best === null || best === undefined) ? "" : (best > 0 ? "+" : "") + best + " %" + " " + t("ui.result.best_round_short");
    const kelas = ohne ? "" : (wert > 0 ? "zu" : wert < 0 ? "ab" : "");
    return `<div class="zahl ${kelas}"><b>${anzeige}</b>` +
      `${zweite ? `<i>${zweite}</i>` : ""}<span>${t(beschriftung)}</span></div>`;
  }).join("");
  const schnellster = schnellsterKandidat(stand);
  const knopf = schnellster === null ? "" :
    `<p class="uebernehmen"><button class="primary" data-speichern="${schnellster}"
        title="${t("ui.result.save_title", { neustart: brauchtNeustart(stand.ergebnisse[schnellster]) ? t("ui.result.save_restart") : "" })}">
        ${t("ui.result.group_save", { knopf: text((stand.ergebnisse[schnellster] || {}).knopf) })}</button>
       <span class="klein" data-meldung></span></p>`;
  return `<section class="bewertung">
    <h2>${t("ui.result.whole_scoring")}${bw.bester ? " — " + t("ui.result.best_candidate", { name: bw.bester }) : ""}</h2>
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
  if (!kandidat || !letzter_stand.pfad) { meldung.textContent = t("ui.result.no_run"); return; }
  const aenderungen = (kandidat.anderungen || kandidat.aenderungen || [])
    .map((a) => ({ name: a.name, wert: a.wert, klasse: a.klasse }));
  if (!aenderungen.length) { meldung.textContent = t("ui.result.candidate_changes_nothing"); return; }
  meldung.textContent = t("ui.result.becomes_written");
  try {
    const antwort = await fetch("/api/anwenden", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ pfad: letzter_stand.pfad, aenderungen,
                             neu_starten: brauchtNeustart(kandidat) }),
    });
    const ergebnis = await antwort.json();
    if (ergebnis.fehler) { meldung.textContent = t("ui.result.works_not", { grund: ergebnis.fehler }); return; }
    const protokoll = (ergebnis.protokoll || []).map((p) => `${p.name}: ${p.erg}`).join(", ");
    meldung.textContent = t("ui.result.written", { pfad: ergebnis.pfad, protokoll }) +
      (ergebnis.neustart ? (ergebnis.neustart.ok ? t("ui.result.new_started") : t("ui.result.restart_works_not")) : "");
  } catch (fehler) {
    meldung.textContent = t("ui.result.works_not", { grund: fehler });
  }
}

// Die frei gewählte Kombination: die angekreuzten Kandidaten werden zu EINEM Lauf zusammengefasst.
// Der Automatiklauf misst die Zusammenmessung der Kandidaten mit Gewinn von selbst; hier entscheidet
// der Nutzer (Lauf vom 22.12.2026, 01:57 Uhr: bei 38,5 % Rauschen galt kein Kandidat als gewonnen,
// die gemeinsame Messung zweier Optionen fand dadurch gar nicht statt).
async function kombinationStarten(stand, meldung) {
  if (!stand || !stand.pfad) { meldung.textContent = t("ui.result.no_run"); return; }
  const stellen = [...document.querySelectorAll("[data-kombi]")]
    .filter((kasten) => kasten.checked)
    .map((kasten) => Number(kasten.dataset.kombi));
  if (stellen.length < 2) { meldung.textContent = t("ui.result.combinate_two"); return; }
  const anderungen = [];
  for (const stelle of stellen) {
    const kandidat = (stand.ergebnisse || [])[stelle];
    const aenderungen = (kandidat && (kandidat.anderungen || kandidat.aenderungen)) || [];
    for (const a of aenderungen) {
      anderungen.push({ name: a.name, wert: a.wert, klasse: a.klasse, aktion: a.aktion || "" });
    }
  }
  meldung.textContent = t("ui.result.combinate_running");
  try {
    const antwort = await senden("/api/nachmessung", { id: stand.lauf_id, anderungen });
    if (antwort.fehler) { meldung.textContent = t("ui.result.works_not", { grund: antwort.fehler }); return; }
    meldung.textContent = t("ui.result.started", { gruppe: (antwort.gruppe || []).join(", ") });
    await neuZeichnen();
  } catch (fehler) {
    meldung.textContent = t("ui.result.works_not", { grund: fehler });
  }
}

// Die Speicherzeile eines Kandidaten: die Engine nennt ihre Experten- und Expertenzahlen selbst,
// der Rest ist der Stand des Rechners am Ende der Messung.
function speicherZeile(speicher) {
  if (!speicher || !Object.keys(speicher).length) return "";
  const gesamt = (wert) => (wert === undefined || wert === null || !wert) ? "" : (wert / 1024).toFixed(1);
  const stuecke = [];
  if (speicher.experten_im_cache !== undefined) {
    stuecke.push(t("ui.result.memory.experts", { anzahl: speicher.experten_im_cache,
                                                    fehlt: speicher.experten_verworfen }));
  }
  if (speicher.engine_belegt_ganz !== undefined) {
    stuecke.push(t("ui.result.memory.engine", { belegt: speicher.engine_belegt_ganz,
                                                  ganz: speicher.engine_ganz_gesamt,
                                                  grafik: speicher.grafik_belegt_ganz }));
  }
  if (speicher.ram_leer) stuecke.push(t("ui.result.memory.ram", { leer: gesamt(speicher.ram_leer) }));
  if (speicher.vram_leer) stuecke.push(t("ui.result.memory.vram", { leer: gesamt(speicher.vram_leer) }));
  if (!stuecke.length) return "";
  return `<p class="hinweis">${stuecke.join(" · ")}</p>`;
}

function urteilsZeile(e) {
  const urteil = e.urteil || {};
  const felder = Object.entries(urteil.felder || {}).map(([name, w]) => {
    if (w.gewinn_prozent === null || w.gewinn_prozent === undefined) {
      return t("ui.result.field_no_value", { name }) + (w.grund ? ` (${w.grund})` : "");
    }
    const zweite = (w.gewinn_best === null || w.gewinn_best === undefined) ? "" : t("ui.result.best_round_percent", { wert: w.gewinn_best });
    return t("ui.result.field_median", { name, wert: w.gewinn_prozent }) + zweite;
  }).join(" · ");
  return `<p class="urteilzeile">${t("ui.result.gain", { wert: text(urteil.gewinn) })}` +
    `${urteil.gewinn_best === null || urteil.gewinn_best === undefined ? "" : " (" + t("ui.result.best_round_short", { wert: urteil.gewinn_best }) + " %)"}${felder ? " — " + felder : ""}` +
    `${(urteil.gruende || []).length ? " — " + urteil.gruende.join("; ") : ""}</p>`;
}

function zeiger(stand) {
  const basis = stand.basis || {};
  const kandidaten = (stand.ergebnisse || []).map((e, stelle) => `
    <article class="karte kandidat">
      <h3>${e.knopf}${e.nachtrag ? ` — ${t("ui.result.nachtrag")}` : ""}</h3>
      <p class="kombiZEile"><input type="checkbox" class="kombi" data-kombi="${stelle}"
        ${kombiMarke.has(stelle) ? "checked" : ""}>
        <label>${t("ui.result.combinate_with")}</label></p>
      ${e.messung && e.messung.fehler ? `<p class="grund">${t("ui.result.errors", { grund: e.messung.fehler })}</p>` : ""}
      ${stufenTabelle(e.messung || {})}
      ${qualitaetsListe(e.messung)}
      ${urteilsZeile(e)}
      ${speicherZeile(e.speicher || {})}
    </article>`).join("");
  return `${bewertungsBlock(stand)}
    <article class="karte kandidat">
      <h3>${t("ui.result.base")}</h3>
      ${stufenTabelle(basis)}
      ${qualitaetsListe(basis)}
      <p class="urteilzeile">${t("ui.result.compared", { schwelle: text(schwelle_von(stand)), rauschen: text(stand.rauschen_prozent) })}</p>
      ${stand.rauschen_warnt ? `<p class="warnung">${t("ui.sweep.noise_warns", { rauschen: text(stand.rauschen_prozent), schwelle: text(schwelle_von(stand)) })}</p>` : ""}
    </article>
    ${kandidaten || `<p class="leer">${t("ui.result.no_candidate")}</p>`}
    <p class="kombiWerkzeug"><button class="sekundaer" id="kombi-start">${t("ui.result.combinate_start")}</button>
      <span data-kombimeldung class="hinweis"></span></p>
    <div class="ereignisse">${(stand.ereignisse || []).join("\n")}</div>`;
}

function laufZeile(lauf, inhalt) {
  const gewinn = (lauf.gewinn === null || lauf.gewinn === undefined) ? "" : t("ui.result.best_gain", { wert: lauf.gewinn });
  return `<summary class="laufkopf">${text(lauf.zeitpunkt)} · ${text(lauf.name)} · ${statusText(lauf.status)}
      · ${t("ui.result.candidates_number", { anzahl: text(lauf.ergebnisse) })}
      · ${(lauf.gruppe || []).join(", ") || t("ui.result.without_fixed_change")}
      ${lauf.bewertung ? ` · <span class="bewertungskurz">${lauf.bewertung}</span>` : ""}
      <button class="loeschen" data-loeschen="${lauf.lauf_id}"
        title="${t("ui.result.delete_title")}">X</button></summary>
    <div class="laufkorper" data-korper="${lauf.lauf_id}"${inhalt ? ' data-geladen="1"' : ""}>` +
    `${inhalt || t("ui.result.becomes_loaded")}</div>`;
}

function verlaufsListe(laeufe) {
  if (!laeufe.length) return "";
  return `<h2 class="verlauf">${t("ui.result.earlier")}</h2>` +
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
    knoten.innerHTML = (voll && voll.status) ? zeiger(voll) : `<p class="leer">${t("ui.result.no_content")}</p>`;
    korper_inhalt.set(knoten.dataset.korper, knoten.innerHTML);
  } catch (fehler) {
    knoten.textContent = t("ui.result.loads_not", { grund: fehler });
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
    headers: { "content-type": "application/json" },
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
    t("ui.result.elapsed", { zeit: text(stand.laufzeit_s), anzahl: text(stand.kandidaten), modus: modusText(stand.modus) });
  return `
    <p class="hinweis">${t("ui.result.group", { werte: (stand.gruppe || []).join(", ") || t("ui.result.no_fixed_change") })} ·
      ${t("ui.result.varies", { werte: (stand.variiere || []).join(", ") || t("ui.result.no_range") })}</p>`;
}

let letzter_stand = null;   // die Ergebnisseite speichert davon den gerade gezeigten Lauf
let poller = null;
// Was der Nutzer aufgemacht hat, soll das Neuzeichnen nicht zunehmen: die offenen früheren Läufe und
// ihr schon geladener Inhalt werden über ein Neuzeichnen hinweg behalten (Vorgabe: Neuladen alle
// 10 Sekunden, nicht alle 2).
const geoeffnete = new Set();
// Was der Nutzer für die gemeinsame Messung angekreuzt hat, bleibt über ein Neuladen der Seite
// erhalten: die Seite zeichnet sich alle zehn Sekunden neu, sonst fielen die Häkchen dabei weg.
const kombiMarke = new Set();
const korper_inhalt = new Map();
async function neuZeichnen() {
  let stand;
  try {
    stand = await frage("/api/sweep");
  } catch (fehler) {
    document.getElementById("ergebnis-seite").innerHTML =
      `<p class="grund">${t("ui.notice.helper_answer_not", { grund: fehler })}</p>`;
    return;
  }
  if (!stand || !stand.status) {
    document.getElementById("ergebnis-seite").innerHTML = `<p class="leer">${t("ui.sweep.still_no_run")}</p>`;
    document.getElementById("status").textContent = t("ui.result.waits");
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
  if (ereignis.target.closest && ereignis.target.closest("#kombi-start")) {
    const werkzeug = ereignis.target.closest(".kombiWerkzeug");
    kombinationStarten(letzter_stand, werkzeug.querySelector("[data-kombimeldung]"));
  }
});
document.getElementById("ergebnis-seite").addEventListener("change", (ereignis) => {
  const kasten = ereignis.target.closest ? ereignis.target.closest("[data-kombi]") : null;
  if (!kasten) return;
  const stelle = Number(kasten.dataset.kombi);
  if (kasten.checked) kombiMarke.add(stelle);
  else kombiMarke.delete(stelle);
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

wortschatzLaden().then(() => {
  seitenTexteAnpassen();
  frage("/api/anfang").then((anfang) => {
    document.getElementById("fuss-links").textContent = t("ui.footer.helper", { terminal: anfang.terminal || "" });
  }).catch(() => {});
  neuZeichnen();
});
