#!/usr/bin/env python3
"""Regression for the explicit option-to-basket flow in ui/app.js.

The probe uses a small in-memory DOM and does not start the helper, a model, or a server.
It checks that entering a value only fills the measurement plan, while the Basket checkbox
in the option list or the To Basket button in the measurement plan fills the basket with the
value expected by /api/apply.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent

KNOTEN = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[1], "utf8");

function section(startMarker, endMarker) {
  const start = source.indexOf(startMarker);
  const end = source.indexOf(endMarker, start);
  if (start < 0 || end < 0) throw new Error("UI section not found: " + startMarker);
  return source.slice(start, end);
}

function element() {
  return {
    children: [], listeners: {}, textContent: "", innerHTML: "", className: "",
    dataset: {}, attributes: {},
    classList: { remove() {} },
    setAttribute(name, value) { this.attributes[name] = value; },
    append(...nodes) { this.children.push(...nodes); },
    addEventListener(kind, callback) { this.listeners[kind] = callback; },
    click() { if (this.listeners.click) this.listeners.click(); },
  };
}

const context = vm.createContext({
  console,
  state: {
    options: [
      { opt: { name: "ctx", klasse: "engine", typ: "int", werte: [], uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "switch", klasse: "server", typ: "bool", werte: [], uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "live_only", klasse: "live", typ: "bool", werte: [], uebernehmbar: true },
        urteil: { anwendbar: false } },
      { opt: { name: "request_only", klasse: "anfrage", typ: "bool", werte: [], uebernehmbar: false },
        urteil: { anwendbar: true } },
      { opt: { name: "choice", klasse: "engine", typ: "enum", werte: ["one", "two"], uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "auto", klasse: "engine", typ: "auto_int", werte: [], uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "reason", klasse: "engine", typ: "reasoning", werte: ["low", "high"],
        stufen: [["low", 0.1], ["high", 0.5]], min: 0, max: 1, uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "--ctx", klasse: "engine", typ: "int", werte: [], uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "suggestions", klasse: "engine", typ: "int", werte: ["1", "2"], uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "duplicate", klasse: "live", typ: "bool", uebernehmbar: true },
        urteil: { anwendbar: false } },
      { opt: { name: "duplicate", klasse: "engine", typ: "bool", uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "temp", klasse: "live", typ: "number", werte: [], min: 0, max: 2,
        schritt: "0.01", uebernehmbar: true },
        urteil: { anwendbar: true } },
      { opt: { name: "pfad", klasse: "engine", typ: "path", werte: [], uebernehmbar: true },
        urteil: { anwendbar: true }, aktuell: "/alt/vertippt.bin" },
      { opt: { name: "--gpus", klasse: "engine", typ: "int", werte: [], uebernehmbar: true },
        urteil: { anwendbar: true }, aktuell: "2" },
      // der Fall des q36-Zweigs: derselbe Name, zwei Zeilen, die andre Engine meint einen Schalter
      { opt: { name: "--mtp", klasse: "engine", typ: "enum", werte: ["0", "1"], uebernehmbar: true },
        urteil: { anwendbar: false } },
      { opt: { name: "--mtp", klasse: "engine", typ: "int", min: 0, max: 7, werte: [],
        schritt: "1", uebernehmbar: true }, urteil: { anwendbar: true }, aktuell: "2" },
    ],
    basket: new Map(), measurePlan: new Map(),
  },
  document: {
    createElement(tag) { const node = element(); node.tagName = tag.toUpperCase(); return node; },
    createDocumentFragment() { const node = element(); node.tagName = "#document-fragment"; return node; },
    querySelectorAll() { return []; },
  },
  t(key) { return key === "ui.plan.over_take" ? "To Basket" : key; },
  notice() {}, rangeText() { return ""; }, display(value) { return String(value); },
  planShow() {}, bodyShow() {}, planSecure() {},
  planWertFeld() { return element(); }, werteVorschlaege() { return []; },
});

function run(code) { return vm.runInContext(code, context); }
function assert(condition, message) { if (!condition) throw new Error(message); }
function basket(name) { return run(`state.basket.get(${JSON.stringify(name)})`); }
function findBasketButtons(node, found = []) {
  if (node.textContent === "To Basket") found.push(node);
  for (const child of node.children || []) findBasketButtons(child, found);
  return found;
}
function findInputs(node, found = []) {
  if (node.tagName === "INPUT" || node.tagName === "SELECT") found.push(node);
  for (const child of node.children || []) findInputs(child, found);
  return found;
}
function klick(knopf) {
  knopf.listeners.pointerdown({ preventDefault() {} });
  knopf.listeners.pointerup();
}

// The real basket and plan functions are loaded without running the page startup.
const posted = [];
const applyButton = element();
applyButton.parentElement = element();
const elements = { result: element(), "with-restart": { checked: false }, apply: applyButton };
context.$ = (id) => elements[id];
context.send = async (path, payload) => {
  posted.push({ path, payload });
  return { pfad: "/test.json", protokoll: [] };
};
context.configOpen = async () => {};
// Timers laufen als Warteschlange, damit der Test das Halten-Wiederholen der Pfeile antesten
// kann, ohne zu warten.
const timerQueue = new Map();
let timerId = 1;
context.setTimeout = (fn) => { const id = timerId++; timerQueue.set(id, fn); return id; };
context.clearTimeout = (id) => { timerQueue.delete(id); };
function tickTimer(id) {
  const fn = timerQueue.get(id);
  if (fn === undefined) throw new Error("timer not queued");
  timerQueue.delete(id);
  fn();
}
vm.runInContext(section("async function apply()", "// --------------------------------------------------------------------------- Auswertung"), context);
vm.runInContext(section("function basketValue", "function bodyShow"), context);
vm.runInContext(section("function scoreWahl", "// --------------------------------------------------------------------------- sofort ohne Neustart"), context);
vm.runInContext(section("function optZeile(name)", "// Die Werte, die für diese Option bekannt sind"), context);
vm.runInContext(section("function planZeile", "// Das Einstellfeld"), context);vm.runInContext(section("function planWertFeld", "function vorschlagZeile"), context);
vm.runInContext(section("function stepSize", "// --------------------------------------------------------------------------- Sammelkorb"), context);

// Entering a value is only a measurement candidate; it must not fill the basket.
run('merke(state.options[0].opt, "768")');
assert(run('state.basket.size') === 0, "entering a value filled the basket automatically");
assert(run('state.measurePlan.get("ctx").werte[0]') === "768", "number missing from plan");

// The real plan row contains a To Basket button, and only its click adds the value.
const row = run('planZeile(state.measurePlan.get("ctx"))');
const buttons = findBasketButtons(row);
assert(buttons.length === 1, "plan row has no To Basket button");
assert(run('state.basket.size') === 0, "rendering the row filled the basket");
buttons[0].click();
assert(basket("ctx").wert === "768", "button did not preserve the numeric value");
assert(basket("ctx").klasse === "engine", "button lost the option class");

// False, null, and the UI off spelling all become a real false value.
run('merke(state.options[1].opt, false)');
assert(run('state.measurePlan.get("switch").werte[0]') === "aus", "false is shown as on");
for (const value of [false, null, "aus", "false"]) {
  run('state.basket.delete("switch")');
  const button = run(`planBasketButton("switch", () => ${JSON.stringify(value)}, "server")`);
  button.click();
  assert(basket("switch").wert === false, "off value did not become false: " + JSON.stringify(value));
}
run('state.basket.delete("switch")');
run('planBasketButton("switch", () => true, "server").click()');
assert(basket("switch").wert === true, "on value did not become true");

// Empty fields are not config changes; null is only off for a boolean option.
run('state.basket.clear()');
run('planBasketButton("ctx", () => "", "engine").click()');
run('planBasketButton("ctx", () => null, "engine").click()');
assert(run('state.basket.size') === 0, "empty field entered the basket");

// A live option that does not apply, and a request-only option, stay out of the config basket.
assert(run('planBasketButton("live_only", () => true, "live")') === null,
       "non-applicable live option has a basket button");
assert(run('planBasketButton("request_only", () => true, "anfrage")') === null,
       "request-only option has a basket button");
run('direktUebernehmen("live_only", true)');
run('direktUebernehmen("request_only", true)');
assert(!run('state.basket.has("live_only")'), "non-applicable live option entered basket");
assert(!run('state.basket.has("request_only")'), "request-only option entered basket");

// If the same name occurs in several classes, the applicable config row wins.
const duplicateButton = run('planBasketButton("duplicate", () => "aus", "engine")');
assert(duplicateButton !== null, "applicable duplicate has no basket button");
duplicateButton.click();
assert(basket("duplicate").klasse === "engine", "wrong duplicate class entered basket");
assert(basket("duplicate").wert === false, "duplicate lost off value");
assert(run('planBasketButton("duplicate", () => true, "anfrage")') === null,
       "a different option class received a basket button");

// Input cells stay clean. Every config-writable field exposes its current value to the new
// Basket column, but it does not contain another To Basket button.
const inputCases = [["ctx", "768"], ["switch", false], ["choice", "one"], ["auto", "auto"],
                    ["reason", "low"], ["--ctx", "256K"], ["suggestions", "1"]];
for (const [name, current] of inputCases) {
  const index = run(`state.options.findIndex((z) => z.opt.name === ${JSON.stringify(name)})`);
  const input = run(`inputBuild(state.options[${index}].opt, ${JSON.stringify(current)})`);
  assert(findBasketButtons(input).length === 0, `${name} input still has a direct basket button`);
  assert(typeof input.basketWert === "function", `${name} input lost its basket value reader`);
  if (name === "suggestions") {
    assert(input.basketFeld === findInputs(input)[0], "suggestion input lost its event target");
  }
}
const boolInput = run('inputBuild(state.options[1].opt, false)');
assert(findInputs(boolInput)[0].value === "aus", "false was not shown as off in the input");

// Decimal fields keep the comma value and carry their own up/down arrows: one click is the
// catalog step (0,01), the field rounds to two places and stays inside min/max.
assert(run('stepSize({ typ: "number", schritt: "0.01" })') === "0.01", "decimal step was lost");
assert(run('stepSize({ typ: "number" })') === "0.01", "decimal field has no default step");
assert(run('defaultValueValue({ typ: "number", grundwert: "0,7" }, null)') === 0.7,
       "comma default was not read");
const tempInput = run('inputBuild(state.options[11].opt, 0.5)');
const tempField = findInputs(tempInput)[0];
assert(tempField.type === "text", "decimal field is not a text field");
assert(tempField.attributes.inputmode === "decimal", "decimal field lost the decimal input mode");
assert(tempField.value === "0,5", "decimal field lost the current value");
const pfeile = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON") pfeile.push(kind);
    sammle(kind);
  }
})(tempInput);
assert(pfeile.length === 2, "decimal field has no arrow buttons outside it");
assert(tempInput.children[1] && tempInput.children[1].className === "zahl-pfeile",
       "the arrows do not stand as one fixed stack outside the field");
klick(pfeile[0]);
assert(tempField.value === "0,51", "arrow up did not step by 0,01");
klick(pfeile[1]);
assert(tempField.value === "0,5", "arrow down did not step by 0,01");
tempField.value = "1,234";
tempField.listeners.change();
assert(tempField.value === "1,23", "decimal input was not rounded to two places");
tempField.value = "0,25";
tempField.listeners.change();
assert(run('state.measurePlan.get("temp").werte[0]') === "0,25", "comma value was lost");
tempField.value = "2";
klick(pfeile[0]);
assert(tempField.value === "2", "arrow up left the maximum");
tempField.value = "0";
klick(pfeile[1]);
assert(tempField.value === "0", "arrow down left the minimum");
tempField.listeners.keydown({ key: "ArrowUp", preventDefault() {} });
assert(tempField.value === "0,01", "arrow key did not step by 0,01");

// Halten zählt wie ein nativer Spinner weiter: nach kurzer Verzögerung wiederholt sich der
// Schritt und stoppt, sobald die Hand loslässt.
const timerStand = timerQueue.size;
pfeile[0].listeners.pointerdown({ preventDefault() {} });
assert(tempField.value === "0,02", "pointerdown did not count immediately");
assert(timerQueue.size === timerStand + 1, "holding did not schedule a repeat");
tickTimer([...timerQueue.keys()].pop());
assert(tempField.value === "0,03", "the hold repeat did not count");
tickTimer([...timerQueue.keys()].pop());
assert(tempField.value === "0,04", "the hold repeat stopped too early");
pfeile[0].listeners.pointerup();
assert(timerQueue.size === timerStand, "the hold repeat still runs after release");

// The measurement plan uses the same fixed arrow stack outside the field.
const planDecimal = run('beimWechselWert = null; planWertFeld(state.options[11].opt, "0,25", ' +
                        '(wert) => { beimWechselWert = wert; })');
const planFields = findInputs(planDecimal);
assert(planFields.length === 1 && planFields[0].type === "text",
       "plan decimal field is not a text field");
const planPfeile = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON") planPfeile.push(kind);
    sammle(kind);
  }
})(planDecimal);
assert(planPfeile.length === 2, "plan decimal field has no arrow stack");
planFields[0].listeners.change();
assert(run('beimWechselWert') === "0,25", "plan field lost the value on change");
const planInt = run('planWertFeld(state.options[0].opt, "768", () => {})');
const planIntFields = findInputs(planInt);
assert(planIntFields.length === 1 && planIntFields[0].type === "text",
       "plan integer field is not the stack field");
planIntFields[0].value = "768";
const planIntPfeile = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON") planIntPfeile.push(kind);
    sammle(kind);
  }
})(planInt);
assert(planIntPfeile.length === 2, "plan integer field has no arrow stack");
klick(planIntPfeile[0]);
assert(planIntFields[0].value === "769", "plan integer arrow did not step by 1");

// The same option name in two engines, with a different meaning: the measurement plan builds its
// field from the row of this config (q36 --mtp: the number of drafts, 0 to 7) and not from the
// first row with that name (another engine spells the same name as a switch with 0 and 1).
assert(run('planOptZeile("--mtp", "engine").typ') === "int", "the plan took the wrong --mtp row");
const mtpZeile = run('state.measurePlan.set("--mtp", { name: "--mtp", klasse: "engine", typ: "int",' +
                      ' werte: ["2"] }); planZeile(state.measurePlan.get("--mtp"))');
assert(findInputs(mtpZeile)[0].tagName !== "SELECT",
       "the --mtp plan row built a dropdown instead of a number field");
const mtpStapel = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.className === "zahl-pfeile") mtpStapel.push(kind);
    sammle(kind);
  }
})(mtpZeile);
assert(mtpStapel.length === 1, "the --mtp plan row has no number stack");
const mtpFeld = findInputs(mtpZeile)[0];
mtpFeld.value = "7";
klick(mtpStapel[0].children[0]);
assert(mtpFeld.value === "7", "the --mtp field left its maximum of 7 drafts");
mtpFeld.value = "0";
klick(mtpStapel[0].children[1]);
assert(mtpFeld.value === "0", "the --mtp field left its minimum");
// No value list known for this number: the ladder of the catalog bounds stands ready, so a
// benchmark with --mtp 3, 4 and 5 can be set up without typing.
run('state.measurePlan.set("--mtp", { name: "--mtp", klasse: "engine", typ: "int", werte: [] });');
const mtpZeileNeu = run('planZeile(state.measurePlan.get("--mtp"))');
const mtpHinzu = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON" && kind.textContent === "ui.plan.wert_hinzu") mtpHinzu.push(kind);
    sammle(kind);
  }
})(mtpZeileNeu);
assert(mtpHinzu.length === 1, "the plan row has no add-value button");
for (const stelle of [0, 1, 2]) {
  mtpHinzu[0].listeners.click();
  assert(run(`state.measurePlan.get("--mtp").werte[${stelle}]`) === String(stelle),
         `the ladder for --mtp did not offer value ${stelle}`);
}
// An integer without catalog bounds stays as before: an empty field, nothing invented.
run('state.measurePlan.set("ctx", { name: "ctx", klasse: "engine", typ: "int", werte: [] });');
const ctxHinzu = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON" && kind.textContent === "ui.plan.wert_hinzu") ctxHinzu.push(kind);
    sammle(kind);
  }
})(run('planZeile(state.measurePlan.get("ctx"))'));
ctxHinzu[0].listeners.click();
assert(run('state.measurePlan.get("ctx").werte[0]') === "",
       "an unbounded number got a ladder where none is known");

// The plan fields are the option-list fields: bool and enum come as a dropdown with the
// leading „ohne Angabe" choice, and an empty choice means "leave this one alone".
const planBool = run('planBoolWert = null; planWertFeld(state.options[1].opt, "an", ' +
                     '(wert) => { planBoolWert = wert; })');
assert(planBool.tagName === "SELECT", "plan bool field is not the list dropdown");
assert(planBool.innerHTML.startsWith('<option value="">'), "plan bool dropdown lost ohne Angabe");
planBool.value = "";
planBool.listeners.change();
assert(run('planBoolWert') === "", "plan bool ohne Angabe did not reach the plan as empty");
planBool.value = "aus";
planBool.listeners.change();
assert(run('planBoolWert') === "aus", "plan bool dropdown lost the off value");
const planEnum = run('planEnumWert = null; planWertFeld(state.options[4].opt, "one", ' +
                     '(wert) => { planEnumWert = wert; })');
assert(planEnum.tagName === "SELECT", "plan enum field is not the list dropdown");
assert(planEnum.value === "one", "plan enum dropdown lost its value");
const planAuto = run('planAutoWert = null; planWertFeld(state.options[5].opt, "auto", ' +
                     '(wert) => { planAutoWert = wert; })');
const autoHaekchen = findInputs(planAuto)[0];
assert(autoHaekchen.checked === true, "plan auto field lost its auto checkbox");
autoHaekchen.checked = false;
autoHaekchen.listeners.change();
assert(run('planAutoWert') === "auto", "plan auto field without a number did not stay auto");

// Integer fields in the option list use the same stack and step by 1.
const intInput = run('inputBuild(state.options[0].opt, 768)');
const intField = findInputs(intInput)[0];
assert(intField.type === "text", "integer field is not the stack field");
const intPfeile = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON") intPfeile.push(kind);
    sammle(kind);
  }
})(intInput);
assert(intPfeile.length === 2, "integer field has no arrow stack");
klick(intPfeile[0]);
assert(intField.value === "769", "integer arrow did not step by 1");

// The auto and reasoning fields carry the same stack beside their checkbox/level select.
const autoInput = run('inputBuild(state.options[5].opt, "auto")');
assert(findInputs(autoInput).length === 2, "auto field lost its checkbox");
const autoPfeile = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON") autoPfeile.push(kind);
    sammle(kind);
  }
})(autoInput);
assert(autoPfeile.length === 2, "auto field has no arrow stack");
const reasonInput = run('inputBuild(state.options[6].opt, "low")');
const reasonPfeile = [];
(function sammle(knoten) {
  for (const kind of knoten.children || []) {
    if (kind.tagName === "BUTTON") reasonPfeile.push(kind);
    sammle(kind);
  }
})(reasonInput);
assert(reasonPfeile.length === 2, "reasoning field has no arrow stack");
assert(findInputs(reasonInput)[1].value === "0,1", "reasoning level did not set its number");

// The new column behaves like Bench: ticking adds the current value, unchecking removes it.
function basketCheckbox(name, value) {
  const index = run(`state.options.findIndex((z) => z.opt.name === ${JSON.stringify(name)})`);
  const hakchen = run(`basketHakchen(state.options[${index}].opt, state.options[${index}].urteil,
                                     () => ${JSON.stringify(value)})`);
  assert(hakchen !== null, `${name} basket checkbox is missing`);
  return hakchen;
}
for (const [name, value] of [["ctx", "1024"], ["switch", false], ["choice", "two"], ["auto", "32"],
                              ["reason", "0.25"], ["--ctx", "256K"], ["suggestions", "2"]]) {
  run('state.basket.clear()');
  const hakchen = basketCheckbox(name, value);
  hakchen.checked = true;
  hakchen.listeners.change();
  assert(basket(name) && basket(name).wert === value, `${name} basket checkbox lost the value`);
  hakchen.checked = false;
  hakchen.listeners.change();
  assert(!run(`state.basket.has(${JSON.stringify(name)})`), `${name} was not removed from the basket`);
}

// Empty fields stay out of the config basket; request-only and non-applicable rows get no checkbox.
run('state.basket.clear()');
const emptyCheckbox = basketCheckbox("ctx", "");
emptyCheckbox.checked = true;
emptyCheckbox.listeners.change();
assert(!run('state.basket.has("ctx")'), "empty basket checkbox entered the basket");
assert(run('basketHakchen(state.options[2].opt, state.options[2].urteil, () => true)') === null,
       "non-applicable live option has a basket checkbox");
assert(run('basketHakchen(state.options[3].opt, state.options[3].urteil, () => true)') === null,
       "request-only option has a basket checkbox");

// An option that stands in the config: an empty field is its removal, not a missing value
// (user report 28.12.2026: a mistyped path could never be cleared again).
run('state.basket.clear()');
const leerHaekchen = basketCheckbox("pfad", "");
leerHaekchen.checked = true;
leerHaekchen.listeners.change();
assert(basket("pfad") && basket("pfad").wert === null && basket("pfad").entfernen === true,
       "empty field on a set option did not become a removal");
run('state.basket.clear()');
run('planBasketButton("pfad", () => "", "engine").click()');
assert(basket("pfad") && basket("pfad").wert === null && basket("pfad").klasse === "engine",
       "the plan button lost the removal change");
run('state.basket.clear()');
const leerPlan = run('planBasketButton("ctx", () => "", "engine")');
leerPlan.click();
assert(!run('state.basket.has("ctx")'), "an option that is not in the config gained a removal");

// A start flag is never removed by an empty field: without it the engine does not start
// (user report 28.12.2026: the empty field must not break the model).
run('state.basket.clear()');
const pflichtHaekchen = basketCheckbox("--gpus", "");
pflichtHaekchen.checked = true;
pflichtHaekchen.listeners.change();
assert(!run('state.basket.has("--gpus")'), "an empty field removed a start flag");
assert(elements.result.textContent === "ui.basket.remove_protected",
       "the start flag did not name its own refusal");
run('state.basket.clear()');
const gpusHaekchen = basketCheckbox("--gpus", "1");
gpusHaekchen.checked = true;
gpusHaekchen.listeners.change();
assert(basket("--gpus") && basket("--gpus").wert === "1", "a start flag lost its normal value");

// The evaluation only fills the basket. The measured value stays in the measurement plan
// that produced the result; no new measurement entry is created.
run('state.basket.clear()');
run('state.measurePlan.clear()');
run('scoreTake({ name: "live_only", wert: true, klasse: "live", aktion: "" }, true)');
assert(!run('state.basket.has("live_only")'), "evaluation added a non-applicable live option");
assert(!run('state.measurePlan.has("live_only")'), "evaluation added a measurement plan entry");
run('scoreTake({ name: "switch", wert: false, klasse: "server", aktion: "" }, true)');
assert(basket("switch").wert === false, "evaluation lost false");
assert(!run('state.measurePlan.has("switch")'), "evaluation added a measurement plan entry");

// A package row uses the same explicit button path.
const packageRow = run('planZeile({ name: "package", flaggen: [' +
  '{ name: "switch", wert: "aus", klasse: "server" } ] })');
const packageButtons = findBasketButtons(packageRow);
assert(packageButtons.length === 1, "package row has no To Basket button");
run('state.basket.delete("switch")');
packageButtons[0].click();
assert(basket("switch").wert === false, "package button did not preserve off");

// Apply is the only step that sends the basket to the helper.
run('state.basket.clear()');
run('state.basket.set("ctx", { name: "ctx", wert: "768", klasse: "engine", aktion: "" })');
run('state.basket.set("switch", { name: "switch", wert: false, klasse: "server", aktion: "" })');
run('state.basket.set("pfad", { name: "pfad", wert: null, klasse: "engine", aktion: "", entfernen: true })');
run('state.config = { pfad: "/test.json" }');
assert(posted.length === 0, "basket changes wrote to the helper before Apply");
run('apply()').then(async () => {
  assert(posted.length === 1 && posted[0].path === "/api/apply", "Apply did not call /api/apply");
  const changes = posted[0].payload.aenderungen;
  assert(Array.isArray(changes) && changes.length === 3, "Apply payload is incomplete");
  assert(changes.find((change) => change.name === "ctx").wert === "768",
         "Apply lost the numeric value");
  assert(changes.find((change) => change.name === "switch").wert === false,
         "Apply lost false");
  const entfernung = changes.find((change) => change.name === "pfad");
  assert(entfernung && entfernung.wert === null && entfernung.entfernen === true,
         "Apply lost the empty-field removal");
  assert(run('state.basket.size') === 0, "successful Apply did not clear the basket");

  // The evaluation card deletes the saved runs of this config, but only after a confirmation.
  context.window = { confirm: () => false };
  context.text = (value) => String(value);
  context.optionsShow = () => {};
  context.auswertungLoad = async () => {};
  elements.auswertung = element();
  run('scoreZeige({ optionen: [{ name: "ctx", status: "schneller", median: 12, n: 1, n_gut: 1 }], ' +
      'empfehlung: [], laeufe: [{ lauf_id: "1" }, { lauf_id: "2" }] })');
  const scoreButtons = [];
  (function sammle(knoten) {
    for (const kind of knoten.children || []) {
      if (kind.tagName === "BUTTON") scoreButtons.push(kind);
      sammle(kind);
    }
  })(elements.auswertung);
  assert(scoreButtons.length === 1 && scoreButtons[0].className === "secondary danger",
         "evaluation card has no delete button for its runs");
  assert(scoreButtons[0].textContent === "ui.score.delete_runs", "delete button lost its label");
  const postedBefore = posted.length;
  await scoreButtons[0].listeners.click();
  assert(posted.length === postedBefore, "delete ran without confirmation");
  context.window.confirm = () => true;
  await scoreButtons[0].listeners.click();
  assert(posted.length === postedBefore + 1 && posted[postedBefore].path === "/api/runs/delete",
         "delete button did not call /api/runs/delete");
  assert(JSON.stringify(posted[postedBefore].payload.ids) === '["1","2"]',
         "delete button sent the wrong run ids");
  elements.auswertung = element();
  run('scoreZeige({ optionen: [{ name: "ctx", status: "schneller", median: 12, n: 1, n_gut: 1 }], ' +
      'empfehlung: [], laeufe: [] })');
  const leerButtons = [];
  (function sammle(knoten) {
    for (const kind of knoten.children || []) {
      if (kind.tagName === "BUTTON") leerButtons.push(kind);
      sammle(kind);
    }
  })(elements.auswertung);
  assert(leerButtons.length === 0, "delete button appears without saved runs");
  console.log("basket UI flow: OK");
}).catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
"""


def statischeRegeln() -> list[str]:
    """Rules that keep the measurement plan and the option list on one and the same fields."""
    findings: list[str] = []
    css = (PROJEKT / "ui" / "style.css").read_text(encoding="utf-8")
    app = (PROJEKT / "ui" / "app.js").read_text(encoding="utf-8")
    if "grid-template-rows: 1fr 1fr" not in css.split(".zahl-pfeile", 1)[-1][:200]:
        findings.append("der Pfeilstapel .zahl-pfeile ist kein fester Zweizeilen-Raster")
    if '.plan-value input' in css or '.plan-value select' in css:
        findings.append(".plan-value ueberschreibt ein Feld im Inneren eines .zahl-feld")
    if ".column.side button {" in css:
        findings.append("die Knopf-Regel der rechten Leiste zwingt auch dem Pfeilstapel Hoehe und Padding auf")
    if 'planSteuerFeld("rounds"' not in app or 'planSteuerFeld("bench-time"' not in app:
        findings.append("Runden und Zeit nutzen kein gemeinsames Pfeilstapelfeld")
    plan = app.split("function planWertFeld", 1)[-1].split("function planSteuerFeld", 1)[0]
    if "wertFeldBau(" not in plan:
        findings.append("der Messplan baut eigene Felder statt der Felder der Optionsliste")
    return findings


def main() -> int:
    funde = statischeRegeln()
    for fund in funde:
        print(f"  Fund: {fund}")
    node = shutil.which("node")
    if not node:
        print("  Basket-UI-Test ohne Node: uebersprungen")
        return 0
    try:
        probe = subprocess.run(
            [node, "-e", KNOTEN, str(PROJEKT / "ui" / "app.js")],
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        print("  Fund: Basket-UI-Test haengt")
        return 1
    if probe.returncode:
        print(f"  Basket-UI-Test fehlgeschlagen: {probe.stderr.strip()[:600]}")
        return 1
    if funde:
        return 1
    print("  Basket-UI: neue Basket-Spalte, Plan-Knopf, Werte, false/aus, Leerfelder, "
          "Entfernen und Sperren")
    return 0


if __name__ == "__main__":
    sys.exit(main())
