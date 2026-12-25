#!/usr/bin/env python3
"""The tuner's one language and its texts.

The texts live in the files under `locales/` and not in the source. The format follows
the usual i18n rules:

- keys are dotted names (`option.temperature.text`),
- placeholders are `{name}`,
- plurals are `{count, plural, one {one key} other {{count} keys}}` in ICU style,
- language names are BCP 47 (`en-US`) — the same format the browser sends.

The tuner serves one language: `locales/en-US.json` is the base file. A missing key
stays visible as the key itself, so what is missing shows up on the page instead of
vanishing into a blank field. The mechanism keeps a second language possible: adding a
file to `locales/` is enough, nothing in the source has to change.
"""

from __future__ import annotations

import json
from pathlib import Path

LANGUAGE = "en-US"
DIRECTORY = Path(__file__).resolve().parent / "locales"


def file_for(language_name: str, directory: Path | str | None = None) -> Path:
    """The path to the text file of one language."""
    return Path(directory or DIRECTORY) / f"{language_name}.json"


def available(directory: Path | str | None = None) -> tuple[str, ...]:
    """Every language that has a file in the directory."""
    folder = Path(directory or DIRECTORY)
    if not folder.is_dir():
        return ()
    return tuple(sorted(path.stem for path in folder.glob("*.json")))


def full_pair(mark: str | None, directory: Path | str | None = None) -> str | None:
    """Brings a language mark to an existing pair, also from the short form like `en`."""
    mark_lower = (mark or "").strip().lower()
    if not mark_lower:
        return None
    for pair in available(directory):
        if pair.lower() == mark_lower or pair.split("-")[0].lower() == mark_lower:
            return pair
    return None


def _words(language_name: str, directory: Path | str | None = None) -> dict[str, str]:
    """The content of a text file as a dictionary, empty for a missing or broken file."""
    try:
        read = json.loads(file_for(language_name, directory).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(read, dict):
        return {}
    return {str(key): str(value) for key, value in read.items()}


def _bracket_end(text: str, start: int) -> int:
    """The position of the closing brace that belongs to `{start`, else the text end."""
    depth = 0
    for position in range(start, len(text)):
        if text[position] == "{":
            depth += 1
        elif text[position] == "}":
            depth -= 1
            if depth == 0:
                return position
    return len(text)


def _plural_forms(text: str) -> dict[str, str]:
    """Reads `one {…} other {…}` into a dictionary of forms."""
    forms: dict[str, str] = {}
    position = 0
    name = ""
    while position < len(text):
        if text[position] == "{":
            end = _bracket_end(text, position)
            forms[name.strip()] = text[position + 1:end]
            position = end + 1
            name = ""
        else:
            name += text[position]
            position += 1
    return forms


def _one_item(value: object) -> bool:
    try:
        return float(value) == 1  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(value) == "1"


def _expression(content: str, values: dict[str, object]) -> str:
    """Sets one expression: `{name}` or `{name, plural, …}`."""
    name, _, rest = content.partition(",")
    name = name.strip()
    if not rest:
        value = values.get(name)
        return "{" + content + "}" if value is None else str(value)
    kind, _, branches = rest.partition(",")
    if kind.strip() != "plural":
        return "{" + content + "}"
    forms = _plural_forms(branches)
    form = "one" if _one_item(values.get(name)) else "other"
    branch = forms.get(form, forms.get("other", ""))
    return _insert(branch, values)


def _run(text: str, position: int, values: dict[str, object]) -> tuple[str, int]:
    """Works through the text up to the closing brace or the end."""
    parts: list[str] = []
    while position < len(text) and text[position] != "}":
        if text[position] == "{":
            end = _bracket_end(text, position)
            parts.append(_expression(text[position + 1:end], values))
            position = end + 1
        else:
            parts.append(text[position])
            position += 1
    return "".join(parts), position


def _insert(text: str, values: dict[str, object]) -> str:
    """Replaces the placeholders of a text with the given values."""
    if "{" not in text:
        return text
    return _run(text, 0, values)[0]


def t(key: str, *, language_name: str | None = None, directory: Path | str | None = None,
      values: dict[str, object] | None = None, **placeholders: object) -> str:
    """The text of a key in the given language, with placeholders set."""
    pair = full_pair(language_name or LANGUAGE, directory) or LANGUAGE
    text = _words(pair, directory).get(key)
    if not (text or "").strip():
        return key
    return _insert(text, {**(values or {}), **placeholders})


def lexicon(language_name: str | None = None, *, directory: Path | str | None = None) -> dict[str, str]:
    """All texts of one language as a flat dictionary, empty texts left out."""
    pair = full_pair(language_name or LANGUAGE, directory) or LANGUAGE
    return {
        key: text
        for key, text in sorted(_words(pair, directory).items())
        if (text or "").strip()
    }


def missing_keys(language_name: str, *, directory: Path | str | None = None) -> list[str]:
    """The keys of the base language that a language lacks or leaves empty."""
    pair = full_pair(language_name, directory)
    if pair is None or pair == LANGUAGE:
        return []
    own = _words(pair, directory)
    return sorted(
        key
        for key in _words(LANGUAGE, directory)
        if not (own.get(key) or "").strip()
    )


def check(*, directory: Path | str | None = None) -> dict[str, list[str]]:
    """Per language the keys it lacks, the base language itself excluded."""
    return {
        pair: missing_keys(pair, directory=directory)
        for pair in available(directory)
        if pair != LANGUAGE
    }
