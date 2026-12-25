# Strata Tuner

A dedicated tuning tool for [Strata](https://github.com/Niko1221/Strata): all settings that Strata knows, automatically swept value ranges, measurement against the running server, and a clear distinction between what works **without a restart** and what requires an **engine restart**.

![Strata Tuner: the Strata word mark above the tuner icon (a speedometer) and the words Strata Tuner](social-preview.png)

The German version is available in [README.de.md](README.de.md).

### How it looks

The configuration list groups the configs by model family; measurement options, the plan and
the candidate table sit side by side, and the top row shows which engine, model and port run:

![Example: the configuration dropdown grouped by families (Inkling 2 Mini, Mistral 5 NemoChonk,
Qwen3.6 35B A3B, Qwen3.8 Flash Next, Qwen4 35B A3B), options with test value, change and result,
the measurement run on the right with rounds, deviation and candidates.](https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp1.png)

![Top part: configuration with model name and port, the engine line (model, engine, family,
backend, cards, port, pictures) and the update line for this card and model.](https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp2.png)


## Install directly

Prerequisites are an installed [Strata](https://github.com/Niko1221/Strata) environment and Python 3. The installer copies only the tuner; the engine and models are not included.

On Linux with graphical folder selection (KDE or Zenity):

```sh
curl -fsSL https://raw.githubusercontent.com/Huppat/Strata_Tuner/main/install.py | python3 -
```

The script downloads the package from GitHub, opens a folder-selection window, and copies the tuner into the selected folder under `strata-tuner`. It then installs a desktop launcher with an icon. The launcher opens the web interface at `http://127.0.0.1:8790`.

Alternatively, after extracting the ZIP package:

```sh
python3 install.py
```

A dialog-free installation is possible with `--directory /install/folder/` (replace the path with your desired folder); `--no-desktop` omits the desktop launcher. The installer never asks anything: an existing folder is simply overwritten (runtime data stays where it is), and the last line reports what happened.

**An update of an existing installation always works the same: run the installer again over the
same folder.** It replaces the files in place with **no** backup — moving a backup away would
leave the running helper without its folder, so the desktop icon could no longer recognize and
end it; the old server would stay up and the new code would never arrive. The runs (`laeufe/`),
the inventory (`data/`) and the sessions stay exactly where they are. After the replacement,
click the desktop icon (or run `start.sh`): it stops the old helper and starts the new version.

## Start

```sh
sh start.sh            # interface at http://127.0.0.1:8790
sh start.sh 8123       # different port
```

One script does the job: `start.sh` starts the helper in the background, waits until it is reachable and opens the interface in your browser. Installed with `install.py` it is one desktop icon — **Strata Tuner** — that does the same thing by double-click; no terminal needed. Only Python 3 (standard library) is required. By default the helper binds exclusively to `127.0.0.1`; Strata itself defaults to `127.0.0.1:8080`.

`start.sh` recognizes a helper that is already running from this installation folder. Before restarting, it stops only that verified helper on the selected port and then waits for a free port. A foreign server is left untouched and produces a clear error instead of “Address already in use”. The Strata model server on port 8080 is not stopped.

## Start and stop the engine

Two buttons sit at the top of the options page:

- **Start engine** starts the config you have open.
- **Stop engine** ends every Strata instance that is serving on this machine — the model and its engine, every port that was used. A first click asks, a second click stops.

That second button matters because the terminal does not see everything. A model that the tuner started (a restart after applying or measuring) is unknown to the terminal: `strata launch --stop` there reports “Nothing from `strata launch` is running” while the model is still serving. The tuner asks each known port directly and ends only processes it recognizes as a Strata server — a foreign process on a port is reported, not stopped. The helper on port 8790 is never stopped, and the same route works in the reduced LAN view (`aktion: "alle_stoppen"`).

## Manage models

The button **Manage models** (or the address `/models.html`) opens the models page. It shows
every family the installed Strata Control can set up, grouped by the maker of each build
(Unsloth, Kujirachan, ISTA-DASLab, …):

- **Install button where Strata downloads.** Also for the extra quants that stand outside
  Strata's own menu: they carry the badge “not in the menu — Strata downloads it on name”.
  **your own file / community files** builds have no button: Strata does not download them;
  the family's online folders (Hugging Face) are linked right at the family.
- **Installed models** carry a green badge, the place they take on disk and a Delete button.
- **Broken / incomplete:** the page asks Strata itself (`strata models inspect`) and collects
  every install that is missing files or parts (a model that cannot serve) in one card at the
  end. **Repair** re-downloads just what is missing — existing files stay untouched. Repair is
  offered only where Strata can download the build.
- **One download at a time:** the header on both pages shows the running setup with its
  progress in percent.
- Family and maker groups fold away; groups with installed or broken models open by
  themselves. **Reload the list** reads menu, installs and health checks fresh without the
  15-minute cache.
- **Model folders:** the green button **Add Model Folder** opens the system's folder window.
  Each click adds one folder to the tuner's settings (several work, they survive restarts) —
  Strata on a fresh PC does not always know where the files stand. The tuner reads the model
  files there: one folder down from the chosen one, and two folders up (one level each) when
  those hold folders of their own. Files that match a family's build get a green “found on
  disk” badge there and in the card **Found on disk (not installed)**; mmproj, MTP and drafter
  side files are named too. The button **Setup (uses your files)** runs `strata install …
  --gguf-dir` for the find: Strata checks the files against their pins, downloads nothing when
  they fit and writes the run settings — which you can then check and test on the options page
  like any other config. Folders the install records name are searched in silently; the free
  disk space shows for the model folders you chose; packs that come as one single `.strata`
  file (NemoChonk) are found the same way.

![Top of the models page: the green button „Add Model Folder“ with the chosen folder beside
it, the free model disk on the right, and below it families with installed (green) and broken
(red) rows.](https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp4.png)

![The card „Found on disk (not installed)“: model files from the chosen folders with a green
badge („found on disk“ or „found, unassigned“), the folder they stand in, their size and the
green button „Setup (uses your files)“; below it the „Broken / incomplete“ card with Repair
and Delete.](https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp3.png)

## The components

| File | What it does |
| --- | --- |
| `extract_flags.py` | Collects the option inventory: `--help` from the installed engines, the parse block in the Strata source text and the words in the installed Control package. Keeps what an older run already knew (`data/inventur.json` is merged, not rebuilt). Writes `data/inventur.json`. |
| `catalog.py` | The knowledge base: 263 options with German text, type, hard limit (`regel`), measurement suggestion (`vorschlag`), default, its own sentence for the results column, and the conditions under which it applies. |
| `usage.py` | Decides for each option whether it applies here at all and gives the reason for greying it out. |
| `strata_io.py` | Finds configurations (one per saved launch, see below), reads and writes them (engine flags in `user_args`, config keys at the top of the config, with a `.vor-tuner` backup), stops and restarts the engine, sends commands to the running server, and waits for free graphics memory before starting. |
| `measure.py` / `sweep.py` | Measurement via `/v1/chat/completions` with power: the three-stage measurement block (short, medium, long, each round with a fresh prompt prefix) and the three test requests with thinking headroom; the measurement run combines the changed values as a group and applies engine flags like config keys. |
| `tuner.py` + `ui/` | The helper on `127.0.0.1` and two pages: `index.html` (options, measurement run) and `ergebnis.html` (results, reloads itself). |
| `start.sh` / `start_helper.py` | Starts the helper in the background and, before a restart, stops only the verified own helper on the selected port. Foreign servers and the Strata model server remain untouched. |
| `check_auto_options.py` | Checks the automatic-tuning labels: language keys are resolved before display and never remain visible as raw keys. |
| `check_ergebnis_flow.py` | Runs the results page in Node with a screen stub: “write into config”, “measure together” and “delete visible runs” must send name/wert/klasse/aktion in pfad/aenderungen, and ids for the deletion. Skipped when Node is missing. |
| `check_run_delete.py` | Deletes runs in a temporary run folder: one run by itself, several at once, the last shown state falls away with them, and a running measurement is skipped. No real run and no model is touched. |
| `check_install.py` | Checks the desktop starter and an update run in temporary folders: the `Exec` value names the path plainly (spaces escaped), the installer overwrites without a backup folder, and `data/`, `daten/`, `laeufe/` and `sessions/` stay exactly where they are. Works in temporary folders only. |
| `check_start.py` | Checks the controlled helper restart with mock processes: own helper, foreign server and free port. No real process is stopped. |
| `check_catalog_gaps.py` | Read-only; reports gaps in the catalog: missing sentence, inappropriate type, no range, no default. |
| `check_families.py` | Read-only; checks the families themselves: every launch file that the installed Control package names has a template here, every engine program it names belongs to a catalog family, every catalog family has an entry in the inventory and its own options, and every reasoning level a template admits is quoted in a module of that family. Four deliberately broken tables run against it. Starts nothing, writes nothing. |
| `check_measurement.py` | Read-only; checks the measurement: whether the test requests pass against pattern answers, whether the stages are graduated, whether the candidate count is correct, whether median and best round are compared, whether response time no longer determines the verdict, whether the group writes both kinds of changes, and whether the comparison rule separates “not measured” from “incorrect”. |
| `options_extract.py` | Retrieves the **measured speed options** of the bundled tuner (`ARMS` in `strata_control/tune_knobs.py` of the installed version) and stores them as `data/optionen-<Fassung>.json`. 16 entries, 12 for flash-next, 4 for qwen36, none for DeepSeek V4.1 (as of 21.12.2026, version 0.1.87). For a new version without its own table, the tuner uses the newest existing one and says so — most options remain valid across versions. |
| `compare_versions.py` | Read-only; compares two tables from the same folder: which options were removed, added, or have a different field. Without arguments, the two newest. |
| `auto_tune.py` | The automatic tuning run: decides which options fit this model and this card, translates them into changes, and measures them individually via the existing measurement run; at the end, the winning group is measured again. Also two own options that are missing from the Strata table: context size and speculation (`zusatz_option`). |
| `auto_check.py` | Read-only; shows exactly this decision for a real config: which options are offered, which are not and why, and how many candidates result. |
| `check_ids.py` | Read-only; compares the screen IDs of both pages: `ui/app.js` against `ui/index.html` and `ui/ergebnis.js` against `ui/ergebnis.html`. |
| `check_names.py` | Read-only; checks that the screen files do not assign names twice. A duplicate name overwrites the earlier one in JavaScript: the options table remained empty when the auto card received the same function (20.12.2026, 19:55). And that the language layer no longer uses old argument words: a `language.t(…, werte=…)` silently passes because `values` is expected, and the text placeholders remain on the screen (22.12.2026, seven places). |
| `check_http.py` | Read-only; checks the traffic between screen, helper, and language file: the keys of the `send()` bodies and the question marks must match what the helper reads; the values of every `t()` call must agree with the placeholders in the language file (including `language.t` in the Python files), and all called keys — except the `data-key` attributes — must be in the file. And: the screen files contain no German names without a definition — a `zustand` or `vorhanden` from a half-finished refactor would otherwise cause a `ReferenceError`, and the options table would remain empty. The English screen refactor found exactly this gap on 22.12.2026: the screen sent `path`, the helper read `pfad` — config loading aborted, and “{grund}” remained on the screen. |
| `check_draft.py` | Read-only; checks speculation: `--draft` reads the config key `drafting`, the DFlash2 flags follow it, writing goes to the key, and the auto list offers off/MTP/DFlash2. Starts nothing and writes nothing to the real config. |
| `check_apply_changes.py` | Read-only; checks applying changes: an option that is not in the config (the “immediate” and “per request” classes) is rejected and gives the reason; the options list says for each option whether it can be written to the config; a value from the fixed value list (`drafting=dflash2`, `--rope-scaling=linear`) is activated. Writing goes only to a copy. (20.12.2026: every text value of a value list failed the numeric conversion, while `reasoning_effort` passed as a config key.) |
| `check_test_requests.py` | Read-only; checks the measurement request: the chat defaults next to the config are read, temperature and reasoning reason are in the request, the display of the current setting comes from it, and the test requests remain at temperature 0. Starts nothing and writes nothing to the real file. |
| `check_run.py` | Read-only; checks cleanup during a run (config restored, model loaded again, also in “running server” mode), that the winners of the automatic run fill the group, and that an options table of another version still offers levers. Also the two couplings of the English rename: the states of a run must have the same names in helper and results page, and the lever table must read the same fields as the translator (`environment` against the old `umgebung`). The engine start is only recorded. |
| `check_restart.py` | Read-only; checks the restart: the worker and its engine are stopped immediately, the port is checked before starting, the start uses the config file instead of the launch default, and a failed restart leaves the write result on the screen. **No check may stop a running model:** `strata_io.stop` and `worker_stop` refuse this while `STRATA_TUNER_PRUEFUNG` is set (21.12.2026, 00:47: a check had stopped the running model). |
| `check_update.py` | Read-only; checks the update thread without running a real update or stopping a model: the thread receives the correct parameter name, errors during the update or thread start end the “running” state, and a server already running after the update with the same config is not stopped again. Foreign servers are left untouched; a free port is started with the original config. After a successful update, old protocol lines are cleared in the helper as well; error messages remain visible. |

## Which families the tuner knows

An option belongs to the family whose **engine** starts the model. Which launch file belongs to which
family stands in `catalog.py::START_TEMPLATES`; `check_families.py` checks that against the Control
version on the disk (0.1.92, as of 23.12.2026). The flag count in the table is the number of entries in
`data/inventur.json`; “rejected” are the flags that the Control package of a family expressly does not
name (`not_taken`).

| Family | Launch file | Flag count | Levels of the single request |
| --- | --- | --- | --- |
| qwen | `component:strata-engine` | 194: 150 from `--help` (engine 0.1.91), 180 from the parse block and the Control package | none, low, medium, high, xhigh |
| qwen4 | `component:strata-q4-lite` | 205: 156 from `--help` of the shape engine 0.1.89 | none, low, high, xhigh |
| inkling2 | `component:strata-inkling` | 39: 11 from `--help`, 30 from the Control package | numbers from 0 to 0.99 |
| nemochonk | `component:strata-nemochonk` | 55: 53 read, 2 rejected (the engine writes no help text) | none, low, high, max |
| dsv41 | `component:strata-dsv41` | 48, all read, **not measured** | none, low, medium, high, max |
| glimmer | `component:strata-muse`, `component:strata-glimmer` | 21: 18 read, 3 rejected, **not measured** | none, low, medium, high, xhigh |
| ling32 | `component:strata-ling32` | 37: 34 read, 3 rejected, **not measured** | every level turns thinking on, only none and off turn it off |
| hy4 | `component:strata-hy4` | 52: 48 read, 4 rejected, **not measured** | low and medium land on high, xhigh on max |

“Read, not measured” means: this engine is not installed on this computer, so its `--help` was never
read. The names stand word for word in the modules of the Control version 0.1.92 (`serve/*_kind.py`,
`serve/*_dialect.py`, `strata_control/*_fit.py`, `strata_control/*_family.py`). A sentence that names a
number for these families is a source reference, not a measurement — the “Current setting” column and
the measurement runs stay with the families that are measured.

Muse Glimmer appears under two launch files (`strata-muse` and `strata-glimmer`,
`serve/muse_kind.py::EXE_PREFIXES`). Both belong to the same family, and both have the same template.

## One configuration, one entry in the dropdown

Strata stores a configuration in up to five files in four folders. For the same slug, the files are related as follows: `iq3_s-324k-dflash2` names the launch preset in `~/.config/strata/launch-presets/`, the run config in `~/.local/state/strata/launch/`, and the selected values; the serving profile in `~/.config/strata/profiles/` is named `launch-iq3_s-324k-dflash2`. The dropdown shows **one** row: the display name from Strata (for example, “IQ3_S 324K DFlash2”), with the associated files in the tooltip. The run config is loaded because only it contains `args` and `user_args`.

Three sources provide the mapping: the saved launch presets themselves, `strata models list` (which assigns each model installation its `source_config`), and `strata launch --status` (what is running). The model registry decides the installation file, not a comparison of model paths: with `iq3_xxs`, two installation files point to different mounts.

What does not belong to the standard config stays out: backups (`.bak`, `.vor-*`), copies, side files (`.choices.json`, `.tune.json`, logs), foreign folders (`install/moe-mtp/`), the tuning templates from `~/.config/strata/presets/`, and runs without a saved launch preset (`iq3_s-200k`, `iq3_xxs`, `ud-iq4_xs-v31-314k`). Models without a launch preset are added as their own row; launch presets without a run config are shown but not made selectable.

## The screen columns

| Column | What is there | Where it comes from |
| --- | --- | --- |
| Option | The name as Strata writes it | `--flag`, key in the runtime config, request key, or environment variable |
| Explanation | A sentence in simple words, below it the possible values | Help text and engine source text |
| Current setting | What this config and the running server currently set; if the config says nothing, the **base value** is shown | Runtime config, `GET /config`, otherwise the source in `catalog.py` |
| Default | The value when unspecified; “off” for switches, “unset” when nothing is documented | `serve/runconfig.py`, the engine initializations, `data/inventur.json` |
| Test value | The field for a candidate of the measurement run, **prefilled with the current setting** (otherwise the default); only what was changed goes into the measurement plan | Range and validation limit are in `catalog.py` |
| Change | What requires a restart: immediately, per request, worker restart, engine restart | `usage.py` |
| Result | **One sentence per option**, what this option does to the answers | Read from help text and source text, not measured |

The result column itself says for each option what happens — “answers remain bit for bit identical”, “minor deviations possible”, “the answer becomes different”, “longer, more thorough answer, more time”, “administration only”. The classes in `catalog.py` (`ANTWORT`) are only the ordering behind it and appear in the tooltip when an option has no own long text.

The top bar — title, configuration, model display, and column headings — stays in place while scrolling; the options run underneath it. Its height is measured by `ui/app.js` and set as `--leistenhoehe`, so the column heading sticks directly below it.

If no value for an option appears in any config, the “Current setting” column shows the **base value** — the value that applies without any specification — along with the location in the source text in the tooltip. For `sampling.top_p`, for example, that is 1.0 (`src/program/generate.cpp:13680`), and for `sampling.top_k`, 20. The chain for a request is: value in the request → otherwise the `sampling` block of the runtime config → otherwise the engine's base value. The server sends the sampling values only if the block has them (`serve/server.py:1266`). The engine switches `--top-p`, `--top-k`, and `--temperature` belong to a single run without a server and are not measured here.

Speculation makes an exception: `--draft` rarely appears in a run config as a flag, because Control builds the draft from the config key `drafting` (`serve/qwen4_kind.py`). The tuner therefore reads that key for `--draft` and always writes a change into it — a flag alongside it would be overridden by the key at the next start. The mode words are `auto`, `mtp`, `dflash2`, and `off` (`MODES` in `strata_control/drafting.py`); `off` then means only the draft layer, while text lookup with `--spec` remains on.

The fields of the “Test value” column are prefilled with the current setting: if the value is in the config, it is in the field; if the config says nothing, the catalog default applies (a number, “on”/“off”, or a value from the list). The arrow-key step follows the range: 0.1 for temperature, 0.05 for top_p. 36 of the 151 fields of this config remain blank because Strata gives no single value for them (paths, card-dependent enumerations).

Two fields are written separately: `regel` is literally what Strata checks (`serve/runconfig.py::EDITABLE`), and `vorschlag` is the measurement range the tuner enters for a value range. Neither is a guarantee about answer quality.

The check is in the project: `python3 check_catalog_gaps.py` (read-only) reports whether every option has its own sentence, an appropriate type, a range, a default, and a source. The type is compared against the help text of **its own** family, because the same flag name can mean something else at another engine (`--draft` is a level at Qwen and a file path at Muse Glimmer). `python3 check_families.py` (read-only) checks the families themselves: every launch file that the installed Control package names has a template here, every engine program it names belongs to a catalog family, every catalog family has an entry in the inventory and its own options, and every reasoning level a template admits is quoted in a module of that family. Four deliberately broken tables are tried against the same check, and all four have to report something.


## What can change when

| Class in the screen | Option | Effect |
| --- | --- | --- |
| **immediately** | Sampling (`temperature`, `top_p`, `top_k`, `min_p`), `reasoning_effort`, `reasoning_budget_tokens`, `seed`, `max_tokens`, speed projection | `POST /settings` on the running server, engine keeps running |
| **immediately (one command)** | Return graphics memory to other programs | stdin line `VRAM <MiB>` → `POST /v1/vram`. **Requires `--vram-elastic` at startup** — without this startup switch, this option does not exist. In the screen, the field is attached to the row of `--vram-elastic` |
| **per request** | Penalties, `logit_bias`, `draft=mtp\|dflash2`, `cvec=0\|1` | In the request body, no intervention |
| **engine restart** | Everything in `args`/`user_args`/`env`: `--expert-cache`, `--kv`, `--spec`, `--prefill`, `--pcie-frac`, `--adapt-*`, `--pool-*`, `--max-context`, `--rope-*` | Write the runtime config, restart the engine |
| **worker restart** | `idle_unload_s`, `lazy_load`, `aliases`, `min_free_vram_mib`, … | `POST /config` or config key, applies from the next start |

This is not an interpretation, but the state of the engine: it has exactly **one** runtime location (the `VRAM` command in `src/program/generate.cpp:13364`). Everything else is fixed at startup; for `--rope-scaling`, the help text explicitly says so (“Fixed at startup”).

The “immediately” and “per request” classes are not in the config file. “Immediately” means the **chat defaults**, which `POST /settings` writes alongside the config — `<Name>.shared-settings.json` (`serve/server_parts/http_api.py::load_shared_settings`) — and which the server reads again at the next start; “per request” is only in the request itself. `reasoning_effort` can be both: at the top of the config it is read by `serve/server.py:10529` at startup (a `--reasoning-effort` in `args` lifts Control in `http_api.py::lift_reasoning_effort_arg` into exactly this key), and as a chat default during operation. Control itself names the reasoning keys of the launch config in `strata_control/model_reset.py:106`: `effort`, `thinking`, and `reasoning_effort`. Only in the list of editable keys (`serve/runconfig.py::EDITABLE`) does the word not appear, so `POST /config` rejects it.

The tuner also reads the same chat defaults for the “Current setting” column: without looking at the file, it remained empty for such options even though the setting was known (20.12.2026: `reasoning_effort` on `low`, shown as “without value”).

The “immediately” options are nevertheless written to the config file — `reasoning_effort` and `reasoning_budget_tokens` as keys at the top of the file, the word selection in the `sampling` block. Both apply from the next start; therefore the “with restart” checkbox belongs there too. Only the **per request** class has no place in the file (Penalties, `logit_bias`, `cvec`): it remains in the measurement request, and the measurement plan row then says “only for measurement” instead of “apply”.

## The measurement run

Each measurement request states its word selection and reasoning reason itself, as they are set — from the chat defaults next to the config (`<Name>.shared-settings.json`). Without this information, the measurement would depend on the engine default rather than on what is set (20.12.2026: every request had `temperature: 0`, and the temperature of the chat defaults was never measured). Strata's own benchmark does the same: `strata_cli/bench_standard.py:55` sets `temperature 1.0`, `top_p 0.95`, `top_k 20`, `min_p 0.0`, and `reasoning_effort xhigh` in the request. The three test requests remain at temperature 0 so that their comparison with pattern answers does not fail because of a free word choice. A test value of an “immediately” option goes into the request and not via `POST /settings` to the server: otherwise the last test value would remain the default in the chat defaults. The measurement request also names `reasoning_budget_tokens` when the config file or the chat defaults name it (`serve/server.py:5187`, `reasoning_budget`: the request wins against both, 0 means no limit). This also measures the thinking limit without touching the chat defaults.

1. The baseline is measured: first a discarded warm-up round, then the three stages. For each stage, the **median** of the rounds and the **best round** are recorded; from these comes the **measurement noise value** of this session, but it is no longer used as a limit.
2. The **group** is measured: all changed values are together in the config. An entered value range varies exactly this one option, while the other changes remain in every candidate. Without a value range, there is exactly one candidate. If the number of combinations exceeds 24, the tuner aborts with a message.
3. The measurement block runs in three fixed stages, without selection in the screen:
   **short** (24 answer words, the main number is the response) → **medium** (around 1,150 prompt words, the main number is words/s when answering) → **long** (around 2,400 prompt words, the main number is words/s when reading). A stage is invalid if its prompt count differs by more than 20% from the target, fewer than two rounds are usable, or the main number varies by more than 25%. In the medium and long-text stages, **each round begins with a different word** (“prefix 1”, “prefix 2” …): without this, the second run of the same prompt is completely in the server cache. Measured on 20 December 2026, these were 1,750 ms response against 58 ms and 1,378 against 41,633 words/s in one and the same stage — the reading number would have been a cache hit, not reading.
4. After that come three **test requests for answer quality**:
   **counting test** (the numbers from 40 down to 1, continuous — reverse, because a thinking model often counts forward from 0 to 39 and then the task checks nothing),
   **arithmetic test** (three steps: 17 boxes of 23 bottles, 118 sold, 6 boxes of 9 added — the target is 327), and
   **story test** (around two DIN-A4 pages, i.e. about 1,000 words, about three named people; checked are the length, the appearance of the three names, and that the answer does not end in a repetition). The story test is also a speed test over a long answer: it reports its words/s at the length. The requests additionally get 900 words of space for thinking: without this space, thinking consumes the answer limit and the check never sees the answer (measured on 20 December 2026: all 220 / 24 / 120 words were thinking, and the answer remained empty). The **visible answer** is requested, not the thinking before it. A test has three states: passed, failed, and **not measured** (if no answer arrived). If the candidate fails a request that the baseline answers, this **forbids “taking”** — a faster config with a wrong answer is no gain. If the answer is missing for both, the comparison is neutral and is mentioned.
5. The baseline is measured **once** — against the server that is currently running, without stopping it beforehand. The engine is started only for the candidates. A second baseline test in the middle of the run is omitted; the run checks before starting that the baseline is nevertheless correct: the config file must not have been written since the running worker was started.
6. Only what is above the **effective threshold** is taken: the larger value of the entered swing (default 3%) and the **measured baseline noise in the same run** (`messung.schwelle_wirksam`). The run of 20.12.2026, 23:46 showed +11.1% at 36.5% baseline noise — the same group measured a second time at −2.8%. What is below the noise is no gain; the evaluation says which number was compared against for this reason. And the answers must not be worse. Two numbers are compared: the median and the **best round** (best round against best round). If both are above the threshold, the verdict is `beide`. Response no longer decides “taking”, because the short stage fluctuates the most — it is displayed. The spread of the rounds is reported but no longer blocks anything: on a fully loaded computer, the same config naturally fluctuates (the user on 20.12.2026, run of 17:24 with 27.6% measurement noise).
7. The **default is 5 rounds per candidate** (`sweep.RUNDEN_VORGABE`, the page gets the number from the helper): because the baseline noise is the comparison threshold, counting more helps more than anything else. From **10% noise** (`messung.RAUSCHEN_WARNUNG`), the run reports a warning — on the results page and in the measurement-run display — because with an effective threshold this large, small gains are no longer demonstrable. The run of 20.12.2026, 23:46 had 36.5%.
7. At the end there is an **overall assessment** (`messung.gesamturteil`): the three numbers of the best candidate (answers, prompt reading, response) in percent, the answer quality against the baseline, the recommendation (“apply” or “apply nothing”), and a warning sentence if the baseline itself varied too much. It appears at the top of the results page and in the list of runs.
8. Every measurement run is retained: `laeufe/lauf-<Kennung>.json` is added to the earlier runs and can be deleted individually on the results page with the X (the second click asks). The states of a run (`waiting`, `running`, `aborted`, `done`) and the fault reason (`status_code`) are data values in this file — only what is shown on the screen is translated. Runs that are still stored with the German values (`fertig`, `übernehmen`) are converted by the helper when reading; the files on disk remain as they were measured.
9. Applying happens only on a button press: the winner button is called **“Save group”** and writes all changes together into the config. Engine flags go into `user_args`, the runtime-config keys (`effort_position`, `mtp`, `idle_unload_s`, and the others from `serve/runconfig.py`) at the top of the config — both together require a worker restart. Before writing, a `.vor-tuner` backup is created.

The broad numbers (prompt words, generated words, answer words, and thinking words per stage, the spread in percent, and the answer texts of the test requests) are not in the table but on the **results page** — that is its own page `ergebnis.html` (accessible via the “Open results page” button or directly at `127.0.0.1:8790/ergebnis`). It queries the same run and reloads every two seconds. The measurement run meanwhile runs in the helper: **reloading the options page or the results page does not interrupt it**, and a measurement run on a second screen page is no problem: opening the results page in a second browser window does not disturb the running measurement. Each stage is shown there with median and best round; a note remains only if a round failed or the prompt count does not match the target. The winning group is still saved on the options page (the config is there).

Measurement is via the same interface that the programs use (queue, prompt handling, and power are therefore included). The engine's internal numbers (`tok_s_mean`, `prefill_tok_s_mean` from `/status`) are placed alongside, not mixed. The prompt texts are hard-coded; the latest measurement counted 2,413 prompt words in the long-text stage (20 December 2026, same computer).

Measurement is against the running model on its port; there is no longer a selection. The baseline needs no restart — the tuner stops the engine only for the candidates.
   It is also stopped when the model comes from an earlier tuner run — `strata launch --stop` does not know it. If the port is occupied by a server that the tuner did not start itself, the run aborts with a message instead of measuring against that server.
   It measures the same path as normal operation and costs a forced pause. At the end, the tuner resets the config to the state at the beginning and starts the model again with it — **in every run**, even if the engine restarts came only from the candidates (the automatic run of 20.12.2026, 19:17 omitted both: the model stayed down, and `--kv-grow` was in the file afterwards). It is started by the tuner and at the address named in the config, not by `strata launch`. If you want supervision from `strata launch` back: `strata launch --stop` and then start the default normally.

## Automatic tuning

The **“Measure one by one”** button on the benchmark card measures the speed options by itself: first each option alone against the baseline, then the group of all winning options once more. What it measures comes from the **option table of the bundled tuner** — `ARMS` in `strata_control/tune_knobs.py` of the installed version (`options_extract.py` stores them in `data/optionen-<Fassung>.json`, as of 21.12.2026: 16 options, 12 for flash-next, 4 for qwen36, **none for DeepSeek V4.1**); the Strata proposals stand as rows in the option list, everything else you select with the Bench box there. What does not fit this model, this backend, and these computer conditions is listed with a reason in the list.

When Strata switches to a new Control version (21.12.2026, 00:17: 0.1.85 → 0.1.87), there is initially no table for this version. The tuner is not left without an offering: `options_extract.laden()` takes the newest existing table and reports `tabelle_unpassend`. The card then says which version the list comes from and which version Strata is running, and names the command to read it again. Comparing two tables shows what actually changed about the options:
`python3 compare_versions.py` — for 0.1.85 against 0.1.87 there were **no** differences.

- **One option, one measurement.** If the option wins, **both** numbers must be above the entered swing (median of the rounds and best round) **and** all three test requests must continue to pass. This is the same rule as in the measurement run; the three test requests prevent an answer change from being treated as a speed gain.
- **Time is the measure, not the candidate count.** The field “Time in minutes” says how long the run may take. It is calculated with the average duration of the previous candidates; if the time is no longer enough for the next one, it is omitted and mentioned in the log. A candidate costs one engine restart plus one measurement block, on this computer around **95 seconds** (restart 22 s, measurement block 70 s, measured on 20.12.2026).
- **The context size is selectable, but explicitly not measured.** For `--max-context` there is no entry in the option table: it is not a speed option, but memory and content. The option is called “Context size (memory and content, not a speed option)”, measures three sizes (half, current, double), and carries the note “not measured”; larger needs more graphics memory and can destabilize the model.
- **Speculation is its own selectable option: off, MTP, or DFlash2.** The table lacks the entry for it. Measurement is via the config key `drafting`, because that is the switch: Control builds `--draft`, `--draft-model`, and `--draft-fallback` from it at startup (`serve/qwen4_kind.py`). “Off” means only the draft layer — text lookup with `--spec` remains on (`strata_control/drafting.py:15`). The draft costs graphics memory: 715 MiB with DFlash2 (selq4), 890 MiB with DFlash2, 1082 MiB with MTP, and 0 MiB with off (`DRAFTER_MIB` in the same place). `strata drafting plan` says for this config to all three modes “Nothing to download” — the MTP file and DFlash2 pack are there (checked on 20.12.2026).
- **Nothing is adopted automatically.** The run stores measurements and verdict. During the run, the values of the respective candidate are in the config file; at the end, the tuner resets them to the state at the beginning and starts the model again with it. The winning options are the group that “Save group” on the options page offers. There is no automatic preset like `strata tune auto` here.
- **Caution with two switches:** “Allow partitioning options” and “allow non-repeatable options” correspond to the bundled tuner's `--allow-small-differences`. They can shift close answers; therefore the tuner otherwise runs only with options whose answers are identical line for line.

To read before a run starts: `python3 auto_check.py` names the options of this config, the omissions with reasons, and the number of candidates.

## Evaluation and recommendation

The card at the top right reads the stored runs of this config and says for every option what it did here: faster, slower, lost quality, or nothing. The calculation is in `score.py`, the helper offers it under `/api/auswertung` — reading only, no new measurement step.

- **Every option gets its own numbers.** Candidates with exactly one change count for that one option directly — that is the way of automatic tuning. Candidates with several changes together never count as proof for any of them; the card notes “measured together with …”. Otherwise a group gain would write a success to an option that nobody ever measured alone.
- **One valid measurement recommends already**, without any confirmation note. From two valid good measurements the option joins **„confirmed faster“** and is listed first. Over or below the threshold is each run's own noise-adjusted value („Deviation in %“ and the noise of the baseline together, as in the run).
- **Quality beats speed.** Once a test riddle passed in the baseline and the candidate makes it wrong, the option turns red — no matter how fast the candidate was. In the recommendation, red options never join.
- **Only the runs of the same config count.** Entries from other dropdown files never join the numbers, not even as a side note.
- **The recommendation lands in the basket through a checkbox** — per line or with „Put recommendation into the basket“. The button „Save recommendation as test group“ puts the same options into the measurement plan above, so the next run measures them together. Written is nothing by itself: applied stays only on your own click.

## Greyed-out options

An option does not disappear silently; it is listed with a reason:

- “This option belongs to dsv41, not to this model's engine” — DeepSeek flags on a Qwen engine and vice versa (`--dspark`, `--ssd-cache`, `--tp` …)
- “This requires two or more graphics cards” — `--pipeline-windows`, `--peer-*`, `--layer-split`, `--tp`
- “This requires `--draft dflash2` or `auto`” — `--draft-conf`, `--draft-cap`, `--draft-model`
- “This flag does not occur in engine 0.1.84-…” — the engine itself was queried
- “Only on HIP graphics cards; this computer runs CUDA” — `STRATA_RDNA2_SGEMM`, `STRATA_SH_STREAM`

Notes are written as notes, not as prohibitions: the numbers from Strata's own study (`--spec ≥ 6`: 4–16% slower; `--kv-resident` below the context: 22–34% slower) are included because they were measured on specific hardware — they do not decide for your computer.

## What a run showed on this computer

Measured on 20 December 2026 on `iq3_s-256k-tuned` (Qwen3.8-Flash-Next IQ3_S, engine 0.1.84, one CUDA card, 256K context). None of this is a general statement about Strata — it is an example of what the runs show.

| | Baseline | Candidate | Gain |
| --- | ---: | ---: | ---: |
| `reasoning_effort = none` | 64.5 words/s | 101.9 words/s | **+58.1%** |
| `reasoning_effort = low` | 64.5 | 59.6 | −7.5% (rejected) |
| `reasoning_effort = medium` | 64.5 | 61.2 | −5.1% (rejected) |
| `reasoning_effort = high` | 64.5 | 63.0 | −0.3% (too little) |

In addition, the measurement techniques that proved necessary:

- **A warm-up round is mandatory.** Without it, the spread of the baseline was **21.5%** (cold page cache and still-cold expert table directly after startup); with it, **3.3%**, and the control measurement of the baseline in the middle of the run differed by only **1.0%** instead of 5.3%.
- **A broken individual field must not judge.** The first version let a prompt measurement of 0.9 words/s against 61 words/s run and reported “+6756%, take”. Now a field counts only if both measurements mark it as valid (prompt round of at least 500 words, no error), and an answer improvement against a deterioration of answer speed is no longer offset.
- **A thinking model sends its words as `reasoning_content`.** Whoever counts only `delta.content` gets “the server has sent not a single word” and measures nothing at all. Both streams count, with thinking words additionally broken out separately.
- **Otherwise the server cache measures while reading.** The same prompt, second round: response **58 ms** instead of 1,750 ms, reading **41,633** words/s instead of 1,378 — the spread of the stage was 40,254 at a mean of 20,792. Therefore, in the medium and long-text stages, each round begins with a different word.
- **Test requests without thinking headroom get no answer.** Thinking filled the answer limit (220 / 24 / 120 words, all thinking), the answer remained empty, and the check found only the thinking log. Since then, the tests have been generous (900 additional words for thinking), check the **visible** answer, and know the third state “not measured”.
- **Before the engine starts, the last process must be finished.** A still-dying engine process held 9,804 MiB of graphics memory; the first `cudaMalloc` (1,538 MiB) failed with 980 MiB free. The tuner now waits up to 45 seconds until no engine process is running.
- **Before starting, the port must be free.** A run in “apply” mode wanted from 17:04 on 20 December a model start that from the outset ended with “port 8080 is already in use”. The old model continued to answer `/health`, so the tuner considered the start successful and measured three runs against the old engine with the old values — a restart never happened because `strata launch --stop` does not know a model that the tuner itself started. Since then, the tuner checks the port before every start, stops its own worker on this port (and afterwards a hanging engine), and aborts with a message if a **foreign** server holds the port.

## The three states: purely German, internationalized, purely English

There are **three states**, one after another on a line — not three side branches:

| Tag | State | What is there | Check scripts |
| --- | --- | --- | --- |
| `stand1-deutsch` (`deutsch-vor-i18n`) | `c37188c` | State 1, purely German: all texts hard-coded in the source text, no language layer | green |
| `stand2-i18n` (`deutsch-mit-sprachdateien`, branch `archiv/deutsch`, `main`) | `f99a19d` | State 2, internationalized: `sprache.py` with `sprachen/de-DE.json` **and** `en-US.json` (1,027 keys each), German as fallback | green |
| `stand3-englisch` | `f-english-code` | State 3, purely English: `language.py` with `locales/en-US.json`; source text, identifiers, API fields, and screen names (CSS classes, HTML IDs, `data-` attributes, JS names) English (22.12.2026) | nine of ten without findings; `check_catalog_gaps` reports the catalog gaps |

**Work is only done on state 3** (`f-english-code`). States 1 and 2 are frozen checkpoints; bugs are not brought back there. A fix that should nevertheless go into the i18n state is brought back manually: `git cherry-pick`. The English tag `stand3-englisch` points to the state after the English conversion: check scripts closed (nine of ten without findings, `check_catalog_gaps` still reports the catalog gaps (39 options without a default, two ranges without a range — as before the rename)), and the checker `tools/english_names.py` reports zero German places in Python identifiers, language keys, API fields, and screen names; comments and documentation remain German. The screen names are the last stage: classes, IDs, `data-` attributes, CSS variable, and JS names are English, while the fields in the JSON templates (`opt.klasse`, `g.titel`) are not — the helper sends them that way. The fallback texts in `ui/index.html` and `ui/ergebnis.html` are now already English in the file; the language file `locales/en-US.json` only replaces them after the first view.

Extract and inspect alongside:

```sh
git worktree add ../strata-tuner-i18n archiv/deutsch    # state 2, bilingual
git worktree add ../strata-tuner-deutsch stand1-deutsch # state 1, purely German
```

Checked on 22.12.2026 in the checked-out state 2: `python3 check_measurement.py` runs there without errors (`Funde: 0`), and state 1 likewise. On the English branch, the same check aborts with `KeyError: 'Reaktion'` — there the display names are already in the language file, but the check still calls them German. States 1 and 2 are thus the last versions in which all check scripts run closed.

This project has no `origin`. The second copy on the same disk is the bundle `../sicherungen/strata-tuner-alle-stande-20261222.bundle` (all branches and all tags of states 1 and 2, `git bundle verify` passed).

## Changes in past versions

The newest version is 0.1.4. Every published version stands on the
[releases page](https://github.com/Huppat/Strata_Tuner/releases) with its package; only the largest
changes are named here, oldest first.

### v0.1.1

The installer previously created an additional `strata-tuner.backup-<date>.desktop` file on the desktop.
That file appeared as a new icon — this was a bug. [Version v0.1.1](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.1)
now overwrites only `strata-tuner.desktop` and does not create additional desktop launchers.
Existing backup icons are not removed automatically.

### v0.1.2

The update from the page stayed at “update is running” because the update thread used a wrong
parameter name. [Version v0.1.2](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.2)
corrects the parameter and resets the update state after an error as well. An already running helper
must be restarted to load the corrected version; this does not stop a model.

### v0.1.3

Four fixes from 23.12.2026. [Version v0.1.3](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.3):

- The automatic tuning list showed raw language keys such as `option.vram_elastic.text` instead of
  the sentence behind the key. Keys are now resolved before display; `check_auto_options.py` guards this.
- New options from Strata 0.2.40 added: `--batch` / `--batch-mtp` / `--batch-groups` /
  `--prefill-yield-tokens`, `--lookup-max-t` / `--lookup-sizes`, `--pcie-frac` / `--pcie-mode`,
  `--ram-keep-gib` and the Inkling-2-Mini tail skip (`STRATA_INK_TAIL_SKIP`).
- The “measure the checked candidates together” button on the results page sent the wrong keys and
  hung on a repeated variable; “write into config” sent wrong keys as well. Both buttons now send
  what the helper reads; `check_ergebnis_flow.py` runs the page in Node and checks both paths.
- Only one start script: `anlassen.sh` is gone, `start.sh` does everything itself. The desktop icon
  installed by `install.py` points at it.
- The results page is tidied up: every candidate and the base block is collapsible. The closed card
  shows the name and the speed gain — comparing runs needs no opening; the measurement table, test
  answers, the scoring history and the run events are folded away and stay folded over the
  automatic ten-second reload.

### v0.1.4

Three fixes from 23.12.2026. [Version v0.1.4](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.4)

- New on the results page: every result has its own delete field (the single X), and at the top
  there is a button “delete visible runs” — it deletes every run the page shows right now. A
  measurement that is currently running stays where it is.
- The installer had two defects. Its desktop starter put the path in double quotes
  (`Exec="/path/start.sh"`) — no desktop environment starts that, so the icon did nothing. And it
  moved the program folder to a backup and copied it back without the runtime data, so earlier test
  runs were gone after a reinstall. Both are corrected: the starter now names the path plainly, and
  `check_install.py` keeps it that way; `data/`, `daten/`, `laeufe/` and `sessions/` move into the
  new installation.
- Every page names the helper version in its footer, so you can see which version is running
  without a terminal.

### v0.1.5

One new button and one tidy-up: [Version v0.1.5](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.5)

- A button “Stop engine” at the top of the options page ends every Strata instance that is serving
  here — the model and its engine, every port in use. A first click asks, the second stops. That is
  needed because the terminal only knows its own starts: a model the tuner started (a restart after
  applying or measuring) is unknown to `strata launch --stop`, which then says “Nothing from
  `strata launch` is running” while the model is still serving. Only processes recognized as a Strata
  server are ended; a foreign process on a port is reported but not stopped, and the helper on port
  8790 stays up.
- The readmes no longer list every older version on top: the notes now sit together in one area near
  the end (“Changes in past versions” and “Änderungen früherer Fassungen”).

### v0.1.18

The benchmark was rebuilt and two fields in the catalog had to go. [Version v0.1.18](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.18)

- The option list has a new column **Bench**: a tick there puts the option into the measurement
  plan — the right card now only shows what was ticked, with the settings fields that fit the
  option: switch as a dropdown, numbers with up/down keys, known values as a list, and up to ten
  test values per option via “add value”. Strata’s own proposals (16 levers, sets with several
  flags) are now rows in the list as well, with a tick like any option. The search stands above
  the list and only names option names.
- New field type “auto or number”: `--expert-cache` keeps a number with arrows and a tick for
  `auto`. Its text now says what the number means: one slot is one expert of one layer,
  Qwen3.8-Flash-Next has 24,576 slots, and a slot is 1.3 to 2.4 MiB big.
- Two fields in the catalog were wrong and are corrected: `--pool-affinity` offered `none`, which
  the engine refuses — it now offers `all`, `auto`, `p-cores`; `--aux-cpus` asked for a number
  where the engine only takes `off`, `auto` or a CPU list.
- After an update the repair now walks every start folder: old runs without a saved start, copies
  and side files move onto the installed packages too — four configs had still been pointing at
  engine builds from 2026-11.
- Every script carries its executable bit again (755): `start.sh` could not be started directly
  from copied installations.
- The installer asks nothing any more: an existing folder is overwritten without a prompt and the
  desktop launcher is replaced without one too. The only message is now at the end — “Installation
  complete. The icon is on the desktop.”

### v0.1.17

Installer without backup: the program folder is simply overwritten (runtime data like `laeufe/` stays
where it is), and a new `--yes` answers the installer's questions for scripts. The repair of doubled
flags now keeps Strata Control's snapshot in step too — previously Control could read a healed flag
as “removed by hand” and dropped the user's own argument group. And the options page has a new card
**Evaluation and recommendation**: it reads the stored runs of this config, says per option what it
did here (faster, slower, quality lost), recommends the best options, and the recommendation can go
into the basket by checkbox — see “Evaluation and recommendation”:
[Version v0.1.17](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.17)

### v0.1.16

A round of fixes around the models page and the config list: the page now finds NemoChonk's
`.strata` packs on disk too; a missing shape engine is asked for and fetched, and the fetched
pack fixes the paths inside the configs; a flag that stood twice in a config now stands once;
dead engine paths move to the newest build and are checked at the helper's start; home paths
read `~/.…` on the screens (never inside the config files); the check report names what
blocks first and folds the rest away; the config list and the models page check themselves
when they load; the engine probes write no core files any more; and the update starts the
model no longer twice: [Version v0.1.16](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.16)

### v0.1.15

The models page now knows your own model folders: green button **Add Model Folder** (several
possible), the model files are read one folder down and two folders up, matched builds get a
green “found on disk” badge, and **Setup (uses your files)** builds the config from the files
that already stand there — see “Manage models”: [Version v0.1.15](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.15)

### v0.1.14

The models page: every family Strata can set up, grouped by maker; install, delete and repair;
**Broken / incomplete** card via `strata models inspect`; foldable families and maker groups —
see “Manage models”: [Version v0.1.14](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.14)

### v0.1.13

Inkling-2-Mini gets new options: a context field (`256K` is typed and turned into 262144 by
itself) and a reasoning field with numbers from 0 to 1 (arrow keys step through them). The same
value now stands on the options page only once. And after applying, a green “Config written”
shows for four seconds: [Version v0.1.13](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.13)

### v0.1.12

Inkling 2 config debugged: [Version v0.1.12](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.12)

### v0.1.11

The config list splits the model families apart: [Version v0.1.11](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.11)

- Configurations are now grouped by the model behind them: `Qwen3.6 35B A3B`, `Qwen3.8
  Flash Next`, and `Qwen4 35B A3B` are separate groups; the old groups came from the engine
  name and mixed all three together. Each option now also names the model and the port, so
  `UD-Q6_K_XL 128K` reads `· qwen4-35b-a3b-ud-q6_k_xl · port 8080`. Group headings sort.
  (Fixes a hidden second `_family` definition that fed the engine family into the config list.)
- New read-only check `check_config_gruppen.py`: the three Qwen branches must be separate
  groups and every entry must carry a family.

### v0.1.10

Start scripts that no longer lose the component folders: [Version v0.1.10](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.10)

- After an update, the helper now rewrites all known run files: every reference to
  `components/control`, `components/engine`, or a shapes-engine that points at a deleted
  package gets set to the installed one (for control: the folder from its active.json, for
  builds: the newest one with the same suffix). Before any start — a measurement run or the
  button — dead references are repaired in the same way; the old file stays as `.vor-tuner`.
  (23.12.2026: a NemoChonk file with a deleted `control/0.1.90` ended in FileNotFoundError.)
- New read-only check `check_paths.py`: dead references must be rewritten, live ones must stay,
  and the build suffix must survive.

### v0.1.9

Translated headings again: [Version v0.1.9](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.9)

- The group headings on the options page said `group.server.title` and the like. Since the
  English renaming, `catalog.GROUPS` holds language keys, but `groups_text` passed them
  through unchanged, and the screen shows them as-is. The answer-class texts had the same
  miss in `beginning()`.
- The guard `check_http.py` now checks that the groups come back translated.

### v0.1.8

The same rename error, this time in the sending side: [Version v0.1.8](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.8)

- A test value now starts the measurement run again. `sweepStart` sent each entry of the run under
  the key `values`, while the helper reads `werte` — every run said “reasoning_effort: invalid range
  (‘von’)” and nothing started.
- The guard `check_http.py` now checks the keys inside a run entry as well: it compares them with
  what the helper reads there. Against this, the old misspelling is reported again.

### v0.1.7

One repair to the measurement plan: [Version v0.1.7](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.7)

- A test value that you enter at an option on the left now shows up in the measurement run on the
  right again and is measured along. The English rename (22.12.2026) made `merke` write the value
  under the key `values`, but the plan, the run, and “over take in the basket” kept reading `werte` —
  the value silently fell out. When a saved plan loads, an old `values` is now set to `werte`.

### v0.1.6

Option templates for every model family Strata knows: [Version v0.1.6](https://github.com/Huppat/Strata_Tuner/releases/tag/v0.1.6)

- The catalog knows four more families with their own template, texts, and options: Muse-Glimmer 1.5 30B
  (both launch files, `component:strata-muse` and `component:strata-glimmer`), DeepSeek-V4.1-Flash-1214,
  inclusionAI Ling-3.2-Air, and Tencent Hy4-Flash. The catalog grows from 202 to 263 options; 53 of them
  are new engine rows for these families. The table “Which families the tuner knows” says which file
  belongs to which family.
- The flags of these engines are **read, not measured**: none of them is installed on this computer, so
  `extract_flags.py` takes the names from the installed Control package 0.1.92, and every option text of
  these families says “read from the Control package, not measured”. A switch that the Control package of
  a family names as *not* taken (`--batch`, `--vram-reserve-mib`, `--resident-budget-gib`,
  `--pool-workers`) stays in the inventory as `not_taken` and is not offered.
- `data/inventur.json` is now merged instead of rebuilt: what an older run already knew stays. Without
  this, 42 of the 194 qwen flags — which came from a source checkout that is not here any more — would
  have been lost with the first new run.
- Reasoning per family: Ling 3.2 decides only on or off, Hy4-Flash keeps three states behind its five
  names, and Muse Glimmer has no “off”.
- New read-only check `check_families.py`: every launch file, every engine program, every family, and
  every reasoning level is compared with the Control package on the disk, and four deliberately broken
  tables are tried against it — all four must report.
- Auto-tuning now picks the context switch by family (`--ctx` at NemoChonk and Ling 3.2, `--max-context`
  at the others) and offers only `off` and `dfly2` as the draft of Hy4-Flash.

## Limits I know

- The help text of the Qwen engine breaks off after 203 lines with a **segfault** (return value 139) and omits 76 of 192 flags — including `--expert-cache`, `--adapt-*`, `--pool-*`, `--pcie-frac`, `--layer-split`. Therefore, the inventory is supplemented from the source parse block. The help text alone would be an incomplete basis.
- The **DeepSeek engine (`strata-dsv41`) is not installed on this computer**. Its 48 flags come from `src/dsv41/ds4_main.cpp` and from the Control package 0.1.92. As soon as it is installed, its flags additionally come from its own help text.
- The engines of **Muse Glimmer, Ling 3.2 and Hy4-Flash are not installed here** either: their flags are read from the Control package 0.1.92, and their option texts say so (“read from the Control package, not measured”). Their defaults are unconfirmed, and no measurement run has been made on them. The **NemoChonk** engine is installed here, but its `--help` prints two lines and stops, so its 55 flags are read too.
- The tuner writes only to the **active installation** (`~/.local/share/strata/install`, `~/.local/state/strata/launch`) and, via the file-selection window, to the path you specify.
- A measurement run starts engines. That is work on the computer; every run is deliberately kept short and can be aborted.
