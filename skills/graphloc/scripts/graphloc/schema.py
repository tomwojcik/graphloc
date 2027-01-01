"""Checks a value against one of our JSON Schemas.

The standard library can't do that, and the editor should follow the same rules as `check`. So this knows just the part of JSON Schema that
our own files use, and refuses a schema that uses more.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "schemas"

_NOTES = {"$schema", "$defs", "title", "description", "default", "patternErrorMessage"}
_RULES = {
    "$ref", "type", "const", "enum", "pattern", "minimum", "required", "properties", "additionalProperties", "propertyNames",
    "items", "minItems", "uniqueItems", "if", "then", "else",
}
_TYPES = {
    "object": "a group in { }",
    "array": "a list in [ ]",
    "string": "a text in quotes",
    "integer": "a whole number",
    "boolean": "true or false",
    "null": "null",
}


@dataclass(frozen=True)
class Flaw:
    path: tuple[str | int, ...]
    code: str
    message: str


@cache
def load(name: str) -> dict[str, Any]:
    schema: dict[str, Any] = json.loads((FOLDER / f"{name}.schema.json").read_text(encoding="utf-8"))
    return schema


def validate(value: Any, schema: dict[str, Any]) -> list[Flaw]:
    return list(_flaws(value, schema, schema, ()))


def suggest(word: str, known: Iterator[str] | list[str]) -> str:
    """ ", did you mean `next`?" or nothing."""
    close = difflib.get_close_matches(word, list(known), n=1)
    return f", did you mean `{close[0]}`?" if close else ""


def _is(value: Any, kind: str) -> bool:
    match kind:
        case "object":
            return isinstance(value, dict)
        case "array":
            return isinstance(value, list)
        case "string":
            return isinstance(value, str)
        case "boolean":
            return isinstance(value, bool)
        case "null":
            return value is None
        case "integer":
            return isinstance(value, int) and not isinstance(value, bool) or isinstance(value, float) and value.is_integer()
    raise NotImplementedError(f"type {kind}")


def _same(one: Any, other: Any) -> bool:
    """In Python, True equals 1. In JSON it doesn't."""
    return isinstance(one, bool) == isinstance(other, bool) and one == other


def _flaws(value: Any, schema: dict[str, Any], root: dict[str, Any], path: tuple[str | int, ...]) -> Iterator[Flaw]:
    if more := schema.keys() - _NOTES - _RULES:
        raise NotImplementedError(f"JSON Schema: {', '.join(sorted(more))}")
    name = f"`{path[-1]}`" if path and isinstance(path[-1], str) else "this"

    if "$ref" in schema:
        yield from _flaws(value, root["$defs"][schema["$ref"].removeprefix("#/$defs/")], root, path)
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(value, kind) for kind in kinds):
            yield Flaw(path, "wrong-type", f"{name} must be {' or '.join(_TYPES[kind] for kind in kinds)}")
            return
    if "const" in schema and not _same(value, schema["const"]):
        yield Flaw(path, "bad-value", f"{name} must be {json.dumps(schema['const'])}")
    if "enum" in schema and not any(_same(value, each) for each in schema["enum"]):
        yield Flaw(path, "bad-value", f"{name} must be one of: {', '.join(map(str, schema['enum']))}")
    if isinstance(value, str) and "pattern" in schema:
        # Python's $ would also accept a line break at the end
        if not re.search(re.sub(r"\$$", r"\\Z", schema["pattern"]), value):
            yield Flaw(path, "bad-value", f"{name} {schema.get('patternErrorMessage', 'has the wrong form')}")
    if "minimum" in schema and _is(value, "integer") and value < schema["minimum"]:
        yield Flaw(path, "bad-value", f"{name} must be at least {schema['minimum']}")
    if isinstance(value, dict):
        yield from _flaws_of_object(value, schema, root, path)
    if isinstance(value, list):
        yield from _flaws_of_list(value, schema, root, path, name)
    if "if" in schema:
        branch = "else" if any(_flaws(value, schema["if"], root, path)) else "then"
        yield from _flaws(value, schema.get(branch, {}), root, path)


def _flaws_of_object(value: dict[str, Any], schema: dict[str, Any], root: dict[str, Any], path: tuple[str | int, ...]) -> Iterator[Flaw]:
    known = schema.get("properties", {})
    others = schema.get("additionalProperties", True)
    for field in schema.get("required", []):
        if field not in value:
            yield Flaw(path, "missing-field", f"`{field}` is missing")
    for field, inside in value.items():
        if "propertyNames" in schema:
            yield from _flaws(field, schema["propertyNames"], root, (*path, field))
        if field in known:
            yield from _flaws(inside, known[field], root, (*path, field))
        elif others is False:
            yield Flaw((*path, field), "unknown-field", f"`{field}` isn't a field here{suggest(field, list(known))}")
        elif isinstance(others, dict):
            yield from _flaws(inside, others, root, (*path, field))


def _flaws_of_list(value: list[Any], schema: dict[str, Any], root: dict[str, Any], path: tuple[str | int, ...], name: str) -> Iterator[Flaw]:
    if len(value) < schema.get("minItems", 0):
        yield Flaw(path, "bad-value", f"{name} must not be empty")
    if schema.get("uniqueItems") and len({json.dumps(each, sort_keys=True) for each in value}) < len(value):
        yield Flaw(path, "bad-value", f"{name} has the same entry twice")
    if "items" in schema:
        for index, each in enumerate(value):
            yield from _flaws(each, schema["items"], root, (*path, index))
