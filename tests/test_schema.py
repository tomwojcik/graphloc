"""Our small validator has to agree with the real one, or the editor and `check` would say different things."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

import pytest
from conftest import scene, settings
from jsonschema import Draft202012Validator

from graphloc import schema

ODD: list[Any] = [None, True, 0, -1, 1, 2.0, 2.5, "", " ", "word", "two words", "a/b", "a/b/c", "pl", "zh-Hans", "zh-hans", [], ["a"], ["a", "a"], [1], {}, {"a": 1}]


def variants(value: Any) -> Iterator[Any]:
    """The same with one thing in it replaced, taken away or added."""
    yield from ODD
    if isinstance(value, dict):
        for key in value:
            yield {name: each for name, each in value.items() if name != key}
            for inside in variants(value[key]):
                yield value | {key: inside}
        yield value | {"something": "else"}
    if isinstance(value, list):
        for index, each in enumerate(value):
            for inside in variants(each):
                yield [*value[:index], inside, *value[index + 1:]]


def full_settings() -> Any:
    return settings() | {
        "$schema": "x",
        "glossary": [{"term": "forge", "note": "", "translations": {"pl": "kuźnia"}}],
        "placeholders": {"he": {"note": "", "may_drop": True, "only_in_translation": False}},
        "patterns": ["\\[\\w+\\]"],
        "unreal": {"namespace": "Dialogue", "po": "{lang}.po", "string_tables": "."},
    }


def full_scene() -> Any:
    its_scene = scene()
    its_scene["nodes"] = [its_scene["nodes"][3] | {"context": "", "max_length": 9, "next": ["a", "b"], "requires": ["paid"], "kind": "ui"}]
    return its_scene


def full_translation() -> Any:
    entry = {"source": "a", "text": "b", "back_translation": "c", "status": "approved", "flag": "", "note": "", "context_hash": "0", "text_hash": "0", "model": "x"}
    return {"$schema": "x", "schema_version": 1, "scene": "forge", "language": "pl", "entries": {"hello": entry}}


def full_answer() -> Any:
    line = {"id": "hello", "text": "Cześć", "back_translation": None, "branch_conflict": None, "flag": "", "note": None}
    return {"$schema": "x", "packet": "0", "language": "pl", "model": None, "translations": [line]}


SOUND = [("graphloc", full_settings()), ("scene", full_scene()), ("scene", scene()), ("translation", full_translation()), ("answer", full_answer())]


@pytest.mark.parametrize(("name", "sound"), SOUND)
def test_agrees_with_the_real_validator(name: str, sound: Any) -> None:
    rules = schema.load(name)
    real = Draft202012Validator(rules)
    assert schema.validate(sound, rules) == [] and real.is_valid(sound)
    seen = {True: 0, False: 0}
    for variant in variants(copy.deepcopy(sound)):
        is_sound = real.is_valid(variant)
        seen[is_sound] += 1
        assert (schema.validate(variant, rules) == []) == is_sound, variant
    assert seen[True] > 20 and seen[False] > 100


@pytest.mark.parametrize("name", ["graphloc", "scene", "translation", "answer"])
def test_our_schemas_are_schemas(name: str) -> None:
    Draft202012Validator.check_schema(schema.load(name))


def test_refuses_rules_it_does_not_know() -> None:
    with pytest.raises(NotImplementedError, match="maxLength"):
        schema.validate("word", {"maxLength": 3})


def test_line_break_at_the_end_is_not_overlooked() -> None:
    its_scene = scene()
    its_scene["nodes"][3]["id"] = "answer\n"
    assert [flaw.code for flaw in schema.validate(its_scene, schema.load("scene"))] == ["bad-value"]
