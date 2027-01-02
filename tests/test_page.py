"""The way through a conversation as the page reads it. This part is JavaScript, so it needs Node, which only the tests use."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

GRAPH = Path(__file__).parent.parent / "skills" / "graphloc" / "scripts" / "graphloc" / "page" / "graph.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node isn't installed")

Links = dict[str, list[str]]

PROGRAM = """
import {connect, picksTo, wayThrough} from %s;
const {links, to} = %s;
const scene = {id: "here", start: [], lines: Object.entries(links).map(([id, next]) => ({id, next}))};
const lines = connect({scenes: [scene, {id: "there", start: [], lines: [{id: "far", next: []}]}]});
const way = wayThrough(scene, lines, to ? picksTo(scene, lines, to) : new Map());
console.log(JSON.stringify(way.map(step => [step.read.join(" "), step.others.join(" "), step.back ?? step.elsewhere.join(" ")])));
"""


def way(links: Links, to: str | None = None) -> list[list[str]]:
    """For each step: what one reads, which other ways there are, and where it goes back to, or in another conversation."""
    assert NODE
    program = PROGRAM % (json.dumps(GRAPH.as_uri()), json.dumps({"links": links, "to": to}))
    result = subprocess.run([NODE, "--input-type=module", "-"], input=program.encode(), capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode()
    read: list[list[str]] = json.loads(result.stdout)
    return read


def test_what_leads_nowhere_else_is_simply_read() -> None:
    assert way({"hi": ["a", "b", "c"], "a": [], "b": [], "c": []}) == [["hi", "", ""], ["a b c", "", ""]]
    assert way({"hi": ["a", "b"], "a": ["c"], "b": ["c"], "c": ["far"]}) == [["hi", "", ""], ["a b", "", ""], ["c", "", "far"]]


def test_another_way_needs_a_choice() -> None:
    links: Links = {"hi": ["bye", "a", "b"], "bye": [], "a": ["a2"], "a2": [], "b": ["b2"], "b2": []}
    assert way(links) == [["hi", "", ""], ["bye a", "b", ""], ["a2", "", ""]]
    for line in ("b", "b2"):
        assert way(links, to=line) == [["hi", "", ""], ["bye b", "a", ""], ["b2", "", ""]]
    assert way(links, to="bye") == way(links)


def test_back_to_a_question_that_has_answers_left() -> None:
    links: Links = {"ask": ["a", "b"], "a": ["a2"], "a2": ["ask"], "b": ["b2"], "b2": ["ask"]}
    assert way({"hi": ["ask"], **links}) == [["hi", "", ""], ["ask", "", ""], ["a", "b", ""], ["a2", "", "ask"], ["b", "", ""], ["b2", "", ""]]
    # No line is the beginning here, so it is the first one
    assert [step[0] for step in way(links)] == ["ask", "a", "a2", "b", "b2"]
