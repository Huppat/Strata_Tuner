"use strict";

const state = { beginning: {}, config: null, options: [], basket: new Map(), measurePlan: new Map(),
                  ranges: new Map(), port: null, key: null };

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
  const payload = await answer.json().catch(() => ({ fehler: "keine Antwort" }));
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
  const first = configs.find((k) => k.pfad === pendingPath) ||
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
  const groups = new Map();
  for (const k of state.beginning.configs || []) {
    const caption = k.familie || t("ui.config_without_family");
    if (!groups.has(caption)) groups.set(caption, []);
    groups.get(caption).push(k);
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
    state.ranges = new Map(Object.entries(plan.bereiche || {}).map(([k, v]) => [k, entries(v)]));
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
        bereiche: Object.fromEntries(state.ranges),
        korb: Object.fromEntries(state.basket),
      } });
    } catch (errors) {
      // Beim nächsten Öffnen der Seite steht der Plan wieder; hier nicht stören.
    }
  }, 400);
}

async function configOpen(path) {
  if (!path) { notice(t("ui.config_first_choose")); return; }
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
    if (payload.hinweis) notice(payload.hinweis);
  }
  if (state.config && state.config.pfad !== ziel) {
    // Andere Config = andere Optionen: der Messplan passt dann nicht mehr.
    state.measurePlan.clear();
    state.ranges.clear();
  }
  state.config = payload;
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
  if (opt.typ === "pfadliste") return t("ui.values.path_list");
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
        .filter((z) => !onlySpeed || z.opt.tempo);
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
  if (!visible) container.innerHTML = `<p class="empty">${t("ui.no_option")}</p>`;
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
  if (verdict.anwendbar) newCell.append(inputBuild(opt, line.aktuell));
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
      const [klasse, wahltext] = scoreWahl(gemessen.status);
      verdictNode.innerHTML = `<span class="score-chip ${klasse}">${text(wahltext)}</span>` +
        ` <small>${gemessen.median === null ? "—" : (gemessen.median > 0 ? "+" : "") + gemessen.median + " %"} · n=${gemessen.n}</small>`;
      verdictNode.title = [t("ui.score.tip.single", { n: gemessen.n, gut: gemessen.n_gut })];
    } else {
      verdictNode.innerHTML = `<span class="ok">${opt.ergebnis || answerText(opt.antwort)}</span>`;
      verdictNode.title = opt.ergebnis_lang || ((state.beginning.antwortklassen || {})[opt.antwort] || {}).text || "";
    }
  }
  nodes.append(verdictNode);
  return nodes;
}

function answerText(answer) {
  const cssClass = state.beginning.antwortklassen[answer];
  return cssClass ? cssClass.titel : answer;
}

// Die Schrittweite kommt aus dem Katalog, nicht aus einer Heuristik über min und max.
// Integer nutzt Schritt 1; jede Kommazahl hat ihre eigene, im Katalog eingetragene Schrittweite.
function stepSize(opt) {
  if (opt.schritt) return String(opt.schritt);
  if (opt.typ === "int") return "1";
  if (opt.typ === "reasoning") return "0.01";
  return opt.typ === "number" ? "any" : undefined;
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
  for (const t of texts) {
    if (opt.typ === "int" || opt.typ === "number") {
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

function inputBuild(opt, current) {
  if (opt.typ === "bool") {
    const field = document.createElement("select");
    field.innerHTML = `<option value="">${t("ui.input.without_statement")}</option>` +
      `<option value="an">${t("ui.input.on")}</option>` +
      `<option value="aus">${t("ui.input.off")}</option>`;
    const before = defaultValueValue(opt, current) || "";
    field.value = before;
    field.dataset.name = opt.name;
    field.title = t("ui.input.before_busy_current") +
                 (before ? ": " + display(before) : t("ui.input.default_column"));
    field.addEventListener("change", () => merke(opt, field.value === "an" ? true : field.value === "aus" ? null : undefined));
    return field;
  }
  if (opt.typ === "reasoning") {
    // Inkling hat benannte Stufen und zusätzlich einen Zahlenbereich. Wer eine Stufe wählt,
    // bekommt ihre Zahl ins Feld — das Feld trägt den wirklichen Wert, die Pfeiltasten
    // schalten von dort, und angewendet wird die Zahl, nicht der Name der Stufe.
    const frame = document.createElement("div");
    const stufen = new Map(opt.stufen || []);
    const choice = document.createElement("select");
    choice.innerHTML = `<option value="">${t("ui.input.name_or_number")}</option>` +
      opt.werte.map((w) => `<option value="${w}">${w}</option>`).join("");
    const numberField = document.createElement("input");
    numberField.type = "number";
    numberField.min = opt.min;
    numberField.max = opt.max;
    numberField.step = stepSize(opt);
    numberField.placeholder = t("ui.input.number_to", { von: "0,00", bis: "1,00" });
    const before = defaultValueValue(opt, current);
    if (before !== null && opt.werte.map(String).includes(String(before))) {
      choice.value = String(before);
      numberField.value = stufen.has(String(before)) ? String(stufen.get(String(before))) : "";
    } else if (before !== null) numberField.value = before;
    choice.dataset.name = opt.name;
    numberField.dataset.name = opt.name;
    frame.title = t("ui.input.reasoning_title");
    choice.addEventListener("change", () => {
      if (choice.value && stufen.has(choice.value)) {
        numberField.value = String(stufen.get(choice.value));
        merke(opt, numberField.value);
      } else {
        numberField.value = "";
        merke(opt, undefined);
      }
    });
    numberField.addEventListener("change", () => {
      // Eine eigene Zahl verlässt die Stufe: die Auswahl bleibt nur stehen, während sie passt.
      if (numberField.value !== "" && numberField.value !== String(stufen.get(choice.value)))
        choice.value = "";
      merke(opt, numberField.value === "" ? undefined : numberField.value);
    });
    frame.append(choice, numberField);
    return frame;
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
      if (zahl === null) { merke(opt, field.value === "" ? undefined : field.value); return; }
      field.value = String(zahl);
      merke(opt, field.value);
    };
    const before = defaultValueValue(opt, current);
    if (before !== null) field.value = String(before);
    field.dataset.name = opt.name;
    field.placeholder = t("ui.input.raummass_placeholder");
    field.title = t("ui.input.raummass_title");
    field.addEventListener("change", umwandeln);
    field.addEventListener("keydown", (ereignis) => {
      if (ereignis.key !== "ArrowUp" && ereignis.key !== "ArrowDown") return;
      ereignis.preventDefault();
      const richtung = ereignis.key === "ArrowUp" ? 1 : -1;
      const zahl = deute(field.value);
      const grund = zahl !== null ? zahl : Number(String(defaultValueValue(opt, current) ?? opt.min ?? 0));
      let neu = (Number.isFinite(grund) ? grund : 0) + richtung * (ereignis.altKey ? 131072 : 1024);
      if (opt.min !== null && opt.min !== undefined && neu < Number(opt.min)) neu = Number(opt.min);
      if (opt.max !== null && opt.max !== undefined && neu > Number(opt.max)) neu = Number(opt.max);
      field.value = String(neu);
      merke(opt, field.value);
    });
    return field;
  }
  const nummerisch = opt.typ === "int" || opt.typ === "number";
  if (opt.werte.length && !nummerisch) {
    const field = document.createElement("select");
    field.innerHTML = `<option value="">${t("ui.input.without_statement")}</option>` + opt.werte.map((w) => `<option value="${w}">${w}</option>`).join("");
    const before = defaultValueValue(opt, current) || "";
    field.value = before;
    field.dataset.name = opt.name;
    field.title = t("ui.input.before_busy_current") + (before ? ": " + display(before) : t("ui.input.default_column"));
    field.addEventListener("change", () => merke(opt, field.value || undefined));
    return field;
  }
  const field = document.createElement("input");
  field.type = opt.typ === "number" ? "number" : opt.typ === "int" ? "number" : "text";
  if (opt.min !== null) field.min = opt.min;
  if (opt.max !== null) field.max = opt.max;
  const step = stepSize(opt);
  if (step) field.step = step;
  if (opt.typ === "number") field.setAttribute("inputmode", "decimal");
  const before = defaultValueValue(opt, current);
  if (before !== null) field.value = before;
  field.placeholder = t("ui.input.test_value");
  field.title = (rangeText(opt) || t("ui.input.after_statement")) +
                (step && step !== "any" && step !== "1" ? t("ui.input.steps", { schritt: step }) : "") +
                (before === null ? "" : (current === null || current === undefined || current === ""
                    ? t("ui.input.before_busy_base_value", { wert: before })
                    : t("ui.input.before_busy_current")));
  field.dataset.name = opt.name;
  field.addEventListener("change", () => merke(opt, field.value === "" ? undefined : field.value));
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
    return fragment;
  }
  return field;
}

// --------------------------------------------------------------------------- Sammelkorb

function merke(opt, value) {
  // Ein eingetragener Wert ist ein Kandidat für den Messlauf, noch keine Änderung an der Config.
  if (value === undefined) { state.measurePlan.delete(opt.name); planShow(); return; }
  const shown = value === true ? "an" : (value === null || value === "aus") ? "aus" : String(value);
  state.ranges.delete(opt.name);   // dieselbe Option: entweder Testwert oder Bereich
  state.measurePlan.set(opt.name, {
    name: opt.name, klasse: opt.klasse, typ: opt.typ, aktion: liveAction(opt), werte: [shown],
  });
  planShow();
}

function liveAction(opt) {
  if (opt.klasse === "live") return "settings";
  return "";
}

function direktUebernehmen(name, value) {
  const hit = state.options.find((z) => z.opt.name === name && z.urteil.anwendbar);
  const cssClass = hit ? hit.opt.klasse : "engine";
  // Die Schlüssel heißen wie beim Helfer (/api/apply): name/wert/klasse/aktion. Der Korb zeigt
  // und sendet dasselbe Stück — bis 24.12.2026 stand der Wert unter „value", die Anzeige und
  // der Helfer lasen „wert": die Liste zeigte nur „—", und die Anwendung lief ohne Wert.
  state.basket.set(name, { name, wert: value, klasse: cssClass, aktion: hit ? liveAction(hit.opt) : "" });
  bodyShow();
}

function bodyShow() {
  const container = $("body");
  container.innerHTML = "";
  planSecure();
  if (!state.basket.size) {
    container.innerHTML = `<p class="empty">${t("ui.basket.empty")}</p>`;
    $("apply").disabled = true;
    return;
  }
  $("apply").disabled = false;
  for (const [name, change] of state.basket) {
    const line = document.createElement("div");
    line.className = "piece";
    line.innerHTML = `<span>${name}<br><span class="value">→ ${change.wert === true ? t("ui.input.on") : change.wert === null ? t("ui.input.off") : text(change.wert)}</span></span>`;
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
// Angewendet wird hier nichts — die Häkchen und Knöpfe füllen nur Korb und Messplan.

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

function scoreWahl(status) {
  if (status === "bestaetigt_schneller") return ["ok", t("ui.score.status.confirmed")];
  if (status === "schneller") return ["ok", t("ui.score.status.faster")];
  if (status === "qualitaet_verloren") return ["warn", t("ui.score.status.quality")];
  if (status === "langsamer") return ["warn", t("ui.score.status.slower")];
  return ["neutral", t("ui.score.status.neutral")];
}

function scoreNehme(opt, an) {
  // Das Häkchen legt eine Option in den Korb (oder wieder heraus) — wie der Korb selbst.
  if (an) {
    state.basket.set(opt.name, { name: opt.name, wert: opt.wert,
                                 klasse: opt.klasse || "engine", aktion: opt.aktion || "" });
  } else {
    state.basket.delete(opt.name);
  }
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
    const [klasse, wahltext] = scoreWahl(opt.status);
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
    if (opt.wert !== null && opt.wert !== undefined) {
      const haekchen = document.createElement("input");
      haekchen.type = "checkbox";
      haekchen.checked = state.basket.has(opt.name);
      haekchen.title = t("ui.score.take");
      haekchen.addEventListener("change", () => scoreNehme(opt, haekchen.checked));
      zeile.append(haekchen);
    }
    feld.append(zeile);
  }
  if (empfehlung.length) {
    const tat = document.createElement("div");
    tat.className = "action";
    const knopf = document.createElement("button");
    knopf.className = "primary";
    knopf.textContent = t("ui.score.take_all");
    knopf.addEventListener("click", () => {
      empfehlung.forEach((opt) => state.basket.set(opt.name, {
        name: opt.name, wert: opt.wert, klasse: opt.klasse || "engine", aktion: opt.aktion || "" }));
      bodyShow();
      scoreZeige(daten);
    });
    const merker = document.createElement("button");
    merker.className = "secondary";
    merker.title = t("ui.score.plan.tip");
    merker.textContent = t("ui.score.plan");
    merker.addEventListener("click", scoreMerkeGruppe);
    tat.append(knopf, merker);
    feld.append(tat);
  }
  const fuss = document.createElement("p");
  fuss.className = "note";
  fuss.textContent = t("ui.score.used_runs", { anzahl: (daten.laeufe || []).length });
  feld.append(fuss);
  container.append(feld);
  // Die Liste malt den Mess-Badge in der Ergebnis-Spalte: erst mit den Daten hierher.
  if (state.options && state.options.length) optionsShow();
}

function scoreMerkeGruppe() {
  // Die Empfehlung als Messgruppe vormerken: der „zusammen messen“-Knopf kann sofort los.
  const empfehlung = (scoreStand.daten && scoreStand.daten.empfehlung) || [];
  empfehlung.forEach((opt) => {
    const treffer = (state.options.find((z) => z.opt.name === opt.name) || {}).opt;
    const shown = opt.wert === true ? "an"
      : (opt.wert === null || opt.wert === false || opt.wert === "aus") ? "aus" : String(opt.wert);
    state.ranges.delete(opt.name);
    state.measurePlan.set(opt.name, {
      name: opt.name,
      klasse: opt.klasse || (treffer ? treffer.klasse : "engine"),
      typ: treffer ? treffer.typ : "string",
      aktion: opt.aktion || (treffer ? liveAction(treffer) : ""),
      werte: [shown],
    });
  });
  planShow();
  planSecure();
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

// --------------------------------------------------------------------------- Messlauf

// Der Messplan ist Zustand: Testwerte und Wertebereiche bleiben einen Neuaufbau
// über erhalten. Beide Karten werden aus dem Zustand neu aufgebaut.
//   zustand.messplan  Name -> {name, klasse, typ, aktion, werte: […]}
//   zustand.bereiche  Name -> {name, klasse, typ, aktion, text} oder {von, bis, schritte}

function planShow() {
  const container = $("plan");
  container.innerHTML = "";
  planSecure();
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = t("ui.plan.note");
  container.append(note);

  for (const entry of state.measurePlan.values()) container.append(planLineTest(entry));
  for (const entry of state.ranges.values()) container.append(planLineRange(entry));
  if (!state.measurePlan.size && !state.ranges.size) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = t("ui.plan.empty");
    container.append(empty);
  }

  const fit = state.options.filter((z) =>
    z.urteil.anwendbar && ["int", "number", "enum", "enums", "reasoning"].includes(z.opt.typ));
  const choice = document.createElement("select");
  choice.id = "plan-auswahl";
  choice.disabled = !fit.length;
  choice.innerHTML = `<option value="">${t("ui.plan.choice")}</option>` +
    fit.map((z) => `<option value="${z.opt.name}">${z.opt.name} — ${z.opt.deutsch.slice(0, 60)}</option>`).join("");
  choice.addEventListener("change", () => {
    if (!choice.value) return;
    rangeBuild(choice.value);
    choice.value = "";
  });
  container.append(choice);
}

const nameSpan = (name) => `<span class="name">${name}</span>`;

function routeButton(entry, collection) {
  const route = document.createElement("button");
  route.className = "secondary";
  route.textContent = "✕";
  route.title = t("ui.plan.path_title");
  route.addEventListener("click", () => { collection.delete(entry.name); planShow(); });
  return route;
}

function planLineTest(entry) {
  const series = document.createElement("div");
  series.className = "plan-line test";
  series.innerHTML = nameSpan(entry.name);
  const values = document.createElement("span");
  values.className = "values";
  values.textContent = "= " + entry.werte.join(", ");
  series.append(values, routeButton(entry, state.measurePlan));
  const hit = state.options.find((z) => z.opt.name === entry.name && z.urteil.anwendbar);
  const canApply = hit ? hit.opt.uebernehmbar !== false : true;
  if (!canApply) {
    // Diese Option steht nicht in der Config: sie kommt vom laufenden Server oder aus der Anfrage.
    // Zum Messen taugt sie, zum Hinschreiben nicht.
    const merk = document.createElement("small");
    merk.className = "values";
    merk.textContent = t("ui.plan.only_measure");
    merk.title = t("ui.plan.only_measure_title");
    series.append(merk);
    return series;
  }
  const direkt = document.createElement("button");
  direkt.className = "secondary";
  direkt.textContent = t("ui.plan.over_take");
  direkt.title = t("ui.plan.over_take_title") +
                 (entry.klasse === "engine" ? " " + t("ui.plan.over_take_engine_restart") : "");
  direkt.addEventListener("click", () => {
    const value = entry.werte[0];
    direktUebernehmen(entry.name, value === "an" ? true : value === "aus" ? null : value);
  });
  series.append(direkt);
  return series;
}

function rangeBuild(name) {
  if (state.ranges.has(name)) { planShow(); return; }
  const hit = state.options.find((z) => z.opt.name === name && z.urteil.anwendbar);
  if (!hit) return;
  const opt = hit.opt;
  const entry = { name, klasse: opt.klasse, typ: opt.typ, aktion: liveAction(opt) };
  // Der Tuner nimmt den Messvorschlag des Katalogs, sonst die harte Grenze der Engine.
  const spread = (opt.vorschlag && opt.vorschlag.length === 2) ? opt.vorschlag : null;
  const von = spread ? spread[0] : opt.min;
  const to = spread ? spread[1] : opt.max;
  const withoutRange = von === null || von === undefined || to === null || to === undefined;
  if (["enum", "enums", "reasoning"].includes(opt.typ) || withoutRange) {
    // Aufzählung oder kein bekannter Bereich: die Werte stehen als Liste da. Semikolon und neue
    // Zeile trennen die Werte, damit ein Dezimalkomma innerhalb einer Zahl erhalten bleibt.
    const listUp = ["enum", "enums", "reasoning"].includes(opt.typ);
    entry.text = listUp ? (opt.werte || []).join("; ") : "";
    entry.tipp = listUp ? t("ui.plan.values_separate")
        : (rangeText(opt) || t("ui.plan.no_range")) + " — " + t("ui.plan.values_entry");
  } else {
    entry.von = von;
    entry.bis = to;
    entry.schritte = 4;
    entry.schritt = stepSize(opt) || "any";
    entry.tipp = rangeText(opt) || "";
  }
  state.measurePlan.delete(name);   // dieselbe Option: entweder Testwert oder Bereich
  state.ranges.set(name, entry);
  planShow();
}

function planLineRange(entry) {
  const series = document.createElement("div");
  series.className = "plan-line area";
  series.innerHTML = nameSpan(entry.name);
  if (entry.text !== undefined) {
    const field = document.createElement("input");
    field.type = "text";
    field.value = entry.text;
    field.title = entry.tipp || t("ui.plan.values_separate");
    field.placeholder = t("ui.plan.placeholder_values");
    field.style.gridColumn = "2 / 5";
    field.addEventListener("change", () => { entry.text = field.value; });
    series.append(field);
  } else {
    for (const caption of ["von", "bis", "schritte"]) {
      const field = document.createElement("input");
      field.type = "number";
      field.value = entry[caption];
      field.title = caption === "schritte" ? t("ui.plan.steps_title") : (entry.tipp || t(`ui.plan.${caption}`));
      if (caption === "schritte") { field.min = 2; field.max = 24; field.step = "1"; }
      else if (entry.typ === "int") field.step = "1";
      else { field.step = entry.schritt || "any"; field.setAttribute("inputmode", "decimal"); }
      field.addEventListener("change", () => { entry[caption] = field.value; });
      series.append(field);
    }
  }
  series.append(routeButton(entry, state.ranges));
  return series;
}

async function sweepStart() {
  const knopfe = [];
  for (const entry of state.measurePlan.values()) {
    if ((entry.werte || []).length) {
      knopfe.push({ name: entry.name, klasse: entry.klasse, typ: entry.typ,
                    aktion: entry.aktion || "", werte: entry.werte });
    }
  }
  for (const entry of state.ranges.values()) {
    const grundlage = { name: entry.name, klasse: entry.klasse, typ: entry.typ, aktion: entry.aktion || "" };
    if (entry.text !== undefined) {
      // Der Server parse den Text anhand des Katalogtyps; Dezimalkommas bleiben dabei erhalten.
      grundlage.werte = String(entry.text || "");
    } else {
      grundlage.von = entry.von;
      grundlage.bis = entry.bis;
      grundlage.schritte = entry.schritte;
    }
    knopfe.push(grundlage);
  }
  if (!knopfe.length) { $("sweep").textContent = t("ui.sweep.first_value"); return; }
  if (!state.config) { $("sweep").textContent = "Erst eine Config laden."; return; }
  $("sweep-start").disabled = true;
  try {
    const answer = await send("/api/sweep", {
      pfad: state.config.pfad,
      knopfe,
      runden: Number($("rounds").value || state.beginning.runden_vorgabe || 5),
      schwelle: Number($("threshold").value || 3),
      schluessel: state.key,
    });
    if (answer.fehler) { $("sweep").textContent = t("ui.sweep.start_works_not", { grund: answer.fehler }); return; }
    const groupText = (answer.gruppe || []).join(", ") || t("ui.sweep.no_change");
    $("sweep").textContent = t("ui.sweep.started",
      { anzahl: answer.kandidaten || 1, gruppe: groupText }) +
      ((answer.variiere || []).length ? ", " + t("ui.sweep.varies", { werte: (answer.variiere || []).join(", ") }) : "");
    pollingStart();
  } catch (errors) {
    $("sweep").textContent = t("ui.sweep.start_works_not", { grund: errors.message });
  } finally {
    $("sweep-start").disabled = false;
  }
}

// --------------------------------------------------------------- das automatische Tunen

const autoOptions = { markiert: new Set() };

function autoOptionsShow(templates) {
  const field = $("options-listing");
  if (templates.fehler) { field.textContent = t("ui.auto.options_missing", { grund: templates.fehler }); return; }
  const line = (entry) => {
    const candidates = (entry.kandidaten || []).join(", ");
    const small = (text) => `<span class="small">${text}</span>`;
    return `<label class="option">
      <input type="checkbox" data-options="${entry.id}" ${autoOptions.markiert.has(entry.id) ? "checked" : ""}>
      <span class="option-head"><b>${entry.etikett}</b> <span class="small">(${entry.antwort})</span></span>
      ${small((entry.aenderungen || []).map((a) => a.name + " = " + a.wert).join(", "))}
      ${candidates ? small(t("ui.auto.measurements", { werte: candidates })) : ""}
      ${(entry.ungeprueft || []).length ? small(t("ui.auto.condition_unchecked", { bedingungen: entry.ungeprueft.join(", ") })) : ""}
      ${small(entry.herkunft || "")}
    </label>`;
  };
  const series = (templates.optionen || []).map(line).join("");
  const leftOut = (templates.ausgelassen || []).length
    ? `<p class="small">${t("ui.auto.not_in_offer")}: ${templates.ausgelassen
        .map((a) => a.id + " — " + a.grund).join(", ")}</p>` : "";
  field.innerHTML = series + leftOut;
  $("auto-note").textContent = t("ui.auto.note", {
      anzahl: (templates.optionen || []).length,
      familie: templates.familie || "?",
      backend: templates.backend ? " / " + templates.backend : "",
      fassung: templates.fassung || "?",
    }) +
    (templates.tabelle_unpassend
      ? " — " + t("ui.auto.table_unfit", {
          fassung: templates.fassung, control_fassung: templates.control_fassung || "?" })
      : "");
}

async function autoOptionsLoad(path = state.config?.pfad, sequence = configLoadSequence) {
  if (!path) { $("options-listing").textContent = t("ui.first_config"); return; }
  try {
    const templates = await frage("/api/options?pfad=" + encodeURIComponent(path));
    if (sequence !== configLoadSequence) return;
    autoOptionsShow(templates);
  } catch (errors) {
    if (sequence === configLoadSequence)
      $("options-listing").textContent = t("ui.auto.options_missing", { grund: errors.message });
  }
}

async function autoStart() {
  const checked = [...document.querySelectorAll("#options-listing input[data-options]:checked")]
    .map((knopf) => knopf.dataset.options);
  if (!checked.length) { $("auto-note").textContent = t("ui.auto.first_check"); return; }
  if (!state.config) { $("auto-note").textContent = t("ui.first_config"); return; }
  $("auto-start").disabled = true;
  try {
    const answer = await send("/api/auto", {
      pfad: state.config.pfad, optionen: checked,
      zeit_min: Number($("auto-time").value || 60),
      runden: Number($("rounds").value || state.beginning.runden_vorgabe || 5),
      schwelle: Number($("threshold").value || 3),
      erlaubt_platzierung: $("auto-placement").checked,
      erlaubt_nicht_wiederholbar: $("auto-non-repeatable").checked,
      schluessel: state.key,
    });
    if (answer.fehler) { $("auto-note").textContent = t("ui.auto.run_works_not", { grund: answer.fehler }); return; }
    $("auto-note").textContent = t("ui.auto.running", {
      optionen: answer.optionen.length, kandidaten: answer.kandidaten, zeit: answer.zeit_min });
    pollingStart();
  } catch (errors) {
    $("auto-note").textContent = t("ui.auto.run_works_not", { grund: errors.message });
  } finally {
    $("auto-start").disabled = false;
  }
}

document.getElementById("options-listing").addEventListener("change", (event) => {
  const knopf = event.target.closest("input[data-options]");
  if (!knopf) return;
  if (knopf.checked) autoOptions.markiert.add(knopf.dataset.options);
  else autoOptions.markiert.delete(knopf.dataset.options);
});
document.getElementById("auto-new").addEventListener("click", () => autoOptionsLoad());
document.getElementById("auto-start").addEventListener("click", autoStart);


let poller = null;
// Wie oft die Options-Seite den Stand des Messlaufes holt — derselbe Wert wie auf der
// Ergebnisseite (10 Sekunden).
const AKTUAL_INTERVALL_S = 10;
function pollingStart() {
  if (poller) clearInterval(poller);
  poller = setInterval(async () => {
    const snap = await frage("/api/sweep");
    sweepShow(snap);
    if (snap.status_code || ["done", "aborted"].includes(String(snap.status))) {
      clearInterval(poller);
      poller = null;
      // Die gerade gemessenen Kandidaten stehen in der Ablage: Auswertung neu laden.
      if (state.config) auswertungLoad(state.config.pfad);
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
       { rauschen: text(snap.rauschen_prozent), schwelle: text(snap.schwelle_wirksam) })}</p>` : ""}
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
    const hit = state.options.find((z) => z.opt.name === change.name);
    const opt = hit ? hit.opt : { name: change.name, klasse: change.klasse, typ: "text" };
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
  if (!state.config) { line.textContent = "Erst eine Config laden."; return; }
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
  if (!state.config) { line.textContent = "Erst eine Config laden."; return; }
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

async function fastMeasure() {
  if (!state.port) { $("result").textContent = t("ui.fast.without_model"); return; }
  $("sweep").textContent = t("ui.fast.running");
  const measure = await send("/api/measure", { port: state.port, runden: 2, schluessel: state.key });
  $("sweep").innerHTML = `<p>${t("ui.fast.on_port", { port: state.port })}</p>
    <table class="table"><tbody>
    <tr><td>${t("ui.fast.answers")}</td><td>${t("ui.fast.words_per_second", { wert: text(measure.decode_tok_s) })}</td></tr>
    <tr><td>${t("ui.fast.prompt_read")}</td><td>${t("ui.fast.words_per_second", { wert: text(measure.prompt_tok_s) })}</td></tr>
    <tr><td>${t("ui.fast.first_answer")}</td><td>${t("ui.fast.milliseconds", { wert: text(measure.ttft_ms) })}</td></tr>
    <tr><td>${t("ui.fast.measure_noise")}</td><td>${t("ui.fast.words_per_second", { wert: text(measure.decode_streuung) })}</td></tr>
    </tbody></table>`;
}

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
$("sweep-start").addEventListener("click", sweepStart);
$("sweep-abort").addEventListener("click", async () => { await send("/api/sweep/abort", {}); });
$("fast").addEventListener("click", fastMeasure);
$("plan-clear").addEventListener("click", () => {
  state.measurePlan.clear();
  state.ranges.clear();
  planShow();
  $("sweep").textContent = t("ui.plan.emptied");
});
$("engine-start").addEventListener("click", engineStart);
$("engine-stop").addEventListener("click", engineStop);
$("engine-new").addEventListener("click", engineNewStart);
$("check-config").addEventListener("click", configCheck);

// --------------------------------------------------------------------------- Strata-Update

// Die Update-Auskunft holt der Helfer beim Start selbst. Sie nennt die fehlenden Fassungen und
// jede Startdatei, der eine eigene Optionen-Vorlage fehlt — beides steht hier, nicht irgendwo
// darunter, weil die Frage nach einem Update am Anfang steht.
const megBen = (bytes) => bytes > 0 ? " (" + Math.round(bytes / 1000 / 1000) + " MB" + ")" : "";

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

function checkShow(bericht) {
  const field = $("check");
  if (!field) return;
  if (!bericht || !bericht.pfad) { field.hidden = true; field.innerHTML = ""; return; }
  field.hidden = false;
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

  const wichtig = (bericht.prüfung || []).filter((f) => f.befund === "fehler"
    || f.befund === "warnung");
  const weiche = (bericht.prüfung || []).filter((f) => f.befund !== "fehler"
    && f.befund !== "warnung");
  if (wichtig.length) {
    const lines = document.createElement("ul");
    lines.className = "check-lines";
    for (const fund of wichtig) lines.append(checkZeile(fund));
    field.append(lines);
  } else {
    const ok = document.createElement("p");
    ok.className = "note";
    ok.textContent = t("ui.check.alles_ok");
    field.append(ok);
  }

  const dateien = (bericht.dateien || []).slice();
  const dateienWarnung = dateien.some((datei) => !datei.da);
  if (dateien.length && dateienWarnung) field.append(checkChips(dateien));
  const verbergen = [];
  if (dateien.length && !dateienWarnung) verbergen.push(checkChips(dateien));
  if (weiche.length || verbergen.length) field.append(...checkRest(weiche, verbergen));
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
// zuvor geöffneten Config den gerade offenen.
let checkFolge = 0;

async function configCheck() {
  const path = state.config?.pfad || $("path").value.trim();
  const field = $("check");
  if (!path) { notice(t("helper.no_config")); return; }
  const folge = ++checkFolge;
  const knopf = $("check-config");
  if (knopf) knopf.disabled = true;
  if (field) {
    field.hidden = false;
    field.innerHTML = `<div class="cards-head"><h2>${text(t("helper.check.running"))}</h2></div>`;
  }
  try {
    const bericht = await send("/api/check", { pfad: path });
    if (folge === checkFolge) checkShow(bericht);
  } catch (errors) {
    // Der Bericht ist die Antwort des Helfers: ein Fehler gehört in das Feld, nicht über die Seite.
    if (folge === checkFolge && field) {
      field.innerHTML = `<div class="cards-head"><h2>${text(t("helper.check.running"))}</h2>` +
        `<span class="chip warn">${text(errors.message)}</span></div>`;
    }
  } finally {
    if (folge === checkFolge && knopf) knopf.disabled = false;
  }
}

lexiconLoad().then(() => {
  pageTextsAdjust();
  beginningLoad().then(() => {
    $("footer-links").textContent = t("ui.footer.helper",
                                      { terminal: hausKurz(state.beginning.terminal || ""),
                                        fassung: state.beginning.fassung || "" });
  });
  updateFetch();
});
