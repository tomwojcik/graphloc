"""Every file is read and written here, always as UTF-8. Windows would otherwise pick another encoding."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


class Unreadable(Exception):
    """The file can't be used at all."""

    def __init__(self, code: str, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.line = line


class _DuplicateKey(ValueError):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def _without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Python would silently keep only the last of two equal keys."""
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise _DuplicateKey(key)
        found[key] = value
    return found


def read_json(path: Path) -> tuple[Any, str]:
    """What the file says, and its text. A byte order mark, as Windows' Notepad may write it, does no harm."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise Unreadable("not-utf8", "isn't saved as UTF-8. Save it again with that encoding") from error
    except OSError as error:
        raise Unreadable("unreadable", f"can't be read: {error.strerror or error}") from error
    try:
        return json.loads(text, object_pairs_hook=_without_duplicates), text
    except json.JSONDecodeError as error:
        raise Unreadable("invalid-json", f"isn't valid JSON: {error.msg}, column {error.colno}", error.lineno) from error
    except _DuplicateKey as error:
        again = list(re.finditer(re.escape(json.dumps(error.key, ensure_ascii=False)) + r"\s*:", text))
        line = line_at(text, again[1].start()) if len(again) == 2 else None
        raise Unreadable("duplicate-key", f"has `{error.key}` twice in the same place", line) from error


def write_text(path: Path, text: str) -> None:
    """All or nothing: an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(text, encoding="utf-8", newline="\n")
    os.replace(draft, path)


def line_at(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def find_line(text: str, data: Any, path: tuple[str | int, ...]) -> int | None:
    """The line of something inside a JSON file. Python's reader doesn't say, so this looks for the keys on the way there, one after the other."""
    position = 0
    found = False
    for step in path:
        if isinstance(step, int):
            inside = data[step]
            own_id = inside.get("id") if isinstance(inside, dict) else None
            if not isinstance(own_id, str):
                data = inside
                continue
            # A line of dialogue is found by its ID, which can be there twice by mistake
            before = sum(1 for other in data[:step] if isinstance(other, dict) and other.get("id") == own_id)
            matches = list(re.finditer(r'"id"\s*:\s*' + re.escape(json.dumps(own_id, ensure_ascii=False)), text[position:]))
            return line_at(text, position + matches[before].start()) if before < len(matches) else None
        match = re.search(re.escape(json.dumps(step, ensure_ascii=False)) + r"\s*:", text[position:])
        if match is None:
            break
        position += match.start()
        found = True
        data = data.get(step) if isinstance(data, dict) else None
    return line_at(text, position) if found else None
