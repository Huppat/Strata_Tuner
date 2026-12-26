#!/usr/bin/env python3
"""Regression for the explicit option-to-basket flow in ui/app.js.

The probe uses a small in-memory DOM and does not start the helper, a model, or a server.
It checks that entering a value only fills the measurement plan, while the To Basket
button in either the option list or the measurement plan fills the basket with the value
expected by /api/apply.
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
    dataset: {},
    classList: { remove() {} },
    setAttribute() {},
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
    ],
    basket: new Map(), measurePlan: new Map(),
  },
  document: {
    createElement(tag) { const node = element(); node.tagName = tag.toUpperCase(); return node; },
    createDocumentFragment() { const node = element(); node.tagName = "#document-fragment"; return node; },
  },
  t(key) { return key === "ui.plan.over_take" ? "To Basket" : key; },
  rangeText() { return ""; }, display(value) { return String(value); },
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
context.setTimeout = () => {};
vm.runInContext(section("async function apply()", "// --------------------------------------------------------------------------- Auswertung"), context);
vm.runInContext(section("function basketValue", "function bodyShow"), context);
vm.runInContext(section("const scoreHasValue", "function scoreZeige"), context);
vm.runInContext(section("function planZeile", "// Das Einstellfeld"), context);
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

// The left-hand input has the same explicit action for every field type. Changing a field
// alone still does not write the basket; only the button does.
run('state.basket.clear()');
const numberInput = run('inputBuild(state.options[0].opt, "768")');
const numberButtons = findBasketButtons(numberInput);
assert(numberButtons.length === 1, "number input has no direct To Basket button");
const numberFields = findInputs(numberInput);
numberFields[0].value = "1024";
numberFields[0].listeners.change();
assert(run('state.basket.size') === 0, "changing a direct input filled the basket automatically");
numberButtons[0].click();
assert(basket("ctx").wert === "1024", "direct number input did not reach the basket");

run('state.basket.clear()');
const boolInput = run('inputBuild(state.options[1].opt, false)');
const boolFields = findInputs(boolInput);
assert(boolFields[0].value === "aus", "false was not shown as off in the input");
findBasketButtons(boolInput)[0].click();
assert(basket("switch").wert === false, "direct boolean input did not preserve false");
run('state.basket.clear()');
boolFields[0].value = "";
findBasketButtons(boolInput)[0].click();
assert(!run('state.basket.has("switch")'), "empty direct boolean input entered the basket");

const requestInput = run('inputBuild(state.options[3].opt, true)');
assert(findBasketButtons(requestInput).length === 0, "request-only input has a direct basket button");

const choiceInput = run('inputBuild(state.options[4].opt, "one")');
const choiceFields = findInputs(choiceInput);
choiceFields[0].value = "two";
findBasketButtons(choiceInput)[0].click();
assert(basket("choice").wert === "two", "direct enum input did not reach the basket");

const autoInput = run('inputBuild(state.options[5].opt, "auto")');
const autoFields = findInputs(autoInput);
autoFields[0].checked = false;
autoFields[1].value = "32";
findBasketButtons(autoInput)[0].click();
assert(basket("auto").wert === "32", "direct auto input did not reach the basket");

const reasonInput = run('inputBuild(state.options[6].opt, "low")');
const reasonFields = findInputs(reasonInput);
reasonFields[1].value = "0.25";
findBasketButtons(reasonInput)[0].click();
assert(basket("reason").wert === "0.25", "direct reasoning input did not reach the basket");

const contextInput = run('inputBuild(state.options[7].opt, "256K")');
assert(findBasketButtons(contextInput).length === 1, "context input has no direct basket button");
const suggestionInput = run('inputBuild(state.options[8].opt, "1")');
const suggestionFields = findInputs(suggestionInput);
suggestionFields[0].value = "2";
findBasketButtons(suggestionInput)[0].click();
assert(basket("suggestions").wert === "2", "input with suggestions did not reach the basket");

// Evaluation selections use the same filter, but remain available for measurement.
run('scoreTake({ name: "live_only", wert: true, klasse: "live", aktion: "" }, true)');
assert(!run('state.basket.has("live_only")'), "evaluation added a non-applicable live option");
assert(run('state.measurePlan.has("live_only")'), "measurement candidate was lost");
run('scoreTake({ name: "switch", wert: false, klasse: "server", aktion: "" }, true)');
assert(basket("switch").wert === false, "evaluation lost false");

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
run('state.config = { pfad: "/test.json" }');
assert(posted.length === 0, "basket changes wrote to the helper before Apply");
run('apply()').then(() => {
  assert(posted.length === 1 && posted[0].path === "/api/apply", "Apply did not call /api/apply");
  const changes = posted[0].payload.aenderungen;
  assert(Array.isArray(changes) && changes.length === 2, "Apply payload is incomplete");
  assert(changes.find((change) => change.name === "ctx").wert === "768",
         "Apply lost the numeric value");
  assert(changes.find((change) => change.name === "switch").wert === false,
         "Apply lost false");
  assert(run('state.basket.size') === 0, "successful Apply did not clear the basket");
  console.log("basket UI flow: OK");
}).catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
"""


def main() -> int:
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
    print("  Basket-UI: direkte Felder und Plan, nur Knopfdruck, Werte, false/aus, Leerfelder und Sperren")
    return 0


if __name__ == "__main__":
    sys.exit(main())
