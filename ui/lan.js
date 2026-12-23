"use strict";

const $ = (id) => document.getElementById(id);
const state = { beginning: null, config: null };
const LEXICON = { words: {} };
let configSequence = 0;

function t(key, values) {
  const template = LEXICON.words[key] || key;
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g,
    (box, name) => (Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : box));
}

async function frage(path, option = {}) {
  const answer = await fetch(path, option);
  const payload = await answer.json().catch(() => ({ fehler: "no answer" }));
  if (!answer.ok || payload.fehler) throw new Error(payload.fehler || (`HTTP ${answer.status}`));
  return payload;
}

async function send(path, payload) {
  return frage(path, { method: "POST", headers: { "content-type": "application/json" },
                       body: JSON.stringify(payload) });
}

function pageTextsAdjust() {
  document.querySelectorAll("[data-key]").forEach((element) => {
    element.textContent = t(element.dataset.key);
  });
  document.querySelectorAll("[data-title-key]").forEach((element) => {
    element.title = t(element.dataset.titleKey);
  });
}

async function lexiconLoad() {
  try {
    const report = await frage("/api/lexicon");
    LEXICON.words = report.woerter || {};
  } catch (_errors) {
    LEXICON.words = {};
  }
}

function status(message, active = false) {
  const field = $("lan-status");
  field.textContent = message;
  field.classList.toggle("active", active);
}

function result(message) {
  const field = $("result");
  field.classList.remove("hidden");
  field.textContent = message;
}

function configChoiceBuild() {
  const choice = $("config");
  choice.replaceChildren();
  for (const entry of state.beginning.configs || []) {
    const option = document.createElement("option");
    option.value = entry.pfad;
    option.textContent = `${entry.anzeige || entry.slug || entry.pfad}` +
      (entry.port ? ` · Port ${entry.port}` : "");
    choice.append(option);
  }
}

function showProfile(payload) {
  const profile = $("profile");
  profile.replaceChildren();
  const engine = payload.engine || {};
  const config = payload.config || {};
  const rows = [
    ["Model", config.model_name || config.model || "—"],
    ["Engine", engine.version || "—"],
    ["Family", engine.family || engine.familie || "—"],
    ["Backend", engine.backend || "—"],
    ["Port", config.port || "—"],
  ];
  for (const [label, value] of rows) {
    const span = document.createElement("span");
    span.textContent = `${label}: ${value === null || value === undefined || value === "" ? "—" : value}`;
    profile.append(span);
  }
}

async function configOpen(path) {
  if (!path) return;
  const sequence = ++configSequence;
  try {
    const payload = await frage(`/api/config?pfad=${encodeURIComponent(path)}`);
    if (sequence !== configSequence) return;
    state.config = payload;
    showProfile(payload);
    $("config-data").textContent = JSON.stringify(payload.config || {}, null, 2);
    const current = state.beginning?.current || "";
    $("restart").disabled = !current || current !== payload.pfad;
  } catch (errors) {
    if (sequence === configSequence) result(t("ui.config_loads_not", { grund: errors.message }));
  }
}

async function beginningLoad() {
  state.beginning = await frage("/api/lan/state");
  const local = Boolean(state.beginning.strata_lokal);
  status(local ? t("ui.lan.local") : t("ui.lan.not_local"), local);
  $("restart").disabled = true;
  if (!local) {
    $("config").replaceChildren();
    state.config = null;
    $("config-data").textContent = t("ui.lan.not_local");
    $("profile").replaceChildren();
    // No IP field and no manual server address: as soon as the local server
    // cannot be reached, the LAN search starts by itself.
    await discover();
    return;
  }
  configChoiceBuild();
  const configs = state.beginning.configs || [];
  const running = state.beginning.laufende || [];
  const pendingPath = running.find((entry) => entry.config)?.config;
  const first = configs.find((entry) => entry.pfad === state.beginning.current) ||
                configs.find((entry) => entry.pfad === pendingPath) ||
                configs.find((entry) => entry.laeuft) || configs[0];
  if (first) await configOpen(first.pfad);
  else $("config-data").textContent = t("ui.lan.no_config");
}

async function discover() {
  const button = $("discover");
  const results = $("lan-results");
  button.disabled = true;
  results.textContent = t("ui.lan.searching");
  try {
    const answer = await send("/api/lan/suchen", {});
    const servers = answer.server || [];
    results.replaceChildren();
    if (!servers.length) {
      results.textContent = t("ui.lan.none");
      return;
    }
    for (const server of servers) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${server.name || server.host} · ${server.host}` +
        (server.tuner_reachable ? "" : ` · ${t("ui.lan.tuner_not_reachable")}`);
      button.disabled = !server.tuner_reachable;
      button.addEventListener("click", () => { window.location.href = server.tuner_url; });
      results.append(button);
    }
  } catch (errors) {
    results.textContent = t("ui.lan.search_failed", { grund: errors.message });
  } finally {
    button.disabled = false;
  }
}

async function restart() {
  if (!state.config?.pfad) return;
  const path = state.config.pfad;
  const button = $("restart");
  button.disabled = true;
  try {
    const answer = await send("/api/lan/restart", { aktion: "neu_starten", pfad: path });
    if (!answer.ok) throw new Error(answer.fehler || t("ui.engine.unknown_reason"));
    status(t("ui.engine.starts_asked_new"), true);
    result(t("ui.engine.starts_asked_new"));
    await beginningLoad();
    if (state.beginning?.strata_lokal) await configOpen(path);
  } catch (errors) {
    result(t("ui.engine.restart_works_not", { grund: errors.message }));
  } finally {
    button.disabled = false;
  }
}

async function start() {
  await lexiconLoad();
  pageTextsAdjust();
  $("config").addEventListener("change", (event) => configOpen(event.target.value));
  $("discover").addEventListener("click", discover);
  $("restart").addEventListener("click", restart);
  await beginningLoad();
}

start().catch((errors) => result(t("ui.notice.helper_answer_not", { grund: errors.message })));
