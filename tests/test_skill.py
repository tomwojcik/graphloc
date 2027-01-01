"""What the instructions promise has to be true: commands, fields, links and examples."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest

from graphloc import schema
from graphloc.cli import _parser
from graphloc.tokens import broken

SKILL = Path(__file__).parent.parent / "skills" / "graphloc"
TEXTS = {file.relative_to(SKILL).as_posix(): file.read_text(encoding="utf-8") for file in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]}
MAIN = TEXTS["SKILL.md"]


def test_the_head_follows_the_format() -> None:
    """https://agentskills.io/specification"""
    head = re.match(r"---\n(.*?)\n---\n", MAIN, re.S)
    assert head
    fields = dict(line.split(": ", 1) for line in head[1].splitlines())
    assert fields.keys() <= {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    assert fields["name"] == SKILL.name and len(fields["description"]) <= 1024 and len(fields["compatibility"]) <= 500
    assert not any(": " in value or " #" in value for value in fields.values()), "YAML would read it differently"
    assert MAIN.count("\n") < 500


@pytest.mark.parametrize("name", TEXTS)
def test_links_lead_somewhere(name: str) -> None:
    headings = {re.sub(r"[^\w\- ]", "", line.lstrip("# ").lower()).replace(" ", "-") for line in TEXTS[name].splitlines() if line.startswith("#")}
    for target in re.findall(r"\]\(([^)]+)\)", TEXTS[name]):
        assert target[1:] in headings if target.startswith("#") else (SKILL / name).parent.joinpath(target).is_file(), target


def test_every_reference_is_mentioned() -> None:
    assert all(f"({name})" in MAIN for name in TEXTS if name != "SKILL.md")


def commands() -> list[str]:
    found = {match for text in TEXTS.values() for match in re.findall(r"`graphloc ([^`]+)`", text)}
    return sorted(re.sub(r"<[^>]+>", "x", command) for command in found)


@pytest.mark.parametrize("command", commands())
def test_every_command_exists(command: str) -> None:
    _parser().parse_args(shlex.split(command))


def test_the_example_is_a_valid_answer() -> None:
    examples = re.findall(r"^ *```json\n(.*?)^ *```", MAIN, re.S | re.M)
    assert examples
    for example in examples:
        assert schema.validate(json.loads(example), schema.load("answer")) == []


def test_every_field_of_an_answer_is_explained() -> None:
    fields = schema.load("answer")["$defs"]["line"]["properties"]
    assert [name for name in fields if f"`{name}`" not in MAIN and f'"{name}"' not in MAIN] == []


def test_examples_of_forms_are_what_they_say() -> None:
    examples = re.findall(r"`([^`\n]*\}\|[^`\n]*)`|^    (.*\}\|.*)$", TEXTS["references/placeholders.md"], re.M)
    texts = [one or other for one, other in examples]
    assert len(texts) >= 6
    wrong = {text for text in texts if broken(text, "en" if "day" in text else "ko" if "hpp" in text else "pl")}
    assert wrong == {"był{G}|gender(,a)"}
