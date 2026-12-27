# Strata Tuner

**All Strata settings on one web page — and one click that shows what really got faster on
this machine.** The tuning tool for [Strata](https://github.com/Niko1221/Strata).
The German version is in [README.de.md](README.de.md).

<img src="social-preview.png" alt="Strata Tuner: the Strata word mark above the tuner icon (a speedometer)" width="500">

## Install directly

An installed [Strata](https://github.com/Niko1221/Strata) and Python 3, then:

```sh
curl -fsSL https://raw.githubusercontent.com/Huppat/Strata_Tuner/main/install.py | python3 -
```

The installer picks a folder with you, copies the tuner there and puts the **“Strata Tuner”**
icon on your desktop. Double-clicking the icon opens the browser at
`http://127.0.0.1:8790` — no terminal needed. The ZIP package from the [releases
page](https://github.com/Huppat/Strata_Tuner/releases) installs offline the same way:
`python3 install.py`. Updates: run the installer again over the same folder — runs and
settings stay where they are, the installer asks nothing.

## What it can do

- **Auto-Tune.** One click: each fitting speed option is measured alone against the state
  before, then the group of winners is measured together. Every candidate must also answer
  three test riddles (counting, arithmetic, a short story): wrong answer, option dropped.
- **Bench planner.** Tick options into the plan — up to ten test values per option — and one
  run measures everything at once. Strata's own suggestions are already in the list; the
  search finds any option by name.
- **Evaluation.** The page knows what past runs showed for this config and recommends the
  best options; one click and they stand in the test group.

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp1.png"
     alt="Configs grouped by families, options with the Bench column, the measurement plan on the right" width="720">

- **Any model, even from your own files.** The models page installs everything Strata
  offers, repairs broken installations, and builds the config from model files that already
  stand on disk — no download needed. **Start** and **Stop engine** are one button each.
  **Rescan model folders** reads the disk again after you copied files in yourself, and
  checks every installed model against its config. If a folder holds more than one model —
  Strata refuses those — the page offers to sort them: one folder per model, named after
  the publisher.
- **Strata updates from the page.** The tuner checks for a newer Strata for this card and
  model, and only switches over once the new build passes its test start.
- **LAN page (optional).** `sh start.sh --lan` lets another machine in the network drive
  the tuner.

The top line shows what is running — model, engine, family, backend, cards, port — and the
update check for this card and model:

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp2.png"
     alt="The engine line (model, engine, family, backend, cards, port, pictures) and the update line" width="720">

The models page with its folders and the found files:

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp4.png"
     alt="Top of the models page: the green button „Add Model Folder“, the free model disk, families with installed (green) and broken (red) rows" width="720">

<img src="https://raw.githubusercontent.com/Huppat/Strata_Tuner/bilder/bsp3.png"
     alt="Model files from your own folders with the green button „Setup (uses your files)“" width="720">

The tuner works with every model family Strata has — the option list is read from the Strata
on your own machine, not from a fixed table. Nothing is applied without your click, and every
run stays stored for later comparison.
