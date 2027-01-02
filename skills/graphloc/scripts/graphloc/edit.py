"""Changes one field in a JSON file that a person has written. Everything else stays as it is: order, spaces, line breaks."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass

_DECODER = json.JSONDecoder()
_SPACE = re.compile(r"[ \t\r\n]*")


@dataclass(frozen=True)
class _Part:
    """A field of a group, or an item of a list (then key_start is the same as start)."""

    key: str | int
    key_start: int
    start: int
    end: int


def set_field(text: str, path: tuple[str | int, ...], name: str, value: str | None, after: str) -> str:
    """Sets a field of the group at `path`. None takes it out. A new one goes behind the field `after`, laid out like that one."""
    fields = list(_parts(text, _find(text, path)))
    place = {field.key: index for index, field in enumerate(fields)}
    if name in place:
        index = place[name]
        field = fields[index]
        if value is not None:
            return text[:field.start] + _quoted(value) + text[field.end:]
        if index > 0:
            return text[:fields[index - 1].end] + text[field.end:]
        return text[:field.key_start] + text[fields[1].key_start if len(fields) > 1 else field.end:]
    if value is None:
        return text
    beside = fields[place[after]]
    indent = text[len(text[:beside.key_start].rstrip(" \t\r\n")):beside.key_start]
    return text[:beside.end] + "," + (indent if "\n" in indent else " ") + f"{_quoted(name)}: {_quoted(value)}" + text[beside.end:]


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _find(text: str, path: tuple[str | int, ...]) -> int:
    """Where the value at `path` begins."""
    at = _after_space(text, 0)
    for step in path:
        at = next(part.start for part in _parts(text, at) if part.key == step)
    return at


def _parts(text: str, at: int) -> Iterator[_Part]:
    """What is directly inside the group or list that begins here. The text has to be valid JSON."""
    in_group = text[at] == "{"
    at, count = _after_space(text, at + 1), 0
    while text[at] not in "}]":
        key: str | int = count
        key_start = at
        if in_group:
            key, at = _DECODER.raw_decode(text, at)
            at = _after_space(text, _after_space(text, at) + 1)     # behind the colon
        end = _DECODER.raw_decode(text, at)[1]
        yield _Part(key, key_start, at, end)
        at, count = _after_space(text, end), count + 1
        if text[at] == ",":
            at = _after_space(text, at + 1)


def _after_space(text: str, at: int) -> int:
    found = _SPACE.match(text, at)
    return found.end() if found else at
