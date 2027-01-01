"use strict";

const state = { beginning: {}, config: null, options: [], basket: new Map(), measurePlan: new Map(),
                  vorlagen: [], vorlagenInfo: null, vorlagenHinweis: "",
                  port: null, key: null };

// Jede Config-Aktion bekommt eine eigene Folge: geht eine ältere Anfrage zu spät ein, darf sie die
// gerade geöffnete Config nicht mehr überschreiben (21.12.2026: die erste Config der Liste gewann).
let configLoadSequence = 0;

const $ = (id) => document.getElementById(id);
const text = (value) => (value === null || value === undefined || value === "" ? "—" : String(value));

// Ein Pfad im Haus dieses Rechners wird als `~/.…` gezeigt, nicht mit dem ganzen Haus davor:
// `~` ist auf jedem System dasselbe Haus, der ganze Pfad aber nur auf diesem. Der Helfer sagt
// das Haus in `heim`; geschrieben wird in den Dateien weiter der ganze Pfad — Strata und die
// Engine lesen `args`, `cwd` und `vision.exe` wortwörtlich (strata_control: serve/server.py
// `args = list(cfg["args"])`, drafting.py `Path(cfg.get("cwd") or ".")`, kein expanduser).
function hausKurz(wert) {
  if (wert === null || wert === undefined) return "";
  const heim = String(state.beginning.heim || "");
  const zeichen = String(wert);
  return heim && zeichen.startsWith(heim + "/") ? "~" + zeichen.slice(heim.length) : zeichen;
}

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

async function frage(path, option = {}) {
  const answer = await fetch(path, option);
  const payload = await answer.json().catch(() => ({ fehler: t("ui.notice.no_answer") }));
  if (!answer.ok || payload.fehler) throw new Error(payload.fehler || ("HTTP " + answer.status));
  return payload;
}

function notice(message) {
  const field = $("result");
  if (field) { field.classList.remove("hidden"); field.textContent = message; }
  const steck = $("profile");
  if (steck) steck.innerHTML = `<span style="color:var(--up)">${message}</span>`;
  const options = $("options");
  if (options) options.innerHTML = "";
}

async function send(path, payload) {
  return frage(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(payload) });
}

// --------------------------------------------------------------------------- die feste Leiste

// Die Leiste oben (Konfiguration, Modell-Anzeige, Spaltenköpfe) bleibt stehen. Der Spaltenkopf
// klebt direkt unter ihr, deshalb wird ihre Höhe gemessen und als Variable gesetzt.
function barHeightAdjust() {
  const bar = $("bar");
  if (!bar) return;
  document.documentElement.style.setProperty("--bar-height", bar.offsetHeight + "px");
}

if (typeof ResizeObserver === "function") {
  const watch = () => {
    const bar = $("bar");
    if (bar) new ResizeObserver(barHeightAdjust).observe(bar);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", watch);
  else watch();
}
window.addEventListener("resize", barHeightAdjust);

// --------------------------------------------------------------------------- Anfang

async function beginningLoad() {
  if (location.protocol === "file:") {
    notice(t("ui.notice.helper_needed"));
    return;
  }
  try {
    state.beginning = await frage("/api/beginning");
  } catch (errors) {
    notice(t("ui.notice.helper_answer_not", { grund: errors.message }));
    return;
  }
  configChoiceBuild();
  const groups = $("group");
  groups.innerHTML = `<option value="">${t("ui.group.all")}</option>`;
  for (const g of state.beginning.gruppen) {
    const option = document.createElement("option");
    option.value = g.id;
    option.textContent = g.titel;
    groups.append(option);
  }
  $("rounds").value = state.beginning.runden_vorgabe || 5;
  runShow(state.beginning.laufende);
  sweepShow(state.beginning.sweep);
  const configs = state.beginning.configs || [];
  const pendingPath = (state.beginning.laufende || []).find((l) => l.config)?.config;
  const zuletzt = localStorage.getItem("strata.config.last");
  const first = configs.find((k) => k.pfad === pendingPath) ||
                configs.find((k) => k.pfad === zuletzt) ||
                configs.find((k) => k.laeuft) || configs[0];
  if (first) await configOpen(first.pfad);
}

// Eine Zeile pro Konfiguration im Dropdown: der Anzeiname aus Strata, die Familie als Gruppenkopf,
// im Tooltip die Dateien, die zu dieser einen Konfiguration gehören. Was keine Lauf-Config hat,
// ist nicht anwählbar — ohne sie kann der Tuner nichts schreiben.
// Das Dropdown zeigt, was die Seite bearbeitet: fehlt für die geladene Datei ein Eintrag, wird er
// nachgebaut. Ein stilles Behalten des alten Eintrags wäre die falsche Config, die dann gespeichert
// wird (24.12.2026: eine gewählte Datei von einem anderen Laufwerk hatte keinen Eintrag).
function configChoiceSelect(path) {
  const choice = $("config");
  const direct = [...choice.options].find((option) => option.value === path);
  if (direct) { choice.value = path; return direct; }
  const eintrag = (state.beginning.configs || []).find((k) => k.pfad === path);
  if (eintrag) {
    configChoiceBuild();
    const again = [...choice.options].find((option) => option.value === path);
    if (again) { choice.value = path; return again; }
  }
  const option = configOptionBuild(eintrag || {
    pfad: path, anzeige: String(path).split("/").pop(), schreibbar: true,
  });
  choice.append(option);
  choice.value = path;
  return option;
}

function configChoiceBuild() {  const choice = $("config");
  choice.innerHTML = "";
  const all = state.beginning.configs || [];
  // Das zuletzt geöffnete Modell steht ganz oben: man sieht die Seite, die man gerade
  // bearbeitet hat, zuerst — nicht die erste Config der Liste (Benutzer, 28.12.2026).
  const zuletzt = all.find((k) => k.pfad === localStorage.getItem("strata.config.last"));
  const groups = new Map();
  for (const k of all) {
    if (zuletzt && k.pfad === zuletzt.pfad) continue;
    const caption = k.familie || t("ui.config_without_family");
    if (!groups.has(caption)) groups.set(caption, []);
    groups.get(caption).push(k);
  }
  if (zuletzt) {
    const block = document.createElement("optgroup");
    block.label = t("ui.config.group_last");
    block.append(configOptionBuild(zuletzt));
    choice.append(block);
  }
  for (const [caption, configs] of [...groups].sort((a, b) => a[0].localeCompare(b[0]))) {
    const block = document.createElement("optgroup");
    block.label = caption;
    for (const k of configs) block.append(configOptionBuild(k));
    choice.append(block);
  }
}

function configOptionBuild(k) {
  const option = document.createElement("option");
  option.value = k.pfad;
  const extra = [];
  // Der Modellname bringt die Genauigkeit und den Modellzweig mit — der Anzeiname allein
  // heißt bei mehreren Familien gleich („UD-Q6_K_XL 128K" ist Qwen3.6 oder Qwen4).
  if (k.modell && k.modell !== k.anzeige) extra.push(k.modell);
  // Der Port steht nicht mehr als eigener Punkt in der Liste: was hier nicht läuft, läuft auf
  // keinem Port, und bei mehreren Konfigurationen auf demselben Port sagt der Konfliktblick mehr
  // als die Zahl, die ohnehin alle nennen. Für einen laufenden Server ist der Port die Adresse.
  if (k.laeuft) extra.push(t("ui.config.running_on", { port: k.port }));
  if (k.art === "run") extra.push(t("ui.config.not_saved"));
  if (k.art === "modell") extra.push(t("ui.config.model_without_start"));
  if (k.art === "zusatz") extra.push(t("ui.config.added"));
  // Eine fehlende Engine soll in der Liste stehen, bevor jemand prüft: die Config ist da, aber
  // ihre Engine liegt nicht auf diesem Rechner.
  if (k.engine_da === false) {
    extra.push(k.engine_form ? t("ui.config.engine_missing", { name: k.engine_form })
                             : t("ui.config.engine_missing_nameless"));
  }
  if (!k.schreibbar) extra.push(t("ui.config.not_loadable"));
  option.textContent = [k.anzeige, ...extra].filter(Boolean).join(" · ");
  option.title = [k.hinweis,
    k.port ? t("ui.config.port_on", { port: k.port }) : "",
    ...(k.tuning && k.tuning.name
      ? [t("ui.config.tuning", { name: k.tuning.name, seit: k.tuning.seit || "" })] : []),
    ...Object.entries(k.dateien || {}).map(([rolle, path]) => rolle + ": " + String(path).split("/").pop()),
  ].filter(Boolean).join("\n");
  if (!k.schreibbar) option.disabled = true;
  return option;
}

function runShow(pending, modelLabel) {
  const field = $("run");
  if (!pending || !pending.length) {
    field.textContent = t("ui.run.nothing");
    field.classList.remove("active");
    state.port = null;
    return;
  }
  const l = pending[0];
  // Der laufende Server nennt seine Config-Datei. Die geöffnete Config darf hier nicht als laufende
  // Config ausgegeben werden: mehrere Configs teilen sich denselben Port, und die geöffnete muss nicht
  // diejenige sein, die gerade lädt.
  const opened = state.config?.pfad || "";
  const passend = l.config ? (!opened || l.config === opened)
                           : (!opened || !modelLabel || modelLabel === l.name);
  const entry = (state.beginning.configs || []).find((k) => k.pfad === l.config || k.slug === l.profile);
  const name = entry?.anzeige || l.profile || l.name || `Port ${l.port}`;
  field.textContent = `${name} · ${l.state} · Port ${l.port}` + (passend ? "" : " " + t("ui.run.opened_running_not"));
  field.classList.add("active");
  state.port = passend ? l.port : null;
}

// --------------------------------------------------------------------------- Config öffnen

// Der Messplan gehört zur Config und liegt beim Helfer (daten/merke/): ohne das wäre nach einem
// Neuladen der Seite alles weg, was eingetragen ist — und niemand kann sich 90 Werte merken.
async function planLoad(path) {
  try {
    const answer = await frage("/api/plan?pfad=" + encodeURIComponent(path));
    const plan = answer.plan || {};
    // Ein gespeicherter Plan darf nicht entscheiden, was übernommen werden kann: die Option
    // sagt das heute. Sonst bleibt ein alter Stand (20.12.2026: uebernehmbar false für die
    // „sofort"-Optionen) für immer in den Einträgen stehen.
    // Der Schlüssel heißt seit der Englischen Umbenennung „werte“; ein gespeicherter Plan von
    // 22.–23.12.2026 kann ihn noch als „values“ enthalten (Fehler in merke, repariert).
    const entries = (entry) => {
      delete entry.uebernehmbar;
      if (entry.werte === undefined && Array.isArray(entry.values)) {
        entry.werte = entry.values;
        delete entry.values;
      }
      return entry;
    };
    state.measurePlan = new Map(Object.entries(plan.messplan || {}).map(([k, v]) => [k, entries(v)]));
    // Ein gespeicherter Plan von vor dem 25.12.2026 konnte noch „bereiche“ mit Wertelisten
    // enthalten: die Werte wandern in den Plan, mehr als zehn pro Option sind nicht vorgesehen.
    for (const [name, bereich] of Object.entries(plan.bereiche || {})) {
      const eintrag = entries(bereich);
      if (state.measurePlan.has(name)) continue;
      if (eintrag.text !== undefined) {
        eintrag.werte = String(eintrag.text).split(/[;\n]+/).map((w) => w.trim()).filter((w) => w);
        delete eintrag.text;
      } else if (eintrag.von !== undefined) {
        continue;                       // ein alter Bereich ohne Werteliste: neu ankreuzen statt schätzen
      }
      delete eintrag.von; delete eintrag.bis; delete eintrag.schritte;
      if ((eintrag.werte || []).length) state.measurePlan.set(name, eintrag);
    }
    if (!state.basket.size) state.basket = new Map(Object.entries(plan.korb || {}));
  } catch (errors) {
    // Ein leerer Plan ist der Normalfall; die Fehlermeldung bringt sonst nur durcheinander.
  }
}

let safe = null;
function planSecure() {
  if (!state.config || !state.config.pfad) return;
  if (safe) clearTimeout(safe);
  safe = setTimeout(async () => {
    try {
      await send("/api/plan", { pfad: state.config.pfad, plan: {
        messplan: Object.fromEntries(state.measurePlan),
        korb: Object.fromEntries(state.basket),
      } });
    } catch (errors) {
      // Beim nächsten Öffnen der Seite steht der Plan wieder; hier nicht stören.
    }
  }, 400);
}

async function configOpen(path) {
  if (!path) { notice(t("ui.config_first_choose")); return; }
  // Die zuletzt geöffnete Config prägt die Reihenfolge im Dropdown (Benutzer, 28.12.2026).
  localStorage.setItem("strata.config.last", path);
  const sequence = ++configLoadSequence;
  configChoiceSelect(path);
  let payload;
  try {
    payload = await frage("/api/config?pfad=" + encodeURIComponent(path));
  } catch (errors) {
    if (sequence === configLoadSequence) notice(t("ui.config_loads_not", { grund: errors.message }));
    return;
  }
  if (sequence !== configLoadSequence) return;
  const ziel = payload.pfad || path;
  if (ziel !== path) {
    // Der Helfer hat eine andere Datei geladen: eine Datei ohne args (Serving-Profil und
    // desgleichen) zeigt die Startdatei derselben Konfiguration. Das Dropdown muß das mitmachen,
    // sonst zeigt es eine andere Config an, als die Seite bearbeitet.
    configChoiceSelect(ziel);
    localStorage.setItem("strata.config.last", ziel);
    if (payload.hinweis) notice(payload.hinweis);
  }
  if (state.config && state.config.pfad !== ziel) {
    // Andere Config = andere Optionen: der Messplan passt dann nicht mehr.
    state.measurePlan.clear();
  }
  state.config = payload;
  // "show only changeable options" starts on for every config and family: a row this
  // engine cannot change should not stand in a long list (2026-12-31: until now the box
  // was only pre-activated for the q36 family, every other model showed all rows).
  $("only-possible").checked = true;
  autoOptionsLoad(ziel, sequence);
  auswertungLoad(ziel);
  state.options = payload.optionen;
  state.basket.clear();
  runShow(payload.laufende, (payload.config || {}).model_name);
  await planLoad(ziel);
  if (sequence !== configLoadSequence) return;

  const e = payload.engine;
  $("profile").innerHTML = [
    [t("ui.profile.model"), payload.config.model_name || payload.config.model || "—"],
    // Die Engine ist die erste Frage jeder Config: fehlt sie, steht das hier und nicht irgendwo
    // im Prüfbericht unten.
    [t("ui.profile.engine"), e.version || (e.pfad === "" ? t("ui.engine.not_here") : "—")],
    [t("ui.profile.family"), e.familie === "dsv41" ? t("ui.profile.family_deepseek") : t("ui.profile.family_qwen")],
    [t("ui.profile.backend"), e.backend || t("ui.profile.unknown")],
    [t("ui.profile.cards"), payload.karten],
    [t("ui.profile.port"), payload.config.port || "—"],
    [t("ui.profile.pictures"), e.vision_programm ? t("ui.yes") : t("ui.no")],
  ].map(([k, v]) => `<span>${k}: <b>${text(v)}</b></span>`).join("");

  optionsShow();
  planShow();
  bodyShow();
  $("path").value = hausKurz(payload.pfad);
  // Gleich beim Laden nachsehen, was am Start hindert: eine fehlende Engine soll da stehen,
  // wo die Config geöffnet wird, und nicht erst nach zwei Klicks. Derselbe Bericht wie unten.
  configCheck();
}

const CLASSES_ORDER = ["live", "server", "engine", "request"];

// Was in der Spalte „Vorgabe" steht: der Wert aus dem Katalog, bei Schaltern die Regel „ohne
// Angabe aus“, und „nicht belegt“, wenn Strata an keiner Stelle einen Wert nennt.
function defaultText(opt) {
  if (opt.standard) return opt.standard;
  if (opt.typ === "bool") return t("ui.default.off");
  return t("ui.default.not_busy");
}

function valuesPossible(opt) {
  if (opt.typ === "bool") return t("ui.values.on_off");
  if (opt.typ === "auto_int") return t("ui.values.auto_number");
  if (opt.typ === "reasoning") return opt.werte.join(" · ") + " " + t("ui.values.reasoning_number");
  const nummerisch = opt.typ === "int" || opt.typ === "number";
  if (opt.werte && opt.werte.length && !nummerisch) return opt.werte.join(" · ");
  const limit = rangeText(opt);
  if (nummerisch) {
    const tips = opt.werte && opt.werte.length ? t("ui.values.tips", { werte: opt.werte.join(" · ") }) : "";
    if (tips && limit) return `${tips} · ${limit}`;
    return tips || limit || t("ui.values.from_hand");
  }
  if (limit) return limit;
  if (opt.typ === "path") return t("ui.values.path");
  if (opt.typ === "path_list") return t("ui.values.path_list");
  if (opt.typ === "text") return t("ui.values.text");
  if (opt.typ === "int" || opt.typ === "number") return t("ui.values.range_unknown");
  return "";
}

// Was die Spalte „möglich" über den Zahlenbereich sagt: die harte Grenze der Engine, dazu die
// Prüfung, die Strata selbst anstellt, und der Messvorschlag des Tuners.
function rangeText(opt) {
  let reason = "";
  if (opt.min !== null && opt.max !== null) reason = t("ui.range.from_to", { von: opt.min, bis: opt.max });
  else if (opt.min !== null) reason = t("ui.range.from", { von: opt.min });
  else if (opt.max !== null) reason = t("ui.range.to", { bis: opt.max });
  if (!reason && !(opt.vorschlag && opt.vorschlag.length === 2)) return "";
  const parts = [reason || t("ui.range.none")];
  if (opt.regel) parts.push(t("ui.range.strata_check", { regel: opt.regel }));
  if (opt.vorschlag && opt.vorschlag.length === 2) {
    parts.push(t("ui.range.measure_tip", { von: opt.vorschlag[0], bis: opt.vorschlag[1] }));
  }
  return parts.join(" · ");
}

function optionsShow() {
  const groupFilter = $("group").value;
  const onlyPossible = $("only-possible").checked;
  const alsoDiagnosis = $("also-diagnosis").checked;
  const onlySpeed = $("only-speed").checked;
  // Die Suche nennt nur die Optionsnamen: Beschreibungen mitzusuchen verwischt sonst die Gruppen.
  const suche = String(($("option-suche") || {}).value || "").trim().toLowerCase();
  const container = $("options");
  container.innerHTML = "";
  let visible = 0;

  const groupsTitle = {};
  for (const g of state.beginning.gruppen) groupsTitle[g.id] = g.titel;

  const present = new Set(state.options.map((z) => z.opt.klasse));
  const cssClasses = CLASSES_ORDER.filter((k) => present.has(k));
  cssClasses.push(...[...present].filter((k) => !cssClasses.includes(k)));

  for (const cssClass of cssClasses) {
    container.append(trenner(t("ui.class." + cssClass), "class " + cssClass, "class-name"));
    const inClass = state.options.filter((z) => z.opt.klasse === cssClass);
    const groups = new Set(inClass.map((z) => z.opt.gruppe));
    const groupsOrder = state.beginning.gruppen.map((g) => g.id).filter((g) => groups.has(g));
    groupsOrder.push(...[...groups].filter((g) => !groupsOrder.includes(g)));

    for (const groupId of groupsOrder) {
      if (groupFilter && groupId !== groupFilter) continue;
      if (!alsoDiagnosis && groupId === "developer") continue;
      const lines = inClass.filter((z) => z.opt.gruppe === groupId)
        .filter((z) => !onlySpeed || z.opt.tempo)
        .filter((z) => !suche || String(z.opt.name).toLowerCase().includes(suche));
      const viable = lines.filter((z) => z.urteil.anwendbar)
        .sort((a, b) => a.opt.name.localeCompare(b.opt.name));
      const notViable = lines.filter((z) => !z.urteil.anwendbar)
        .sort((a, b) => a.opt.name.localeCompare(b.opt.name));
      const shown = onlyPossible ? viable : [...viable, ...notViable];
      if (!shown.length) continue;
      container.append(trenner(groupsTitle[groupId] || groupId, "group", "group"));
      for (const line of shown) { container.append(lineBuild(line)); visible += 1; }
    }
  }
  // Beside the search field: how many option rows the current filters leave visible.
  const counter = $("option-count");
  if (counter) counter.textContent = visible === 1 ? t("ui.option_count_one")
                  : visible ? t("ui.option_count", {anzahl: visible}) : "";
  if (!visible && !state.vorlagen.some((vorlage) => istPaket(vorlage))) {
    container.innerHTML = `<p class="empty">${t("ui.no_option")}</p>`;
  }
  // Strata-Vorschläge: Pakete und Optionen, die Strata selbst misst, erscheinen als Zeilen
  // in der Liste — mit Bench-Häkchen; ein Klick setzt das ganze Paket in den Messplan.
  const vorschlagsZeilen = state.vorlagen.filter((vorlage) => istPaket(vorlage) &&
    ((vorlage.etikett || "") + " " + (vorlage.id || "") + " " +
     (vorlage.aenderungen || []).map((a) => a.name).join(" ")).toLowerCase().includes(suche));
  if (vorschlagsZeilen.length) {
    container.append(trenner(t("ui.bench.vorschlaege"), "group", "group"));
    for (const vorlage of vorschlagsZeilen) container.append(vorschlagZeile(vorlage));
  }
}

function trenner(caption, classNames, art) {
  const nodes = document.createElement("div");
  nodes.className = "separator " + art;
  nodes.textContent = caption;
  return nodes;
}

function lineBuild(line) {
  const opt = line.opt, verdict = line.urteil;
  const nodes = document.createElement("div");
  nodes.className = "line" + (verdict.anwendbar ? "" : " not");

  const name = document.createElement("div");
  name.className = "name";
  name.textContent = opt.name;
  nodes.append(name);

  const tun = document.createElement("div");
  tun.className = "tun";
  const textNode = document.createElement("span");
  textNode.className = "explanation";
  textNode.textContent = opt.deutsch;
  tun.append(textNode);
  const possible = valuesPossible(opt);
  if (possible) {
    const values = document.createElement("small");
    values.className = "values";
    values.textContent = t("ui.possible", { werte: possible });
    tun.append(values);
  }
  if (opt.schalter) {
    const switchTag = document.createElement("small");
    switchTag.className = "switch";
    switchTag.textContent = t("ui.app_switch", { schalter: opt.schalter });
    tun.append(switchTag);
  }
  nodes.append(tun);

  const today = document.createElement("div");
  today.className = "today";
  if (line.aktuell === null || line.aktuell === undefined || line.aktuell === "") {
    if (opt.grundwert) {
      // Die Config nennt die Option nicht; was trotzdem zählt, nennt der Katalog mit der Quellstelle.
      today.innerHTML = `<span class="base">${t("ui.base_value")}</span><span class="score">${opt.grundwert}</span>`;
      today.title = t("ui.today.base_value_title", { herkunft: opt.herkunft || t("ui.today.base_value_no_source") });
    } else {
      today.textContent = "—";
      today.title = t("ui.today.nothing");
    }
  } else {
    today.textContent = display(line.aktuell);
    today.title = t("ui.today.config_holds");
  }
  nodes.append(today);

  const defaultValue = document.createElement("div");
  defaultValue.className = "default-value";
  defaultValue.textContent = defaultText(opt);
  const graenden = [];
  if (opt.regel) graenden.push(t("ui.default.check", { regel: opt.regel }));
  if (opt.herkunft) graenden.push(opt.herkunft);
  if (!opt.standard && opt.typ === "bool") graenden.push(t("ui.default.switch_off"));
  if (!opt.standard && opt.typ !== "bool") graenden.push(t("ui.default.nowhere"));
  graenden.push(t("ui.default.engine_does"));
  defaultValue.title = graenden.join(" — ");
  nodes.append(defaultValue);

  const newCell = document.createElement("div");
  newCell.className = "new-value";
  newCell.title = t("ui.new.title", { regel: opt.regel ? t("ui.default.check", { regel: opt.regel }) : "" });
  const input = verdict.anwendbar ? inputBuild(opt, line.aktuell) : null;
  if (input) newCell.append(input);
  // Die Grafikspeicher-Rückgabe ist eine Einzelaktion auf den laufenden Server: sie hängt an dieser
  // Zeile, weil sie ohne jeden Neustart passiert und sonst nirgends im Weg steht.
  if (opt.name === "--vram-elastic" && verdict.anwendbar && state.port) newCell.append(vramLineBuild());
  nodes.append(newCell);

  const cssClass = document.createElement("div");
  cssClass.className = "class-name " + opt.klasse;
  cssClass.textContent = t("ui.class.short." + opt.klasse);
  cssClass.title = state.beginning.klassen[opt.klasse] || "";
  nodes.append(cssClass);

  const verdictNode = document.createElement("div");
  verdictNode.className = "verdict";
  if (!verdict.anwendbar) verdictNode.innerHTML = `<span class="reason">${t("ui.verdict.works_not", { grund: verdict.grund })}</span>`;
  else if (verdict.warnung) verdictNode.innerHTML = `<span class="warn">${t("ui.verdict.note", { warnung: verdict.warnung })}</span>`;
  else {
    // Kein Vorwort und keine Klasse: die Spalte sagt je Option selbst, was sie mit den Antworten macht.
    const gemessen = ((scoreStand.daten || {}).optionen || []).find(o => o.name === opt.name);
    if (gemessen) {
      // Hier ist schon gemessen: das Mess-Urteil ersetzt den Katalogtext, der Katalog steht im Tooltip.
      const [klasse, wahltext] = scoreWahl(gemessen.status, gemessen.median);
      verdictNode.innerHTML = `<span class="score-chip ${klasse}">${text(wahltext)}</span>` +
        ` <small>${gemessen.median === null ? "—" : (gemessen.median > 0 ? "+" : "") + gemessen.median + " %"} · n=${gemessen.n}</small>`;
      verdictNode.title = [t("ui.score.tip.single", { n: gemessen.n, gut: gemessen.n_gut })];
    } else {
      verdictNode.innerHTML = `<span class="ok">${opt.ergebnis || answerText(opt.antwort)}</span>`;
      verdictNode.title = opt.ergebnis_lang || ((state.beginning.antwortklassen || {})[opt.antwort] || {}).text || "";
    }
  }
  nodes.append(verdictNode);

  // Die Bench-Box in der letzten Spalte: nur messbare Zeit-Optionen kommen in den Messplan.
  // Pfade (`--expert-profile`, `--draft-model`) sind im Benchmark wertlos — der Wert ist eine
  // Datei, keine Zahl — und Einstellungen wie `api_monitor` gehören nicht dazu (tempo-Flag).
  const bench = document.createElement("div");
  bench.className = "bench-cell";
  if (benchZulaessig(opt, verdict)) {
    const haekchen = document.createElement("input");
    haekchen.type = "checkbox";
    haekchen.className = "bench-haekchen";
    haekchen.dataset.name = opt.name;
    haekchen.checked = state.measurePlan.has(opt.name);
    haekchen.title = t("ui.column.bench.tip");
    haekchen.addEventListener("change", () => {
      if (haekchen.checked) planHinzufuegen(opt, line.aktuell);
      else state.measurePlan.delete(opt.name);
      planShow();
    });
    bench.append(haekchen);
  }
  nodes.append(bench);

  // The Basket column is the only direct config action in the option list. It is a checkbox
  // like Bench: ticking it adds the current input value, Apply remains the only write step.
  const basketCell = document.createElement("div");
  basketCell.className = "basket-cell";
  const basketCheckbox = basketHakchen(opt, verdict,
    () => input && input.basketWert ? input.basketWert() : "");
  if (basketCheckbox && input) {
    const feldMitEreignis = input.basketFeld || input;
    feldMitEreignis.addEventListener("change", () => {
      if (basketCheckbox.checked) basketWertUebernehmen(basketCheckbox, opt,
        () => input.basketWert ? input.basketWert() : "");
    });
  }
  if (basketCheckbox) basketCell.append(basketCheckbox);
  nodes.append(basketCell);
  return nodes;
}

function benchZulaessig(opt, verdict) {
  return verdict.anwendbar && opt.tempo && !["path", "path_list"].includes(opt.typ);
}

// Ein Häkchen setzt die Option in den Messplan — vorausgefüllt in der Reihenfolge:
// aktuelle Einstellung, sonst Vorgabe aus dem Katalog, sonst ein sinnvoller Vorschlag.
function planHinzufuegen(opt, current) {
  if (opt.typ === "bool") {
    const an = current === true || current === "an" || String(current).toLowerCase() === "true";
    const aus = current === false || current === "aus" || String(current).toLowerCase() === "false";
    if (an || aus) {
      state.measurePlan.set(opt.name, { name: opt.name, klasse: opt.klasse, typ: opt.typ,
                                        aktion: liveAction(opt), werte: an ? ["an"] : ["aus"] });
      return;
    }
  }
  const vorgabe = defaultValueValue(opt, current);
  let wert = vorgabe === null || vorgabe === undefined ? "" : String(vorgabe);
  if (wert === "" || wert === "null") {
    const vorschlag = werteVorschlaege(opt.name);
    if (vorschlag.length) wert = String(vorschlag[0]);
    else if (opt.werte && opt.werte.length) wert = String(opt.werte[0]);
  }
  state.measurePlan.set(opt.name, { name: opt.name, klasse: opt.klasse, typ: opt.typ,
                                    aktion: liveAction(opt), werte: wert === "" ? [] : [wert] });
}


function answerText(answer) {
  const cssClass = state.beginning.antwortklassen[answer];
  return cssClass ? cssClass.titel : answer;
}

// Die Schrittweite kommt aus dem Katalog, nicht aus einer Heuristik über min und max.
// Integer nutzt Schritt 1; jede Kommazahl hat ihre eigene, im Katalog eingetragene Schrittweite —
// ohne Eintrag gilt 0,01 (zwei Nachkommastellen, ein Pfeilklick = 0,01).
function stepSize(opt) {
  if (opt.schritt && opt.schritt !== "any") return String(opt.schritt);
  if (opt.typ === "int" || opt.typ === "auto_int") return "1";
  if (opt.typ === "reasoning") return "0.01";
  if (opt.typ === "number") return "0.01";
  return undefined;
}

// Die Felder der Spalte „Testwert“ sind mit der aktuellen Einstellung vorbelegt: man sieht, was
// gerade gilt, und in den Messplan kommt erst dann etwas, wenn der Wert tatsächlich geändert wird.
// nennt die Config nichts, gilt die Vorgabe der Engine — übernommen wird sie nur, wenn der Katalog
// sie als Zahl, als „an“/„aus“ oder als Wert der Liste angeben kann.
function defaultValueValue(opt, current) {
  if (current !== null && current !== undefined && current !== "") return current;
  const texts = [opt.grundwert, opt.standard].map((t) => String(t || "").trim()).filter((t) => t !== "");
  if (opt.typ === "bool") {
    for (const t of texts) if (t === "an" || t === "aus") return t;
    return "aus";              // wie die Spalte Vorgabe: ein Schalter, den die Engine not nennt, steht aus
  }
  if (opt.typ === "auto_int") {
    // Das Schlüsselwort bleibt Schlüsselwort: „auto“ rechnet die Engine selbst, eine Zahl nicht.
    for (const t of texts) if (/^auto$/i.test(t)) return "auto";
  }
  for (const t of texts) {
    if (opt.typ === "int" || opt.typ === "number" || opt.typ === "auto_int") {
      const number = t.match(/^(-?\d+(?:[.,]\d+)?)/);
      if (number) {
        const n = Number(number[1].replace(",", "."));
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

// Kommafeld: Textfeld mit Komma-Eingabe plus einem festen Pfeilstapel AUSSERHALB des Feldes —
// ein Klick (oder die Pfeiltaste) schreitet in der Katalog-Schrittweite, standardmäßig 0,01,
// also zwei Nachkommastellen, und bleibt in min/max. Der Stapel wächst mit der Feldhöhe und
// verrutscht beim Zoomen der Seite deshalb nicht. meldung(wert) übernimmt den neuen Wert.
function zahlFeldBau(opt, meldung, start) {
  const schritt = Number(stepSize(opt)) || 0.01;
  const frame = document.createElement("span");
  frame.className = "zahl-feld";
  const feld = document.createElement("input");
  feld.type = "text";
  feld.setAttribute("inputmode", "decimal");
  const deute = (text) => {
    const roh = String(text).trim();
    if (roh === "") return null;
    const zahl = Number(roh.replace(",", "."));
    return Number.isFinite(zahl) ? zahl : null;
  };
  const zeige = (zahl) => {
    const stellen = schritt >= 1 ? 0 : 2;
    const faktor = 10 ** stellen;
    return String(Math.round(zahl * faktor) / faktor).replace(".", ",");
  };
  const pfeil = (richtung) => {
    const grund = deute(feld.value);
    let neu = (grund !== null ? grund : 0) + richtung * schritt;
    if (opt.min !== null && opt.min !== undefined) neu = Math.max(Number(opt.min), neu);
    if (opt.max !== null && opt.max !== undefined) neu = Math.min(Number(opt.max), neu);
    feld.value = zeige(neu);
    meldung(feld.value);
  };
  const startZahl = deute(start);
  if (startZahl !== null) feld.value = zeige(startZahl);
  feld.dataset.name = opt.name;
  feld.addEventListener("change", () => {
    const zahl = deute(feld.value);
    if (zahl !== null) feld.value = zeige(zahl);
    meldung(feld.value === "" ? undefined : feld.value);
  });
  feld.addEventListener("keydown", (ereignis) => {
    if (ereignis.key !== "ArrowUp" && ereignis.key !== "ArrowDown") return;
    ereignis.preventDefault();
    pfeil(ereignis.key === "ArrowUp" ? 1 : -1);
  });
  frame.append(feld);
  const pfeile = document.createElement("span");
  pfeile.className = "zahl-pfeile";
  for (const [zeichen, richtung, schluessel] of [["▲", 1, "ui.input.arrow_up"],
                                                  ["▼", -1, "ui.input.arrow_down"]]) {
    const pfeilKnopf = document.createElement("button");
    pfeilKnopf.type = "button";
    pfeilKnopf.className = "zahl-pfeil";
    pfeilKnopf.textContent = zeichen;
    pfeilKnopf.title = t(schluessel) + t("ui.input.steps", { schritt: zeige(schritt) });
    // Wie ein nativer Spinner: ein Klick zählt einmal, gedrückthalten zählt nach kurzer
    // Verzögerung weiter und stopspt, sobald die Hand loslässt oder das Feld verlässt.
    let halte = null;
    const los = () => { if (halte !== null) { clearTimeout(halte); halte = null; } };
    const wieder = () => { pfeil(richtung); halte = setTimeout(wieder, 70); };
    pfeilKnopf.addEventListener("pointerdown", (ereignis) => {
      ereignis.preventDefault();
      pfeil(richtung);
      los();
      halte = setTimeout(wieder, 200);
    });
    for (const art of ["pointerup", "pointerleave", "pointercancel"]) {
      pfeilKnopf.addEventListener(art, los);
    }
    pfeile.append(pfeilKnopf);
  }
  frame.append(pfeile);
  return { frame, feld };
}

// Ein Baustück für alle Wertfelder: Optionsliste und Messplan bauen mit dieser Funktion
// dasselbe Format — Zahlenfeld mit festem Pfeilstapel, auto-Häkchen, Stufen-Dropdown mit
// Zahlenfeld, K/M-Kontextfeld, Werte-Dropdown, Textfeld. melden(wert) nimmt die Schalter
// true/false, das Schlüsselwort „auto", die Zeichenkette des Feldes und undefined für
// „ohne Angabe". Zurückkommt {container, feld, lesen}: der container gehört auf den
// Bildschirm, feld ist das bedienbare Element, lesen holt den jetzigen Wert.
function wertFeldBau(opt, start, melden, current) {
  const vorgabe = start === undefined ? null : start;
  if (opt.typ === "bool") {
    const field = document.createElement("select");
    field.innerHTML = `<option value="">${t("ui.input.without_statement")}</option>` +
      `<option value="an">${t("ui.input.on")}</option>` +
      `<option value="aus">${t("ui.input.off")}</option>`;
    const beforeValue = vorgabe;
    const before = beforeValue === null || beforeValue === undefined || beforeValue === "" ? ""
      : (basketValue({ typ: "bool" }, beforeValue) ? "an" : "aus");
    field.value = before;
    field.dataset.name = opt.name;
    field.title = t("ui.input.before_busy_current") +
                 (before ? ": " + display(before) : t("ui.input.default_column"));
    field.addEventListener("change", () =>
      melden(field.value === "an" ? true : field.value === "aus" ? false : undefined));
    return { container: field, feld: field,
             lesen: () => field.value === "an" ? true : field.value === "aus" ? false : "" };
  }
  if (opt.typ === "auto_int") {
    // Zahl oder Schlüsselwort: „auto" rechnet die größte passende Menge selbst. Das Häkchen
    // vor dem Feld macht das Feld dazu leer; beide zusammen ergeben immer einen Wert.
    const auto = String(vorgabe ?? "").toLowerCase() === "auto";
    const haekchen = document.createElement("input");
    haekchen.type = "checkbox";
    haekchen.title = "auto";
    haekchen.checked = auto;
    const meldenAuto = (wert) => melden(haekchen.checked ? "auto" : (wert === "" ? undefined : wert));
    const { frame, feld } = zahlFeldBau(opt, meldenAuto, auto ? null : vorgabe);
    feld.disabled = auto;
    feld.title = t("ui.input.auto_number_title");
    haekchen.addEventListener("change", () => {
      feld.disabled = haekchen.checked;
      meldenAuto(feld.value);
    });
    const outer = document.createElement("span");
    outer.className = "auto-int";
    outer.append(haekchen, frame);
    return { container: outer, feld,
             lesen: () => haekchen.checked ? "auto" : (feld.value === "" ? "" : feld.value) };
  }
  if (opt.typ === "reasoning") {
    // Inkling hat benannte Stufen und zusätzlich einen Zahlenbereich. Wer eine Stufe wählt,
    // bekommt ihre Zahl ins Feld — das Feld trägt den Wert mit dem festen Pfeilstapel,
    // angewendet wird die Zahl, nicht der Name der Stufe.
    const frame = document.createElement("div");
    frame.className = "reasoning-feld";
    const stufen = new Map(opt.stufen || []);
    const choice = document.createElement("select");
    choice.innerHTML = `<option value="">${t("ui.input.name_or_number")}</option>` +
      opt.werte.map((w) => `<option value="${w}">${w}</option>`).join("");
    const startWert = vorgabe !== null && opt.werte.map(String).includes(String(vorgabe))
      ? (stufen.has(String(vorgabe)) ? String(stufen.get(String(vorgabe))) : "")
      : (vorgabe === null ? null : vorgabe);
    const { frame: zahlFrame, feld: numberField } = zahlFeldBau(opt, (wert) => {
      // Eine eigene Zahl verlässt die Stufe: die Auswahl bleibt nur stehen, während sie passt.
      if (numberField.value !== "" && choice.value && stufen.has(choice.value)
          && numberField.value !== String(stufen.get(choice.value))) choice.value = "";
      melden(wert === "" ? undefined : wert);
    }, startWert);
    if (vorgabe !== null && opt.werte.map(String).includes(String(vorgabe))) choice.value = String(vorgabe);
    numberField.placeholder = t("ui.input.number_to", { von: "0,00", bis: "1,00" });
    choice.dataset.name = opt.name;
    numberField.dataset.name = opt.name;
    frame.title = t("ui.input.reasoning_title");
    choice.addEventListener("change", () => {
      if (choice.value && stufen.has(choice.value)) {
        numberField.value = String(stufen.get(choice.value));
        melden(numberField.value);
      } else {
        numberField.value = "";
        melden(undefined);
      }
    });
    frame.append(choice, zahlFrame);
    return { container: frame, feld: numberField, lesen: () => numberField.value };
  }
  if (opt.typ === "int" && ["--max-context", "--ctx", "--context"].includes(opt.name)) {
    // Kontextmaße: 256K wird beim Bestätigen mit Enter zu 262144, 1M zu 1048576 — K und M sind
    // Einheiten von 1024 wie in der Engine. Das Feld bleibt sonst frei wie ein Zahlenfeld;
    // die Pfeiltasten schalten in 1024-Schritten, mit Alt in 131072-Schritten.
    const field = document.createElement("input");
    field.type = "text";
    field.setAttribute("inputmode", "numeric");
    const deute = (text) => {
      const treff = String(text).trim().match(/^(-?\d+(?:[.,]\d+)?)\s*([km])?$/i);
      if (!treff) return null;
      const einheit = (treff[2] || "").toUpperCase();
      let zahl = Number(treff[1].replace(",", "."));
      if (!Number.isFinite(zahl)) return null;
      if (einheit === "K") zahl *= 1024;
      if (einheit === "M") zahl *= 1048576;
      return Math.round(zahl);
    };
    const umwandeln = () => {
      const zahl = deute(field.value);
      if (zahl === null) { melden(field.value === "" ? undefined : field.value); return; }
      field.value = String(zahl);
      melden(field.value);
    };
    if (vorgabe !== null) field.value = String(vorgabe);
    field.dataset.name = opt.name;
    field.placeholder = t("ui.input.raummass_placeholder");
    field.title = t("ui.input.raummass_title");
    field.addEventListener("change", umwandeln);
    field.addEventListener("keydown", (ereignis) => {
      if (ereignis.key !== "ArrowUp" && ereignis.key !== "ArrowDown") return;
      ereignis.preventDefault();
      const richtung = ereignis.key === "ArrowUp" ? 1 : -1;
      const zahl = deute(field.value);
      const grund = zahl !== null ? zahl : Number(String(vorgabe ?? opt.min ?? 0));
      let neu = (Number.isFinite(grund) ? grund : 0) + richtung * (ereignis.altKey ? 131072 : 1024);
      if (opt.min !== null && opt.min !== undefined && neu < Number(opt.min)) neu = Number(opt.min);
      if (opt.max !== null && opt.max !== undefined && neu > Number(opt.max)) neu = Number(opt.max);
      field.value = String(neu);
      melden(field.value);
    });
    return { container: field, feld: field, lesen: () => field.value };
  }
  if (["int", "number"].includes(opt.typ)) {
    const { frame, feld } = zahlFeldBau(opt, (wert) => melden(wert), vorgabe);
    feld.placeholder = t("ui.input.test_value");
    feld.title = (rangeText(opt) || t("ui.input.after_statement")) +
                 t("ui.input.steps", { schritt: String(Number(stepSize(opt)) || 0.01) }) +
                 (vorgabe === null || vorgabe === "" ? ""
                     : (current === null || current === undefined || current === ""
                        ? t("ui.input.before_busy_base_value", { wert: vorgabe })
                        : t("ui.input.before_busy_current")));
    return { container: frame, feld, lesen: () => feld.value };
  }
  const nummerisch = opt.typ === "int" || opt.typ === "number";
  if (opt.werte.length && !nummerisch) {
    const field = document.createElement("select");
    field.innerHTML = `<option value="">${t("ui.input.without_statement")}</option>` + opt.werte.map((w) => `<option value="${w}">${w}</option>`).join("");
    const before = vorgabe === null ? "" : String(vorgabe);
    if (before && !opt.werte.map(String).includes(before)) {
      const option = document.createElement("option");
      option.value = before; option.textContent = before;
      field.append(option);
    }
    field.value = before;
    field.dataset.name = opt.name;
    field.title = t("ui.input.before_busy_current") + (before ? ": " + display(before) : t("ui.input.default_column"));
    field.addEventListener("change", () => melden(field.value || undefined));
    return { container: field, feld: field, lesen: () => field.value };
  }
  const field = document.createElement("input");
  field.type = opt.typ === "number" ? "number" : opt.typ === "int" ? "number" : "text";
  if (opt.min !== null) field.min = opt.min;
  if (opt.max !== null) field.max = opt.max;
  const step = stepSize(opt);
  if (step) field.step = step;
  if (opt.typ === "number") field.setAttribute("inputmode", "decimal");
  if (vorgabe !== null) field.value = vorgabe;
  field.placeholder = t("ui.input.test_value");
  field.title = (rangeText(opt) || t("ui.input.after_statement")) +
                (step && step !== "any" && step !== "1" ? t("ui.input.steps", { schritt: step }) : "") +
                (vorgabe === null ? "" : (current === null || current === undefined || current === ""
                    ? t("ui.input.before_busy_base_value", { wert: vorgabe })
                    : t("ui.input.before_busy_current")));
  field.dataset.name = opt.name;
  field.addEventListener("change", () => melden(field.value === "" ? undefined : field.value));
  if (nummerisch && opt.werte.length) {
    // Die bekannten Werte bleiben als Auswahlhilfe da; das Zahlenfeld akzeptiert aber auch
    // jeden anderen ganzzahligen Wert innerhalb der Grenzen.
    const listing = document.createElement("datalist");
    listing.id = `vorschlaege-${opt.name.replace(/[^a-z0-9_-]/gi, "-")}`;
    for (const w of opt.werte) {
      const option = document.createElement("option");
      option.value = w;
      listing.append(option);
    }
    field.setAttribute("list", listing.id);
    const fragment = document.createDocumentFragment();
    fragment.append(field, listing);
    return { container: fragment, feld: field, lesen: () => field.value };
  }
  return { container: field, feld: field, lesen: () => field.value };
}

// Die Felder der Spalte „Testwert" sind mit der aktuellen Einstellung vorbelegt: man sieht, was
// gerade gilt, und in den Messplan kommt erst dann etwas, wenn der Wert tatsächlich geändert
// wird. Die Werte bleiben in der eigenen Eingabezelle; die Korb-Spalte liest sie erst, wenn ihr
// Häkchen gesetzt ist — die Optionsliste sammelt darum in jeder Reihe keinen eigenen Knopf.
function inputBuild(opt, current) {
  const { container, feld, lesen } = wertFeldBau(opt, defaultValueValue(opt, current),
                                                 (wert) => merke(opt, wert), current);
  container.basketWert = lesen;
  if (feld !== container) container.basketFeld = feld;
  return container;
}

// --------------------------------------------------------------------------- Sammelkorb

function basketValue(opt, value) {
  // Schalter kommen aus den Feldern als an/aus, null oder true/false. In der Config
  // müssen sie echte boolesche Werte sein; null würde die Option sonst entfernen.
  if (opt.typ !== "bool") return value;
  if (value === true) return true;
  if (value === false || value === null) return false;
  if (typeof value === "string") {
    const word = value.trim().toLowerCase();
    if (["an", "true", "on", "1"].includes(word)) return true;
    if (["aus", "false", "off", "0"].includes(word)) return false;
  }
  return value;
}

// Die Schalter, die sagen, welches Modell auf welchen Karten läuft: ein leeres Feld darf sie
// nicht entfernen, sonst fährt die Engine nicht (dieselbe Liste in strata_io.py, STARTPFLICHTIG).
const STARTPFLICHTIG = ["--model", "--pack", "--native", "--ple-gguf", "--gpus", "--gpu",
                        "--serve", "--serve-stdio", "--info", "--version", "--selfcheck",
                        "--export-tokenizer"];
const startPflichtig = (name) => STARTPFLICHTIG.includes(name);

function koerbchenAbsage(name, wert) {
  // Warum ein leeres Feld nicht in den Korb kam: ein Start-Schalter bleibt stehen, alles andere
  // ohne Wert ist keine Änderung.
  const leer = wert === "" || wert === null || wert === undefined;
  if (!leer) return;
  const meldung = $("result");
  if (!meldung) return;
  meldung.classList.remove("hidden");
  meldung.textContent = startPflichtig(name)
    ? t("ui.basket.remove_protected") : t("ui.basket.empty_value");
}

function konfigWertVorhanden(name, klasse) {
  // Steht diese Option wirklich in der Config? Nur dann ist ein leeres Feld eine Änderung:
  // es meint „diese Option entfernen". Die Zeilen der Optionsliste tragen dafür `aktuell`.
  const zeilen = (state.options || []).filter((z) => z.opt.name === name &&
                                                    (!klasse || z.opt.klasse === klasse));
  return zeilen.some((z) => z.aktuell !== null && z.aktuell !== undefined && z.aktuell !== "");
}

function configBasketChange(name, value, fallback = {}) {
  if (fallback.uebernehmbar === false || fallback.klasse === "anfrage") return null;
  const treffer = state.options.filter((z) => z.opt.name === name);
  const kandidaten = fallback.klasse ? treffer.filter((z) => z.opt.klasse === fallback.klasse) : treffer;
  const hit = kandidaten.find((z) => z.urteil && z.urteil.anwendbar && z.opt.uebernehmbar !== false);
  // Eine bekannte, heute nicht passende oder nicht in der Config schreibbare Option
  // bleibt messbar, kommt aber nie in den Config-Korb. Bei mehreren Klassen wählt die
  // anwendbare Zeile der gleichen Klasse; ein nicht schreibbarer Fallback wird abgelehnt.
  if ((fallback.klasse && !hit) || (treffer.length && !hit)) return null;
  const klasse = (hit ? hit.opt.klasse : fallback.klasse) || "engine";
  const aktion = hit ? liveAction(hit.opt) : (fallback.aktion || "");
  // Ein leeres Feld ist keine Config-Änderung — außer die Option steht schon in der Datei:
  // dann meint es „diese Option entfernen", und der Helfer nimmt einen leeren Wert genau so
  // (strata_io.remove_value, tuner.py). null ist bei einem Schalter dagegen „aus“.
  const typ = hit ? hit.opt.typ : "text";
  if (value === undefined || value === "" || (value === null && typ !== "bool")) {
    if (startPflichtig(name) || !konfigWertVorhanden(name, fallback.klasse)) return null;
    return { name, wert: null, klasse, aktion, entfernen: true };
  }
  const opt = hit ? hit.opt : { typ: "text" };
  return { name, wert: basketValue(opt, value), klasse, aktion };
}

function merke(opt, value) {
  // Ein eingetragener Wert ist zunächst nur ein Kandidat für den Messlauf.
  // In den Apply-Korb kommt er ausdrücklich über den Knopf „To Basket“.
  if (value === undefined) { state.measurePlan.delete(opt.name); planShow(); return; }
  const shown = value === true || value === "an" ? "an"
    : (value === false || value === null || value === "aus" || value === "false") ? "aus" : String(value);
  state.measurePlan.set(opt.name, {
    name: opt.name, klasse: opt.klasse, typ: opt.typ, aktion: liveAction(opt), werte: [shown],
  });
  planShow();
}

function liveAction(opt) {
  if (opt.klasse === "live") return "settings";
  return "";
}

function direktUebernehmen(name, value, fallback = {}) {
  const change = configBasketChange(name, value, fallback);
  if (!change) return null;
  // Die Schlüssel heißen wie beim Helfer (/api/apply): name/wert/klasse/aktion.
  state.basket.set(name, change);
  bodyShow();
  return change;
}

function planBasketButton(name, aktuellerWert, klasse) {
  const hit = state.options.find((z) => z.opt.name === name && (!klasse || z.opt.klasse === klasse) &&
                                z.urteil && z.urteil.anwendbar && z.opt.uebernehmbar !== false);
  if (!hit) return null;
  const knopf = document.createElement("button");
  knopf.className = "secondary plan-basket";
  knopf.textContent = t("ui.plan.over_take");
  knopf.title = t("ui.plan.over_take_title") +
    (klasse === "engine" ? " " + t("ui.plan.over_take_engine_restart") : "");
  knopf.addEventListener("click", () => {
    const wert = aktuellerWert();
    if (!direktUebernehmen(name, wert, {
      klasse: hit.opt.klasse, uebernehmbar: hit.opt.uebernehmbar, aktion: liveAction(hit.opt),
    })) koerbchenAbsage(name, wert);
  });
  return knopf;
}

function basketWertUebernehmen(hakchen, opt, wertLesen) {
  const change = direktUebernehmen(opt.name, wertLesen(), {
    klasse: opt.klasse, uebernehmbar: opt.uebernehmbar, aktion: liveAction(opt),
  });
  if (!change) {
    hakchen.checked = false;
    koerbchenAbsage(opt.name, wertLesen());
  }
  basketHaekchenSynchronisieren();
  return change;
}

function basketHakchen(opt, verdict, wertLesen) {
  if (!verdict || !verdict.anwendbar || opt.uebernehmbar === false || opt.klasse === "anfrage") return null;
  const hakchen = document.createElement("input");
  hakchen.type = "checkbox";
  hakchen.className = "basket-haekchen";
  hakchen.dataset.name = opt.name;
  hakchen.checked = state.basket.has(opt.name);
  hakchen.title = t("ui.column.basket.tip");
  hakchen.ariaLabel = t("ui.column.basket.tip");
  hakchen.addEventListener("change", () => {
    if (hakchen.checked) basketWertUebernehmen(hakchen, opt, wertLesen);
    else {
      state.basket.delete(opt.name);
      bodyShow();
      basketHaekchenSynchronisieren();
    }
  });
  return hakchen;
}

function basketHaekchenSynchronisieren() {
  for (const hakchen of document.querySelectorAll(".basket-haekchen")) {
    hakchen.checked = state.basket.has(hakchen.dataset.name);
  }
}

function bodyShow() {
  const container = $("body");
  container.innerHTML = "";
  planSecure();
  basketHaekchenSynchronisieren();
  if (!state.basket.size) {
    container.innerHTML = `<p class="empty">${t("ui.basket.empty")}</p>`;
    $("apply").disabled = true;
    return;
  }
  $("apply").disabled = false;
  for (const [name, change] of state.basket) {
    const line = document.createElement("div");
    line.className = "piece";
    const pfeil = change.entfernen ? t("ui.basket.remove_value")
      : change.wert === true || change.wert === "an" ? t("ui.input.on")
      : change.wert === false || change.wert === null || change.wert === "aus" ? t("ui.input.off")
      : text(change.wert);
    line.innerHTML = `<span>${name}<br><span class="value">→ ${pfeil}</span></span>`;
    const route = document.createElement("button");
    route.className = "secondary";
    route.textContent = t("ui.basket.path");
    route.addEventListener("click", () => { state.basket.delete(name); bodyShow(); });
    line.append(route);
    container.append(line);
  }
}

async function apply() {
  const changes = [...state.basket.values()];
  if (!changes.length) return;
  const field = $("result");
  let result;
  try {
    result = await send("/api/apply", {
      pfad: state.config.pfad,
      aenderungen: changes,
      neu_starten: $("with-restart").checked,
    });
  } catch (errors) {
    // Ohne diesen Zweig blieb der Bildschirm leer: der Helfer meldete den Fehler nur als
    // HTTP-Fehler, und der Korb stand weiter da (21.12.2026, 00:36 Uhr).
    field.classList.remove("hidden");
    field.textContent = t("ui.apply.works_not", { grund: errors.message }) +
                       "\n" + t("ui.apply.file_keeps");
    return;
  }
  field.classList.remove("hidden");
  field.textContent = t("ui.apply.written", { pfad: result.pfad || state.config.pfad }) + "\n"
    + (result.protokoll || [])
      .map((p) => p.warnung
        ? t("ui.apply.line_with_note", { name: p.name, erg: p.erg, warnung: p.warnung })
        : t("ui.apply.line", { name: p.name, erg: p.erg })).join("\n")
    + (result.neustart
        ? "\n\n" + t("ui.apply.restart",
              { status: result.neustart.ok ? t("ui.apply.restart.triggered") : t("ui.apply.restart.failed") }) +
          "\n" + (result.neustart.ausgabe || result.neustart.fehler || "")
        : "");
  state.basket.clear();
  bodyShow();
  // Deutbare Bestätigung: ein grünes Feld in der Anwenden-Karte, das nach vier Sekunden weg ist.
  const badge = document.createElement("div");
  badge.className = "apply-ok";
  badge.textContent = t("ui.apply.config_written");
  const entfernen = () => badge.remove();
  badge.addEventListener("click", entfernen);
  $("apply").parentElement.append(badge);
  setTimeout(entfernen, 4000);
  await configOpen(state.config.pfad);
}

// --------------------------------------------------------------------------- Auswertung & Empfehlung

// Karte oberhalb des Korbes: der Rechner liest nur die gespeicherten Läufe ein.
// Angewendet wird hier nichts — die Häkchen und Knöpfe füllen nur den Korb.

let scoreStand = { geld: 0, daten: null };

async function auswertungLoad(pfad) {
  const container = $("auswertung");
  if (!container) return;
  const laufNr = (scoreStand.geld += 1);
  let daten;
  try {
    daten = await frage("/api/auswertung?pfad=" + encodeURIComponent(pfad));
  } catch (errors) {
    if (laufNr === scoreStand.geld) {
      container.innerHTML = `<p class="empty">${text(t("ui.score.loads_not", { grund: errors.message }))}</p>`;
    }
    return;
  }
  if (laufNr !== scoreStand.geld) return;
  scoreStand.daten = daten;
  scoreZeige(daten);
}

function scoreWahl(status, median) {
  if (status === "bestaetigt_schneller") return ["ok", t("ui.score.status.confirmed")];
  if (status === "schneller") return ["ok", t("ui.score.status.faster")];
  if (status === "qualitaet_verloren") return ["warn", t("ui.score.status.quality")];
  if (status === "langsamer") return ["warn", t("ui.score.status.slower")];
  if (status === "neutral") {
    return ["neutral", median === null || median === undefined
      ? t("ui.score.status.not_measured") : t("ui.score.status.neutral")];
  }
  // Alte Läufe mit within_noise werden anhand des Messwerts gelesen, nicht als Sperre.
  if (status === "within_noise") {
    if (typeof median !== "number" || !Number.isFinite(median)) {
      return ["neutral", t("ui.score.status.not_measured")];
    }
    if (median < 0) return ["warn", t("ui.score.status.slower")];
    if (median > 0) return ["ok", t("ui.score.status.faster")];
  }
  return ["neutral", t("ui.score.status.neutral")];
}

const scoreHasValue = (opt) => opt && opt.wert !== null && opt.wert !== undefined && opt.wert !== ""
  && (typeof opt.wert !== "number" || Number.isFinite(opt.wert));

function scoreTake(opt, an) {
  // The measured value is already in the measurement plan. The evaluation only offers it
  // again in the config basket; Apply remains the only write step.
  if (an) {
    if (!scoreHasValue(opt)) return;
    const change = configBasketChange(opt.name, opt.wert,
                                      { klasse: opt.klasse, aktion: opt.aktion });
    if (change) state.basket.set(opt.name, change);
  } else {
    state.basket.delete(opt.name);
  }
}

function scoreNehme(opt, an) {
  scoreTake(opt, an);
  bodyShow();
  scoreZeige(scoreStand.daten || { optionen: [], empfehlung: [] });
}

function scoreZeige(daten) {
  const container = $("auswertung");
  container.innerHTML = "";
  const optionen = daten.optionen || [];
  const empfehlung = daten.empfehlung || [];
  if (!optionen.length) {
    container.innerHTML = `<p class="empty">${t("ui.score.no_runs")}</p>`;
    return;
  }
  const feld = document.createElement("div");
  if (empfehlung.length) {
    const zeile = document.createElement("p");
    zeile.className = "note";
    zeile.textContent = t("ui.score.recommendation", { anzahl: empfehlung.length });
    feld.append(zeile);
  }
  for (const opt of optionen) {
    const [klasse, wahltext] = scoreWahl(opt.status, opt.median);
    const zeile = document.createElement("div");
    zeile.className = "score-line";
    const zug = opt.median === null ? "—" : (opt.median > 0 ? "+" : "") + opt.median + " %";
    const tips = [wahltext, t("ui.score.tip.single", { n: opt.n, gut: opt.n_gut })];
    if ((opt.kombi_mit || []).length) {
      tips.push(t("ui.score.tip.kombi", { optionen: opt.kombi_mit.join(", ") }));
    }
    zeile.title = tips.join(" · ");
    zeile.innerHTML = `<span class="score-chip ${klasse}">${text(wahltext)}</span>` +
      `<span class="score-name" title="${text(opt.name)}">${text(opt.name)}</span>` +
      `<span class="score-num">${text(zug)} <small>n=${opt.n}</small></span>`;
    if (scoreHasValue(opt)) {
      const haekchen = document.createElement("input");
      haekchen.type = "checkbox";
      haekchen.checked = state.basket.has(opt.name);
      haekchen.title = t("ui.score.take");
      haekchen.addEventListener("change", () => scoreNehme(opt, haekchen.checked));
      zeile.append(haekchen);
    }
    feld.append(zeile);
  }
  const laeufe = daten.laeufe || [];
  const tat = document.createElement("div");
  tat.className = "action score-action";
  if (empfehlung.length) {
    const knopf = document.createElement("button");
    knopf.className = "primary";
    knopf.textContent = t("ui.score.take_all");
    knopf.addEventListener("click", () => {
      empfehlung.forEach((opt) => scoreTake(opt, true));
      bodyShow();
      scoreZeige(daten);
    });
    tat.append(knopf);
  }
  // Frische Daten: die gespeicherten Läufe dieser Config löschen, damit die Auswertung neu
  // zählt. Erst die Rückfrage, dann der Helper, danach zählt die Karte neu.
  if (laeufe.length) {
    const loeschen = document.createElement("button");
    loeschen.className = "secondary danger";
    loeschen.textContent = t("ui.score.delete_runs");
    loeschen.title = t("ui.score.delete_runs.tip");
    loeschen.addEventListener("click", async () => {
      if (!window.confirm(t("ui.score.delete_runs.ask", { anzahl: laeufe.length }))) return;
      try {
        await send("/api/runs/delete", { ids: laeufe.map((lauf) => lauf.lauf_id) });
      } catch (errors) {
        const meldung = $("result");
        if (meldung) {
          meldung.classList.remove("hidden");
          meldung.textContent = String(errors && errors.message ? errors.message : errors);
        }
      }
      if (state.config) await auswertungLoad(state.config.pfad);
    });
    tat.append(loeschen);
  }
  if (tat.children.length) feld.append(tat);
  const fuss = document.createElement("p");
  fuss.className = "note";
  fuss.textContent = t("ui.score.used_runs", { anzahl: laeufe.length });
  feld.append(fuss);
  container.append(feld);
  // Die Liste malt den Mess-Badge in der Ergebnis-Spalte: erst mit den Daten hierher.
  if (state.options && state.options.length) optionsShow();
}

// --------------------------------------------------------------------------- sofort ohne Neustart

// Die Optionen, die ohne Neustart gehen, stehen in der Liste der Optionen (Spalte Testwert) und gehen
// von dort in den Messplan. Nur die Grafikspeicher-Rückgabe ist eine Einzelaktion: sie hängt an der
// Zeile von --vram-elastic.

function vramLineBuild() {
  const series = document.createElement("div");
  series.className = "vram-line";
  series.title = t("ui.vram.title");
  const field = document.createElement("input");
  field.type = "number";
  field.placeholder = t("ui.vram.placeholder");
  series.append(field);
  const knopf = document.createElement("button");
  knopf.textContent = t("ui.vram.now");
  knopf.addEventListener("click", async () => {
    const answer = await send("/api/live", {
      port: state.port, aktion: "vram",
      reserve_mib: field.value === "" ? null : Number(field.value), schluessel: state.key,
    });
    const r = $("result");
    r.classList.remove("hidden");
    r.textContent = t("ui.vram.message", { code: answer.code, antwort: JSON.stringify(answer.antwort).slice(0, 300) });
  });
  series.append(knopf);
  return series;
}

// --------------------------------------------------------------- Benchmark und Messplan

// Die rechte Karte ist seit dem 25.12.2026 die einzige Stelle, an der ausgewählt wird: Alle
// messbaren Optionen und alle Strata-Vorschläge stehen hier mit einem Häkchen, daneben ihre
// Testwerte (pro Wert ein Kandidat, einer nach dem anderen). Was links in der Spalte „Testwert“
// eingetragen wird, landet in derselben Karte — sie zeigt den Zustand, nicht die Liste links.
//   zustand.messplan  Schlüssel -> Options-Eintrag {name, klasse, typ, aktion, werte: […]}
//   zustand.messplan  Schlüssel -> Paket-Eintrag   {bund, name, etikett, flaggen: […]}
// Options-Einträge misst jeder Wert allein, Paket-Einträge werden als Ganzes gemessen.

const anzeigeWert = (value) =>
  (value === true ? "an" : (value === false || value === null) ? "aus" : String(value));

function optZeile(name) {
  // Nicht die erste Zeile mit diesem Namen: eine Config kennt denselben Namen mehrfach, weil
  // eine andre Engine denselben Schalter anders meint (--mtp: q36 die Zahl der Entwürfe, die
  // allgemeine Engine ein Pfad). Maßgeblich ist die Zeile, die diese Config schreiben darf.
  const anwendbare = state.options.filter((z) => z.opt.name === name && z.urteil && z.urteil.anwendbar);
  return anwendbare.length ? anwendbare[0].opt : null;
}

// Die Katalogzeile, die zu einem Messplan-Eintrag passt: zuerst die anwendbare Zeile derselben
// Klasse, dann eine mit diesem Namen überhaupt. Der Messplan baut sein Feld aus dieser Zeile;
// wäre es die erste Zeile mit demselben Namen, wäre es die einer andren Engine — q36 zeigte in
// der rechten Leiste nur 0 und 1 für --mtp, obwohl dieser Zweig 0 bis 7 Entwürfe nimmt
// (3.1.2027, Benutzer: Ornith 3.6).
function planOptZeile(name, klasse) {
  const treffer = state.options.filter((z) => z.opt.name === name &&
                                              (!klasse || z.opt.klasse === klasse));
  const anwendbare = treffer.filter((z) => z.urteil && z.urteil.anwendbar);
  for (const menge of [anwendbare, treffer]) {
    if (menge.length) return menge[0].opt;
  }
  return optZeile(name);
}

// Eine Zahl ohne Werteliste: die Leiterung ihrer Grenzen, in der Schrittweite des Katalogfelds,
// höchstens zehn Werte. q36 --mtp (0 bis 7) sind das 0, 1, 2 … 7; ein Feld wie --max-context mit
// einem Sprung von 256 auf 262144 bekommt dagegen keine Leiterung, weil die Werte nur stören.
function planWertLeiterung(opt) {
  if (!opt || (opt.typ !== "int" && opt.typ !== "number")) return [];
  const unten = Number(opt.min), oben = Number(opt.max);
  if (!Number.isFinite(unten) || !Number.isFinite(oben)) return [];
  const schritt = Number(stepSize(opt)) || 1;
  if (oben - unten > 20 * schritt) return [];
  const werte = [];
  for (let wert = unten; wert <= oben && werte.length < 10; wert += schritt)
    werte.push(opt.typ === "int" ? String(Math.round(wert)) : String(wert));
  return werte;
}

// Die Werte, die für diese Option bekannt sind: die Vorschläge der Strata-Tabelle zuerst,
// danach die Werteliste des Katalogs. Sie stehen in den Wertefeldern als Auswahl bereit.
function werteVorschlaege(name) {
  const vorschlag = [];
  const aufnehmen = (wert) => {
    const geordnet = anzeigeWert(wert);
    if (geordnet !== "" && !vorschlag.includes(geordnet)) vorschlag.push(geordnet);
  };
  for (const vorlage of state.vorlagen) {
    for (const variante of (vorlage.varianten || []))
      for (const a of variante) if (a.name === name) aufnehmen(a.wert);
    for (const a of (vorlage.aenderungen || [])) if (a.name === name) aufnehmen(a.wert);
  }
  const opt = optZeile(name);
  if (opt) for (const w of (opt.werte || [])) aufnehmen(w);
  return vorschlag;
}

// Ein Vorschlag, der genau eine Option setzt, erscheint als Zeile dieser Option in der Liste —
// seine Werte sind dann die Vorschläge des Wertefelds. Alles andere (ein Satz mehrerer Flaggen,
// eine Option, die es hier nicht als Zeile gibt) bleibt eine eigene Vorschlags-Zeile.
function istPaket(vorlage) {
  const varianten = (vorlage.varianten || []).filter((v) => (v || []).length);
  if (!varianten.length) return true;
  if (!varianten.every((v) => v.length === 1)) return true;
  const erste = varianten[0][0];
  if (!varianten.every((v) => v[0].name === erste.name && v[0].klasse === erste.klasse)) return true;
  return optZeile(erste.name) === null;
}

function planShow() {
  const container = $("plan");
  container.innerHTML = "";
  planSecure();
  benchHaekchenSynchronisieren();

  for (const eintrag of state.measurePlan.values()) container.append(planZeile(eintrag));
  if (!state.measurePlan.size) {
    const leer = document.createElement("p");
    leer.className = "empty";
    leer.textContent = t("ui.plan.empty");
    container.append(leer);
  }

  // Strata-Vorschläge stehen in der Liste links (Zeilen mit Bench-Häkchen), nicht mehr auf der Karte.
  if (!state.options.length) {
    const leer = document.createElement("p");
    leer.className = "empty";
    leer.textContent = t("ui.first_config");
    container.append(leer);
  }
  benchNotiz();
}

// Die Bench-Häkchen links spiegeln den Messplan: auch wenn Testwert-Feld oder Planzeile
// etwas ändern, bleibt der Haken der betroffenen Zeile richtig gesetzt.
function benchHaekchenSynchronisieren() {
  for (const haekchen of document.querySelectorAll(".bench-haekchen")) {
    haekchen.checked = state.measurePlan.has(haekchen.dataset.name);
  }
}

function planZeile(eintrag) {
  const zeile = document.createElement("div");
  zeile.className = "plan-line";
  const titel = document.createElement("span");
  titel.className = "name";
  titel.textContent = eintrag.flaggen ? (eintrag.etikett || eintrag.name) : eintrag.name;
  titel.title = eintrag.flaggen
    ? (eintrag.flaggen.map((f) => f.name + " = " + f.wert).join(", ")) : "";
  zeile.append(titel);
  let dazu = null;

  if (eintrag.flaggen) {
    // Ein Paket aus Stratas Tabelle: jede Flagge mit ihrem Wert, alles zusammen veränderbar.
    for (const flag of eintrag.flaggen) {
      const wertzeile = document.createElement("div");
      wertzeile.className = "plan-value package-value";
      const beschriftung = document.createElement("span");
      beschriftung.className = "values";
      beschriftung.textContent = flag.name + " =";
      const treffer = planOptZeile(flag.name, flag.klasse);
      const feld = planWertFeld(treffer ? treffer : null, flag.wert,
                                (neu) => { flag.wert = neu; planSecure(); });
      wertzeile.append(beschriftung, feld);
      const direkt = planBasketButton(flag.name, () => flag.wert, flag.klasse);
      if (direkt) wertzeile.append(direkt);
      zeile.append(wertzeile);
    }
  } else {
    const treffer = planOptZeile(eintrag.name, eintrag.klasse);
    (eintrag.werte || []).forEach((wert, stelle) => {
      const wertzeile = document.createElement("div");
      wertzeile.className = "plan-value";
      const feld = planWertFeld(treffer ? treffer : null, wert,
                                (neu) => { eintrag.werte[stelle] = neu; planSecure(); });
      const raus = document.createElement("button");
      raus.className = "secondary plan-remove-value";
      raus.textContent = "✕";
      raus.title = t("ui.plan.path_title");
      raus.ariaLabel = t("ui.plan.path_title");
      raus.addEventListener("click", () => {
        eintrag.werte.splice(stelle, 1);
        if (!eintrag.werte.length) state.measurePlan.delete(eintrag.name);
        planShow();
      });
      wertzeile.append(feld, raus);
      const direkt = planBasketButton(eintrag.name, () => eintrag.werte[stelle], eintrag.klasse);
      if (direkt) wertzeile.append(direkt);
      zeile.append(wertzeile);
    });
    if ((eintrag.werte || []).length < 10) {
      dazu = document.createElement("button");
      dazu.className = "secondary plan-add";
      dazu.textContent = t("ui.plan.wert_hinzu");
      dazu.title = t("ui.plan.wert_hinzu.title");
      dazu.addEventListener("click", () => {
        const vorschlag = werteVorschlaege(eintrag.name);
        // Keine Werteliste bekannt (eine Zahl ohne Kandidaten): die Leiterung der Kataloggrenzen,
        // damit --mtp 3 nicht erst geschrieben werden muss, sondern 0 … 7 bereitstehen.
        if (!vorschlag.length) vorschlag.push(...planWertLeiterung(treffer));
        const neueStelle = eintrag.werte.length;
        eintrag.werte.push(vorschlag[neueStelle] !== undefined ? vorschlag[neueStelle] : "");
        planShow();
      });
    }
  }
  const weg = document.createElement("button");
  weg.className = "secondary plan-remove-option";
  weg.textContent = "✕";
  weg.title = t("ui.plan.path_title");
  weg.ariaLabel = t("ui.plan.path_title");
  weg.addEventListener("click", () => { state.measurePlan.delete(eintrag.name); planShow(); });
  const aktionen = document.createElement("div");
  aktionen.className = "plan-actions";
  if (dazu) aktionen.append(dazu);
  aktionen.append(weg);
  zeile.append(aktionen);
  return zeile;
}

// Das Einstellfeld einer Planzeile, passend zum Katalogtyp: Schalter als Dropdown (an/aus),
// Auswahloptionen als Dropdown mit den Kandidaten, Zahlen mit Pfeilen (Ganze Schritt 1,
// Kommas nach Katalog-Schrittweite, sonst 0,1), Text mit Vorschlagsliste.
function planWertFeld(katalog, wert, beimWechsel) {
  if (!katalog) {
    const feld = document.createElement("input");
    feld.type = "text";
    feld.value = wert;
    feld.addEventListener("change", () => beimWechsel(feld.value));
    return feld;
  }
  // Genau dieselben Felder wie in der Optionsliste links: gleiches Zahlenfeld mit
  // Pfeilstapel, gleiches auto-Häkchen, gleiche Dropdowns. Der Messplan hält Werte als
  // Text; ein leeres Feld meint „ohne Angabe", Schalter stehen als „an"/„aus".
  const start = (wert === "" || wert === null || wert === undefined) ? null : wert;
  const { container } = wertFeldBau(katalog, start,
    (neu) => {
      if (neu === undefined || neu === null)
        // Wie bisher im Messplan: das auto-Feld ohne Zahl meint „auto", sonst „ohne Angabe".
        beimWechsel(katalog.typ === "auto_int" ? "auto" : "");
      else if (neu === true) beimWechsel("an");
      else if (neu === false) beimWechsel("aus");
      else beimWechsel(String(neu));
    }, null);
  return container;
}

// Die Steuerfelder des Messlaufs: derselbe Pfeilstapel wie alle anderen Zahlenfelder der
// Seite, kein nativer Browser-Spinner. Die Knöpfe lesen das Feld weiterhin über seine Id.
function planSteuerFeld(id, min, max) {
  const alt = document.getElementById(id);
  if (!alt) return;
  const opt = { name: id, typ: "int", min, max, werte: [], stufen: [] };
  const { frame, feld } = zahlFeldBau(opt, () => {}, Number(alt.value));
  feld.id = id;
  feld.title = alt.title;
  alt.replaceWith(frame);
}

function vorschlagZeile(vorlage) {
  const zeile = document.createElement("label");
  zeile.className = "option";
  const haekchen = document.createElement("input");
  haekchen.type = "checkbox";
  haekchen.className = "bench-haekchen";
  haekchen.dataset.name = vorlage.id;
  haekchen.checked = state.measurePlan.has(vorlage.id);
  haekchen.addEventListener("change", () => {
    if (haekchen.checked) state.measurePlan.set(vorlage.id, vorlageEintrag(vorlage));
    else state.measurePlan.delete(vorlage.id);
    planShow();
  });
  const kopf = document.createElement("span");
  kopf.className = "option-head";
  
  kopf.innerHTML = `<b></b> <span class="badge"></span> <span class="small antwort"></span>`;
  kopf.querySelector("b").textContent = vorlage.etikett || vorlage.id;
  kopf.querySelector(".badge").textContent = t("ui.plan.vorschlag");
  kopf.querySelector(".antwort").textContent = "(" + text(vorlage.antwort) + ")";
  const aenderung = document.createElement("span");
  aenderung.className = "small";
  aenderung.textContent = (vorlage.aenderungen || [])
    .map((a) => `${a.name} = ${anzeigeWert(a.wert)}`).join(", ");
  const herkunft = document.createElement("span");
  herkunft.className = "small option-source";
  herkunft.textContent = vorlage.herkunft || "";
  zeile.append(haekchen, kopf, aenderung, herkunft);
  return zeile;
}

function vorlageEintrag(vorlage) {
  // Eine Einzel-Flaggen-Vorlage wird zum Options-Eintrag: jeder Kandidat ist ein eigener Wert.
  const varianten = (vorlage.varianten || []).filter((v) => (v || []).length);
  if (!istPaket(vorlage) && varianten.length && varianten.every((v) => v.length === 1)) {
    const erste = varianten[0][0];
    const opt = optZeile(erste.name);
    const werte = [];
    for (const variante of varianten.slice(0, 10)) {
      const geordnet = anzeigeWert(variante[0].wert);
      if (!werte.includes(geordnet)) werte.push(geordnet);
    }
    return { name: erste.name, klasse: erste.klasse, typ: opt ? opt.typ : "text",
             aktion: erste.aktion || (opt ? liveAction(opt) : ""), werte };
  }
  return { bund: vorlage.id, name: vorlage.id, etikett: vorlage.etikett || vorlage.id,
           flaggen: (vorlage.aenderungen || []).map((a) => ({ name: a.name, wert: anzeigeWert(a.wert),
                                                              klasse: a.klasse || "engine",
                                                              aktion: a.aktion || "" })) };
}

function benchNotiz() {
  const notiz = $("auto-note");
  if (!notiz) return;
  const information = state.vorlagenInfo || {};
  notiz.textContent = (state.vorlagen.length
    ? t("ui.auto.note", { anzahl: state.vorlagen.length, familie: information.familie || "?",
                          backend: information.backend ? " / " + information.backend : "",
                          fassung: information.fassung || "?" })
    : "") + (state.vorlagenHinweis || "");
}

async function benchZusammen() {
  const knopfe = [];
  for (const eintrag of state.measurePlan.values()) {
    if (eintrag.flaggen) {
      for (const flag of eintrag.flaggen) {
        if (String(flag.wert ?? "").trim() === "") continue;  // „ohne Angabe": die Flagge bleibt, wie sie steht
        knopfe.push({ name: flag.name, klasse: flag.klasse, typ: "",
                      aktion: flag.aktion || "", werte: String(flag.wert) });
      }
    } else if ((eintrag.werte || []).length) {
      // Mehrere Werte derselben Option: ein Bereich, jeder Wert ein Kandidat.
      // Ein leeres Feld meint „ohne Angabe" und kommt nicht in den Lauf.
      const dieWerte = eintrag.werte.map((w) => String(w).trim()).filter((w) => w !== "");
      if (!dieWerte.length) continue;
      knopfe.push({ name: eintrag.name, klasse: eintrag.klasse, typ: eintrag.typ,
                    aktion: eintrag.aktion || "", werte: dieWerte.join("; ") });
    }
  }
  if (!knopfe.length) { $("sweep").textContent = t("ui.sweep.first_value"); return; }
  if (!state.config) { $("sweep").textContent = t("ui.first_config"); return; }
  $("bench-zusammen").disabled = true;
  try {
    const answer = await send("/api/sweep", {
      pfad: state.config.pfad,
      knopfe,
      runden: Number($("rounds").value || state.beginning.runden_vorgabe || 5),
      schluessel: state.key,
    });
    if (answer.fehler) { $("sweep").textContent = t("ui.sweep.start_works_not", { grund: answer.fehler }); return; }
    const gruppenText = (answer.gruppe || []).join(", ") || t("ui.sweep.no_change");
    $("sweep").textContent = t("ui.sweep.started",
      { anzahl: answer.kandidaten || 1, gruppe: gruppenText }) +
      ((answer.variiere || []).length ? ", " + t("ui.sweep.varies", { werte: (answer.variiere || []).join(", ") }) : "");
    pollingStart();
  } catch (errors) {
    $("sweep").textContent = t("ui.sweep.start_works_not", { grund: errors.message });
  } finally {
    $("bench-zusammen").disabled = false;
  }
}

// ------------------------------------------------- Strata-Vorschläge und der Einzeln-Lauf

// Stratas Tuning-Tabelle (die 16 Hebel) hat keine eigene Karte mehr: die Vorschläge kommen in
// die rechte Karte, als Zeilen mit Badge. Ein Häkchen setzt das Paket (oder die Einzel-Flaggen)
// in den Messplan — dort sind die Werte veränderbar; der Lauf misst jeden Eintrag einzeln.

async function autoOptionsLoad(path = state.config?.pfad, sequence = configLoadSequence) {
  if (!path) { state.vorlagen = []; benchNotiz(); return; }
  const schalter = "erlaubt_platzierung=" + ($("auto-placement").checked ? "1" : "0") +
                   "&erlaubt_nicht_wiederholbar=" + ($("auto-non-repeatable").checked ? "1" : "0");
  try {
    const vorlagenbericht = await frage("/api/options?pfad=" + encodeURIComponent(path) + "&" + schalter);
    if (sequence !== configLoadSequence) return;
    state.vorlagen = vorlagenbericht.optionen || [];
    state.vorlagenInfo = vorlagenbericht;
    state.vorlagenHinweis = vorlagenbericht.tabelle_unpassend
      ? t("ui.auto.table_unfit", { fassung: vorlagenbericht.fassung,
                                   control_fassung: vorlagenbericht.control_fassung || "?" }) : "";
    planShow();
  } catch (errors) {
    state.vorlagen = [];
    state.vorlagenInfo = null;
    state.vorlagenHinweis = t("ui.auto.options_missing", { grund: errors.message });
    if ($("plan")) planShow();
  }
}

async function benchEinzel() {
  const plan = [];
  for (const eintrag of state.measurePlan.values()) {
    if (eintrag.flaggen) {
      plan.push({ name: eintrag.name, etikett: eintrag.etikett || "",
                  flaggen: eintrag.flaggen });
    } else if ((eintrag.werte || []).length) {
      plan.push({ name: eintrag.name, klasse: eintrag.klasse, typ: eintrag.typ,
                  aktion: eintrag.aktion || "", werte: eintrag.werte });
    }
  }
  if (!plan.length) { $("sweep").textContent = t("ui.sweep.first_value"); return; }
  if (!state.config) { $("sweep").textContent = t("ui.first_config"); return; }
  $("bench-einzeln").disabled = true;
  try {
    const answer = await send("/api/auto", {
      pfad: state.config.pfad, plan,
      zeit_min: Number($("bench-time").value || 60),
      runden: Number($("rounds").value || state.beginning.runden_vorgabe || 5),
      schluessel: state.key,
    });
    if (answer.fehler) { $("sweep").textContent = t("ui.auto.run_works_not", { grund: answer.fehler }); return; }
    $("sweep").textContent = t("ui.auto.running", {
      optionen: answer.optionen.length, kandidaten: answer.kandidaten, zeit: answer.zeit_min });
    pollingStart();
  } catch (errors) {
    $("sweep").textContent = t("ui.auto.run_works_not", { grund: errors.message });
  } finally {
    $("bench-einzeln").disabled = false;
  }
}
let poller = null;
// Wie oft die Options-Seite den Stand des Messlaufes holt — derselbe Wert wie auf der
// Ergebnisseite (10 Sekunden).
const AKTUAL_INTERVALL_S = 10;
function pollingStart() {
  if (poller) clearInterval(poller);
  poller = setInterval(async () => {
    try {
      const snap = await frage("/api/sweep");
      sweepShow(snap);
      if (snap.status_code || ["done", "aborted"].includes(String(snap.status))) {
        clearInterval(poller);
        poller = null;
        // Die gerade gemessenen Kandidaten stehen in der Ablage: Auswertung neu laden.
        if (state.config) auswertungLoad(state.config.pfad);
      }
    } catch (errors) {
      $("sweep").textContent = t("ui.sweep.poll_failed", { grund: errors.message });
    }
  }, AKTUAL_INTERVALL_S * 1000);
}

function sweepShow(snap) {
  const container = $("sweep");
  if (!snap || !snap.status) { container.innerHTML = '<p class="empty">' + t("ui.sweep.still_no_run") + '</p>'; return; }
  const base = snap.basis || {};
  const lines = (snap.ergebnisse || []).map((e) => {
    const verdict = e.urteil || {};
    const gain = verdict.gewinn;
    const cssClass = gain === null || gain === undefined ? "" : gain >= 0 ? "plus" : "minus";
    const mess = e.messung || {};
    return `<tr><td>${e.knopf}</td><td>${text(mess.decode_tok_s)}</td><td>${text(mess.prompt_tok_s)}</td>` +
      `<td>${text(mess.ttft_ms)}</td><td class="gain ${cssClass}">${gain === null || gain === undefined ? "—" : gain + " %"}</td>` +
      `<td>${verdict.nimmt ? t("ui.sweep.take") : ((verdict.gruende || []).join("; ") || t("ui.sweep.keeps_outer"))}</td></tr>`;
  }).join("");
  const pending_events = (snap.ereignisse || []).slice(-4);
  container.innerHTML = `
    <p><b>${snap.status}</b>${snap.schritt ? " · " + snap.schritt : ""} · ${snap.laufzeit_s || 0} s</p>
    <div class="progress"><div style="width:${Math.round((snap.fortschritt || 0) * 100)}%"></div></div>
    <p class="note">${t("ui.sweep.does_just")}: <b>${pending_events.length
      ? pending_events[pending_events.length - 1].replace(/^\d\d:\d\d:\d\d /, "")
      : t("ui.sweep.begins")}</b></p>
    <details class="events small"${snap.status === "running" ? " offen" : ""}>
      <summary>${t("ui.sweep.so_far")}</summary>
      ${(pending_events.join("\n") || t("ui.sweep.still_nothing"))}</details>
    <p>${t("ui.sweep.base", { antworten: text(base.decode_tok_s), lesen: text(base.prompt_tok_s),
       reaktion: text(base.ttft_ms), rauschen: text(snap.rauschen_prozent), kandidaten: text(snap.kandidaten) })}</p>
    ${snap.rauschen_warnt ? `<p class="warning">${t("ui.sweep.noise_warns",
       { rauschen: text(snap.rauschen_prozent) })}</p>` : ""}
    <table class="table"><thead><tr><th>${t("ui.sweep.head.candidate")}</th><th>${t("ui.sweep.head.answers")}</th><th>${t("ui.sweep.head.read")}</th><th>${t("ui.sweep.head.reaction")}</th><th>${t("ui.sweep.head.gain")}</th><th>${t("ui.sweep.head.result")}</th></tr></thead>
    <tbody>${lines}</tbody></table>
    <button class="secondary" id="details">${t("ui.sweep.details")}</button>`;
  $("details").addEventListener("click", () => {
    window.location.href = "/ergebnis.html";
  });
  const top = (snap.ergebnisse || []).filter((e) => e.urteil && e.urteil.nimmt)
    .sort((a, b) => (b.urteil.gewinn || 0) - (a.urteil.gewinn || 0))[0];
  if (!top) return;
  const knopf = document.createElement("button");
  knopf.className = "primary";
  knopf.textContent = t("ui.sweep.group_save", { knopf: top.knopf });
  knopf.title = (top.klasse === "live" || top.klasse === "request")
    ? t("ui.sweep.group_save_live")
    : t("ui.sweep.group_save_config") +
      (top.klasse === "engine" || top.klasse === "server" ? " " + t("ui.sweep.group_save_restart") : "");
  knopf.addEventListener("click", () => groupSave(top));
  container.append(knopf);
}

// Der Helfer nennt Schalter als Datenwert „an“/„aus“ (tuner.py::_aktueller_wert); gezeigt wird der
// Text der Sprache. true/false bleiben daneben möglich, weil andere Stellen sie so schicken.
const display = (value) => {
  if (value === true || value === "an") return t("ui.input.on");
  if (value === false || value === "aus") return t("ui.input.off");
  return (value === null || value === undefined) ? "—" : String(value);
};

// Die breite Ergebnisseite liegt für sich in ergebnis.html + ergebnis.js: sie fragt denselben Lauf ab
// und ein Neuladen dort unterbricht den Messlauf nicht. Hier bleibt nur die schmale Tabelle oben.

// Die beste Gruppe aus dem Messlauf kommt in die Config: alle Änderungen zusammen, geschrieben
// wie über den Button "anwenden". Optionen, die nicht in der Config stehen (der laufende Server
// oder die einzelne Anfrage entscheiden), gehen stattdessen ohne Neustart an den Server.
async function groupSave(top) {
  const changes = (top.anderungen || []).length ? top.anderungen
      : [{ name: top.knopf, wert: top.wert, klasse: top.klasse, aktion: "" }];
  const instant = [];
  for (const change of changes) {
    // Die Zeile dieser Config, nicht die erste mit diesem Namen: mehrere Engines meinen denselben
    // Schalter unterschiedlich (q36: --mtp als Zahl, allgemeine Engine: als Pfad).
    const opt = planOptZeile(change.name, change.klasse) ||
      { name: change.name, klasse: change.klasse, typ: "text" };
    merke(opt, change.wert);
    if (opt.uebernehmbar === false) { instant.push({ name: change.name, wert: change.wert }); continue; }
    direktUebernehmen(change.name, change.wert);
  }
  if (instant.length) await instantTune(instant);
  if (!state.basket.size) return;
  $("with-restart").checked = top.klasse === "engine" || top.klasse === "server";
  try {
    await apply();
  } catch (errors) {
    $("sweep").textContent = t("ui.sweep.save_works_not", { grund: errors.message });
  }
}

// Eine Einstellung, die nicht in der Config steht, wird über /settings am laufenden Server gesetzt.
const numberOrText = (value) => {
  if (value === "an") return true;
  if (value === "aus") return false;
  if (typeof value === "string" && value !== "" && !Number.isNaN(Number(value))) return Number(value);
  return value;
};

async function instantTune(changes) {
  const line = $("sweep");
  if (!state.port) {
    line.textContent = t("ui.instant.without_model",
                        { namen: changes.map((a) => a.name).join(", ") });
    return;
  }
  try {
    const answer = await send("/api/live", {
      port: state.port, aktion: "settings", schluessel: state.key,
      pfad: state.config?.pfad || "",
      daten: Object.fromEntries(changes.map((a) => [a.name, numberOrText(a.wert)])),
    });
    if (answer.fund && answer.fund.length) {
      line.textContent = t("ui.instant.nothing") + ": " +
        answer.fund.map((f) => `${f.name} — ${f.grund}`).join("; ");
      return;
    }
    line.textContent = t("ui.instant.without_restart", { namen: changes.map((a) => a.name).join(", "), code: answer.code });
  } catch (errors) {
    line.textContent = t("ui.instant.works_not", { grund: errors.message });
  }
}

// --------------------------------------------------------------------------- Engine starten

// Der Knopf oben in der Werkzeugzeile, direkt neben „Öffnen": er startet die Engine mit der
// geöffneten Config, ohne dass man die Konsole bemühen muss. Läuft schon eine Engine, hält der
// Helfer sie über das Terminal-Profil an und startet dieselbe Datei neu — derselbe Weg wie beim
// Anwenden, nur ohne Korb.
async function engineStart() {
  const line = $("sweep"), knopf = $("engine-start");
  if (!state.config) { line.textContent = t("ui.first_config"); return; }
  const path = state.config.pfad;
  knopf.disabled = true;
  knopf.textContent = t("ui.engine.starts");
  line.textContent = t("ui.engine.starts_with", { datei: String(path).split("/").pop() });
  try {
    const answer = await send("/api/engine", { aktion: "start", pfad: path });
    line.textContent = answer.ok ? t("ui.engine.starts_asked")
                                   : t("ui.engine.works_not", { grund: answer.fehler || t("ui.engine.unknown_reason") });
  } catch (errors) {
    line.textContent = t("ui.engine.works_not", { grund: errors.message });
  } finally {
    knopf.disabled = false;
    knopf.textContent = t("ui.engine.start");
  }
  try {
    const payload = await frage("/api/beginning");
    state.beginning = payload;
    configChoiceBuild();
    if (state.config?.pfad === path)
      runShow(payload.laufende, (state.config.config || {}).model_name);
  } catch (errors) { /* die Anzeige bleibt stehen, bis die Seite neu lädt */ }
}

// Ein Klick aufs X fragt, das zweite löscht; so wie beim einzelnen Ergebnis auf der Ergebnisseite.
async function engineStop() {
  const line = $("sweep"), knopf = $("engine-stop");
  if (knopf.dataset.safe !== "1") {
    knopf.dataset.safe = "1";
    knopf.textContent = t("ui.engine.stop_again");
    setTimeout(() => {
      if (knopf.isConnected && knopf.dataset.safe === "1") {
        knopf.dataset.safe = "";
        knopf.textContent = t("ui.engine.stop");
      }
    }, 6000);
    return;
  }
  knopf.dataset.safe = "";
  knopf.disabled = true;
  knopf.textContent = t("ui.engine.stops");
  line.textContent = t("ui.engine.stops_all");
  try {
    const answer = await send("/api/engine", { aktion: "alle_stoppen" });
    if (answer.fehler) {
      line.textContent = t("ui.engine.works_not", { grund: answer.fehler });
    } else if (answer.anzahl) {
      line.textContent = t("ui.engine.stopped_number", { anzahl: answer.anzahl });
    } else {
      line.textContent = t("ui.engine.stopped_none");
    }
  } catch (errors) {
    line.textContent = t("ui.engine.works_not", { grund: errors.message });
  } finally {
    knopf.disabled = false;
    knopf.textContent = t("ui.engine.stop");
  }
  try {
    const payload = await frage("/api/beginning");
    state.beginning = payload;
    configChoiceBuild();
    if (state.config) runShow(payload.laufende, (state.config.config || {}).model_name);
  } catch (errors) { /* die Anzeige bleibt stehen, bis die Seite neu lädt */ }
}

// --------------------------------------------------------------------------- Engine neu starten

// Der Knopf in der Leiste oben: derselbe Neustart, den das Anwenden macht — nur von Hand. Der Helfer
// startet dabei die geöffnete Config-Datei selbst, nicht die Startvorgabe: in der stehen die
// abgestimmten Flags nicht, und sie würde die Datei beim Start neu schreiben.
async function engineNewStart() {
  const line = $("sweep"), knopf = $("engine-new");
  if (!state.config) { line.textContent = t("ui.first_config"); return; }
  const path = state.config.pfad;
  knopf.disabled = true;
  knopf.textContent = t("ui.engine.starts_new");
  line.textContent = t("ui.engine.starts_with_new", { datei: String(path).split("/").pop() });
  try {
    const answer = await send("/api/engine", { aktion: "neu_starten", pfad: path });
    line.textContent = answer.ok ? t("ui.engine.starts_asked_new")
                                   : t("ui.engine.restart_works_not", { grund: answer.fehler || t("ui.engine.unknown_reason") });
  } catch (errors) {
    line.textContent = t("ui.engine.restart_works_not", { grund: errors.message });
  } finally {
    knopf.disabled = false;
    knopf.textContent = t("ui.engine.new_start");
  }
  try {
    const payload = await frage("/api/beginning");
    state.beginning = payload;
    configChoiceBuild();
    if (state.config?.pfad === path)
      runShow(payload.laufende, (state.config.config || {}).model_name);
  } catch (errors) { /* die Anzeige bleibt stehen, bis die Seite neu lädt */ }
}

// --------------------------------------------------------------------------- los geht es

// Die schnelle Messung auf dem laufenden Server ist kein Knopf mehr: sie misst das Modell, das gerade
// dient, und nicht die geöffnete Config. Der Helfer-Aufruf /api/measure bleibt und wird auf der
// Ergebnisseite von der Beobachtung benutzt.

$("config").addEventListener("change", (e) => configOpen(e.target.value));
$("group").addEventListener("change", optionsShow);
$("only-possible").addEventListener("change", optionsShow);
$("only-speed").addEventListener("change", optionsShow);
$("also-diagnosis").addEventListener("change", optionsShow);
// ---------------------------------------------------------------- download chip (models page jobs)

// The „Manage models" button leads to the models page in the same tab — like options and result,
// only one view is shown at a time.
$("models").addEventListener("click", () => { window.location.href = "/models.html"; });

// The header chip shows an install run from the models page: it must be seen on the options page
// too, so that nobody loses the overview after switching pages. Same job on both pages.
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
    chip.title = (job.fortschritt && job.fortschritt.zeile) || report.protokoll || "";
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
  chip.onclick = () => { window.location.href = "/models.html"; };
}

async function downloadChipUpdate() {
  try {
    const report = await fetch("/api/models").then((answer) => answer.json());
    if (!report.fehler) downloadChipRender(report);
  } catch (errors) { /* the helper is asked later again: the chip simply stays as it is */ }
}
downloadChipUpdate();
setInterval(downloadChipUpdate, 5000);

// Der Konfigurationsliste hinterhersehen: eine aufgenommene Config, ein Start von außen oder ein
// geänderter Port-Konflikt soll ohne Neuladen zu sehen sein. Gebaut wird nur, wenn sich etwas
// geändert hat — sonst verschwindet mitten in der Auswahl der gerade offene Eintrag.
function configListSign(configs) {
  return (configs || []).map((k) => [k.pfad, k.anzeige, k.port, k.laeuft, k.engine_da,
    k.schreibbar].join("|")).join("\n");
}
async function configListCheck() {
  try {
    const answer = await send("/api/folder", { pfade: [] });
    const alt = state.beginning.configs || [], neu = answer.configs || [];
    if (configListSign(alt) === configListSign(neu)) return;
    state.beginning = { ...state.beginning, configs: neu };
    configChoiceBuild();
    if (state.config) configChoiceSelect(state.config.pfad);
  } catch (errors) { /* der nächste Blick ändert es */ }
}
setInterval(configListCheck, 20000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) configListCheck(); });
$("choose").addEventListener("click", async () => {
  $("choose").textContent = t("ui.choose.open");
  try {
    const answer = await send("/api/pick", { anfang: $("path").value || "" });
    if (answer.pfad) {
      // Der Helfer hat aus der gewählten Datei die Konfiguration gemacht (bei einer Datei von
      // einem anderen Laufwerk: eine Kopie in den eigenen Ordnern). Danach gehört sie in die Liste.
      if (answer.configs) {
        state.beginning = { ...state.beginning, configs: answer.configs };
        configChoiceBuild();
      }
      await configOpen(answer.pfad);
      if (answer.hinweis) notice(answer.hinweis);
    } else if (answer.fehler) $("result").textContent = answer.fehler;
  } finally {
    $("choose").textContent = t("ui.choose.ready");
  }
});
$("apply").addEventListener("click", apply);
$("clear").addEventListener("click", () => { state.basket.clear(); bodyShow(); });
$("bench-einzeln").addEventListener("click", benchEinzel);
$("bench-zusammen").addEventListener("click", benchZusammen);
$("option-suche").addEventListener("input", optionsShow);
$("auto-placement").addEventListener("change", () => { autoOptionsLoad(); planShow(); });
$("auto-non-repeatable").addEventListener("change", () => { autoOptionsLoad(); planShow(); });
$("sweep-abort").addEventListener("click", async () => { await send("/api/sweep/abort", {}); });
$("plan-clear").addEventListener("click", () => {
  state.measurePlan.clear();
  planShow();
  $("sweep").textContent = t("ui.plan.emptied");
});
$("engine-start").addEventListener("click", engineStart);
$("engine-stop").addEventListener("click", engineStop);
$("engine-new").addEventListener("click", engineNewStart);
$("check-config").addEventListener("click", () => configCheck(true));

// --------------------------------------------------------------------------- tuner self-update

// The button left of the engine buttons: one click checks GitHub for a newer Strata
// Tuner and, if there is one, installs it into the tuner's own folder. The helper then
// restarts itself; the page notices the new helper by its marker and reloads.

let tunerMarke = null;

function tunerText(text) {
  const feld = $("tuner-update-text");
  if (feld) feld.textContent = text;
}

function tunerShow(stand) {
  // The pill in the head shows the automatic check: green with the version this folder
  // runs, red with "Update available" when GitHub has a newer one, neutral until that
  // is known (GitHub did not answer). The dot in front takes the color.
  if (!stand || stand.laufend) {
    return;                                  // the update run keeps its own busy look
  }
  const knopf = $("tuner-update");
  knopf.classList.remove("gruen", "rot");
  const fassung = stand.fassung ? " v" + stand.fassung : "";
  if (stand.neuer_stand === false) {
    knopf.classList.add("gruen");
    tunerText("Strata Tuner" + fassung);
  } else if (stand.neuer_stand === true) {
    knopf.classList.add("rot");
    tunerText(t("ui.tuner_update.available"));
  } else {
    tunerText("Strata Tuner" + fassung);
  }
}

async function tunerUpdateKlick() {
  const knopf = $("tuner-update");
  const textAlt = $("tuner-update-text").textContent;
  knopf.disabled = true;
  tunerText(t("ui.tuner_update.checking"));
  const answer = await send("/api/tuner_update", { aktion: "update" });
  if (answer.fehler) {
    notice(answer.fehler);
    knopf.disabled = false;
    tunerText(textAlt);
    frage("/api/tuner_update").then(tunerShow).catch(() => {});
    return;
  }
  if (answer.gleich) {
    notice(t("ui.tuner_update.newest"));
    knopf.disabled = false;
    frage("/api/tuner_update").then(tunerShow).catch(() => {});
    return;
  }
  knopf.disabled = false;
  tunerText(t("ui.tuner_update.updating"));
  tunerUpdateWarten();
}

function tunerUpdateWarten() {
  // The old helper answers until the starter script replaces it; the page reloads only
  // when a helper with another marker answers — that is the new version.
  frage("/api/tuner_update").then((stand) => {
    if (stand && stand.marke && tunerMarke && stand.marke !== tunerMarke) {
      window.location.reload();
      return;
    }
    setTimeout(tunerUpdateWarten, 2000);
  }).catch(() => setTimeout(tunerUpdateWarten, 2000));
}

$("tuner-update").addEventListener("click", tunerUpdateKlick);

function tunerUpdateAnschluss() {
  // Remember which helper run this page belongs to; a run that was already going when the
  // page opened (or a page reload mid-update) keeps waiting instead of showing the idle button.
  // The button's color comes from the check the helper runs at its own start; while that
  // check is still out of reach, the page asks again.
  frage("/api/tuner_update").then((stand) => {
    if (!stand || !stand.marke) return;
    tunerMarke = stand.marke;
    if (stand.laufend) {
      const knopf = $("tuner-update");
      knopf.disabled = true;
      tunerText(t("ui.tuner_update.updating"));
      tunerUpdateWarten();
      return;
    }
    tunerShow(stand);
    if (!stand.geprüft_am || Date.now() / 1000 - stand.geprüft_am > 6 * 3600)
      setTimeout(tunerUpdateAnschluss, 4000);   // the helper refreshed in the background
  }).catch(() => {});
}

// --------------------------------------------------------------------------- Strata-Update

// Die Update-Auskunft holt der Helfer beim Start selbst. Sie nennt die fehlenden Fassungen und
// jede Startdatei, der eine eigene Optionen-Vorlage fehlt — beides steht hier, nicht irgendwo
// darunter, weil die Frage nach einem Update am Anfang steht.
const megBen = (bytes) => bytes > 0 ? " (" + Math.round(bytes / 1000 / 1000) + " MB" + ")" : "";

// Known model update cases (tuner.UPDATE_FAELLE names model, revision and folder —
// nothing is guessed, 31.12.2026, user). The helper asks once per machine inside the
// case's version window: "ja" starts the built-in setup run, "spaeter" leaves it to
// the Models page. The helper stores the answer; the question never comes back.
let updateFrageGellaufen = false;

async function modellUpdateFrage() {
  if (updateFrageGellaufen) return;
  updateFrageGellaufen = true;
  let bericht;
  try {
    bericht = await frage("/api/model_updates");
  } catch (errors) { return; }
  for (const fall of (bericht.faelle || [])) {
    const teil = Number(fall.teil_bytes || 0);
    if (fall.uebernehmen) {
      // the download finished already and only the start files still read the older
      // revision: taking it over needs no download and no new folder
      const ja = window.confirm(t("ui.update_fall_bereit",
                                 { titel: String(fall.titel || ""),
                                   orte: (fall.neu_dateien || []).join("\n") }));
      try {
        await send("/api/model_updates/antwort",
                   { fall: fall.id, aktion: ja ? "ja" : "spaeter" });
      } catch (errors) { /* the answer stays open until the marker can be written */ }
      if (!ja) { notice(t("ui.update_fall_spaeter")); continue; }
      try {
        await send("/api/model_updates/uebernehmen", { fall: fall.id });
        notice(t("ui.update_fall_uebernommen"));
      } catch (errors) { notice(errors.message); }
      continue;
    }
    const frage = t("ui.update_fall_frage",
                    { titel: String(fall.titel || ""),
                      groesse: engineGroesse(Math.max(0, (fall.neue_bytes || 0) - teil)) });
    const ja = window.confirm(teil
                              ? frage + "\n" + t("ui.model.update_part",
                                                { haben: engineGroesse(teil),
                                                  ganz: engineGroesse(fall.neue_bytes) })
                              : frage);
    try {
      await send("/api/model_updates/antwort",
                 { fall: fall.id, aktion: ja ? "ja" : "spaeter" });
    } catch (errors) { /* the answer stays open until the marker can be written */ }
    if (!ja) { notice(t("ui.update_fall_spaeter")); continue; }
    try {
      // no folder named: the built-in Setup-Lauf decides, as every install button does,
      // and links the files the table says stay the same from the folders that hold them
      await send("/api/models/install", { familie: fall.familie, modell: fall.modell,
                                          download: true });
      notice(t("ui.update_fall_ja"));
    } catch (errors) { notice(errors.message); }
  }
}

async function updateFetch() {
  let snap = null;
  try {
    snap = await frage("/api/update");
  } catch (errors) {
    return;
  }
  updateShow(snap);
  if (snap.laufend || snap.pruefung_laeuft) setTimeout(updateFetch, 4000);
}

function updateLine(k) {
  if (k.status === "available") return `${k.name}: ${k.installiert} → ${k.angeboten}${megBen(k.download_bytes)}`;
  return null;
}

function updateShow(snap) {
  const field = $("update");
  const report = snap.bericht;
  field.innerHTML = "";
  if (!report) {
    field.hidden = false;
    field.textContent = t("ui.update.check_running");
    return;
  }
  const newRows = (report.komponenten || []).map(updateLine).filter(Boolean);
  if (report.control && report.control.status === "available") {
    newRows.push(`Control: ${report.control.installiert} → ${report.control.offered}` +
              megBen(report.control.download_bytes || 0));
  }
  if (report.engine && report.engine.status === "available") {
    newRows.push(`Engine: ${report.engine.installiert} → ${report.engine.angeboten}` +
              megBen(report.engine.download_bytes || 0));
  }
  const missing = report.fehlende_vorlagen || [];
  const engineNote = (report.engine && report.engine.status !== "available")
    ? (report.engine_zeile || "") : "";
  if (!report.fehler && !newRows.length && !missing.length && !snap.laufend && !engineNote) {
    field.hidden = true;                       // nichts zu melden: die Leiste bleibt weg
    return;
  }
  field.hidden = false;

  const heading = document.createElement("b");
  heading.textContent = report.fehler ? t("ui.update.not_checked") :
    (newRows.length ? t("ui.update.available") : t("ui.update.newest_state"));
  field.append(heading);

  const versucht = Number(snap["geprüft_am"] || 0);
  if (versucht) {
    // Der Helfer prüft nur beim Start und auf Knopfdruck. Ohne diese Zeile stünde tagelang
    // „up to date“, obwohl die Auskunft von einem früheren Tag ist.
    const termin = new Date(versucht * 1000);
    const uhr = termin.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
    const zeit = termin.toDateString() === new Date().toDateString()
      ? uhr
      : `${termin.toLocaleDateString("en-US", { day: "2-digit", month: "short" })} ${uhr}`;
    const hinweis = document.createElement("span");
    hinweis.className = "zeit";
    hinweis.textContent = t("ui.update.checked_at", { zeit: zeit });
    hinweis.title = termin.toLocaleString("en-US");
    field.append(hinweis);
  }

  for (const text of (report.fehler ? [report.fehler] : newRows)) {
    const line = document.createElement("span");
    line.className = "chip";
    line.textContent = text;
    field.append(line);
  }
  if (engineNote) {
    // Die Engine-Fassung gilt je Karte: der Hinweis nennt cuda13 und dergleichen, damit klar ist,
    // dass eine neuere Engine anderswo liegen kann, aber nicht für diese Karte.
    const line = document.createElement("span");
    line.className = "chip";
    line.textContent = engineNote;
    field.append(line);
  }
  for (const template of missing) {
    const line = document.createElement("span");
    line.className = "chip warn";
    line.textContent = t("ui.update.without_template",
                        { datei: template.name, form: template.form || template.name });
    field.append(line);
  }

  const action = document.createElement("div");
  action.className = "action";
  if (newRows.length && !snap.laufend) {
    const bracket = document.createElement("label");
    bracket.className = "field switch-field";
    bracket.innerHTML = '<input type="checkbox" id="update-stop">' +
      `<span>${t("ui.update.model_stop")}</span>`;
    bracket.title = t("ui.update.model_stop_title");
    if (!report.modell_laeuft) bracket.style.display = "none";
    action.append(bracket);
    const knopf = document.createElement("button");
    knopf.className = "primary";
    knopf.textContent = t("ui.update.now");
    knopf.title = t("ui.update.now_title");
    knopf.addEventListener("click", async () => {
      knopf.disabled = true;
      const answer = await send("/api/update", {
        aktion: "update", port: state.port || 0,
        modell_stopp: $("update-stop") ? $("update-stop").checked : false,
      });
      if (answer.fehler) notice(answer.fehler);
      updateFetch();
    });
    action.append(knopf);
  }
  const check = document.createElement("button");
  check.className = "secondary";
  check.textContent = t("ui.update.again");
  check.addEventListener("click", async () => {
    await send("/api/update", { aktion: "pruefen" });
    updateFetch();
  });
  action.append(check);
  if (snap.laufend) {
    const run = document.createElement("span");
    run.className = "chip";
    run.textContent = t("ui.update.running");
    action.append(run);
  }
  if (snap.meldung) {
    const reason = document.createElement("span");
    reason.className = "chip warn";
    reason.textContent = snap.meldung;
    action.append(reason);
  }
  field.append(action);

  if (snap.protokoll) {
    const protokoll = document.createElement("pre");
    protokoll.textContent = snap.protokoll;
    field.append(protokoll);
  }
}

// Die Ergebnisseite liegt als eigene Seite in ergebnis.html: sie lädt für sich neu, und der Messlauf
// läuft dabei im Helfer weiter. Diese Seite hier ist davon unabhängig neu ladbar.

// --------------------------------------------------------------------------- Startbarkeit prüfen

// Der Prüfbericht zu einer Startdatei: was einen Start blockiert, steht offen da — die Zeilen, die
// nur etwas bestätigen oder einen Stand nennen, bleiben eingeklapt. Der Bericht kommt vom Helfer,
// der die Engine selbst fragt; die Seite erfindet keine Regel.
function checkZeile(fund) {
  const line = document.createElement("li");
  line.className = "check-" + fund.befund;
  const label = document.createElement("b");
  label.textContent = t("ui.check.punkt." + fund.punkt);
  line.append(label);
  line.append(document.createTextNode(" " + (fund.text || "")));
  if (fund.wert !== "" && fund.wert !== null && fund.wert !== undefined) {
    const value = document.createElement("code");
    value.textContent = hausKurz(fund.wert);
    line.append(value);
  }
  return line;
}

function checkRest(weiche, elemente) {
  // Was nichts zu melden hat — die Zeilen, die etwas bestätigt haben, einen Stand nennen oder die
  // Dateien derselben Konfiguration — bleibt eingeklapt und kommt erst auf Klappen zum Vorschein.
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

function checkShow(bericht, manuell) {
  const field = $("check");
  if (!field) return;
  const wichtig = (bericht && bericht.prüfung || []).filter((f) => f.befund === "fehler"
    || f.befund === "warnung");
  if (!bericht || !bericht.pfad || (!wichtig.length && !manuell)) {
    // Der Auto-Lauf beim Config-Waehlen bleibt stumm, solange nichts zu melden ist: ein Fehler
    // oder eine Warnung blendet die Karte ein, und der Knopf "Check Config" zeigt sie auch
    // dann, wenn alles in Ordnung ist.
    field.hidden = true; field.innerHTML = ""; return;
  }
  field.hidden = false;
  field.classList.remove("kompakt");
  field.innerHTML = "";

  const head = document.createElement("div");
  head.className = "cards-head";
  const title = document.createElement("h2");
  title.textContent = t("helper.check.config_title", { anzeige: bericht.anzeige || bericht.pfad });
  head.append(title);
  const badge = document.createElement("span");
  badge.className = "chip" + (bericht.ok ? "" : " warn");
  badge.textContent = t("ui.check.befund." + bericht.befund);
  head.append(badge);
  field.append(head);

  const weiche = (bericht.prüfung || []).filter((f) => f.befund !== "fehler"
    && f.befund !== "warnung");
  if (!wichtig.length) field.classList.add("kompakt");
  if (wichtig.length) {
    const lines = document.createElement("ul");
    lines.className = "check-lines";
    for (const fund of wichtig) lines.append(checkZeile(fund));
    field.append(lines);
    // Right where the findings are: the repair button. It runs the same heal chain the
    // Update-Lauf applies to every file (strata_io.heal_config_file) on this one file,
    // lists what was repaired, and re-runs the check so the card shows the new state.
    const repair = document.createElement("button");
    repair.className = "secondary check-repair";
    repair.textContent = t("ui.check.repair");
    repair.onclick = async () => {
      try {
        const answer = await send("/api/repair", { pfad: bericht.pfad });
        const meldungen = (answer && answer.meldungen) || [];
        const done = document.createElement("p");
        done.className = "note check-repaired";
        done.textContent = meldungen.length
          ? t("ui.check.repaired", { zahl: meldungen.length })
          : t("ui.check.repaired_none");
        field.append(done);
        for (const m of meldungen) {
          const p = document.createElement("p");
          p.className = "note check-repaired";
          p.textContent = m;
          field.append(p);
        }
        configCheck(true);
      } catch (err) {
        const fail = document.createElement("p");
        fail.className = "note check-repaired";
        fail.textContent = (err && err.message) || String(err);
        field.append(fail);
      }
    };
    field.append(repair);
  } else {
    // Nichts zu melden: der Hinweis sitzt in der Kopfzeile, die Karte bleibt eine Zeile hoch.
    const ok = document.createElement("span");
    ok.className = "note";
    ok.textContent = t("ui.check.alles_ok");
    head.append(ok);
  }

  const dateien = (bericht.dateien || []).slice();
  const dateienWarnung = dateien.some((datei) => !datei.da);
  if (dateien.length && dateienWarnung) field.append(checkChips(dateien));
  const verbergen = [];
  if (dateien.length && !dateienWarnung) verbergen.push(checkChips(dateien));
  if (weiche.length || verbergen.length) {
    const [umschalter, ruhe] = checkRest(weiche, verbergen);
    if (!wichtig.length) head.append(umschalter);
    else field.append(umschalter);
    field.append(ruhe);
  }
  engineBlock(field, bericht);
}

function checkChips(dateien) {
  const files = document.createElement("div");
  files.className = "check-files";
  for (const datei of dateien) {
    const chip = document.createElement("span");
    chip.className = "chip" + (datei.da ? "" : " warn");
    chip.textContent = datei.art + ": " + String(datei.pfad).split("/").pop();
    chip.title = hausKurz(datei.pfad);
    files.append(chip);
  }
  return files;
}

// --------------------------------------------------------------------------- die fehlende Formen-Engine

// Eine Config mit component:strata-<form> braucht eine eigene Engine, und ein Start holt sie nie
// nach (strata_control/shape_engine.py: „Starting a model never downloads an engine“). Was der Feed
// für diese Form bereithält, fragt die Seite ab und zeigt sie, bevor sie nach dem Download fragt;
// geholt wird die Engine danach über Strata selbst (shape_engine.refresh).
const engineInfo = {};
let engineTimer = null;

function engineGroesse(bytes) {
  if (bytes === null || bytes === undefined) return "—";
  return (bytes / 1e9).toLocaleString("en-US", { maximumFractionDigits: 1 }) + " GB";
}

async function engineBlock(field, bericht) {
  const fund = (bericht.prüfung || []).find((f) => f.punkt === "engine" && f.form);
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
      try { engineInfo[fund.form] = await send("/api/engine/info", { form: fund.form }); }
      catch (errors) { engineInfo[fund.form] = { fehler: errors.message }; }
    }
    const stand = engineInfo[fund.form] || {};
    const paket = stand.paket || {};
    if (stand.hier) {
      zeile.textContent = t("ui.engine.hier", { fassung: stand.hier });
      knopf.hidden = true;
    } else if (paket.download) {
      zeile.textContent = t("ui.engine.paket", { fassung: paket.fassung,
                                                 download: engineGroesse(paket.download),
                                                 platte: engineGroesse(paket.platte) });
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
      configCheck();
      return;
    }
    await groesse();
  };

  knopf.onclick = async () => {
    const paket = (engineInfo[fund.form] || {}).paket || {};
    const frageText = t("ui.engine.ask", { name: fund.form, download: engineGroesse(paket.download),
                                           platte: engineGroesse(paket.platte) });
    if (!window.confirm(frageText)) return;
    knopf.disabled = true;
    try { await send("/api/engine/fetch", { form: fund.form, bestaetigt: true }); }
    catch (errors) { zeile.textContent = errors.message; }
    knopf.disabled = false;
    await sehen();
  };
  await sehen();
}

// Der Prüfbericht zu einer Config: er wird beim Laden mitgeholt und auf Knopfdruck neu geholt.
// Welche Antwort zählt, entscheidet die Folge — sonst überschreibt ein langsamer Bericht einer
// zuvor geöffneten Config den gerade offenen. Der Knopf heisst manuell: nur er zeigt die Karte
// auch dann, wenn die Prüfung nichts zu melden hat.
let checkFolge = 0;

async function configCheck(manuell = false) {
  const path = state.config?.pfad || $("path").value.trim();
  const field = $("check");
  if (!path) { notice(t("helper.no_config")); return; }
  const folge = ++checkFolge;
  const knopf = $("check-config");
  if (knopf) knopf.disabled = true;
  if (field && manuell) {
    field.hidden = false;
    field.innerHTML = `<div class="cards-head"><h2>${text(t("helper.check.running"))}</h2></div>`;
  }
  try {
    const bericht = await send("/api/check", { pfad: path });
    if (folge === checkFolge) checkShow(bericht, manuell);
  } catch (errors) {
    // Der Bericht ist die Antwort des Helfers: ein Fehler gehört in das Feld, nicht über die Seite.
    // Auch der Auto-Lauf zeigt ihn — ohne Antwort ist nicht zu beurteilen, ob die Config startet.
    if (folge === checkFolge && field) {
      field.hidden = false;
      field.classList.remove("kompakt");
      field.innerHTML = `<div class="cards-head"><h2>${text(t("helper.check.running"))}</h2>` +
        `<span class="chip warn">${text(errors.message)}</span></div>`;
    }
  } finally {
    if (folge === checkFolge && knopf) knopf.disabled = false;
  }
}

lexiconLoad().then(() => {
  pageTextsAdjust();
  planSteuerFeld("rounds", 1, 9);
  planSteuerFeld("bench-time", 10, 600);
  beginningLoad().then(() => {
    $("footer-links").textContent = t("ui.footer.helper",
                                      { terminal: hausKurz(state.beginning.terminal || ""),
                                        fassung: state.beginning.fassung || "" });
  });
  updateFetch();
  tunerUpdateAnschluss();
  modellUpdateFrage();
});
