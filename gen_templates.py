#!/usr/bin/env python3
"""Writes one option list per model family into ``templates/<family>.txt``.

The list is generated from the catalogue through ``options_for_template`` —
the same function the page uses — so each file lists exactly the option
names that family's page shows. When several rows share a name (a generic
and a family-specific entry), the row ``option_for`` resolves for that
family is the one kept. The files are review material: they show, family
by family, which options the page offers.

Run: python3 gen_templates.py
"""
from __future__ import annotations

from pathlib import Path

import catalog

# One entry per model family. The q36 branch shares the Qwen3 start file
# but has its own Parse-Block, so it gets its own list.
FAMILIES: tuple[tuple[str, str], ...] = tuple(
    (t.model_family, t.start_file) for t in catalog.START_TEMPLATES
) + (("qwen36", "component:strata-engine"),)

OUT = Path(__file__).parent / "templates"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    for family, start_file in FAMILIES:
        rows = catalog.options_for_template(start_file, family)
        chosen: list[catalog.Opt] = []
        seen: set[tuple[str, str]] = set()
        for opt in rows:
            key = (opt.name, opt.class_name)
            if key in seen:
                continue
            seen.add(key)
            # When the name is duplicated, keep the row this family resolves.
            best = catalog.option_for(opt.name, opt.class_name, "", family)
            chosen.append(best if best is not None else opt)
        datei = OUT / f"{family}.txt"
        # A name that appears under two classes (``reasoning_effort``: config
        # and per-request) is written with its class, so the file stays one
        # unambiguous name per line.
        twice = {o.name for o in chosen if sum(1 for x in chosen if x.name == o.name) > 1}
        lines = [f"# {family}: {len(chosen)} Optionen"]
        lines += [f"{o.name}@{o.class_name}" if o.name in twice else o.name for o in chosen]
        datei.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{family}: {len(chosen)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
