"use strict";
// The models page: every family Strata's installed Control offers, marked with what is installed
// (and — through `strata models inspect` — what is broken), plus the install run and repairs.
// The header of the options page shows the same job, so the overview is never lost.

const $ = (id) => document.getElementById(id);
const text = (value) => (value === null || value === undefined || value === "" ? "—" : String(value));

// This machine's home folder, so a home path shows as `~/.…` instead of the whole path before it.
// The helper says it in `heim`; the files keep the whole path, because Strata and the engine read
// `args`, `cwd` and `vision.exe` verbatim (strata_control: serve/server.py `args =
// list(cfg["args"])`, drafting.py `Path(cfg.get("cwd") or ".")`, no expanduser).
let HOME_PATH = "";

function homePath(value) {
  if (value === null || value === undefined) return "";
  const path = String(value);
  return HOME_PATH && path.startsWith(HOME_PATH + "/") ? "~" + path.slice(HOME_PATH.length) : path;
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

async function ask(path, option = {}) {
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
// The run log stays collapsed until the user opens it (29.12.2026, user: not the whole time
// standing there while I sit not knowing what happens). A fresh run starts collapsed again.
let logZeigt = false;
let logStart = 0;

// The model the last install run was for, as an installed model name — the same derivation
// nach_install_pruefung uses (familie + "-" + modell lowercased).
function install_name(job) {
  return String(job.familie || "") + "-" + String(job.modell || "").toLowerCase();
}

// The defect entry of the model an install run produced, or null when it is whole afterwards.
function install_defekt(report, job) {
  const name = install_name(job);
  return (report.defekt || []).find((e) => String(e.modellname) === name) || null;
}

function downloadChipRender(report) {
  const chip = $("dl-chip");
  if (!chip) return;
  const job = report.install || {};
  chip.classList.remove("laeuft", "fertig", "fehlgeschlagen", "hidden", "warn");
  if (job.laufend) {
    chip.classList.add("laeuft");
    const prozent = job.fortschritt && job.fortschritt.prozent;
    chip.textContent = t("ui.dl.running", { titel: job.titel,
                       prozent: prozent === 0 || prozent ? " " + prozent + "%" : "" });
    chip.title = (job.fortschritt && job.fortschritt.zeile) || "";
  } else if (job.status === 0 && job.fertig_am) {
    // "installed" only when the model is really whole afterwards: a run that left files
    // missing reads "incomplete", not "done" — the chip must not contradict the broken list
    // below (user, 29.12.2026)
    if (install_defekt(report, job)) {
      chip.classList.add("warn");
      chip.textContent = t("ui.dl.incomplete", { titel: job.titel });
    } else {
      chip.classList.add("fertig");
      chip.textContent = t("ui.dl.done", { titel: job.titel });
    }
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
  const message = $("install-meldung");
  const log = $("install-log");
  const running = Boolean(job.laufend);
  const paused = Boolean(job.pausiert);
  const seen = running || job.fertig_am || job.status;
  card.classList.toggle("hidden", !seen);
  if (!seen) return;
  const percent = job.fortschritt && job.fortschritt.prozent;

  // The answer line. It settles into "ready / incomplete / failed" only when the run is over —
  // while it runs it says what it is doing, and "installed" never shows before the run is
  // truly done (user, 29.12.2026: no more sitting not knowing what happens or what is next).
  let zeile = "";
  let zustand = "";                       // "lauf" | "ok" | "warn" | "fail"
  if (running) {
    // the download figure stays on screen: what we have, what it takes, and the time left —
    // the seconds base is the run's own start time, so the line survives page redraws.
    let extra = percent === 0 || percent ? " · " + percent + "%" : "";
    const st = job.fortschritt || {};
    if (st.haben && st.ganz) extra += " · " + gb(st.haben * 1e9) + " / " + gb(st.ganz * 1e9);
    if (percent > 0 && job.beginn_am) {
      const elapsed = (Date.now() / 1000) - job.beginn_am;
      if (elapsed > 5) {
        const minutes = Math.max(1, Math.round(elapsed * (100 - percent) / percent / 60));
        extra += " · " + t("ui.install.left", { zeit: minutes });
      }
    }
    zeile = t("ui.install.running", { titel: job.titel }) + extra;
    zustand = "lauf";
  } else if (paused) {
    zeile = job.meldung || t("ui.install.paused_note");
    zustand = "warn";
  } else if (job.status === 0) {
    const defekt = install_defekt(report, job);
    if (defekt) {
      const gründe = (defekt.gruende || []).concat(defekt.teile || []).join(" · ");
      zeile = t("ui.install.outcome.incomplete",
                { titel: job.titel, gruende: gründe || t("ui.defekt.no_repair") });
      zustand = "warn";
    } else {
      zeile = t("ui.install.outcome.ready", { titel: job.titel });
      zustand = "ok";
    }
  } else if (job.status !== null && job.status !== undefined) {
    zeile = t("ui.install.outcome.failed", { titel: job.titel, meldung: job.meldung || "" });
    zustand = "fail";
  } else if (job.meldung) {
    zeile = job.meldung;
  }
  message.textContent = zeile;
  message.className = "install-outcome" + (zustand ? " " + zustand : "");

  const bar = $("install-bar");
  if (bar) {
    bar.style.width = running && (percent || 0) >= 0 ? (percent || 0) + "%" : "0%";
  }
  // the log stays collapsed until the user opens it; a fresh run starts collapsed again
  if (job.beginn_am && job.beginn_am !== logStart) { logStart = job.beginn_am; logZeigt = false; }
  log.textContent = report.protokoll || "";
  log.classList.toggle("hidden", !logZeigt);
  const logKnopf = $("install-abort");
  logKnopf.classList.toggle("hidden", !report.protokoll);
  logKnopf.textContent = t(logZeigt ? "ui.install.hide_log" : "ui.install.log_show");
  downloadFrageRender(job, report.protokoll || "");
  pauseButtonRender(running, paused);
}

// A setup that stopped on missing files asks right away: the yellow popup names the
// folder and offers the download — Strata's own note says "drop --gguf-dir to download
// it" (user, 29.12.2026: the plain button at the top of the card was too hard to spot).
let frageZeiger = "";
function downloadFrageRender(job, protokoll) {
  const popup = $("download-frage");
  if (!popup) return;
  const fehlend = !job.laufend && job.status !== null && job.status !== undefined && job.status !== 0
    && Boolean(job.gguf_dir) && /missing/i.test(protokoll);
  const zeiger = String(job.beginn_am || "");
  if (!fehlend || frageZeiger === zeiger) return;
  frageZeiger = zeiger;
  popup.classList.remove("hidden");
  $("download-frage-text").textContent = t("ui.install.missing.text", { ordner: job.gguf_dir });
  $("download-frage-ja").textContent = t("ui.install.missing.yes");
  $("download-frage-nein").textContent = t("ui.install.missing.no");
  $("download-frage-ja").onclick = () => {
    popup.classList.add("hidden");
    modelDownload(job.familie, job.modell, job.titel);
  };
  $("download-frage-nein").onclick = () => { popup.classList.add("hidden"); };
}

// the pause button beside the log: Pause while the run goes on, Resume after a pause —
// the download picks up at the half-written files (user, 27.12.2026)
function pauseButtonRender(running, paused) {
  const button = $("install-pause");
  if (!button) return;
  // same look as „Hide the log" beside it: secondary with the reddish edge (user, 27.12.2026)
  button.classList.toggle("hidden", !(running || paused));
  button.textContent = t(paused ? "ui.install.resume" : "ui.install.pause");
  button.onclick = async () => {
    button.disabled = true;
    try {
      if (running) {
        await ask("/api/models/install/pause", { method: "POST", body: "{}" });
        notice(t("ui.install.paused_note"));
      } else {
        await ask("/api/models/install/resume", { method: "POST", body: "{}" });
        notice("");
        pollSet();
      }
    } catch (errors) {
      notice(errors.message);
    } finally {
      button.disabled = false;
    }
    await redraw();
  };
}

async function modelStart(family, build, title) {
  // the caller asks first — with the size from the table or the menu, never this blind one
  // (29.12.2026, user: pressing Repair said "its size is not in the menu" and asked twice)
  try {
    await ask("/api/models/install", { method: "POST",
      body: JSON.stringify({ familie: family, modell: build }) });
    notice("");
    await redraw();
    pollSet();
  } catch (errors) { notice(errors.message); }
}

async function modelSetup(folder, family, build, title) {
  // the files already stand there — Strata checks them and writes the run settings
  if (!window.confirm(t("ui.model.setup.ask", { titel: title, ordner: folder }))) return;
  try {
    await ask("/api/models/setup", { method: "POST",
      body: JSON.stringify({ familie: family, modell: build, ordner: folder }) });
    notice("");
    await redraw();
    pollSet();
  } catch (errors) { notice(errors.message); }
}

async function modelUpdate(family, build, folder) {
  // the current revision of a file the tools know: Strata fetches to the model's own
  // folder (or the freshly chosen one) — byte-identical files link or copy there first,
  // and only what the table changed downloads (31.12.2026, user: both ways keep open)
  try {
    await ask("/api/models/install", { method: "POST",
      body: JSON.stringify({ familie: family, modell: build, download: true,
                             ...(folder ? { ordner: folder } : {}) }) });
    notice("");
    await redraw();
    pollSet();
  } catch (errors) { notice(errors.message); }
}

async function modelTakeover(fall_id) {
  // the newer revision is already on this disk; only the start files still read the older
  // one. The helper links or copies the new files into the model's own folder and points
  // the start files at them — nothing downloads (31.12.2026, user: the run had downloaded
  // to the family folder while the model kept starting from its own)
  try {
    await ask("/api/model_updates/uebernehmen", { method: "POST",
      body: JSON.stringify({ fall: fall_id }) });
    notice("");
    await redraw();
  } catch (errors) { notice(errors.message); }
}

async function modelFreigeben(fall_id) {
  // the older revision's files, for good: only what no start file reads any more
  try {
    await ask("/api/model_updates/freigeben", { method: "POST",
      body: JSON.stringify({ fall: fall_id, bestaetigt: true }) });
    notice("");
    await redraw();
  } catch (errors) { notice(errors.message); }
}

async function updateNeuerOrdner(familie, build, upd) {
  // the folder picked here is registered as a model folder right away: the newer
  // revision then sits in the official list beside the older one (31.12.2026, user)
  let gewaehlt;
  try {
    gewaehlt = await ask("/api/models/folders", { method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ aktion: "waehlen" }) });
  } catch (errors) { notice(errors.message); return; }
  if (!gewaehlt.ok || !gewaehlt.wahl) return;      // dialog closed without a choice
  if (!window.confirm(t("helper.check.tabelle_new_folder_ask",
                        { ordner: String(gewaehlt.wahl),
                          download: gb(((upd || {}).bytes) || 0) }))) return;
  await modelUpdate(familie, build, String(gewaehlt.wahl));
}

async function modelDownload(family, build, title) {
  // the setup stopped on missing files: let Strata download them, its own note says
  // "drop --gguf-dir to download it" — the helper runs exactly that without the folder
  try {
    await ask("/api/models/install", { method: "POST",
      body: JSON.stringify({ familie: family, modell: build, download: true }) });
    notice("");
    await redraw();
    pollSet();
  } catch (errors) { notice(errors.message); }
}

async function modelDelete(name) {
  let plan;
  try {
    plan = await ask("/api/models/delete", { method: "POST",
      body: JSON.stringify({ modellname: name, bestaetigt: false }) });
  } catch (errors) { notice(errors.message); return; }
  const report = plan.bestaetigung || {};
  const askText = t("ui.delete.ask", { name: name,
    groesse: gb(report.gesamt_bytes || 0),
    dateien: String((report.pfade || []).filter((e) => !e.bleibt).length),
    configs: String((report.configs || []).length) });
  if (!window.confirm(askText)) return;
  try {
    await ask("/api/models/delete", { method: "POST",
      body: JSON.stringify({ modellname: name, bestaetigt: true }) });
    notice(t("ui.delete.done", { name: name }));
    START_FILES = null;
    await redraw();
  } catch (errors) { notice(errors.message); }
}

// ---------------------------------------------------------------- check the installed model

// One button per installed model: the helper checks every start file that starts this model and
// says what would stop a start. The page shows what the helper found; it checks nothing itself.
function checkButton(name) {
  const button = document.createElement("button");
  button.className = "secondary warn";
  button.textContent = t("helper.check.running_short");
  button.title = t("helper.check.running_title_model");
  button.addEventListener("click", async () => {
    button.disabled = true;
    lastCheck = name;
    const field = document.getElementById("modell-check");
    if (field) {
      field.hidden = false;
      field.innerHTML = `<div class="cards-head"><h2>${text(name)}</h2></div>`;
      field.scrollIntoView({ block: "nearest" });
    }
    try {
      modelCheckShow(await ask("/api/models/check", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ modellname: name }) }));
    } catch (errors) {
      if (field) field.innerHTML = `<div class="cards-head"><h2>${text(name)}</h2>` +
        `<span class="chip warn">${text(errors.message)}</span></div>`;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function modelCheckShow(report) {
  const field = document.getElementById("modell-check");
  if (!field) return;
  field.hidden = false;
  field.innerHTML = "";
  checkCardModell = String(report.modell || "");

  const head = document.createElement("div");
  head.className = "cards-head";
  const title = document.createElement("h2");
  title.textContent = t("helper.check.model_title", { modell: report.modell });
  head.append(title);
  const badge = document.createElement("span");
  badge.className = "chip" + (report.befund === "startbar" ? "" : " warn");
  badge.textContent = t("helper.check.model_befund." + report.befund);
  head.append(badge);
  field.append(head);
  lastBefund[report.modell] = report.befund;

  for (const missing of report.fehlende_dateien || []) {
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

  // a config that points to an existing but foreign main file: the path checks stay silent
  // about it, so the card names it itself (29.12.2026, user: the Ornith config showed the
  // Qwen file for weeks and nobody said so)
  for (const falsch of (report.haupt_datei || [])) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-fehler";
    item.textContent = t("helper.check.haupt_datei_falsch", {
      datei: String(falsch.pfad || "").split(/[\\/]/).pop(),
      soll: (falsch.soll || []).join(", "),
    });
    if (falsch.bytes) item.textContent += " · " + gb(falsch.bytes);
    line.append(item);
    field.append(line);
  }

  // the Datei-Tabelle (28.12.2026): what the build must hold, what the disk holds,
  // and where the disk is not the file the table expects. 30.12.2026: a checksum that
  // differs is a defect only when nothing knows it — the states come from tabelle.abgleich
  const tab = report.tabelle || {};
  for (const fehlt of tab.fehlt || []) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-fehler";
    item.textContent = t("helper.check.tabelle_fehlt");
    const value = document.createElement("code");
    value.textContent = (fehlt.hf ? fehlt.name + " — " + fehlt.hf : fehlt.name)
                        + (fehlt.bytes ? " · " + gb(fehlt.bytes) : "");
    item.append(value);
    line.append(item);
    field.append(line);
  }
  // a checksum that differs from the table is a defect only when nothing knows it: a
  // variant the tools know (Strata Control, the cut view's own ancestry, another row of
  // the family) is an older revision of the same file, never a download offer
  for (const sum of tab.pruefsummen || []) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-fehler";
    item.textContent = t("helper.check.tabelle_sha");
    const value = document.createElement("code");
    value.textContent = sum.name + (sum.soll_bytes ? " · " + gb(sum.soll_bytes) : "");
    item.append(value);
    const note = document.createElement("span");
    note.textContent = " " + t("helper.check.tabelle_sha_note");
    item.append(note);
    line.append(item);
    field.append(line);
  }
  for (const one of tab.variant || []) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-hinweis";
    item.textContent = t("helper.check.tabelle_variant",
                         { source: t("helper.check.tabelle_variant." + one.known) });
    const value = document.createElement("code");
    value.textContent = one.name + (one.ist_bytes ? " · " + gb(one.ist_bytes) : "");
    item.append(value);
    const note = document.createElement("span");
    note.textContent = " " + t("helper.check.tabelle_variant_note");
    item.append(note);
    // the table knows the newer revision: say what it would cost before asking (31.12.2026,
    // user: "the user wants to test — maybe the newer one is not better at all")
    if (one.update && one.soll_bytes) {
      const neuer = document.createElement("span");
      neuer.textContent = " · " + t("helper.check.tabelle_variant_newer",
                                    { soll: gb(one.soll_bytes) });
      item.append(neuer);
    }
    line.append(item);
    field.append(line);
  }
  const view_gone = (tab.not_needed || []).filter((f) => f.why === "view");
  if (view_gone.length) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-hinweis";
    item.textContent = t("helper.check.tabelle_not_needed",
                         { zahl: String(view_gone.length) });
    const value = document.createElement("code");
    value.textContent = view_gone.map((f) => f.name).join(", ");
    item.append(value);
    line.append(item);
    field.append(line);
  }
  const unread = (tab.not_needed || []).filter((f) => f.why === "not_read");
  if (unread.length) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-hinweis";
    item.textContent = t("helper.check.tabelle_not_read",
                         { zahl: String(unread.length) });
    const value = document.createElement("code");
    value.textContent = unread.map((f) => f.name).join(", ");
    item.append(value);
    line.append(item);
    field.append(line);
  }
  for (const one of tab.size_note || []) {
    const line = document.createElement("div");
    line.className = "check-lines";
    const item = document.createElement("li");
    item.className = "check-hinweis";
    item.textContent = t("helper.check.tabelle_size_note",
                         { ist: gb(one.ist_bytes), soll: gb(one.soll_bytes) });
    const value = document.createElement("code");
    value.textContent = one.name;
    item.append(value);
    line.append(item);
    field.append(line);
  }
  const angebote = tab.angebote || [];
  if (angebote.length) {
    const line = document.createElement("div");
    line.className = "check-lines";
    for (const angebot of angebote) {
      const item = document.createElement("li");
      item.textContent = angebot.tempo
        ? t("helper.check.tabelle_tempo", { datei: angebot.name })
        : t("helper.check.tabelle_angbot", { datei: angebot.name });
      if (angebot.hf) item.textContent += " — " + angebot.hf;
      if (angebot.bytes) item.textContent += " · " + gb(angebot.bytes);
      line.append(item);
    }
    field.append(line);
  }
  if (tab.as_of) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = t("helper.check.tabelle_as_of", { date: tab.as_of });
    field.append(note);
  }

  if (!(report.prüfungen || []).length) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = t("helper.check.model_no_file");
    field.append(note);
    const actions = checkActions(report);
    if (actions) field.append(actions);
    return;
  }
  for (const single of report.prüfungen) {
    const card = document.createElement("div");
    card.className = "check-one";
    const start = document.createElement("div");
    start.className = "cards-head";
    const name = document.createElement("h3");
    name.textContent = String(single.pfad).split("/").pop();
    name.title = homePath(single.pfad);
    start.append(name);
    const state = document.createElement("span");
    state.className = "chip" + (single.ok ? "" : " warn");
    state.textContent = t("ui.check.befund." + single.befund);
    start.append(state);
    card.append(start);

    const serious = (single.prüfung || []).filter((f) => f.befund === "fehler"
      || f.befund === "warnung");
    const soft = (single.prüfung || []).filter((f) => f.befund === "hinweis");
    if (serious.length) {
      const lines = document.createElement("ul");
      lines.className = "check-lines";
      for (const finding of serious) lines.append(checkLine(finding));
      card.append(lines);
    } else if (!soft.length) {
      const ok = document.createElement("p");
      ok.className = "note";
      ok.textContent = t("ui.check.befund.startbar");
      card.append(ok);
    }
    if (soft.length) card.append(...checkRest(soft, []));
    field.append(card);
    engineBlock(card, single);
  }
  const actions = checkActions(report);
  if (actions) field.append(actions);
}

// ------------------------------------------------------ what the check can do about it

// The check names what is gone; one button is the way out (29.12.2026, user: "can this all go
// onto one button? — no matter whether only a path must change or the model is broken, just
// with different hints"). The repair does what the report found: rewrite the paths first
// (fast, nothing downloads), then the setup run for truly missing files (which may download a
// lot). The ask text composes itself: the path sentence, the download sentence with the size
// from the table, or both.
function checkActions(report) {
  const plan = report.pfad_plan || [];
  const missing = (report.fehlende_dateien || []).length;
  // A file the table says must be there, and a config that points to a foreign main file,
  // are repair reasons too: the path checks cannot see either (29.12.2026, Ornith). A
  // checksum that differs counts as well (30.12.2026, user) — but only because tabelle
  // already filtered it: `pruefsummen` holds files nothing on this machine knows, never
  // an older upstream revision and never a shard the cut view stands in for.
  const tab = report.tabelle || {};
  const fehlt = tab.fehlt || [];
  const falsch = report.haupt_datei || [];
  const pruef = tab.pruefsummen || [];
  const hatDateien = missing > 0 || fehlt.length > 0 || falsch.length > 0 || pruef.length > 0;
  // what the table could still explain about this model: a known variant, a checksum
  // nothing knows, a size that differs, a shard the cut view stands in for
  const stale = (tab.variant || []).length + (tab.pruefsummen || []).length
                + (tab.size_note || []).length + (tab.not_needed || []).length;
  const reason = hatDateien || report.befund === "keine_startdatei"
                 || report.befund === "datei_fehlt";
  if (!plan.length && !(reason && report.reparat) && !stale) return null;
  const wrap = document.createElement("div");
  wrap.className = "check-aktionen";
  if (plan.length) {
    const lines = document.createElement("ul");
    lines.className = "check-lines";
    for (const single of plan) {
      const item = document.createElement("li");
      item.className = "check-ok";
      const label = document.createElement("b");
      const art = t(single.art === "ordner" ? "helper.check.pfad_folder"
                                            : "helper.check.pfad_file");
      label.textContent = String(single.datei).split(/[\\/]/).pop() + " (" + art + ")";
      item.append(label);
      item.append(document.createTextNode(" " + t("helper.check.pfad_row") + " "));
      const altCode = document.createElement("code");
      altCode.textContent = String(single.alt);
      const neuCode = document.createElement("code");
      neuCode.textContent = String(single.neu);
      item.append(altCode);
      item.append(document.createTextNode(" → "));
      item.append(neuCode);
      item.title = String(single.alt) + " → " + String(single.neu);
      lines.append(item);
    }
    wrap.append(lines);
  }
  if (reason && report.reparat) {
    const button = document.createElement("button");
    button.className = "primary";
    button.textContent = (plan.length || hatDateien) ? t("ui.defekt.repair")
                                                     : t("ui.model.setup");
    button.addEventListener("click", async () => {
      // the table knows the sizes; say what the repair would download (29.12.2026, user:
      // you never know whether it pulls 10 or 90 GB the moment you are asked). A file
      // whose checksum matches nothing counts too: repairing it downloads the table's
      // version, so its size comes from the table. The wrong-main-file report carries the
      // expected size instead — never both, or the ask would double it.
      const fehlBytes = (fehlt.reduce((sum, f) => sum + (f.bytes || 0), 0)
                         + pruef.reduce((sum, f) => sum + (f.soll_bytes || 0), 0))
        || falsch.reduce((sum, f) => sum + (f.bytes || 0), 0);
      const teile = [];
      if (plan.length) teile.push(t("helper.check.ask_pfade", { zahl: String(plan.length) }));
      if (fehlBytes) teile.push(t("helper.check.ask_dateien", { download: gb(fehlBytes) }));
      else if (missing) teile.push(t("helper.check.ask_dateien_ohne", { zahl: String(missing) }));
      if (!teile.length) teile.push(t("ui.defekt.ask", { name: report.modell }));
      if (!window.confirm(teile.join("\n\n") + "\n\n" + t("ui.defekt.ask_start"))) return;
      button.disabled = true;
      if (plan.length) {
        try {
          await ask("/api/models/paths", { method: "POST",
            body: JSON.stringify({ modellname: report.modell, bestaetigt: true }) });
          notice(t("helper.check.pfad_fixed", { zahl: String(plan.length) }));
        } catch (errors) { notice(errors.message); button.disabled = false; return; }
      }
      if (reason) {
        await modelStart(report.reparat.familie, report.reparat.modell, report.modell);
        return;   // the install run redraws
      }
      await redraw();
      lastCheck = report.modell;
      modelCheckShow(await ask("/api/models/check", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ modellname: report.modell }) }));
    });
    wrap.append(button);
  }
  // A known older revision on the disk, with the newer one known to the table: two offers
  // (31.12.2026, user: keep every way open — update in place, or keep the old revision and
  // install the newer one beside it, so both can be tested against each other). The repair
  // button above already runs the same setup command when it also downloads, so these
  // buttons only appear when no repair does; they are explicit actions of their own.
  const neu = tab.variant || [];
  if (neu.length && report.reparat && !(reason && report.reparat)) {
    const byte = neu.reduce((sum, f) => sum + (f.soll_bytes || 0), 0);
    const orte = neu.map((f) => f.ordner).filter(Boolean);
    const update = document.createElement("button");
    update.className = "primary";
    update.textContent = t("helper.check.tabelle_update");
    update.addEventListener("click", async () => {
      if (!window.confirm(t("helper.check.tabelle_update_ask",
                            { datei: neu.map((f) => f.name).join(", "),
                              download: gb(byte) })
                          + "\n\n" + t("ui.defekt.ask_start"))) return;
      update.disabled = true;
      await modelUpdate(report.reparat.familie, report.reparat.modell, orte[0] || "");
    });
    wrap.append(update);
    const weg = document.createElement("button");
    weg.textContent = t("helper.check.tabelle_new_folder");
    weg.title = t("helper.check.tabelle_new_folder");
    weg.addEventListener("click", async () => {
      await updateNeuerOrdner(report.reparat.familie, report.reparat.modell,
                              { bytes: byte, ordner: orte[0] || "" });
    });
    wrap.append(weg);
  }
  // Freshness by explicit action, never by the check going online (30.12.2026): a file
  // the tools know but the table does not is usually an older upstream revision — the
  // user decides whether the table should learn the current one. Reads Hugging Face's
  // file list (a few KB per folder, no model data) and shows what changed before it
  // writes; the write needs the confirm below.
  if (stale && report.reparat) {
    const refresh = document.createElement("button");
    refresh.textContent = t("helper.check.tabelle_refresh");
    refresh.addEventListener("click", async () => {
      if (!window.confirm(t("helper.check.tabelle_refresh_ask",
                            { familie: report.reparat.familie })
                          + "\n\n" + t("ui.defekt.ask_start"))) return;
      try {
        const diff = await ask("/api/models/table", { method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ familie: report.reparat.familie, bestaetigt: true }) });
        notice(t("helper.check.tabelle_refresh_done", {
          changed: String((diff.changed || []).length),
          same: String(diff.same || 0),
          unknown: String((diff.unknown || []).length),
          date: diff.as_of_new || "" }));
      } catch (errors) { notice(errors.message); }
    });
    wrap.append(refresh);
  }
  return wrap;
}

function checkLine(finding) {
  const line = document.createElement("li");
  line.className = "check-" + finding.befund;
  const label = document.createElement("b");
  label.textContent = t("ui.check.punkt." + finding.punkt);
  line.append(label);
  line.append(document.createTextNode(" " + (finding.text || "")));
  if (finding.wert !== "" && finding.wert !== null && finding.wert !== undefined) {
    line.append(document.createTextNode(" "));
    const value = document.createElement("code");
    value.textContent = String(finding.wert);
    line.append(value);
  }
  const candidates = Array.isArray(finding.kandidaten) ? finding.kandidaten : [];
  if (finding.gefunden) {
    line.append(document.createTextNode(" " + t("helper.check.pfad_found") + " "));
    const foundCode = document.createElement("code");
    foundCode.textContent = finding.gefunden;
    foundCode.title = finding.gefunden;
    line.append(foundCode);
  } else if (candidates.length > 1) {
    line.append(document.createTextNode(" " + t("helper.check.pfad_multiple") + " "));
    for (const candidate of candidates) {
      const foundCode = document.createElement("code");
      foundCode.textContent = candidate;
      foundCode.title = candidate;
      line.append(foundCode);
      line.append(document.createTextNode(" "));
    }
  }
  return line;
}

function checkRest(soft, elements) {
  // What has nothing to say stays folded: the lines that confirmed something or name a state
  // only show once the section is opened.
  const rest = document.createElement("div");
  rest.className = "check-rest";
  for (const element of elements) rest.append(element);
  if (soft.length) {
    const lines = document.createElement("ul");
    lines.className = "check-lines";
    for (const finding of soft) lines.append(checkLine(finding));
    rest.append(lines);
  }
  const toggle = document.createElement("button");
  toggle.className = "secondary check-umschalter";
  const count = soft.length + (elements.length ? 1 : 0);
  toggle.onclick = () => {
    const open = rest.classList.toggle("offen");
    toggle.textContent = t(open ? "ui.check.rest_hide" : "ui.check.rest_show", { zahl: count });
  };
  toggle.textContent = t("ui.check.rest_show", { zahl: count });
  return [toggle, rest];
}

// ---------------------------------------------------------------- the missing form engine

// A config with component:strata-<form> needs its own engine, and a start never fetches it
// (strata_control/shape_engine.py: „Starting a model never downloads an engine"). What the feed
// holds for this form the page asks for and shows before it asks about the download; the engine
// is fetched through Strata itself afterwards (shape_engine.refresh).
const engineInfo = {};
let engineTimer = null;
let lastCheck = "";
// the model the check card (#modell-check) is showing right now — a persistent element that
// render() never rebuilds, so a finished install/repair run re-checks this one (29.12.2026)
let checkCardModell = "";

// The result of the last check a user ran, kept for the session: the model rows show it as a
// chip, so "check" never answers silently — the row itself reads „installed/OK“ or the finding.
const lastBefund = {};

function statusChip(name) {
  const finding = lastBefund[String(name)];
  if (!finding) return null;
  const chip = document.createElement("span");
  chip.className = "chip" + (finding === "startbar" ? "" : " warn");
  chip.dataset.chip = String(name);
  chip.textContent = t(finding === "startbar" ? "ui.model.check_ok"
                     : "helper.check.model_befund." + finding);
  return chip;
}

// The rescan (28.12.2026, user: „Rescan Model Ordner“): after the page has loaded or the
// rescan button ran, the helper checks every installed model against its config in the
// background — one call at a time so the page keeps answering — and the row chip lights up
// as each answer arrives. The check card itself stays untouched; only the rows report.
function installedNames() {
  const names = [];
  for (const family of (lastReport || {}).familien || []) {
    for (const build of family.bauten || []) {
      if (build.installiert && !names.includes(build.installiert)) names.push(build.installiert);
    }
  }
  for (const record of (lastReport || {}).andere || []) {
    if (record.modellname && !names.includes(record.modellname)) names.push(record.modellname);
  }
  return names;
}

let autoCheckToken = 0;

async function autoCheck() {
  const token = ++autoCheckToken;
  for (const name of installedNames()) {
    if (token !== autoCheckToken) return;           // a newer rescan replaced this run
    if (lastBefund[name]) continue;                 // already reported in this session
    let report;
    try {
      report = await ask("/api/models/check", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ modellname: name }) });
    } catch (errors) {
      continue;                                      // the row stays as it is; Check answers
    }
    if (token !== autoCheckToken) return;
    lastBefund[name] = report.befund;
    for (const old of document.querySelectorAll("[data-chip]")) {
      if (old.dataset.chip !== name) continue;
      const fresh = statusChip(name);
      if (fresh) old.replaceWith(fresh);
    }
  }
}

// ------------------------------------------------------------------ folder layout (0.1.33)
// A mixed model folder (two models in one folder, shards split over folders, copies) is what
// Strata itself refuses when it sets a model up: "the folder holds more than one model". The
// helper proposes the moves that sort it — one folder per model group — and the card shows
// them; one button runs the plan (dry run first, then moves plus the path heal). The user
// asked for exactly this layout on 28.12.2026: maker folders, build subfolders, lowercase.
let layoutPlan = null;

async function layoutLoad() {
  try {
    const answer = await ask("/api/models/layout", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ aktion: "plan" }) });
    layoutPlan = answer.plan || null;
  } catch (errors) { layoutPlan = null; }
  layoutRender();
}

function layoutRender() {
  const field = $("layout-card");
  if (!field) return;
  const plan = layoutPlan;
  if (!plan) {
    field.hidden = true;
    field.innerHTML = "";
    return;
  }
  const zuege = plan.zuege || [], hilfs = plan.hilfsdateien || [];
  const dubletten = plan.dubletten || [], leer = plan.leere_ordner || [];
  const kopien = plan.kopien || [];
  field.hidden = false;
  field.innerHTML = "";
  const head = document.createElement("div");
  head.className = "cards-head";
  const titel = document.createElement("h2");
  titel.textContent = t("ui.layout.title");
  head.append(titel);
  field.append(head);
  if (!zuege.length && !hilfs.length && !dubletten.length && !leer.length && !kopien.length) {
    // the user (28.12.2026): the card must say something — "scanned, all in order" too
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = t("ui.layout.ok");
    field.append(note);
    return;
  }
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = t("ui.layout.text", { zahl: String(zuege.length + hilfs.length + kopien.length) });
  field.append(note);
  const liste = document.createElement("ul");
  liste.className = "check-lines";
  for (const zug of zuege.slice(0, 12)) {
    const item = document.createElement("li");
    item.textContent = `${homePath(zug.von)} → ${homePath(zug.nach)}`;
    liste.append(item);
  }
  if (zuege.length > 12) {
    const item = document.createElement("li");
    item.textContent = t("ui.layout.more", { zahl: String(zuege.length - 12) });
    liste.append(item);
  }
  for (const zug of hilfs.slice(0, 8)) {
    const item = document.createElement("li");
    item.textContent = `${t("ui.layout.sidecar")}: ${homePath(zug.von)} → ${homePath(zug.nach)}`;
    liste.append(item);
  }
  if (hilfs.length > 8) {
    const item = document.createElement("li");
    item.textContent = t("ui.layout.more", { zahl: String(hilfs.length - 8) });
    liste.append(item);
  }
  for (const kop of kopien.slice(0, 6)) {
    const item = document.createElement("li");
    item.textContent = `${t("ui.layout.copy")}: ${homePath(kop.von)} → ${homePath(kop.nach)}`;
    liste.append(item);
  }
  if (kopien.length > 6) {
    const item = document.createElement("li");
    item.textContent = t("ui.layout.more", { zahl: String(kopien.length - 6) });
    liste.append(item);
  }
  for (const dub of dubletten.slice(0, 6)) {
    const item = document.createElement("li");
    item.textContent = t("ui.layout.dup", { name: String(dub.pfad).split("/").pop() });
    liste.append(item);
  }
  for (const ordner of leer.slice(0, 6)) {
    const item = document.createElement("li");
    item.textContent = t("ui.layout.empty", { name: homePath(ordner) });
    liste.append(item);
  }
  for (const grund of (plan.uebersprungen || []).slice(0, 4)) {
    const item = document.createElement("li");
    item.textContent = `${homePath(grund.ordner)}: ${grund.grund}`;
    liste.append(item);
  }
  field.append(liste);
  const button = document.createElement("button");
  button.className = "primary gruen";
  button.textContent = t("ui.layout.button");
  button.addEventListener("click", async () => {
    if (!window.confirm(t("ui.layout.ask"))) return;
    button.disabled = true;
    try {
      const answer = await ask("/api/models/layout", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ aktion: "ausfuehren" }) });
      // the user (28.12.2026): reload the page when the run ends — the fresh page shows the
      // done message and every card in its new state; sessionStorage carries the message over
      // the reload
      sessionStorage.setItem("layout-done", String(answer.verschoben || 0));
      window.location.reload();
    } catch (errors) { notice(errors.message); button.disabled = false; }
  });
  field.append(button);
}

async function engineBlock(field, single) {
  const finding = (single.prüfung || []).find((f) => f.punkt === "engine" && f.form);
  if (!finding) return;
  const wrap = document.createElement("div");
  wrap.className = "check-engine";
  const warn = document.createElement("span");
  warn.className = "chip warn";
  warn.textContent = t("ui.engine.block_missing", { name: finding.form });
  const line = document.createElement("span");
  line.className = "note";
  line.textContent = t("ui.engine.reading");
  const button = document.createElement("button");
  button.className = "secondary";
  button.textContent = t("ui.engine.download");
  button.hidden = true;
  wrap.append(warn, line, button);
  field.append(wrap);

  const sizeInfo = async () => {
    if (!engineInfo[finding.form]) {
      try { engineInfo[finding.form] = await ask("/api/engine/info", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ form: finding.form }) }); }
      catch (errors) { engineInfo[finding.form] = { fehler: errors.message }; }
    }
    const state = engineInfo[finding.form] || {};
    const pack = state.paket || {};
    if (state.hier) {
      line.textContent = t("ui.engine.hier", { fassung: state.hier });
      button.hidden = true;
    } else if (pack.download) {
      line.textContent = t("ui.engine.paket", { fassung: pack.fassung,
                                                download: gb(pack.download), platte: gb(pack.platte) });
      line.title = pack.datei || "";
      button.hidden = false;
    } else {
      line.textContent = t("ui.engine.kein_paket",
                           { grund: state.fehler || t("helper.engine_feed_refused") });
      button.hidden = true;
    }
  };

  let wasRunning = false;
  const watch = async () => {
    let run = {};
    try { run = (await ask("/api/engine/run")).holung || {}; } catch (errors) { return; }
    if (run.laufend && run.form === finding.form) {
      wasRunning = true;
      line.textContent = t("ui.engine.running",
                           { prozent: run.prozent >= 0 ? " " + run.prozent + "%" : "" });
      line.title = run.meldung || "";
      button.hidden = true;
      if (!engineTimer) engineTimer = setInterval(watch, 2000);
      return;
    }
    if (engineTimer) { clearInterval(engineTimer); engineTimer = null; }
    if (wasRunning && run.form === finding.form) {
      // the run is done: the report is fetched anew, then the engine stands there or the reason.
      wasRunning = false;
      if (!lastCheck) return;
      try {
        const request = await ask("/api/models/check", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ modellname: lastCheck }) });
        modelCheckShow(request);
      } catch (errors) { notice(errors.message); }
      return;
    }
    await sizeInfo();
  };

  button.onclick = async () => {
    const pack = (engineInfo[finding.form] || {}).paket || {};
    const askText = t("ui.engine.ask", { name: finding.form, download: gb(pack.download),
                                          platte: gb(pack.platte) });
    if (!window.confirm(askText)) return;
    button.disabled = true;
    try {
      await ask("/api/engine/fetch", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ form: finding.form, bestaetigt: true }) });
    } catch (errors) { line.textContent = errors.message; }
    button.disabled = false;
    await watch();
  };
  await watch();
}

// ---------------------------------------------------------------- rows and badges

function rowButton(build, family, report) {
  const actionsBox = document.createElement("span");
  actionsBox.className = "model-aktionen";
  const running = Boolean(report.install.laufend);
  const route = String(build.weg || "strata");
  if (build.installiert) {
    // the start fields (dropdown of this model's start files + Start) fill in from the
    // helper's list, which the page fetches after rendering (27.12.2026, user); the user
    // wanted Start left of Check, Start in green and Check in orange (27.12.2026, user)
    const start = document.createElement("span");
    start.className = "model-start";
    start.dataset.modell = String(build.installiert);
    actionsBox.appendChild(start);
    actionsBox.appendChild(checkButton(build.installiert));
    const status = statusChip(build.installiert);
    if (status) actionsBox.appendChild(status);
    // the table knows more than the disk holds (31.12.2026, user: the page must offer
    // the update later too — chip, update and second folder live right on this row)
    const upd = build.update || {};
    if ((upd.alt_ordner || []).length) {
      // the current revision is installed and an older revision still stands beside it:
      // startable from the Start files, said here so the track is not lost
      const spur = document.createElement("span");
      spur.className = "model-about";
      spur.textContent = t("ui.model.update_alt", { ordner: homePath(upd.alt_ordner[0]) });
      spur.title = (upd.alt_ordner || []).map(homePath).join(" · ");
      actionsBox.appendChild(spur);
      if (upd.fall_id && (upd.alt_dateien || []).length) {
        // the newer revision runs and the older files still cost space (31.12.2026, user:
        // the update left 79 GB of the old revision on the disk without one word about it)
        const auf = document.createElement("button");
        auf.className = "secondary";
        auf.textContent = t("ui.model.update_free", { groesse: gb(Number(upd.alt_bytes || 0)) });
        auf.title = (upd.alt_dateien || []).join(" · ");
        auf.disabled = running;
        auf.addEventListener("click", async () => {
          if (!window.confirm(t("ui.model.update_free_ask", {
            dateien: (upd.alt_dateien || []).join("\n"),
            groesse: gb(Number(upd.alt_bytes || 0)) }))) return;
          await modelFreigeben(upd.fall_id);
        });
        actionsBox.appendChild(auf);
      }
    } else if (upd.bytes || (upd.dateien || []).length) {
      const teil = Number(upd.teil_bytes || 0);
      const chip = document.createElement("span");
      chip.className = "model-badge installiert";
      chip.textContent = t("ui.model.update_chip");
      actionsBox.appendChild(chip);
      if (upd.uebernehmen) {
        // the newer revision is already on this disk, only the start files still read the
        // older one (31.12.2026, user: the run downloaded to the family folder while the
        // model kept starting from its own folder) — take it over, nothing is downloaded
        const bereit = document.createElement("span");
        bereit.className = "model-about";
        bereit.textContent = t("ui.model.update_bereit",
                               { orte: (upd.neu_dateien || []).map(homePath).join(" · ") });
        bereit.title = (upd.neu_dateien || []).join(" · ");
        actionsBox.appendChild(bereit);
        const tauschen = document.createElement("button");
        tauschen.className = "primary";
        tauschen.textContent = t("ui.model.update_takeover");
        tauschen.disabled = running;
        tauschen.addEventListener("click", async () => {
          if (!window.confirm(t("ui.model.update_takeover_ask",
                                { dateien: (upd.dateien || []).join(", "),
                                  ordner: homePath(upd.ordner || "") }))) return;
          await modelTakeover(upd.fall_id);
        });
        actionsBox.appendChild(tauschen);
      } else {
        if (teil) {
          // a half download is standing there (31.12.2026, user: the page said nothing of
          // the kind) — the next run continues where the stopped one left its pieces
          const halb = document.createElement("span");
          halb.className = "model-about";
          halb.textContent = t("ui.model.update_part",
                               { haben: gb(teil), ganz: gb(upd.bytes || 0) });
          halb.title = upd.teil_ordner || "";
          actionsBox.appendChild(halb);
        }
        const hoch = document.createElement("button");
        hoch.className = "primary";
        hoch.textContent = t(teil ? "ui.model.update_continue" : "helper.check.tabelle_update");
        hoch.disabled = running;
        hoch.addEventListener("click", async () => {
          const frage = t("helper.check.tabelle_update_ask",
                          { datei: (upd.dateien || []).join(", "),
                            download: gb(Math.max(0, (upd.bytes || 0) - teil)) });
          if (!window.confirm(teil ? frage + "\n" + t("ui.model.update_part",
                                                      { haben: gb(teil),
                                                        ganz: gb(upd.bytes || 0) })
                                   : frage)) return;
          hoch.disabled = true;
          await modelUpdate(family.schlussel, build.size, upd.ordner || "");
        });
        actionsBox.appendChild(hoch);
        const weg = document.createElement("button");
        weg.className = "secondary";
        weg.textContent = t("helper.check.tabelle_new_folder");
        weg.disabled = running;
        weg.addEventListener("click", async () => {
          await updateNeuerOrdner(family.schlussel, build.size, upd);
        });
        actionsBox.appendChild(weg);
      }
    }
    const del = document.createElement("button");
    del.className = "secondary danger";
    del.textContent = t("ui.model.delete");
    del.title = t("ui.model.delete.title", { name: build.installiert });
    del.disabled = running;
    del.addEventListener("click", async () => { await modelDelete(build.installiert); });
    actionsBox.appendChild(del);
  }
  const downloadable = route === "strata" || route === "strata_name";
  if (!build.installiert && downloadable && !build.gefunden) {
    // a found file has no Install button: the helper would set the very file up, so the
    // green Setup button is the honest one here (27.12.2026, user)
    const installButton = document.createElement("button");
    installButton.className = "primary";
    installButton.textContent = t("ui.model.install");
    installButton.disabled = running;
    if (running) installButton.title = t("ui.install.other_running", { titel: report.install.titel });
    installButton.addEventListener("click", async () => {
      const size = number(build.download_gb);
      const askText = size === null
        ? t("ui.install.ask_no_size", { titel: family.titel + " · " + build.size })
        : t("ui.install.ask", { titel: family.titel + " · " + build.size, groesse: size });
      if (!window.confirm(askText)) return;
      await modelStart(family.schlussel, build.size, family.titel + " · " + build.size);
    });
    actionsBox.appendChild(installButton);
  }
  if (!build.installiert && build.gefunden) {
    // the very file stands on this PC — set the family up from it instead of downloading
    const setupButton = document.createElement("button");
    setupButton.className = "primary gruen";
    setupButton.textContent = t("ui.model.setup");
    setupButton.title = homePath(build.gefunden.ordner);
    setupButton.disabled = running;
    setupButton.addEventListener("click", async () => {
      await modelSetup(build.gefunden.ordner, family.schlussel, build.size,
                       family.titel + " · " + build.size);
    });
    actionsBox.appendChild(setupButton);
  }
  return actionsBox;
}

function rowBadge(build) {
  const badge = document.createElement("span");
  if (build.defekt) {
    badge.className = "model-badge defekt";
    badge.textContent = t("ui.model.defekt");
    badge.title = ((build.defekt.gruende) || []).join("; ");
    return badge;
  }
  const route = String(build.weg || "strata");
  if (build.installiert) {
    badge.className = "model-badge installiert";
    badge.textContent = route === "alt" ? t("ui.model.still_works") : t("ui.model.installed");
    badge.title = build.installiert + (build.bytes ? " · " + gb(build.bytes) : "");
  } else if (build.gefunden) {
    badge.className = "model-badge gefunden";
    badge.textContent = t("ui.model.found_badge");
    badge.title = homePath(build.gefunden.ordner) + " · " + gb(build.gefunden.bytes);
  } else if (route === "datei") {
    badge.className = "model-badge nicht-vorhanden";
    badge.textContent = t("ui.model.weg_datei");
  } else if (route === "alt") {
    badge.className = "model-badge nicht-mehr";
    badge.textContent = t("ui.model.weg_alt");
  } else if (route === "strata_name") {
    badge.className = "model-badge nicht-vorhanden";
    badge.textContent = t("ui.model.weg_name");
    badge.title = t("ui.model.name_note");
  } else {
    badge.className = "model-badge nicht-vorhanden";
    badge.textContent = t("ui.model.not_installed");
  }
  return badge;
}

function foldableHead(head, body, arrow, open) {
  // heads fold by clicking them; the small arrow is the only visual, no button needed
  const label = () => {
    const closed = body.classList.contains("hidden");
    arrow.textContent = closed ? "▸" : "▾";
    head.title = t(closed ? "ui.family.show" : "ui.family.hide");
  };
  head.addEventListener("click", () => {
    body.classList.toggle("hidden");
    label();
  });
  if (!open) body.classList.add("hidden");
  label();
}

function familyCard(family) {
  const card = document.createElement("section");
  card.className = "card model-family";
  const rows = (family.bauten || []);
  const installed = rows.filter((b) => b.installiert).length;
  const broken = rows.filter((b) => b.defekt).length;
  // open when a model is installed, broken or found on disk — families without any model
  // (only the description texts) stay folded (27.12.2026, user)
  const open = installed > 0 || broken > 0 || rows.some((b) => b.gefunden) || rows.length <= 2;

  const head = document.createElement("div");
  head.className = "fam-kopf";
  const headText = document.createElement("span");
  headText.className = "kopf-text";
  const heading = document.createElement("h2");
  heading.textContent = family.titel;
  const arrow = document.createElement("span");
  arrow.className = "fam-pfeil";
  headText.appendChild(heading);
  headText.appendChild(arrow);
  head.appendChild(headText);
  if (installed || broken) {
    const count = document.createElement("span");
    count.className = "fam-zahl";
    const parts = [];
    if (installed) parts.push(t("ui.model.installed") + " " + installed);
    if (broken) parts.push(t("ui.model.defekt") + " " + broken);
    count.textContent = parts.join(" · ");
    head.appendChild(count);
  }
  card.appendChild(head);

  const body = document.createElement("div");
  body.className = "fam-inhalt";

  const brief = document.createElement("p");
  brief.className = "note";
  brief.textContent = [family.by, family.about].filter(Boolean).join(" — ");
  body.appendChild(brief);
  if ((family.hf || []).length) {
    const source = document.createElement("p");
    source.className = "note fam-hf";
    source.appendChild(document.createTextNode(t("ui.model.online") + ": "));
    family.hf.forEach((url, index) => {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = url.replace("https://huggingface.co/", "");
      source.appendChild(link);
      if (index + 1 < family.hf.length) source.appendChild(document.createTextNode(" · "));
    });
    body.appendChild(source);
  }
  const groups = new Map();
  for (const build of rows) {
    const maker = String(build.geber || "");
    if (!groups.has(maker)) groups.set(maker, []);
    groups.get(maker).push(build);
  }
  if (groups.size > 1 && [...groups.keys()].some(Boolean)) {
    for (const [maker, builds] of groups)
      body.appendChild(groupBlock(maker || String(family.by || family.titel), family, builds));
  } else {
    for (const build of rows) body.appendChild(modelRow(build, family));
  }
  card.appendChild(body);
  if (rows.length > 2) {
    head.classList.add("klappbar");
    foldableHead(head, body, arrow, open);
  } else {
    arrow.remove();
    if (!open) body.classList.add("hidden");
  }
  return card;
}

function groupBlock(maker, family, builds) {
  // one maker inside a family (Unsloth, Kujirachan, ISTA-DASLab …): a quiet section label,
  // foldable; a group with an installed, broken or found model opens by itself,
  // the rest starts folded
  const block = document.createElement("div");
  block.className = "fam-gruppe";
  const head = document.createElement("div");
  head.className = "fam-kopf gruppen-kopf";
  const headText = document.createElement("span");
  headText.className = "kopf-text";
  const title = document.createElement("h3");
  title.textContent = maker;
  const arrow = document.createElement("span");
  arrow.className = "fam-pfeil";
  headText.appendChild(title);
  headText.appendChild(arrow);
  head.appendChild(headText);
  const installed = builds.filter((b) => b.installiert).length;
  const broken = builds.filter((b) => b.defekt).length;
  const count = document.createElement("span");
  count.className = "fam-zahl";
  const parts = [String(builds.length)];
  if (installed) parts.push(t("ui.model.installed") + " " + installed);
  if (broken) parts.push(t("ui.model.defekt") + " " + broken);
  count.textContent = parts.join(" · ");
  head.appendChild(count);
  block.appendChild(head);
  const body = document.createElement("div");
  for (const build of builds) body.appendChild(modelRow(build, family));
  block.appendChild(body);
  const open = installed > 0 || broken > 0 || builds.some((b) => b.gefunden)
               || builds.length <= 2;
  if (builds.length > 2) {
    head.classList.add("klappbar");
    foldableHead(head, body, arrow, open);
  } else {
    arrow.remove();
    if (!open) body.classList.add("hidden");
  }
  return block;
}

function modelRow(build, family) {
  const row = document.createElement("div");
  row.className = "model-row";
  if (build.defekt) row.classList.add("defekt-zeile");
  const name = document.createElement("span");
  name.className = "model-size";
  name.textContent = build.size;
  row.appendChild(name);
  row.appendChild(rowBadge(build));
  const description = document.createElement("span");
  description.className = "model-about";
  description.textContent = build.about || "";
  description.title = build.about || "";
  row.appendChild(description);
  const sizes = document.createElement("span");
  sizes.className = "model-sizes";
  const figures = [];
  if (build.download_gb !== null && build.download_gb !== undefined)
    figures.push(t("ui.model.download", { zahl: number(build.download_gb) }));
  if (build.ram_gb !== null && build.ram_gb !== undefined)
    figures.push(t("ui.model.ram", { zahl: number(build.ram_gb) }));
  if (build.installiert && build.bytes) figures.push(t("ui.model.on_disk", { zahl: gb(build.bytes) }));
  else if (build.gefunden && build.gefunden.bytes)
    figures.push(t("ui.model.on_disk", { zahl: gb(build.gefunden.bytes) }));
  sizes.textContent = figures.join(" · ");
  row.appendChild(sizes);
  row.appendChild(rowButton(build, family, lastReport));
  return row;
}

function defektCard(report) {
  const broken = report.defekt || [];
  if (!broken.length) return null;
  const card = document.createElement("section");
  card.className = "card model-family defekt-card";
  const heading = document.createElement("h2");
  heading.textContent = t("ui.defekt.title");
  card.appendChild(heading);
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = t("ui.defekt.note");
  card.appendChild(note);
  const running = Boolean(report.install.laufend);
  for (const entry of broken) {
    const row = document.createElement("div");
    row.className = "model-row";
    const name = document.createElement("span");
    name.className = "model-size";
    name.textContent = entry.modellname;
    row.appendChild(name);
    const reason = document.createElement("span");
    reason.className = "model-about";
    reason.textContent = (entry.gruende || []).concat(entry.teile || []).join(" · ");
    row.appendChild(reason);
    const buttons = document.createElement("span");
    buttons.className = "model-aktionen";
    const kannHeilen = Boolean(entry.pfad_reparat);
    const kannInstallieren = Boolean(entry.reparat);
    if (kannHeilen || kannInstallieren) {
      // one button, both functions: heal the configs first (nothing downloads), then the
      // setup run for the files that are really gone (29.12.2026, user: one button, not two)
      const repair = document.createElement("button");
      repair.className = "primary";
      repair.textContent = t("ui.defekt.repair");
      repair.disabled = running;
      repair.addEventListener("click", async () => {
        const groessen = entry.fehl_bytes
          ? "\n\n" + t("ui.defekt.ask_download", { download: gb(entry.fehl_bytes) }) : "";
        const frage = kannHeilen && !kannInstallieren
          ? t("ui.defekt.ask_pfad", { name: entry.modellname })
          : t("ui.defekt.ask", { name: entry.modellname }) + groessen;
        if (!window.confirm(frage)) return;
        repair.disabled = true;
        try {
          if (kannHeilen) {
            const answer = await ask("/api/models/repair", { method: "POST",
              headers: { "content-type": "application/json" },
              body: JSON.stringify({ modellname: entry.modellname }) });
            notice((answer.meldungen || []).join(" "));
          }
          if (kannInstallieren) {
            await modelStart(entry.reparat.familie, entry.reparat.modell, entry.modellname);
          }
        } catch (errors) { notice(errors.message); repair.disabled = false; }
        START_FILES = null;
        await redraw();
      });
      buttons.appendChild(repair);
    } else {
      const hint = document.createElement("span");
      hint.className = "model-sizes";
      hint.textContent = t("ui.defekt.no_repair");
      buttons.appendChild(hint);
    }
    const del = document.createElement("button");
    del.className = "secondary danger";
    del.textContent = t("ui.model.delete");
    del.addEventListener("click", async () => { await modelDelete(entry.modellname); });
    buttons.appendChild(checkButton(entry.modellname));
    const status = statusChip(entry.modellname);
    if (status) buttons.appendChild(status);
    buttons.appendChild(del);
    row.appendChild(buttons);
    card.appendChild(row);
  }
  return card;
}

function foundCard(report) {
  // model files that stand in the user's chosen folders but have no install record yet.
  // Only catalog models count: a file the catalog doesn't lead (family empty) is a foreign
  // file that only happens to sit in the same folder — ComfyUI models like Qwen-Image/flux —
  // and is not a Strata build, so it stays out of the list entirely (30.12.2026, user:
  // ignore everything that is not in the catalog).
  const foundList = (report.funde || []).filter((f) => !f.installiert && f.familie);
  if (!foundList.length) return null;
  const card = document.createElement("section");
  card.className = "card model-family";
  const heading = document.createElement("h2");
  heading.textContent = t("ui.model.found_title");
  card.appendChild(heading);
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = t("ui.model.found_note");
  card.appendChild(note);
  const running = Boolean(report.install.laufend);
  for (const entry of foundList) {
    const row = document.createElement("div");
    row.className = "model-row";
    const name = document.createElement("span");
    name.className = "model-size";
    name.textContent = entry.stamm;
    row.appendChild(name);
    const badge = document.createElement("span");
    badge.className = "model-badge gefunden";
    badge.textContent = t("ui.model.found_badge");
    badge.title = (report.modell_ordner || []).join(" · ");
    row.appendChild(badge);
    const description = document.createElement("span");
    description.className = "model-about";
    description.textContent = homePath(entry.ordner);
    description.title = (entry.dateien || []).map(homePath).join("\n");
    row.appendChild(description);
    const sizes = document.createElement("span");
    sizes.className = "model-sizes";
    let figures = gb(entry.bytes);
    if ((entry.dateien || []).length > 1) figures += " · " + String(entry.dateien.length);
    sizes.textContent = figures;
    row.appendChild(sizes);
    const actions = document.createElement("span");
    actions.className = "model-aktionen";
    const setup = document.createElement("button");
    setup.className = "primary gruen";
    setup.textContent = t("ui.model.setup");
    setup.title = entry.ordner;
    setup.disabled = running;
    setup.addEventListener("click", async () => {
      await modelSetup(entry.ordner, entry.familie, entry.modell, entry.stamm);
    });
    actions.appendChild(setup);
    row.appendChild(actions);
    card.appendChild(row);
  }
  return card;
}

function folderRender(report) {
  // the chosen folders: one more per click on the green button, each removable
  const holder = $("folder-list");
  holder.replaceChildren();
  for (const folder of report.modell_ordner || []) {
    const pill = document.createElement("span");
    pill.className = "folder-pille";
    const label = document.createElement("span");
    label.textContent = folder;
    label.title = folder;
    pill.appendChild(label);
    const remove = document.createElement("button");
    remove.className = "secondary danger";
    remove.textContent = t("ui.model.folder_remove");
    remove.addEventListener("click", async () => {
      try {
        await ask("/api/models/folders", { method: "POST",
          body: JSON.stringify({ aktion: "entfernen", pfad: folder }) });
        await redraw();
      } catch (errors) { notice(errors.message); }
    });
    pill.appendChild(remove);
    holder.appendChild(pill);
  }
  if (report.scan_uebersprungen) {
    const warn = document.createElement("span");
    warn.className = "note";
    warn.textContent = t("ui.model.scan_skipped");
    holder.appendChild(warn);
  }
}

function render(report) {
  lastReport = report;
  HOME_PATH = String(report.heim || HOME_PATH);
  downloadChipRender(report);
  installCardRender(report);
  folderRender(report);
  $("free-space").textContent = report.freier_platz
    ? t("ui.model.free", { zahl: gb(report.freier_platz) }) : "";
  const holder = $("familien");
  holder.replaceChildren();
  for (const family of report.familien || []) holder.appendChild(familyCard(family));
  if ((report.defekt || []).some((e) => e.pfad_reparat)) $("repair-all").classList.remove("hidden");
  else $("repair-all").classList.add("hidden");
  const found = foundCard(report);
  if (found) holder.appendChild(found);
  const broken = defektCard(report);
  if (broken) holder.appendChild(broken);
  if ((report.andere || []).length) {
    const card = document.createElement("section");
    card.className = "card model-family";
    const heading = document.createElement("h2");
    heading.textContent = t("ui.model.other_title");
    card.appendChild(heading);
    for (const record of report.andere) {
      const row = document.createElement("div");
      row.className = "model-row";
      const name = document.createElement("span");
      name.className = "model-size";
      name.textContent = record.modellname;
      row.appendChild(name);
      const badge = document.createElement("span");
      badge.className = "model-badge installiert";
      badge.textContent = t("ui.model.still_installed");
      row.appendChild(badge);
      const blank = document.createElement("span");   // the description column stays empty here
      blank.className = "model-about";
      row.appendChild(blank);
      const sizes = document.createElement("span");
      sizes.className = "model-sizes";
      sizes.textContent = gb(record.gesamt_bytes);
      if (record.fehlend) sizes.textContent += " · " + t("ui.model.missing", { zahl: record.fehlend });
      row.appendChild(sizes);
      const actions = document.createElement("span");
      actions.className = "model-aktionen";
      actions.appendChild(checkButton(record.modellname));
      const start = document.createElement("span");
      start.className = "model-start";
      start.dataset.modell = String(record.modellname);
      actions.appendChild(start);
      const del = document.createElement("button");
      del.className = "secondary danger";
      del.textContent = t("ui.model.delete");
      del.addEventListener("click", async () => { await modelDelete(record.modellname); });
      actions.appendChild(del);
      row.appendChild(actions);
      card.appendChild(row);
    }
    holder.appendChild(card);
  }
  // the start fields fill from the helper's list, fetched after the first render
  startFieldsFill();
  if (!START_FILES) startFilesLoad();
}

async function redraw() {
  try {
    render(await ask("/api/models"));
  } catch (errors) {
    notice(t("ui.models.load_failed", { grund: errors.message }));
  }
}

// --------------------------------------------------------------------- start files (27.12.2026)
// Installed models carry a Start button; when a model has more than one start file, the row
// also shows a dropdown of them — the same files the options page lists, only the ones that
// belong to this model. The helper answers in one call after the page has rendered, so the
// page itself keeps answering in seconds (user).

let START_FILES = null;   // payload keys: {modelle: name -> files, dienende: serving names}

async function startFilesLoad() {
  try {
    START_FILES = await ask("/api/models/startdateien");
  } catch (errors) {
    START_FILES = START_FILES || { modelle: {}, dienende: [] };
  }
  startFieldsFill();
}

function startFieldsFill() {
  for (const field of document.querySelectorAll(".model-start")) startFieldFill(field);
}

function startFieldFill(field) {
  field.replaceChildren();
  const name = field.dataset.modell;
  if (!START_FILES) {
    const note = document.createElement("span");
    note.className = "note";
    note.textContent = t("ui.model.start.loading");
    field.appendChild(note);
    return;
  }
  if ((START_FILES.dienende || []).includes(name)) {
    const chip = document.createElement("span");
    chip.className = "model-badge installiert";
    chip.textContent = t("ui.model.serving");
    field.appendChild(chip);
  }
  const files = (START_FILES.modelle || {})[name] || [];
  if (!files.length) {
    const note = document.createElement("span");
    note.className = "note";
    note.textContent = t("ui.model.start.no_file");
    field.appendChild(note);
    return;
  }
  let select = null;
  if (files.length > 1) {
    // more than one start file: the running one is preselected, the others follow
    select = document.createElement("select");
    for (const file of files) {
      const option = document.createElement("option");
      option.value = file.pfad;
      option.textContent = file.anzeige + (file.laeuft ? " · " + t("ui.model.serving") : "");
      option.title = file.pfad;
      if (file.laeuft) option.selected = true;
      select.appendChild(option);
    }
    field.appendChild(select);
  }
  const button = document.createElement("button");
  button.className = "primary gruen";
  button.textContent = t("ui.model.start");
  button.disabled = Boolean(lastReport && lastReport.install && lastReport.install.laufend);
  button.title = files.length > 1 ? t("ui.model.start.title") : files[0].pfad;
  button.addEventListener("click", async () => {
    const path = select ? select.value : files[0].pfad;
    const file = String(path).split("/").pop();
    if (!window.confirm(t("ui.model.start.ask", { titel: name, datei: file }))) return;
    button.disabled = true;
    button.textContent = t("ui.model.start.starts");
    try {
      await ask("/api/models/start", { method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ modellname: name, pfad: path }) });
      notice(t("ui.model.start.done", { titel: name }));
    } catch (errors) {
      notice(errors.message);
    }
    await startFilesLoad();
  });
  field.appendChild(button);
}

// When an install/repair run finishes, the check card and the row chip still hold the report
// from before the run — the run just changed the model, so the stale "main file missing or
// foreign" line would sit there looking unfinished (29.12.2026, user: the page never updates
// after a repair/download). Re-check the model the card shows and light the chip anew.
async function installFinishedRefresh() {
  const field = document.getElementById("modell-check");
  if (!field || field.hidden || !checkCardModell) return;
  const name = checkCardModell;
  delete lastBefund[name];
  let report;
  try {
    report = await ask("/api/models/check", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ modellname: name }) });
  } catch (errors) { return; }
  modelCheckShow(report);
  for (const old of document.querySelectorAll("[data-chip]")) {
    if (old.dataset.chip !== name) continue;
    const fresh = statusChip(name);
    if (fresh) old.replaceWith(fresh);
  }
}

function pollSet() {
  if (poller) return;
  poller = setInterval(async () => {
    await redraw();
    if (!(lastReport && lastReport.install && lastReport.install.laufend)) {
      clearInterval(poller);
      poller = null;
      await startFilesLoad();   // the run wrote new start files: show them
      await installFinishedRefresh();   // the run healed the model: drop the stale check card
    }
  }, 2000);
}

$("install-abort").addEventListener("click", () => {
  // collapse the log, do not delete it — the user opens it when they want the detail
  // (29.12.2026, user: shrink it, do not leave it standing there)
  logZeigt = !logZeigt;
  $("install-log").classList.toggle("hidden", !logZeigt);
  $("install-abort").textContent = t(logZeigt ? "ui.install.hide_log" : "ui.install.log_show");
});

$("refresh").addEventListener("click", async () => {
  $("refresh").disabled = true;
  try {
    await ask("/api/models/refresh", { method: "POST", body: "{}" });
    START_FILES = null;
    for (const key of Object.keys(lastBefund)) delete lastBefund[key];
    await redraw();
    notice("");
    autoCheck();
    layoutLoad();
  } catch (errors) { notice(errors.message); }
  $("refresh").disabled = false;
});

$("repair-all").addEventListener("click", async () => {
  if (!window.confirm(t("ui.defekt.repair_all_ask"))) return;
  $("repair-all").disabled = true;
  try {
    const answer = await ask("/api/models/repair_all", { method: "POST",
      headers: { "content-type": "application/json" }, body: "{}" });
    notice((answer.modelle || []).map((e) =>
      `${e.modellname}: ${(e.meldungen || []).join(" ")}`).join("; "));
    START_FILES = null;
    await redraw();
  } catch (errors) { notice(errors.message); }
  $("repair-all").disabled = false;
});

$("folder-add").addEventListener("click", async () => {
  // every click opens the system's folder window once; the choice is added to the list
  $("folder-add").disabled = true;
  try {
    await ask("/api/models/folders", { method: "POST",
      body: JSON.stringify({ aktion: "waehlen" }) });
    await redraw();
    notice("");
    autoCheck();
    layoutLoad();
  } catch (errors) { notice(errors.message); }
  $("folder-add").disabled = false;
});

lexiconLoad().then(async () => {
  pageTextsAdjust();
  await redraw();
  if (lastReport && lastReport.install && lastReport.install.laufend) pollSet();
  autoCheck();
  layoutLoad();
  const fertig = sessionStorage.getItem("layout-done");
  if (fertig !== null) {
    sessionStorage.removeItem("layout-done");
    notice(t("ui.layout.done", { zahl: fertig }));
  }
});
