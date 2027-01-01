"""What the README shows to a newcomer has to be true."""

from __future__ import annotations

import json
import re
from pathlib import Path

from conftest import Write, settings
from graphloc.check import check
from graphloc.cli import _parser

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_links_lead_somewhere() -> None:
    targets = [target for target in re.findall(r"\]\(([^)]+)\)", README) if not target.startswith("http")]
    assert "skills/graphloc/references/unreal.md" in targets
    assert all((ROOT / target).is_file() for target in targets)
    template = re.search(r"issues/new\?template=([\w.-]+)", README)
    assert template and (ROOT / ".github" / "ISSUE_TEMPLATE" / template[1]).is_file()


def test_the_scene_is_sound(write: Write) -> None:
    example = re.search(r"```json\n(.*?)```", README, re.S)
    assert example
    its_settings = settings()
    its_settings["characters"]["blacksmith"] = its_settings["characters"].pop("smith")
    del its_settings["flags"]
    report = check(write(its_settings, json.loads(example[1])))
    assert report.problems == []


def test_commands_exist() -> None:
    commands = re.findall(r"`python \S+run\.py (\w+)`", README)
    assert commands
    for command in commands:
        _parser().parse_args([command])
