"use strict";
// The models page: every family Strata's installed Control offers, marked with what is installed
// (and — through `strata models inspect` — what is broken), plus the install run and repairs.
// The header of the options page shows the same job, so the overview is never lost.

const $ = (id) => document.getElementById(id);
const text = (value) => (value === null || value === undefined || value === "" ? "—" : String(value));

// Das Haus dieses Rechners, damit ein Hauspfad als `~/.…` statt mit dem ganzen Pfad davor zeigt.
// Der Helfer sagt es in `heim`; in den Dateien bleibt der ganze Pfad stehen, weil Strata und die
// Engine `args`, `cwd` und `vision.exe` wortwörtlich lesen (strata_control: serve/server.py
// `args = list(cfg["args"])`, drafting.py `Path(cfg.get("cwd") or ".")`, kein expanduser).
let HEIM = "";

function hausKurz(wert) {
  if (wert === null || wert === undefined) return "";
  const zeichen = String(wert);
  return HEIM && zeichen.startsWith(HEIM + "/") ? "~" + zeichen.slice(HEIM.length) : zeichen;
}

// --------------------------------------------------------------------------- the texts

const LEXICON = { words: {}, missing: [] };

function t(key, values) {
  const template = LEXICON.words[key];
  if (!template) return key;
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g,
    (box, name) => (Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : box));
}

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

async function frage(path, option = {}) {
  const answer = await fetch(path, option);
  const payload = await answer.json().catch(() => ({ fehler: "keine Antwort" }));
  if (!answer.ok || payload.fehler) throw new Error(payload.fehler || ("HTTP " + answer.status));
  return payload;
}

function notice(message) {
  $("models-note").textContent = message || "";
}

// --------------------------------------------------------------------------- numbers

function gb(bytes) {
  if (bytes === null || bytes === undefined) return "—";
  return (bytes / 1e9).toLocaleString("en-US", { maximumFractionDigits: 1 }) + " GB";
}

function number(value) {
  if (value === null || value === undefined) return null;
  return Number(value).toLocaleString("en-US", { maximumFractionDigits: 1 });
}

// --------------------------------------------------------------------------- the page

let poller = null;
let lastReport = null;

function downloadChipRender(report) {
  const chip = $("dl-chip");
  if (!chip) return;
  const job = report.install || {};
  chip.classList.remove("laeuft", "fertig", "fehlgeschlagen", "hidden");
  if (job.laufend) {
    chip.classList.add("laeuft");
    const prozent = job.fortschritt && job.fortschritt.prozent;
    chip.textContent = t("ui.dl.running", { titel: job.titel,
                       prozent: prozent === 0 || prozent ? " " + prozent + "%" : "" });
    chip.title = (job.fortschritt && job.fortschritt.zeile) || "";
  } else if (job.status === 0 && job.fertig_am) {
    chip.classList.add("fertig");
    chip.textContent = t("ui.dl.done", { titel: job.titel });
    chip.title = "";
  } else if (job.status !== null && job.status !== undefined && job.status !== 0) {
    chip.classList.add("fehlgeschlagen");
    chip.textContent = t("ui.dl.failed");
    chip.title = job.meldung || "";
  } else {
    chip.classList.add("hidden");
  }
  chip.onclick = null;
}

function installCardRender(report) {
  const job = report.install || {};
  const card = $("install-card");
  const mitteilung = $("install-meldung");
  const log = $("install-log");
  const running = Boolean(job.laufend);
  const seen = running || job.fertig_am || job.status;
  card.classList.toggle("hidden", !seen);
  if (!seen) return;
  const fortschritt = job.fortschritt && job.fortschritt.prozent;
  let zeile = "";
  if (running) {
    // the download figure stays on screen: what we have, what it takes, and the time left —
    // the seconds base is the run's own start time, so the line survives page redraws.
    let zusatz = fortschritt === 0 || fortschritt ? " · " + fortschritt + "%" : "";
    const st = job.fortschritt || {};
    if (st.haben && st.ganz) zusatz += " · " + gb(st.haben * 1e9) + " / " + gb(st.ganz * 1e9);
    if (fortschritt > 0 && job.beginn_am) {
      const seit = (Date.now() / 1000) - job.beginn_am;
      if (seit > 5) {
        const minuten = Math.max(1, Math.round(seit * (100 - fortschritt) / fortschritt / 60));
        zusatz += " · " + t("ui.install.left", { zeit: minuten });
      }
    }
    zeile = t("ui.install.running", { titel: job.titel }) + zusatz;
  } else if (job.meldung) {
    zeile = job.meldung;
  }
  mitteilung.textContent = zeile;
  mitteilung.classList.toggle("warning", Boolean(!running && job.status));
  const bar = $("install-bar");
  if (bar) {
    bar.style.width = running && (fortschritt || 0) >= 0 ? (fortschritt || 0) + "%" : "0%";
  }
  log.textContent = report.protokoll || "";
  $("install-abort").classList.toggle("hidden", !report.protokoll);
}

async function modelStart(familie, modell, titel) {
  const bestaetigung = window.confirm(t("ui.install.ask_no_size", { titel: titel }));
  if (!bestaetigung) return;
  try {
    await frage("/api/models/install", { method: "POST",
      body: JSON.stringify({ familie: familie, modell: modell }) });
    notice("");
    await zeichne();
    pollSet();
  } catch (errors) { notice(errors.message); }
}

async function modelSetup(ordner, familie, modell, titel) {
  // the files already stand there — Strata checks them and writes the run settings
  if (!window.confirm(t("ui.model.setup.ask", { titel: titel, ordner: ordner }))) return;
  try {
    await frage("/api/models/setup", { method: "POST",
      body: JSON.stringify({ familie: familie, modell: modell, ordner: ordner }) });
    notice("");
    await zeichne();
    pollSet();
  } catch (errors) { notice(errors.message); }
}

async function modelDelete(name) {
  let plan;
  try {
    plan = await frage("/api/models/delete", { method: "POST",
      body: JSON.stringify({ modellname: name, bestaetigt: false }) });
  } catch (errors) { notice(errors.message); return; }
  const bericht = plan.bestaetigung || {};
  const frageText = t("ui.delete.ask", { name: name,
    groesse: gb(bericht.gesamt_bytes || 0),
    dateien: String((bericht.pfade || []).filter((e) => !e.bleibt).length),
    configs: String((bericht.configs || []).length) });
  if (!window.confirm(frageText)) return;
  try {
    await frage("/api/models/delete", { method: "POST",
      body: JSON.stringify({ modellname: name, bestaetigt: true }) });
    notice(t("ui.delete.done", { name: name }));
    STARTDATEIEN = null;
    await zeichne();
  } catch (errors) { notice(errors.message); }
}

// ---------------------------------------------------------------- check the installed model

// One button per installed model: the helper checks every start file that starts this model and
// says what would stop a start. The page shows what the helper found; it checks nothing itself.
function checkButton(name) {
  const knopf = document.createElement("button");
  knopf.className = "secondary";
  knopf.textContent = t("helper.check.running_short");
  knopf.title = t("helper.check.running_title_model");
  knopf.addEventListener("click", async () => {
    knopf.disabled = true;
    lastCheck = name;
    const field = document.getElementById("modell-check");
    if (field) {
      field.hidden = false;
      field.innerHTML = `<div class="cards-head"><h2>${text(name)}</h2></div>`;
      field.scrollIntoView({ block: "nearest" });
    }
    try {
      modellCheckShow(await frage("/api/models/check", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ modellname: name }) }));
    } catch (errors) {
      if (field) field.innerHTML = `<div class="cards-head"><h2>${text(name)}</h2>` +
        `<span class="chip warn">${text(errors.message)}</span></div>`;
    } finally {
      knopf.disabled = false;
    }
  });
  return knopf;
}

function modellCheckShow(bericht) {
  const field = document.getElementById("modell-check");
  if (!field) return;
  field.hidden = false;
  field.innerHTML = "";

  const head = document.createElement("div");
  head.className = "cards-head";
  const title = document.createElement("h2");
  title.textContent = t("helper.check.model_title", { modell: bericht.modell });
  head.append(title);
  const badge = document.createElement("span");
  badge.className = "chip" + (bericht.befund === "startbar" ? "" : " warn");
  badge.textContent = t("helper.check.model_befund." + bericht.befund);
  head.append(badge);
  field.append(head);
  lastBefund[bericht.modell] = bericht.befund;

  for (const missing of bericht.fehlende_dateien || []) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-fehler";
    item.textContent = t("helper.check.model_file_gone");
    const value = document.createElement("code");
    value.textContent = missing;
    item.append(value);
    line.append(item);
    field.append(line);
  }

  if (!(bericht.prüfungen || []).length) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = t("helper.check.model_no_file");
    field.append(note);
    const aktionen = checkAktionen(bericht);
    if (aktionen) field.append(aktionen);
    return;
  }
  for (const einzel of bericht.prüfungen) {
    const card = document.createElement("div");
    card.className = "check-one";
    const start = document.createElement("div");
    start.className = "cards-head";
    const name = document.createElement("h3");
    name.textContent = String(einzel.pfad).split("/").pop();
    name.title = hausKurz(einzel.pfad);
    start.append(name);
    const stand = document.createElement("span");
    stand.className = "chip" + (einzel.ok ? "" : " warn");
    stand.textContent = t("ui.check.befund." + einzel.befund);
    start.append(stand);
    card.append(start);

    const wichtig = (einzel.prüfung || []).filter((f) => f.befund === "fehler"
      || f.befund === "warnung");
    const weiche = (einzel.prüfung || []).filter((f) => f.befund === "hinweis");
    if (wichtig.length) {
      const lines = document.createElement("ul");
      lines.className = "check-lines";
      for (const fund of wichtig) lines.append(checkZeile(fund));
      card.append(lines);
    } else if (!weiche.length) {
      const ok = document.createElement("p");
      ok.className = "note";
      ok.textContent = t("ui.check.befund.startbar");
      card.append(ok);
    }
    if (weiche.length) card.append(...checkRest(weiche, []));
    field.append(card);
    engineBlock(card, einzel);
  }
  const aktionen = checkAktionen(bericht);
  if (aktionen) field.append(aktionen);
}

// ---------------------------------------------------------------- was der Check jetzt tun kann

// The check names what is gone; these buttons are the way out. Path rewrite comes first: the
// helper found the same file in Strata's own folder or the chosen model folders, so nothing has
// to be downloaded. A download only offers itself when files are truly missing and the family
// build is downloadable (`reparat`); it runs the same install the broken card runs.
function checkAktionen(bericht) {
  const plan = bericht.pfad_plan || [];
  const fehlende = (bericht.fehlende_dateien || []).length;
  const grund = fehlende || bericht.befund === "keine_startdatei";
  if (!plan.length && !(grund && bericht.reparat)) return null;
  const wrap = document.createElement("div");
  wrap.className = "check-aktionen";
  if (plan.length) {
    const zeilen = document.createElement("ul");
    zeilen.className = "check-lines";
    for (const einzel of plan) {
      const item = document.createElement("li");
      item.className = "check-ok";
      const label = document.createElement("b");
      const art = t(einzel.art === "ordner" ? "helper.check.pfad_folder"
                                            : "helper.check.pfad_file");
      label.textContent = String(einzel.datei).split(/[\\/]/).pop() + " (" + art + ")";
      item.append(label);
      item.append(document.createTextNode(" " + t("helper.check.pfad_row") + " "));
      const altCode = document.createElement("code");
      altCode.textContent = String(einzel.alt);
      const neuCode = document.createElement("code");
      neuCode.textContent = String(einzel.neu);
      item.append(altCode);
      item.append(document.createTextNode(" → "));
      item.append(neuCode);
      item.title = String(einzel.alt) + " → " + String(einzel.neu);
      zeilen.append(item);
    }
    wrap.append(zeilen);
    const knopf = document.createElement("button");
    knopf.className = "primary gruen";
    knopf.textContent = t("helper.check.pfad_fix", { zahl: String(plan.length) });
    knopf.addEventListener("click", async () => {
      if (!window.confirm(t("helper.check.pfad_fix_ask", { zahl: String(plan.length) }))) return;
      knopf.disabled = true;
      try {
        await frage("/api/models/paths", { method: "POST",
          body: JSON.stringify({ modellname: bericht.modell, bestaetigt: true }) });
        notice(t("helper.check.pfad_fixed", { zahl: String(plan.length) }));
        await zeichne();
        lastCheck = bericht.modell;
        modellCheckShow(await frage("/api/models/check", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ modellname: bericht.modell }) }));
      } catch (errors) {
        notice(errors.message);
        knopf.disabled = false;
      }
    });
    wrap.append(knopf);
  }
  if ((fehlende || bericht.befund === "keine_startdatei") && bericht.reparat) {
    const knopf = document.createElement("button");
    knopf.className = "primary";
    knopf.textContent = t(fehlende ? "ui.defekt.repair" : "ui.model.setup");
    knopf.addEventListener("click", async () => {
      if (!window.confirm(t("ui.defekt.ask", { name: bericht.modell }))) return;
      await modelStart(bericht.reparat.familie, bericht.reparat.modell, bericht.modell);
    });
    wrap.append(knopf);
  }
  return wrap;
}

function checkZeile(fund) {
  const line = document.createElement("li");
  line.className = "check-" + fund.befund;
  const label = document.createElement("b");
  label.textContent = t("ui.check.punkt." + fund.punkt);
  line.append(label);
  line.append(document.createTextNode(" " + (fund.text || "")));
  if (fund.wert !== "" && fund.wert !== null && fund.wert !== undefined) {
    line.append(document.createTextNode(" "));
    const value = document.createElement("code");
    value.textContent = String(fund.wert);
    line.append(value);
  }
  const kandidaten = Array.isArray(fund.kandidaten) ? fund.kandidaten : [];
  if (fund.gefunden) {
    line.append(document.createTextNode(" " + t("helper.check.pfad_found") + " "));
    const fundCode = document.createElement("code");
    fundCode.textContent = fund.gefunden;
    fundCode.title = fund.gefunden;
    line.append(fundCode);
  } else if (kandidaten.length > 1) {
    line.append(document.createTextNode(" " + t("helper.check.pfad_multiple") + " "));
    for (const kandidat of kandidaten) {
      const fundCode = document.createElement("code");
      fundCode.textContent = kandidat;
      fundCode.title = kandidat;
      line.append(fundCode);
      line.append(document.createTextNode(" "));
    }
  }
  return line;
}

function checkRest(weiche, elemente) {
  // Was nichts zu melden hat, bleibt eingeklapt: erst auf Klappen kommen die Zeilen zum Vorschein,
  // die etwas bestätigt haben oder einen Stand nennen.
  const ruhe = document.createElement("div");
  ruhe.className = "check-rest";
  for (const element of elemente) ruhe.append(element);
  if (weiche.length) {
    const zeilen = document.createElement("ul");
    zeilen.className = "check-lines";
    for (const fund of weiche) zeilen.append(checkZeile(fund));
    ruhe.append(zeilen);
  }
  const umschalter = document.createElement("button");
  umschalter.className = "secondary check-umschalter";
  const zahl = weiche.length + (elemente.length ? 1 : 0);
  umschalter.onclick = () => {
    const offen = ruhe.classList.toggle("offen");
    umschalter.textContent = t(offen ? "ui.check.rest_hide" : "ui.check.rest_show", { zahl });
  };
  umschalter.textContent = t("ui.check.rest_show", { zahl });
  return [umschalter, ruhe];
}

// --------------------------------------------------------------------------- die fehlende Formen-Engine

// Eine Config mit component:strata-<form> braucht eine eigene Engine, und ein Start holt sie nie
// nach (strata_control/shape_engine.py: „Starting a model never downloads an engine“). Was der Feed
// für diese Form bereithält, fragt die Seite ab und zeigt sie, bevor sie nach dem Download fragt;
// geholt wird die Engine danach über Strata selbst (shape_engine.refresh).
const engineInfo = {};
let engineTimer = null;
let lastCheck = "";

// The result of the last check a user ran, kept for the session: the model rows show it as a
// chip, so "check" never answers silently — the row itself reads „installed/OK“ or the finding.
const lastBefund = {};

function standChip(name) {
  const fund = lastBefund[String(name)];
  if (!fund) return null;
  const chip = document.createElement("span");
  chip.className = "chip" + (fund === "startbar" ? "" : " warn");
  chip.textContent = t(fund === "startbar" ? "ui.model.check_ok"
                     : "helper.check.model_befund." + fund);
  return chip;
}

async function engineBlock(field, einzel) {
  const fund = (einzel.prüfung || []).find((f) => f.punkt === "engine" && f.form);
  if (!fund) return;
  const wrap = document.createElement("div");
  wrap.className = "check-engine";
  const hinweis = document.createElement("span");
  hinweis.className = "chip warn";
  hinweis.textContent = t("ui.engine.block_missing", { name: fund.form });
  const zeile = document.createElement("span");
  zeile.className = "note";
  zeile.textContent = t("ui.engine.reading");
  const knopf = document.createElement("button");
  knopf.className = "secondary";
  knopf.textContent = t("ui.engine.download");
  knopf.hidden = true;
  wrap.append(hinweis, zeile, knopf);
  field.append(wrap);

  const groesse = async () => {
    if (!engineInfo[fund.form]) {
      try { engineInfo[fund.form] = await frage("/api/engine/info", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ form: fund.form }) }); }
      catch (errors) { engineInfo[fund.form] = { fehler: errors.message }; }
    }
    const stand = engineInfo[fund.form] || {};
    const paket = stand.paket || {};
    if (stand.hier) {
      zeile.textContent = t("ui.engine.hier", { fassung: stand.hier });
      knopf.hidden = true;
    } else if (paket.download) {
      zeile.textContent = t("ui.engine.paket", { fassung: paket.fassung,
                                                 download: gb(paket.download), platte: gb(paket.platte) });
      zeile.title = paket.datei || "";
      knopf.hidden = false;
    } else {
      zeile.textContent = t("ui.engine.kein_paket",
                            { grund: stand.fehler || t("helper.engine_feed_refused") });
      knopf.hidden = true;
    }
  };

  let mitgelaufen = false;
  const sehen = async () => {
    let holung = {};
    try { holung = (await frage("/api/engine/run")).holung || {}; } catch (errors) { return; }
    if (holung.laufend && holung.form === fund.form) {
      mitgelaufen = true;
      zeile.textContent = t("ui.engine.running",
                            { prozent: holung.prozent >= 0 ? " " + holung.prozent + "%" : "" });
      zeile.title = holung.meldung || "";
      knopf.hidden = true;
      if (!engineTimer) engineTimer = setInterval(sehen, 2000);
      return;
    }
    if (engineTimer) { clearInterval(engineTimer); engineTimer = null; }
    if (mitgelaufen && holung.form === fund.form) {
      // Der Lauf ist fertig: der Bericht wird neu geholt, dann steht die Engine da oder der Grund.
      mitgelaufen = false;
      if (!lastCheck) return;
      try {
        const anfrage = await frage("/api/models/check", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ modellname: lastCheck }) });
        modellCheckShow(anfrage);
      } catch (errors) { notice(errors.message); }
      return;
    }
    await groesse();
  };

  knopf.onclick = async () => {
    const paket = (engineInfo[fund.form] || {}).paket || {};
    const frageText = t("ui.engine.ask", { name: fund.form, download: gb(paket.download),
                                           platte: gb(paket.platte) });
    if (!window.confirm(frageText)) return;
    knopf.disabled = true;
    try {
      await frage("/api/engine/fetch", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ form: fund.form, bestaetigt: true }) });
    } catch (errors) { zeile.textContent = errors.message; }
    knopf.disabled = false;
    await sehen();
  };
  await sehen();
}

// ---------------------------------------------------------------- rows and badges

function rowButton(bau, family, report) {
  const zeile = document.createElement("span");
  zeile.className = "model-aktionen";
  const laufend = Boolean(report.install.laufend);
  const weger = String(bau.weg || "strata");
  if (bau.installiert) {
    zeile.appendChild(checkButton(bau.installiert));
    const status = standChip(bau.installiert);
    if (status) zeile.appendChild(status);
    // the start fields (dropdown of this model's start files + Start) fill in from the
    // helper's list, which the page fetchs after rendering (27.12.2026, user)
    const start = document.createElement("span");
    start.className = "model-start";
    start.dataset.modell = String(bau.installiert);
    zeile.appendChild(start);
    const loeschen = document.createElement("button");
    loeschen.className = "secondary danger";
    loeschen.textContent = t("ui.model.delete");
    loeschen.title = t("ui.model.delete.title", { name: bau.installiert });
    loeschen.disabled = laufend;
    loeschen.addEventListener("click", async () => { await modelDelete(bau.installiert); });
    zeile.appendChild(loeschen);
  }
  const downloadable = weger === "strata" || weger === "strata_name";
  if (!bau.installiert && downloadable && !bau.gefunden) {
    // a found file has no Install button: the helper would set the very file up, so the
    // green Setup button is the honest one here (27.12.2026, user)
    const einstand = document.createElement("button");
    einstand.className = "primary";
    einstand.textContent = t("ui.model.install");
    einstand.disabled = laufend;
    if (laufend) einstand.title = t("ui.install.other_running", { titel: report.install.titel });
    einstand.addEventListener("click", async () => {
      const size = number(bau.download_gb);
      const frageText = size === null
        ? t("ui.install.ask_no_size", { titel: family.titel + " · " + bau.size })
        : t("ui.install.ask", { titel: family.titel + " · " + bau.size, groesse: size });
      if (!window.confirm(frageText)) return;
      await modelStart(family.schlussel, bau.size, family.titel + " · " + bau.size);
    });
    zeile.appendChild(einstand);
  }
  if (!bau.installiert && bau.gefunden) {
    // the very file stands on this PC — set the family up from it instead of downloading
    const ausDerDatei = document.createElement("button");
    ausDerDatei.className = "primary gruen";
    ausDerDatei.textContent = t("ui.model.setup");
    ausDerDatei.title = hausKurz(bau.gefunden.ordner);
    ausDerDatei.disabled = laufend;
    ausDerDatei.addEventListener("click", async () => {
      await modelSetup(bau.gefunden.ordner, family.schlussel, bau.size,
                       family.titel + " · " + bau.size);
    });
    zeile.appendChild(ausDerDatei);
  }
  return zeile;
}

function rowBadge(bau) {
  const badge = document.createElement("span");
  if (bau.defekt) {
    badge.className = "model-badge defekt";
    badge.textContent = t("ui.model.defekt");
    badge.title = ((bau.defekt.gruende) || []).join("; ");
    return badge;
  }
  const weger = String(bau.weg || "strata");
  if (bau.installiert) {
    badge.className = "model-badge installiert";
    badge.textContent = weger === "alt" ? t("ui.model.still_works") : t("ui.model.installed");
    badge.title = bau.installiert + (bau.bytes ? " · " + gb(bau.bytes) : "");
  } else if (bau.gefunden) {
    badge.className = "model-badge gefunden";
    badge.textContent = t("ui.model.found_badge");
    badge.title = hausKurz(bau.gefunden.ordner) + " · " + gb(bau.gefunden.bytes);
  } else if (weger === "datei") {
    badge.className = "model-badge nicht-vorhanden";
    badge.textContent = t("ui.model.weg_datei");
  } else if (weger === "alt") {
    badge.className = "model-badge nicht-mehr";
    badge.textContent = t("ui.model.weg_alt");
  } else if (weger === "strata_name") {
    badge.className = "model-badge nicht-vorhanden";
    badge.textContent = t("ui.model.weg_name");
    badge.title = t("ui.model.name_note");
  } else {
    badge.className = "model-badge nicht-vorhanden";
    badge.textContent = t("ui.model.not_installed");
  }
  return badge;
}

function foldableHead(kopf, inhalt, pfeil, offen) {
  // heads fold by clicking them; the small arrow is the only visual, no button needed
  const beschriften = () => {
    const zu = inhalt.classList.contains("hidden");
    pfeil.textContent = zu ? "▸" : "▾";
    kopf.title = t(zu ? "ui.family.show" : "ui.family.hide");
  };
  kopf.addEventListener("click", () => {
    inhalt.classList.toggle("hidden");
    beschriften();
  });
  if (!offen) inhalt.classList.add("hidden");
  beschriften();
}

function familyCard(family) {
  const card = document.createElement("section");
  card.className = "card model-family";
  const zeilen = (family.bauten || []);
  const installiert = zeilen.filter((b) => b.installiert).length;
  const defekte = zeilen.filter((b) => b.defekt).length;
  // offen, wenn das Modell installiert, kaputt oder als Datei gefunden ist — nur
  // beschreibungstextliche Familien (Titel, by, HF-Link) bleiben zu (27.12.2026, Benutzer)
  const offen = installiert > 0 || defekte > 0 || zeilen.some((b) => b.gefunden)
                || zeilen.length <= 2;

  const kopf = document.createElement("div");
  kopf.className = "fam-kopf";
  const kopftext = document.createElement("span");
  kopftext.className = "kopf-text";
  const ueberschrift = document.createElement("h2");
  ueberschrift.textContent = family.titel;
  const pfeil = document.createElement("span");
  pfeil.className = "fam-pfeil";
  kopftext.appendChild(ueberschrift);
  kopftext.appendChild(pfeil);
  kopf.appendChild(kopftext);
  if (installiert || defekte) {
    const zahl = document.createElement("span");
    zahl.className = "fam-zahl";
    const teile = [];
    if (installiert) teile.push(t("ui.model.installed") + " " + installiert);
    if (defekte) teile.push(t("ui.model.defekt") + " " + defekte);
    zahl.textContent = teile.join(" · ");
    kopf.appendChild(zahl);
  }
  card.appendChild(kopf);

  const inhalt = document.createElement("div");
  inhalt.className = "fam-inhalt";

  const kurz = document.createElement("p");
  kurz.className = "note";
  kurz.textContent = [family.by, family.about].filter(Boolean).join(" — ");
  inhalt.appendChild(kurz);
  if ((family.hf || []).length) {
    const quell = document.createElement("p");
    quell.className = "note fam-hf";
    quell.appendChild(document.createTextNode(t("ui.model.online") + ": "));
    family.hf.forEach((url, lauf) => {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = url.replace("https://huggingface.co/", "");
      quell.appendChild(link);
      if (lauf + 1 < family.hf.length) quell.appendChild(document.createTextNode(" · "));
    });
    inhalt.appendChild(quell);
  }
  const gruppen = new Map();
  for (const bau of zeilen) {
    const hersteller = String(bau.geber || "");
    if (!gruppen.has(hersteller)) gruppen.set(hersteller, []);
    gruppen.get(hersteller).push(bau);
  }
  if (gruppen.size > 1 && [...gruppen.keys()].some(Boolean)) {
    for (const [hersteller, bauten] of gruppen)
      inhalt.appendChild(groupBlock(hersteller || String(family.by || family.titel), family, bauten));
  } else {
    for (const bau of zeilen) inhalt.appendChild(modelRow(bau, family));
  }
  card.appendChild(inhalt);
  if (zeilen.length > 2) {
    kopf.classList.add("klappbar");
    foldableHead(kopf, inhalt, pfeil, offen);
  } else {
    pfeil.remove();
    if (!offen) inhalt.classList.add("hidden");
  }
  return card;
}

function groupBlock(hersteller, family, bauten) {
  // one maker inside a family (Unsloth, Kujirachan, ISTA-DASLab …): a quiet section label,
  // foldable; a group with an installed, broken or found model opens by itself,
  // the rest starts folded
  const block = document.createElement("div");
  block.className = "fam-gruppe";
  const kopf = document.createElement("div");
  kopf.className = "fam-kopf gruppen-kopf";
  const kopftext = document.createElement("span");
  kopftext.className = "kopf-text";
  const titel = document.createElement("h3");
  titel.textContent = hersteller;
  const pfeil = document.createElement("span");
  pfeil.className = "fam-pfeil";
  kopftext.appendChild(titel);
  kopftext.appendChild(pfeil);
  kopf.appendChild(kopftext);
  const installiert = bauten.filter((b) => b.installiert).length;
  const defekte = bauten.filter((b) => b.defekt).length;
  const zahl = document.createElement("span");
  zahl.className = "fam-zahl";
  const teile = [String(bauten.length)];
  if (installiert) teile.push(t("ui.model.installed") + " " + installiert);
  if (defekte) teile.push(t("ui.model.defekt") + " " + defekte);
  zahl.textContent = teile.join(" · ");
  kopf.appendChild(zahl);
  block.appendChild(kopf);
  const inhalt = document.createElement("div");
  for (const bau of bauten) inhalt.appendChild(modelRow(bau, family));
  block.appendChild(inhalt);
  const offen = installiert > 0 || defekte > 0 || bauten.some((b) => b.gefunden)
                || bauten.length <= 2;
  if (bauten.length > 2) {
    kopf.classList.add("klappbar");
    foldableHead(kopf, inhalt, pfeil, offen);
  } else {
    pfeil.remove();
    if (!offen) inhalt.classList.add("hidden");
  }
  return block;
}

function modelRow(bau, family) {
  const zeile = document.createElement("div");
  zeile.className = "model-row";
  if (bau.defekt) zeile.classList.add("defekt-zeile");
  const name = document.createElement("span");
  name.className = "model-size";
  name.textContent = bau.size;
  zeile.appendChild(name);
  zeile.appendChild(rowBadge(bau));
  const beschreibung = document.createElement("span");
  beschreibung.className = "model-about";
  beschreibung.textContent = bau.about || "";
  beschreibung.title = bau.about || "";
  zeile.appendChild(beschreibung);
  const mass = document.createElement("span");
  mass.className = "model-sizes";
  const masse = [];
  if (bau.download_gb !== null && bau.download_gb !== undefined)
    masse.push(t("ui.model.download", { zahl: number(bau.download_gb) }));
  if (bau.ram_gb !== null && bau.ram_gb !== undefined)
    masse.push(t("ui.model.ram", { zahl: number(bau.ram_gb) }));
  if (bau.installiert && bau.bytes) masse.push(t("ui.model.on_disk", { zahl: gb(bau.bytes) }));
  else if (bau.gefunden && bau.gefunden.bytes)
    masse.push(t("ui.model.on_disk", { zahl: gb(bau.gefunden.bytes) }));
  mass.textContent = masse.join(" · ");
  zeile.appendChild(mass);
  zeile.appendChild(rowButton(bau, family, lastReport));
  return zeile;
}

function defektCard(report) {
  const defekte = report.defekt || [];
  if (!defekte.length) return null;
  const card = document.createElement("section");
  card.className = "card model-family defekt-card";
  const ueberschrift = document.createElement("h2");
  ueberschrift.textContent = t("ui.defekt.title");
  card.appendChild(ueberschrift);
  const hinweis = document.createElement("p");
  hinweis.className = "note";
  hinweis.textContent = t("ui.defekt.note");
  card.appendChild(hinweis);
  const laufend = Boolean(report.install.laufend);
  for (const eintrag of defekte) {
    const zeile = document.createElement("div");
    zeile.className = "model-row";
    const name = document.createElement("span");
    name.className = "model-size";
    name.textContent = eintrag.modellname;
    zeile.appendChild(name);
    const grund = document.createElement("span");
    grund.className = "model-about";
    grund.textContent = (eintrag.gruende || []).concat(eintrag.teile || []).join(" · ");
    zeile.appendChild(grund);
    const buttons = document.createElement("span");
    buttons.className = "model-aktionen";
    if (eintrag.pfad_reparat) {
      const ausbessern = document.createElement("button");
      ausbessern.className = "primary";
      ausbessern.textContent = t("ui.defekt.repair");
      ausbessern.disabled = laufend;
      ausbessern.addEventListener("click", async () => {
        if (!window.confirm(t("ui.defekt.ask_pfad", { name: eintrag.modellname }))) return;
        ausbessern.disabled = true;
        try {
          const er = await frage("/api/models/repair", { method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ modellname: eintrag.modellname }) });
          notice((er.meldungen || []).join(" "));
        } catch (errors) { notice(errors.message); ausbessern.disabled = false; }
        STARTDATEIEN = null;
        await zeichne();
      });
      buttons.appendChild(ausbessern);
    } else if (eintrag.reparat) {
      const ausbessern = document.createElement("button");
      ausbessern.className = "primary";
      ausbessern.textContent = t("ui.defekt.repair");
      ausbessern.disabled = laufend;
      ausbessern.addEventListener("click", async () => {
        if (!window.confirm(t("ui.defekt.ask", { name: eintrag.modellname }))) return;
        await modelStart(eintrag.reparat.familie, eintrag.reparat.modell, eintrag.modellname);
      });
      buttons.appendChild(ausbessern);
    } else {
      const verweis = document.createElement("span");
      verweis.className = "model-sizes";
      verweis.textContent = t("ui.defekt.no_repair");
      buttons.appendChild(verweis);
    }
    const loeschen = document.createElement("button");
    loeschen.className = "secondary danger";
    loeschen.textContent = t("ui.model.delete");
    loeschen.addEventListener("click", async () => { await modelDelete(eintrag.modellname); });
    buttons.appendChild(checkButton(eintrag.modellname));
    const status = standChip(eintrag.modellname);
    if (status) buttons.appendChild(status);
    buttons.appendChild(loeschen);
    zeile.appendChild(buttons);
    card.appendChild(zeile);
  }
  return card;
}

function fundeCard(report) {
  // model files that stand in the user's chosen folders but have no install record yet
  const funde = (report.funde || []).filter((f) => !f.installiert);
  if (!funde.length) return null;
  const card = document.createElement("section");
  card.className = "card model-family";
  const ueberschrift = document.createElement("h2");
  ueberschrift.textContent = t("ui.model.found_title");
  card.appendChild(ueberschrift);
  const hinweis = document.createElement("p");
  hinweis.className = "note";
  hinweis.textContent = t("ui.model.found_note");
  card.appendChild(hinweis);
  const laufend = Boolean(report.install.laufend);
  for (const fond of funde) {
    const zeile = document.createElement("div");
    zeile.className = "model-row";
    const name = document.createElement("span");
    name.className = "model-size";
    name.textContent = fond.stamm;
    zeile.appendChild(name);
    const badge = document.createElement("span");
    badge.className = "model-badge gefunden";
    badge.textContent = t(fond.familie ? "ui.model.found_badge" : "ui.model.found_unknown_badge");
    badge.title = (report.modell_ordner || []).join(" · ");
    zeile.appendChild(badge);
    const beschreibung = document.createElement("span");
    beschreibung.className = "model-about";
    beschreibung.textContent = hausKurz(fond.ordner);
    beschreibung.title = (fond.dateien || []).map(hausKurz).join("\n");
    zeile.appendChild(beschreibung);
    const mass = document.createElement("span");
    mass.className = "model-sizes";
    let masse = gb(fond.bytes);
    if ((fond.dateien || []).length > 1) masse += " · " + String(fond.dateien.length);
    mass.textContent = masse;
    zeile.appendChild(mass);
    const aktionen = document.createElement("span");
    aktionen.className = "model-aktionen";
    if (fond.familie) {
      const aufbau = document.createElement("button");
      aufbau.className = "primary gruen";
      aufbau.textContent = t("ui.model.setup");
      aufbau.title = fond.ordner;
      aufbau.disabled = laufend;
      aufbau.addEventListener("click", async () => {
        await modelSetup(fond.ordner, fond.familie, fond.modell, fond.stamm);
      });
      aktionen.appendChild(aufbau);
    } else {
      const verweis = document.createElement("span");
      verweis.className = "model-sizes";
      verweis.textContent = t("ui.model.found_unknown");
      aktionen.appendChild(verweis);
    }
    zeile.appendChild(aktionen);
    card.appendChild(zeile);
  }
  return card;
}

function folderRender(report) {
  // the chosen folders: one more per click on the green button, each removable
  const halter = $("folder-list");
  halter.replaceChildren();
  for (const ordner of report.modell_ordner || []) {
    const pille = document.createElement("span");
    pille.className = "folder-pille";
    const weg = document.createElement("span");
    weg.textContent = ordner;
    weg.title = ordner;
    pille.appendChild(weg);
    const entfernen = document.createElement("button");
    entfernen.className = "secondary danger";
    entfernen.textContent = t("ui.model.folder_remove");
    entfernen.addEventListener("click", async () => {
      try {
        await frage("/api/models/folders", { method: "POST",
          body: JSON.stringify({ aktion: "entfernen", pfad: ordner }) });
        await zeichne();
      } catch (errors) { notice(errors.message); }
    });
    pille.appendChild(entfernen);
    halter.appendChild(pille);
  }
  if (report.scan_uebersprungen) {
    const warn = document.createElement("span");
    warn.className = "note";
    warn.textContent = t("ui.model.scan_skipped");
    halter.appendChild(warn);
  }
}

function render(report) {
  lastReport = report;
  HEIM = String(report.heim || HEIM);
  downloadChipRender(report);
  installCardRender(report);
  folderRender(report);
  $("free-space").textContent = report.freier_platz
    ? t("ui.model.free", { zahl: gb(report.freier_platz) }) : "";
  const halter = $("familien");
  halter.replaceChildren();
  for (const family of report.familien || []) halter.appendChild(familyCard(family));
  if ((report.defekt || []).some((e) => e.pfad_reparat)) $("repair-all").classList.remove("hidden");
  else $("repair-all").classList.add("hidden");
  const funde = fundeCard(report);
  if (funde) halter.appendChild(funde);
  const defekt = defektCard(report);
  if (defekt) halter.appendChild(defekt);
  if ((report.andere || []).length) {
    const card = document.createElement("section");
    card.className = "card model-family";
    const ueberschrift = document.createElement("h2");
    ueberschrift.textContent = t("ui.model.other_title");
    card.appendChild(ueberschrift);
    for (const datensatz of report.andere) {
      const zeile = document.createElement("div");
      zeile.className = "model-row";
      const name = document.createElement("span");
      name.className = "model-size";
      name.textContent = datensatz.modellname;
      zeile.appendChild(name);
      const badge = document.createElement("span");
      badge.className = "model-badge installiert";
      badge.textContent = t("ui.model.still_installed");
      zeile.appendChild(badge);
      const platz = document.createElement("span");   // the description column stays empty here
      platz.className = "model-about";
      zeile.appendChild(platz);
      const mass = document.createElement("span");
      mass.className = "model-sizes";
      mass.textContent = gb(datensatz.gesamt_bytes);
      if (datensatz.fehlend) mass.textContent += " · " + t("ui.model.missing", { zahl: datensatz.fehlend });
      zeile.appendChild(mass);
      const aktionen = document.createElement("span");
      aktionen.className = "model-aktionen";
      aktionen.appendChild(checkButton(datensatz.modellname));
      const start = document.createElement("span");
      start.className = "model-start";
      start.dataset.modell = String(datensatz.modellname);
      aktionen.appendChild(start);
      const loeschen = document.createElement("button");
      loeschen.className = "secondary danger";
      loeschen.textContent = t("ui.model.delete");
      loeschen.addEventListener("click", async () => { await modelDelete(datensatz.modellname); });
      aktionen.appendChild(loeschen);
      zeile.appendChild(aktionen);
      card.appendChild(zeile);
    }
    halter.appendChild(card);
  }
  // the start fields fill from the helper's list, fetched after the first render
  startfelderFullen();
  if (!STARTDATEIEN) startdateienLaden();
}

async function zeichne() {
  try {
    render(await frage("/api/models"));
  } catch (errors) {
    notice(t("ui.models.load_failed", { grund: errors.message }));
  }
}

// --------------------------------------------------------------------- start files (27.12.2026)
// Installed models carry a Start button; when a model has more than one start file, the row
// also shows a dropdown of them — the same files the options page lists, only the ones that
// belong to this model. The helper answers in one call after the page has rendered, so the
// page itself keeps answering in seconds (user).

let STARTDATEIEN = null;   // {modelle: name -> start files, dienende: serving names}

async function startdateienLaden() {
  try {
    STARTDATEIEN = await frage("/api/models/startdateien");
  } catch (errors) {
    STARTDATEIEN = STARTDATEIEN || { modelle: {}, dienende: [] };
  }
  startfelderFullen();
}

function startfelderFullen() {
  for (const feld of document.querySelectorAll(".model-start")) startfeldFullen(feld);
}

function startfeldFullen(feld) {
  feld.replaceChildren();
  const name = feld.dataset.modell;
  if (!STARTDATEIEN) {
    const hinweis = document.createElement("span");
    hinweis.className = "note";
    hinweis.textContent = t("ui.model.start.loading");
    feld.appendChild(hinweis);
    return;
  }
  if ((STARTDATEIEN.dienende || []).includes(name)) {
    const chip = document.createElement("span");
    chip.className = "model-badge installiert";
    chip.textContent = t("ui.model.serving");
    feld.appendChild(chip);
  }
  const dateien = (STARTDATEIEN.modelle || {})[name] || [];
  if (!dateien.length) {
    const hinweis = document.createElement("span");
    hinweis.className = "note";
    hinweis.textContent = t("ui.model.start.no_file");
    feld.appendChild(hinweis);
    return;
  }
  let auswahl = null;
  if (dateien.length > 1) {
    // more than one start file: the running one is preselected, the others follow
    auswahl = document.createElement("select");
    for (const k of dateien) {
      const option = document.createElement("option");
      option.value = k.pfad;
      option.textContent = k.anzeige + (k.laeuft ? " · " + t("ui.model.serving") : "");
      option.title = k.pfad;
      if (k.laeuft) option.selected = true;
      auswahl.appendChild(option);
    }
    feld.appendChild(auswahl);
  }
  const knopf = document.createElement("button");
  knopf.className = "primary";
  knopf.textContent = t("ui.model.start");
  knopf.disabled = Boolean(lastReport && lastReport.install && lastReport.install.laufend);
  knopf.title = dateien.length > 1 ? t("ui.model.start.title") : dateien[0].pfad;
  knopf.addEventListener("click", async () => {
    const pfad = auswahl ? auswahl.value : dateien[0].pfad;
    const datei = String(pfad).split("/").pop();
    if (!window.confirm(t("ui.model.start.ask", { titel: name, datei: datei }))) return;
    knopf.disabled = true;
    knopf.textContent = t("ui.model.start.starts");
    try {
      await frage("/api/models/start", { method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ modellname: name, pfad: pfad }) });
      notice(t("ui.model.start.done", { titel: name }));
    } catch (errors) {
      notice(errors.message);
    }
    await startdateienLaden();
  });
  feld.appendChild(knopf);
}

function pollSet() {
  if (poller) return;
  poller = setInterval(async () => {
    await zeichne();
    if (!(lastReport && lastReport.install && lastReport.install.laufend)) {
      clearInterval(poller);
      poller = null;
      await startdateienLaden();   // the run wrote new start files: show them
    }
  }, 2000);
}

$("install-abort").addEventListener("click", () => {
  $("install-log").textContent = "";
  $("install-card").classList.add("hidden");
});

$("refresh").addEventListener("click", async () => {
  $("refresh").disabled = true;
  try {
    await frage("/api/models/refresh", { method: "POST", body: "{}" });
    STARTDATEIEN = null;
    await zeichne();
    notice("");
  } catch (errors) { notice(errors.message); }
  $("refresh").disabled = false;
});

$("repair-all").addEventListener("click", async () => {
  if (!window.confirm(t("ui.defekt.repair_all_ask"))) return;
  $("repair-all").disabled = true;
  try {
    const er = await frage("/api/models/repair_all", { method: "POST",
      headers: { "content-type": "application/json" }, body: "{}" });
    notice((er.modelle || []).map((e) =>
      `${e.modellname}: ${(e.meldungen || []).join(" ")}`).join("; "));
    STARTDATEIEN = null;
    await zeichne();
  } catch (errors) { notice(errors.message); }
  $("repair-all").disabled = false;
});

$("folder-add").addEventListener("click", async () => {
  // every click opens the system's folder window once; the choice is added to the list
  $("folder-add").disabled = true;
  try {
    await frage("/api/models/folders", { method: "POST",
      body: JSON.stringify({ aktion: "waehlen" }) });
    await zeichne();
    notice("");
  } catch (errors) { notice(errors.message); }
  $("folder-add").disabled = false;
});

lexiconLoad().then(async () => {
  pageTextsAdjust();
  await zeichne();
  if (lastReport && lastReport.install && lastReport.install.laufend) pollSet();
});
