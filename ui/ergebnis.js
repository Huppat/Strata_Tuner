"use strict";
// Die Ergebnis-Seite für sich: sie fragt denselben Lauf ab wie die Options-Seite (/api/sweep) und
// zeichnet ihn hier breit. Ein Neuladen dieser Seite unterbricht den Messlauf nicht — der läuft im
// Helfer, nicht im Bildschirm.

// Wie oft die Seite sich aktualisiert, während ein Messlauf läuft.
const AKTUAL_INTERVALL_S = 10;

const text = (value) => (value === null || value === undefined || value === "" ? "—" : String(value));
const display = (value) => (value === true ? t("ui.input.on") : value === false ? t("ui.input.off") :
                           value === null || value === undefined ? "—" : String(value));

// Der Stand des Laufes kommt als Datenwert aus dem Helfer („läuft“, „fertig“, …). Verglichen wird
// gegen diesen Datenwert, angezeigt der Text der gewählten Sprache. Zusammengesetzte Stände wie
// „Port belegt: …“ bleiben stehen, wie der Helfer sie gespeichert hat.
const RUN_STATUS = "running";
const STATUS_SHORT = {
  waiting: "ui.result.status.waits",
  running: "ui.result.status.running",
  aborted: "ui.result.status.aborted",
  done: "ui.result.status.done",
};
const MODE_SHORT = {
  apply_changes: "ui.result.mode.apply_changes",
  live_server: "ui.result.mode.live_server",
  recheck: "ui.result.mode.remeasure",
};
const modusText = (value) => {
  const key = MODE_SHORT[String(value)];
  return key ? t(key) : text(value);
};
const statusText = (value) => {
  const key = STATUS_SHORT[String(value)];
  return key ? t(key) : text(value);
};

// --------------------------------------------------------------------------- die Texte

// Die Texte stehen in den Sprachdateien des Helfers; die Seite holt sie sich dort ab.
const LEXICON = { words: {}, missing: [] };

// t("schluessel", {name: wert}) — der Text der Sprache, Platzhalter eingesetzt.
function t(key, values) {
  const template = LEXICON.words[key];
  if (!template) return key;
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g,
    (box, name) => (Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : box));
}

// Setzt alle Beschriftungen der Seite, die einen Schlüssel im Attribut tragen.
function pageTextsAdjust() {
  document.querySelectorAll("[data-key]").forEach((element) => {
    element.textContent = t(element.dataset.key);
  });
  document.querySelectorAll("[data-title-key]").forEach((element) => {
    element.title = t(element.dataset.titleKey);
  });
  document.querySelectorAll("[data-placeholder-key]").forEach((element) => {
    element.placeholder = t(element.dataset.placeholderKey);
  });
  document.documentElement.lang = "en";
}

async function lexiconLoad() {
  try {
    const report = await fetch("/api/lexicon").then((answer) => answer.json());
    LEXICON.words = report.woerter || {};
    LEXICON.missing = report.fehlend || [];
  } catch (errors) {
    LEXICON.words = {};
  }
}

// --------------------------------------------------------------------------- die Anfragen

async function frage(path) {
  const answer = await fetch(path);
  if (!answer.ok) throw new Error(path + ": " + answer.status);
  return answer.json();
}

async function send(path, payload) {
  const answer = await fetch(path, { method: "POST", headers: { "content-type": "application/json" },
                                      body: JSON.stringify(payload) });
  return answer.json();
}

async function frageOptional(path) {
  try {
    const answer = await fetch(path);
    return answer.ok ? answer.json() : [];
  } catch (errors) {
    return [];
  }
}

function stagesTable(mess) {
  const stages = mess.stufen || {};
  // Zwei Zahlen pro Stufe: der Median der Runden und die beste Runde. Die Spanne der Runden wird
  // nur berichtet; gesperrt wird wegen ihr nichts mehr.
  const number = (median, best) => `${text(median)}` +
    (best === null || best === undefined ? "" : ` <span class="best">${t("ui.result.best_round", { wert: best })}</span>`);
  const series = ["short", "mittel", "lang"].filter((name) => stages[name]).map((name) => {
    const s = stages[name];
    return `<tr><td>${s.anzeige || name}</td><td>${text(s.prompt_woerter)}</td><td>${text(s.generiert_woerter)}</td>` +
      `<td>${text(s.antwort_woerter)}</td><td>${text(s.denken_woerter)}</td>` +
      `<td>${number(s.ttft_ms, s.bestwert)}</td>` +
      `<td>${number(s.decode_tok_s, s.hauptfeld === "decode_tok_s" ? s.bestwert : null)}</td>` +
      `<td>${number(s.prompt_tok_s, s.hauptfeld === "prompt_tok_s" ? s.bestwert : null)}</td>` +
      `<td>${text(s.streuung_prozent !== undefined ? s.streuung_prozent + " %" : s.streuung)}</td>` +
      `<td>${s.grund ? `<span class="reason">${s.grund}</span>` : ""}</td></tr>`;
  }).join("");
  // Die eignen Zahlen des Servers: sie gelten seiner letzten Anfrage, nicht dem ganzen Block —
  // deshalb steht dabei, dass es die letzte Anfrage ist.
  const eigen = (mess.server_tok_s === undefined && mess.server_prefill_tok_s === undefined) ? "" :
    `<p class="note">${t("ui.result.engine_own", { antworten: text(mess.server_tok_s),
                                                   lesen: text(mess.server_prefill_tok_s) })}</p>`;
  return `<table class="table"><thead><tr><th>${t("ui.result.head.stage")}</th><th>${t("ui.result.head.prompt_words")}</th><th>${t("ui.result.head.produces")}</th>` +
    `<th>${t("ui.result.head.answer_words")}</th><th>${t("ui.result.head.think_words")}</th><th>${t("ui.result.head.reaction_ms")}</th><th>${t("ui.result.head.answers")}</th>` +
    `<th>${t("ui.result.head.read")}</th><th>${t("ui.result.head.spread")}</th><th>${t("ui.result.head.note")}</th></tr></thead><tbody>${series}</tbody></table>` + eigen;
}

function qualityListing(mess) {
  const tests = (mess && mess.qualitaet) || [];
  if (!tests.length) return `<p class="empty">${t("ui.result.no_test_requests")}</p>`;
  return `<ul class="tests">${tests.map((checkResult) => {
    const kle = checkResult.bestanden === true ? "passed" : checkResult.bestanden === false ? "wrong" : "untested";
    const language = checkResult.bestanden === true ? t("ui.result.passed")
      : checkResult.bestanden === false ? t("ui.result.not_passed")
      : t("ui.result.not_measured");
    return `
    <li class="test ${kle}">
      <b>${checkResult.name}</b> — ${language} ·
      ${t("ui.result.answer_words_number", { wert: text(checkResult.antwort_woerter) })}, ${t("ui.result.think_words_number", { wert: text(checkResult.denken_woerter) })}
      ${checkResult.decode_tok_s ? `, ${t("ui.result.words_at_the_length", { wert: text(checkResult.decode_tok_s) })}` : ""}
      ${checkResult.grund ? ` · <span class="reason">${checkResult.grund}</span>` : ""}
      <pre class="answer-text">${checkResult.antwort || t("ui.result.no_visible_answer")}</pre>
      ${checkResult.antwort ? "" : `<pre class="answer-text thought">${t("ui.result.only_thought", { wert: checkResult.gedacht || t("ui.result.nothing") })}</pre>`}
    </li>`;
  }).join("")}</ul>`;
}

// Die Bewertungsfelder werden nach dem Anzeigenamen gespeichert, und der kommt aus der Sprachdatei.
// Ein Lauf von vor der Sprachumstellung speichert sie noch deutsch, also sucht die Seite nach beiden.
const FIELDS_SEARCH = () => [
  ["ui.result.field.answers", [t("measure.field.answers"), "Antworten"]],
  ["ui.result.field.prompt_read", [t("measure.field.read"), "Prompt lesen"]],
  ["ui.result.field.reaction", [t("measure.field.reaction"), "Reaktion"]],
];

function scoringBlock(snap) {
  const bw = snap.bewertung || {};
  if (!bw.punkte) return "";
  // Die Feldnamen in der Bewertung kommen vom Helfer; die Anzeige stammt aus der Sprachdatei.
  const fields = FIELDS_SEARCH().map(([beschriftung, names]) => {
    const payload = names.find((name) => (bw.felder || {})[name] !== undefined) || names[0];
    const value = (bw.felder || {})[payload];
    const best = (bw.felder || {})[payload + " best"];
    const without = (value === null || value === undefined);
    const display = without ? "—" : (value > 0 ? "+" : "") + value + " %";
    const second = (best === null || best === undefined) ? "" : t("ui.result.best_round_short", { wert: (best > 0 ? "+" : "") + best });
    const kelas = without ? "" : (value > 0 ? "gain" : value < 0 ? "loss" : "");
    return `<div class="number ${kelas}"><b>${display}</b>` +
      `${second ? `<i>${second}</i>` : ""}<span>${t(beschriftung)}</span></div>`;
  }).join("");
  const schnellster = fastestCandidate(snap);
  const knopf = schnellster === null ? "" :
    `<p class="apply-line"><button class="primary" data-save="${schnellster}"
        title="${t("ui.result.save_title", { neustart: needsRestart(snap.ergebnisse[schnellster]) ? t("ui.result.save_restart") : "" })}">
        ${t("ui.result.group_save", { knopf: text((snap.ergebnisse[schnellster] || {}).knopf) })}</button>
       <span class="small" data-message></span></p>`;
  return `<section class="scoring">
    <h2>${t("ui.result.whole_scoring")}${bw.bester ? " — " + t("ui.result.best_candidate", { name: bw.bester }) : ""}</h2>
    <div class="numbers">${fields}</div>
    <details class="scoring-history" data-fold="history"${foldMark.get("history") ? " open" : ""}>
      <summary>${t("ui.result.history.title")}</summary>
      <ul class="point">${bw.punkte.map((s) => "<li>" + s + "</li>").join("")}</ul>
    </details>${knopf}
  </section>`;
}

// Der schnellste Kandidat, der genommen werden will: die Reihenfolge folgt dem Tempo, denn das
// ist der Zweck des Tuners. Ein Kandidat ohne „nehmen"-Urteil kommt nicht in die engste Wahl.
function fastestCandidate(snap) {
  let topIndex = null, bestGain = null;
  (snap.ergebnisse || []).forEach((e, index) => {
    if (!(e.urteil && e.urteil.nimmt)) return;
    if (bestGain === null || (e.urteil.gewinn || 0) > bestGain) {
      bestGain = e.urteil.gewinn || 0;
      topIndex = index;
    }
  });
  return topIndex;
}

function needsRestart(e) {
  return ((e || {}).anderungen || [])
    .some((a) => a.klasse === "engine" || a.klasse === "server");
}

// Die Änderungen eines Kandidaten so, wie der Helfer sie beim Anwenden und Nachmessen liest:
// name/wert/klasse/aktion. Die Beschreibungsliste „aenderungen" ist nur für den Bildschirm.
function candidateChanges(candidate) {
  return ((candidate && candidate.anderungen) || [])
    .map((a) => ({ name: a.name, wert: a.wert, klasse: a.klasse, aktion: a.aktion || "" }));
}

// Die angekreuzten Kandidaten zu einer Liste zusammenfassen: alle Änderungen hintereinander.
// (Früher lief hier eine Variable über demselben Namen mit: die Liste blieb leer und der
// Anhängeschritt wiederholte sich selbst ins Unendliche.)
function combinedChanges(snap, indices) {
  const changes = [];
  for (const index of indices) {
    changes.push(...candidateChanges((snap.ergebnisse || [])[index]));
  }
  return changes;
}

async function groupSave(index, message) {
  const candidate = (last_state.ergebnisse || [])[index];
  if (!candidate || !last_state.pfad) { message.textContent = t("ui.result.no_run"); return; }
  const changes = candidateChanges(candidate);
  if (!changes.length) { message.textContent = t("ui.result.candidate_changes_nothing"); return; }
  message.textContent = t("ui.result.becomes_written");
  try {
    const answer = await fetch("/api/apply", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ pfad: last_state.pfad, aenderungen: changes,
                             neu_starten: needsRestart(candidate) }),
    });
    const result = await answer.json();
    if (result.fehler) { message.textContent = t("ui.result.works_not", { grund: result.fehler }); return; }
    const protokoll = (result.protokoll || []).map((p) => `${p.name}: ${p.erg}`).join(", ");
    message.textContent = t("ui.result.written", { pfad: hausKurz(result.pfad), protokoll }) +
      (result.neustart ? (result.neustart.ok ? t("ui.result.new_started") : t("ui.result.restart_works_not")) : "");
  } catch (errors) {
    message.textContent = t("ui.result.works_not", { grund: errors });
  }
}

// Die frei gewählte Kombination: die angekreuzten Kandidaten werden zu EINEM Lauf zusammengefasst.
// Der Automatiklauf misst die Zusammenmessung der Kandidaten mit Gewinn von selbst; hier entscheidet
// der Nutzer (Lauf vom 22.12.2026, 01:57 Uhr: bei 38,5 % Rauschen galt kein Kandidat als gewonnen,
// die gemeinsame Messung zweier Optionen fand dadurch gar nicht statt).
async function combinationStart(snap, message) {
  if (!snap || !snap.pfad) { message.textContent = t("ui.result.no_run"); return; }
  const indices = [...document.querySelectorAll("[data-combo]")]
    .filter((box) => box.checked)
    .map((box) => Number(box.dataset.combo));
  if (indices.length < 2) { message.textContent = t("ui.result.combinate_two"); return; }
  const changes = combinedChanges(snap, indices);
  if (!changes.length) { message.textContent = t("ui.result.candidate_changes_nothing"); return; }
  message.textContent = t("ui.result.combinate_running");
  try {
    const answer = await send("/api/recheck", { id: snap.lauf_id, aenderungen: changes });
    if (answer.fehler) { message.textContent = t("ui.result.works_not", { grund: answer.fehler }); return; }
    message.textContent = t("ui.result.started", { gruppe: (answer.gruppe || []).join(", ") });
    await redraw();
  } catch (errors) {
    message.textContent = t("ui.result.works_not", { grund: errors });
  }
}

// Die Speicherzeile eines Kandidaten: die Engine nennt ihre Experten- und Expertenzahlen selbst,
// der Rest ist der Stand des Rechners am Ende der Messung.
function memoryLine(memory) {
  if (!memory || !Object.keys(memory).length) return "";
  const whole = (value) => (value === undefined || value === null || !value) ? "" : (value / 1024).toFixed(1);
  const stuecke = [];
  if (memory.experten_im_cache !== undefined) {
    stuecke.push(t("ui.result.memory.experts", { anzahl: memory.experten_im_cache,
                                                    fehlt: memory.experten_verworfen }));
  }
  if (memory.engine_belegt_ganz !== undefined) {
    stuecke.push(t("ui.result.memory.engine", { belegt: memory.engine_belegt_ganz,
                                                  ganz: memory.engine_ganz_gesamt,
                                                  grafik: memory.grafik_belegt_ganz }));
  }
  if (memory.ram_leer) stuecke.push(t("ui.result.memory.ram", { leer: whole(memory.ram_leer) }));
  if (memory.vram_leer) stuecke.push(t("ui.result.memory.vram", { leer: whole(memory.vram_leer) }));
  if (!stuecke.length) return "";
  return `<p class="note">${stuecke.join(" · ")}</p>`;
}

function verdictLine(e) {
  const verdict = e.urteil || {};
  const fields = Object.entries(verdict.felder || {}).map(([name, w]) => {
    if (w.gewinn_prozent === null || w.gewinn_prozent === undefined) {
      return t("ui.result.field_no_value", { name }) + (w.grund ? ` (${w.grund})` : "");
    }
    const second = (w.gewinn_best === null || w.gewinn_best === undefined) ? "" : t("ui.result.best_round_percent", { wert: w.gewinn_best });
    return t("ui.result.field_median", { name, wert: w.gewinn_prozent }) + second;
  }).join(" · ");
  return `<p class="verdict-line">${t("ui.result.gain", { wert: text(verdict.gewinn) })}` +
    `${verdict.gewinn_best === null || verdict.gewinn_best === undefined ? "" : " (" + t("ui.result.best_round_short", { wert: verdict.gewinn_best }) + ")"}${fields ? " — " + fields : ""}` +
    `${(verdict.gruende || []).length ? " — " + verdict.gruende.join("; ") : ""}</p>`;
}

function zeiger(snap) {
  const base = snap.basis || {};
  const candidates = (snap.ergebnisse || []).map((e, index) => {
    const verdict = e.urteil || {};
    const gainText = text(verdict.gewinn);
    const fault = e.messung && e.messung.fehler
      ? `<p class="reason">${t("ui.result.errors", { grund: e.messung.fehler })}</p>` : "";
    return `
    <details class="card candidate" data-fold="c-${index}"${foldMark.get(`c-${index}`) ? " open" : ""}>
      <summary class="candidate-head">
        <span class="candidate-name">${e.knopf}${e.nachtrag ? ` — ${t("ui.result.nachtrag")}` : ""}</span>
        <span class="candidate-gain${String(gainText).startsWith("-") ? " loss" : ""}">
          ${t("ui.result.gain", { wert: gainText })}${verdict.nimmt ? " ✓" : ""}</span>
      </summary>
      <p class="combo-line"><input type="checkbox" class="combo" data-combo="${index}"
        ${comboMark.has(index) ? "checked" : ""}>
        <label>${t("ui.result.combinate_with")}</label></p>
      ${fault}
      ${stagesTable(e.messung || {})}
      ${qualityListing(e.messung)}
      ${verdictLine(e)}
      ${memoryLine(e.speicher || {})}
    </details>`;
  }).join("");
  return `${scoringBlock(snap)}
    <details class="card candidate base" data-fold="base"${foldMark.get("base") ? " open" : ""}>
      <summary class="candidate-head"><span class="candidate-name">${t("ui.result.base")}</span></summary>
      ${stagesTable(base)}
      ${qualityListing(base)}
      <p class="verdict-line">${t("ui.result.compared", { rauschen: text(snap.rauschen_prozent) })}</p>
      ${snap.rauschen_warnt ? `<p class="warning">${t("ui.sweep.noise_warns", { rauschen: text(snap.rauschen_prozent) })}</p>` : ""}
    </details>
    ${candidates || `<p class="empty">${t("ui.result.no_candidate")}</p>`}
    <p class="combo-tool"><button class="secondary" id="combo-start">${t("ui.result.combinate_start")}</button>
      <span data-combo-message class="note"></span></p>
    <details class="events-block" data-fold="events"${foldMark.get("events") ? " open" : ""}>
      <summary>${t("ui.result.events.title")}</summary>
      <div class="events">${(snap.ereignisse || []).join("\n")}</div>
    </details>`;
}

function runLine(run, bodyText) {
  const gain = (run.gewinn === null || run.gewinn === undefined) ? "" : t("ui.result.best_gain", { wert: run.gewinn });
  return `<summary class="run-head">${text(run.zeitpunkt)} · ${text(run.name)} · ${statusText(run.status)}
      · ${t("ui.result.candidates_number", { anzahl: text(run.ergebnisse) })}
      · ${(run.gruppe || []).join(", ") || t("ui.result.without_fixed_change")}
      ${run.bewertung ? ` · <span class="scoring-short">${run.bewertung}</span>` : ""}
      <button class="remove" data-remove="${run.lauf_id}"
        title="${t("ui.result.delete_title")}">X</button></summary>
    <div class="run-body" data-body="${run.lauf_id}"${bodyText ? ' data-loaded="1"' : ""}>` +
    `${bodyText || t("ui.result.becomes_loaded")}</div>`;
}

function historyListing(runs) {
  if (!runs.length) return "";
  return `<h2 class="history">${t("ui.result.earlier")}</h2>` +
    runs.map((run) => {
      // Einmal geöffnete Läufe bleiben offen und behalten ihren Inhalt: die Seite zeichnet sich beim
      // Mitlaufen alle 10 Sekunden neu, und ohne dieses Merken fielen sie dabei wieder zu.
      const enabled = opened.has(run.lauf_id) ? " open" : "";
      const loaded = body_content.get(run.lauf_id);
      return `<details class="run" data-run="${run.lauf_id}"${enabled}>${runLine(run, loaded)}</details>`;
    }).join("");
}

async function bodyRecheck(nodes) {
  try {
    const full = await frage("/api/run/" + nodes.dataset.body);
    nodes.innerHTML = (full && full.status) ? zeiger(full) : `<p class="empty">${t("ui.result.no_content")}</p>`;
    body_content.set(nodes.dataset.body, nodes.innerHTML);
  } catch (errors) {
    nodes.textContent = t("ui.result.loads_not", { grund: errors });
  }
}

async function remove(identifier, knopf) {
  if (knopf.dataset.safe !== "1") {              // ein X fragt nach, das zweite löscht
    knopf.dataset.safe = "1";
    knopf.textContent = "?";
    setTimeout(() => {
      if (knopf.isConnected) { knopf.dataset.safe = ""; knopf.textContent = "X"; }
    }, 4000);
    return;
  }
  const answer = await fetch("/api/run/delete", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ id: identifier })
  });
  if (!answer.ok) return;
  opened.delete(identifier);
  body_content.delete(identifier);
  await redraw();
}

function head(snap) {
  const status = statusText(snap.status);
  const field = document.getElementById("status");
  field.textContent = snap.schritt ? `${status} · ${snap.schritt}` : status;
  field.classList.toggle("running-line", String(snap.status).includes(RUN_STATUS));
  document.getElementById("elapsed").textContent =
    t("ui.result.elapsed", { zeit: text(snap.laufzeit_s), anzahl: text(snap.kandidaten), modus: modusText(snap.modus) });
  const laeuft = String(snap.status).includes(RUN_STATUS);
  return `
    <p class="note">${t("ui.result.group", { werte: (snap.gruppe || []).join(", ") || t("ui.result.no_fixed_change") })} ·
      ${t("ui.result.varies", { werte: (snap.variiere || []).join(", ") || t("ui.result.no_range") })}
      ${laeuft ? "" : `<button class="remove" data-remove="${text(snap.lauf_id)}"
        title="${t("ui.result.delete_title")}">X</button>`}</p>`;
}

let last_state = null;   // die Ergebnisseite speichert davon den gerade gezeigten Lauf
let poller = null;
// Was der Nutzer aufgemacht hat, soll das Neuzeichnen nicht zunehmen: die offenen früheren Läufe und
// ihr schon geladener Inhalt werden über ein Neuzeichnen hinweg behalten (Vorgabe: Neuladen alle
// 10 Sekunden, nicht alle 2).
const opened = new Set();
// Was der Nutzer für die gemeinsame Messung angekreuzt hat, bleibt über ein Neuladen der Seite
// erhalten: die Seite zeichnet sich alle zehn Sekunden neu, sonst fielen die Häkchen dabei weg.
const comboMark = new Set();
// Was der Nutzer aufgeklappt hat, bleibt über ein Neuladen erhalten: Kandidaten, Basis,
// Bewertungs-Geschichte und Ereignisse sind zuerst zu; er klappt auf, was er vergleichen will.
const foldMark = new Map();
const body_content = new Map();
// Die Läufe, die gerade auf der Seite stehen: der obere Lauf und die früheren Läufe dahinter.
// Der Knopf „delete visible runs“ löscht genau diese Liste, nicht alles, was der Helfer kennt.
let visible_runs = [];
async function redraw() {
  let snap;
  try {
    snap = await frage("/api/sweep");
  } catch (errors) {
    document.getElementById("result-page").innerHTML =
      `<p class="reason">${t("ui.notice.helper_answer_not", { grund: errors })}</p>`;
    return;
  }
  if (!snap || !snap.status) {
    document.getElementById("result-page").innerHTML = `<p class="empty">${t("ui.sweep.still_no_run")}</p>`;
    document.getElementById("status").textContent = t("ui.result.waits");
    visible_runs = [];
    return;
  }
  const runs = await frageOptional("/api/runs");
  const earlier = (runs || []).filter((run) => run.lauf_id !== snap.lauf_id);
  last_state = snap;
  visible_runs = [snap.lauf_id, ...earlier.map((run) => run.lauf_id)].filter(Boolean);
  document.getElementById("result-page").innerHTML =
    head(snap) + zeiger(snap) + historyListing(earlier);
  pollingAdjust(snap);
}

// Alle Läufe löschen, die gerade zu sehen sind. Wie beim einzelnen X fragt der erste Klick,
// der zweite löscht; nach sechs Sekunden gibt sich der Knopf zurück.
async function visibleDelete(knopf) {
  const note = document.getElementById("delete-note");
  if (knopf.dataset.safe !== "1") {
    knopf.dataset.safe = "1";
    knopf.textContent = t("ui.result.delete_visible_again", { anzahl: visible_runs.length });
    setTimeout(() => {
      if (knopf.isConnected && knopf.dataset.safe === "1") {
        knopf.dataset.safe = "";
        knopf.textContent = t("ui.result.delete_visible");
      }
    }, 6000);
    return;
  }
  knopf.dataset.safe = "";
  knopf.textContent = t("ui.result.delete_visible");
  if (!visible_runs.length) {
    note.textContent = t("ui.result.delete_visible_none");
    return;
  }
  let report;
  try {
    report = await send("/api/runs/delete", { ids: visible_runs });
  } catch (errors) {
    note.textContent = t("ui.result.delete_visible_failed", { grund: String(errors) });
    return;
  }
  if (report && report.fehler) {
    note.textContent = report.fehler;
  } else {
    const geloescht = (report && report.geloescht) || 0;
    note.textContent = t("ui.result.delete_visible_done", { anzahl: geloescht });
    if (report && report.laufend_uebersprungen)
      note.textContent += " " + t("ui.result.delete_visible_running",
                                  { anzahl: report.laufend_uebersprungen });
  }
  opened.clear();
  body_content.clear();
  foldMark.clear();
  comboMark.clear();
  await redraw();
}

// --------------------------------------------------------------------------- die Beobachtung

// Der Beobachter misst das Modell, das gerade dient: die Seite schickt den Zeitraum, der Helfer
// schaut über diesen Zeitraum /status. Eine eigne Anfrage geht nicht raus, ein Modell wird nicht
// neu gestartet — der laufende Betrieb bleibt, wie er ist (Nutzer am 30.12.2026: „ich kann auch
// extern laufende Aufgaben damit messen"). Die Zahlen stammen vom Server selbst: `last_timings`
// nennt die Zahlen seiner letzten Anfrage, `activity.requests` seinen Anfrage-Zähler.
let beobachter_laeuft = false;

async function watchRun() {
  const knopf = document.getElementById("watch-start");
  const hinweis = document.getElementById("watch-note");
  const fenster = document.getElementById("watch-dauer");
  if (beobachter_laeuft) return;
  const dauer = Number(fenster.value || 60);
  beobachter_laeuft = true;
  knopf.disabled = true;
  hinweis.textContent = t("ui.watch.running", { sekunden: dauer, port: "…" });
  const anfang = new Date();
  try {
    const bericht = await send("/api/measure", { zeit: dauer });
    watchShow(bericht, anfang);
    hinweis.textContent = "";
  } catch (fehler) {
    hinweis.textContent = String(fehler && fehler.message ? fehler.message : fehler);
  } finally {
    beobachter_laeuft = false;
    knopf.disabled = false;
  }
}

function watchShow(bericht, anfang) {
  const feld = document.getElementById("watch-karten");
  if (!bericht) return;
  if (bericht.fehler) {
    feld.innerHTML = `<p class="empty">${bericht.fehler}</p>`;
    return;
  }
  const antworten = bericht.antworten || {}, lesen = bericht.lesen || {};
  if (antworten.jetzt === null && lesen.jetzt === null) {
    feld.innerHTML = `<p class="empty">${t("ui.watch.no_serving")}</p>`;
    return;
  }
  const zeit = (anfang || new Date()).toTimeString().slice(0, 5);
  feld.innerHTML = `
    <div class="watch-card">
      <h3>${t("ui.watch.speed")}</h3>
      <div class="watch-zeilen">
        <div>
          <p class="watch-ueberschrift">${t("ui.watch.decode_now")}</p>
          <p class="watch-zahl">${zahl(antworten.jetzt)} <span class="watch-einheit">t/s</span></p>
          <p class="watch-klein">${t("ui.watch.min_max", { kleinste: zahl(antworten.kleinste),
                                                           groesste: zahl(antworten.groesste) })}</p>
          ${spinnlinien(antworten.folgen)}
        </div>
        <div>
          <p class="watch-ueberschrift">${t("ui.watch.prefill_now")}</p>
          <p class="watch-zahl">${zahl(lesen.jetzt)} <span class="watch-einheit">t/s</span></p>
          <p class="watch-klein">${t("ui.watch.min_max", { kleinste: zahl(lesen.kleinste),
                                                           groesste: zahl(lesen.groesste) })}</p>
          ${spinnlinien(lesen.folgen)}
        </div>
      </div>
    </div>
    <div class="watch-card">
      <h3>${t("ui.watch.model")}</h3>
      <p class="watch-name">${bericht.modell || ""}</p>
      <p class="watch-klein">${t("ui.watch.sub", { kontext: Math.round((bericht.kontext || 0) / 1024),
                                                  fassung: bericht.engine || "?" })}</p>
      ${watchZeile(t("ui.watch.decode_avg"), t("ui.watch.words_s", { wert: zahl(antworten.mittel) }))}
      ${watchZeile(t("ui.watch.prefill_avg"), t("ui.watch.words_s", { wert: zahl(lesen.mittel) }))}
      ${watchZeile(t("ui.watch.per_request"), t("ui.watch.in_out", {
          eingang: zahl(bericht.worte_gefragt), ausgang: zahl(bericht.worte_geantwortet) }))}
      ${watchZeile(t("ui.watch.prompt_reused"),
                   bericht.prompt_wiederverwendet === null ? "—"
                     : Math.round(bericht.prompt_wiederverwendet * 100) + "%")}
      ${watchZeile(t("ui.watch.since"), t("ui.watch.requests", { anzahl: zahl(bericht.anfragen) })
                                                  + " · " + zeit)}
    </div>`;
}

function watchZeile(ueberschrift, inhalt) {
  return `<div class="watch-zeile"><span>${ueberschrift}</span><b>${inhalt}</b></div>`;
}

// Eine Zahlenreihe als kleine Spinnlinie: dieselbe Höhe wie in der Skizze, ohne Achsen. Der Helfer
// schickt die Reihe als Proben; zwei Punkte sind nötig, sonst bleibt die Zeile leer.
function spinnlinien(folgen, breite = 150, hoehe = 34) {
  const werte = (folgen || []).filter((wert) => Number.isFinite(Number(wert)));
  if (werte.length < 2) return "";
  const tiefste = Math.min(...werte), hoechste = Math.max(...werte);
  const span = hoechste - tiefste || 1;
  const schritt = breite / (werte.length - 1);
  const punkte = werte.map((wert, folge) =>
    `${(folge * schritt).toFixed(1)},${(hoehe - 3 - ((wert - tiefste) / span) * (hoehe - 6)).toFixed(1)}`
  ).join(" ");
  return `<svg class="watch-spinn" viewBox="0 0 ${breite} ${hoehe}" preserveAspectRatio="none"` +
         ` aria-hidden="true"><polyline points="${punkte}"/></svg>`;
}

function zahl(wert) {
  if (wert === null || wert === undefined || wert === "" || !Number.isFinite(Number(wert))) return "—";
  return Number(wert).toLocaleString("en-US", { maximumFractionDigits: 1 });
}

function pollingAdjust(snap) {
  const running = String(snap.status).includes(RUN_STATUS);
  const wuenscht = document.getElementById("auto").checked;
  if (running && wuenscht && !poller) {
    poller = setInterval(redraw, AKTUAL_INTERVALL_S * 1000);
  } else if ((!running || !wuenscht) && poller) {
    clearInterval(poller);
    poller = null;
  }
}

document.getElementById("result-page").addEventListener("click", (event) => {
  const memory = event.target.closest ? event.target.closest("[data-save]") : null;
  if (memory) {
    groupSave(Number(memory.dataset.save),
                    document.querySelector("[data-message]") || memory);
    return;
  }
  const knopf = event.target.closest("button[data-remove]");
  if (knopf) {
    event.preventDefault();          // das X darf den Lauf dahinter nicht auf- oder zuklappen
    remove(knopf.dataset.remove, knopf);
  }
  if (event.target.closest && event.target.closest("#combo-start")) {
    const tool = event.target.closest(".combo-tool");
    combinationStart(last_state,
      (tool ? tool.querySelector("[data-combo-message]") : document.querySelector("[data-combo-message]")));
  }
});
document.getElementById("result-page").addEventListener("change", (event) => {
  const box = event.target.closest ? event.target.closest("[data-combo]") : null;
  if (!box) return;
  const index = Number(box.dataset.combo);
  if (box.checked) comboMark.add(index);
  else comboMark.delete(index);
});
document.getElementById("result-page").addEventListener("toggle", (event) => {
  const nodes = event.target;
  if (nodes.dataset && nodes.dataset.fold) {          // Kandidaten und Blöche merken ihr Aufgeklapptsein
    foldMark.set(nodes.dataset.fold, nodes.open);
    return;
  }
  if (nodes.dataset && nodes.dataset.run) {           // geöffnet bleibt, bis der Nutzer zumacht
    if (nodes.open) opened.add(nodes.dataset.run);
    else opened.delete(nodes.dataset.run);
  }
  const body = nodes.querySelector ? nodes.querySelector("[data-body]") : null;
  if (body && nodes.open && !body.dataset.loaded) {
    body.dataset.loaded = "1";
    bodyRecheck(body);
  }
}, true);
document.getElementById("load-now").addEventListener("click", redraw);
document.getElementById("watch-start").addEventListener("click", watchRun);
document.getElementById("delete-visible").addEventListener("click", (event) => {
  visibleDelete(event.currentTarget);
});
document.getElementById("auto").addEventListener("change", () => {
  if (poller) { clearInterval(poller); poller = null; }
  redraw();
});
window.addEventListener("pageshow", redraw);

// Ein Pfad im Haus dieses Rechners wird als `~/.…` gezeigt (derselbe Grund wie in app.js und
// models.js: in den Dateien steht der ganze Pfad, weil Strata und die Engine ihn wortwörtlich
// lesen). Der Helfer sagt das Haus in `heim`.
let HEIM = "";

function hausKurz(wert) {
  if (wert === null || wert === undefined) return "";
  const zeichen = String(wert);
  return HEIM && zeichen.startsWith(HEIM + "/") ? "~" + zeichen.slice(HEIM.length) : zeichen;
}

lexiconLoad().then(() => {
  pageTextsAdjust();
  frage("/api/beginning").then((beginning) => {
    HEIM = String(beginning.heim || HEIM);
    document.getElementById("footer-links").textContent = t("ui.footer.helper",
                                                            { terminal: hausKurz(beginning.terminal),
                                                              fassung: beginning.fassung || "" });
  }).catch(() => {});
  redraw();
});
