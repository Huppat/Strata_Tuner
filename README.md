# Strata Tuner

**All Strata settings on one web page — and one click that shows what really got faster on
this machine.** The tuning tool for [Strata](https://github.com/Niko1221/Strata).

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

**Already have models?** Install Strata once and install one existing model in Strata,
pointing it at your model folder. That is all: the tuner searches the folder of every
installed model by itself, so all the other models in the same folder appear on the model
page without any extra path. Models that live somewhere else: add their folder on the
model page — one click, no config files.

## What it can do

**Options your engine actually has.** The tuner shows every setting your model family really
supports — read from the engine's own help, not from a manual. Over 320 options, in tables
that fit Glimmer, Inkling, NemoChonk, DeepSeek and the rest exactly.
clean, traceable, with a safety net for the flags that must stay.
The top line of the page says what is running: model, engine, family, backend, cards
and port.

<img src="docs/promo/img/main-page.png"
     alt="The tuner's main page: configuration picker at the top, the option list with its search, the evaluation card and the apply button" width="720">

**15 families, one tool.** Qwen3.8-Flash-Next (plus Coder, Unsloth, Gyro, NVFP4 variants),
Swift 1.5, Qwen3.6/35B, Qwen4-35B, Ornith, Hy4.1-Flash, Inkling-2-Mini, Ling-3.2-Air,
NemoChonk-Nano-95B, Muse-Glimmer 30B, DeepSeek-V4.1-Flash — install, serve and tune them all
from one window. The models page adds and rescans model folders right at the top, and every
family lists its builds with status chips, download and RAM sizes, and the buttons for
install, start, check and delete. Builds that already stand on the disk are set up from those
files, without a download.

<img src="docs/promo/img/models-top.png"
     alt="Top of the models page: the green button “Add Model Folder”, “Rescan model folders”, and the folder bar with its remove button" width="720">

<img src="docs/promo/img/models-families.png"
     alt="Model families with their builds: installed, broken and serving-now chips, sizes, and the install, start, check and delete buttons" width="720">

**Measure, don't guess.** The benchmark runs against your real model: set a value, measure,
see what happened. Auto-Tune takes one click for the whole job — each fitting speed option is
measured alone against the state before, then the group of winners is measured together, and
every candidate has to answer three test riddles (counting, arithmetic, a short story): wrong
answer, option dropped. The tuner weighs speed against answer quality, and each setting is
marked “confirmed faster here”, “slower here”, “quality lost” or “not measured”. At the end a
recommendation stands, and one click puts it into the basket.

<img src="docs/promo/img/evaluation.png"
     alt="The evaluation card with its status marks and the recommendation line" width="720">

**One option, many values, one run.** Enter several test values (semicolon, new line, or a
range with steps) — the tuner benches them one by one and shows them side by side in the
result column. Bench several options together and it measures them as a combination. Strata's
own suggestions stand in the list already, and the search finds any option by name.

<img src="docs/promo/img/bench-plan.png"
     alt="The measurement plan: the ticked option with its candidate values, the rounds and time settings, and the buttons “Measure one by one” and “Measure together”" width="720">

Two more things stay one click away: **Strata updates from the page** — the tuner checks for a
newer Strata for this card and model and only switches over once the new build passes its
test start — and the optional **LAN page**: `sh start.sh --lan` lets another machine in the
network drive the tuner.

**An applied value replaces the old one.** When you apply an option, the tuner writes the new
value into the start file and drops the old one — the flag stands exactly once there. Fixed:
before, the old value could stay in the start line next to the new one, and the check answered
“the same flag stands twice with different values”.

**A checksum that differs is not always a broken file.** The tuner compares the files of a
build with its table — size first, then the checksum in the `.done` marker, never by reading
a 40 GB shard. A file that matches nothing this machine knows is called wrong and offered
for download, with the size named. A file the tools do know — Strata's own build data, the
ancestry of a cut `trunk40` view, another row of the family — is shown as a variant, usually
an older revision of the same file, and no download is offered: measured on 30.12.2026,
unsloth re-uploaded one shard on 28.12.2026 (1069 MB larger), and the card had offered
41.65 GB for a file the model never opens. Every family table says when it was last updated;
one button reads Hugging Face's file list (a few KB per folder, no model data) and shows
what would change before it writes.

Nothing is applied without your click, and every run stays stored for later comparison.
