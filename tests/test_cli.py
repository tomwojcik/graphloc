"""The program as an agent starts it: from a copied folder, in a process of its own, with Windows' own encoding."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import Write, scene, settings

SKILL = Path(__file__).parent.parent / "skills" / "graphloc"


@pytest.fixture(scope="module")
def skill(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("with a space") / "graphloc"
    shutil.copytree(SKILL, target, ignore=shutil.ignore_patterns("__pycache__"))
    return target


def run(skill: Path, folder: Path, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    environment = {name: value for name, value in os.environ.items() if name not in ("PYTHONUTF8", "PYTHONIOENCODING", "PYTHONPATH")}
    # -S: without anything that is installed, so the standard library has to be enough
    command = [sys.executable, "-S", str(skill / "scripts" / "run.py"), *arguments]
    return subprocess.run(command, cwd=folder, env=environment | {"PYTHONIOENCODING": "cp1250"}, capture_output=True, timeout=60)


def test_from_nothing_to_a_sound_project(skill: Path, tmp_path: Path) -> None:
    assert run(skill, tmp_path, "init").returncode == 0
    result = run(skill, tmp_path, "check")
    assert (result.returncode, result.stderr) == (0, b"")
    assert b"5 lines in 1 scene: 0 errors, 0 warnings" in result.stdout


def test_finds_the_project_from_inside(skill: Path, tmp_path: Path) -> None:
    run(skill, tmp_path, "init")
    assert run(skill, tmp_path / "loc" / "scenes", "check").returncode == 0


def test_problems(skill: Path, write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["speaker"] = "kowal_Łukasz_铁匠"
    root = write(settings(), its_scene)
    before = (root / "scenes" / "forge.json").read_bytes()

    result = run(skill, root, "check")
    assert result.returncode == 1
    assert "error scenes/forge.json:" in result.stdout.decode() and "kowal_Łukasz_铁匠" in result.stdout.decode()

    result = run(skill, root, "check", "--json")
    assert result.returncode == 1 and result.stdout.isascii()
    answer = json.loads(result.stdout)
    assert (answer["ok"], answer["errors"]) == (False, 1)
    assert answer["problems"][0]["id"] == "answer" and "kowal_Łukasz_铁匠" in answer["problems"][0]["message"]
    assert (root / "scenes" / "forge.json").read_bytes() == before


@pytest.mark.parametrize("arguments", [["check"], ["check", "--json"], ["check", "--project", "nowhere"], ["chekc"], []])
def test_wrong_use(skill: Path, tmp_path: Path, arguments: list[str]) -> None:
    assert run(skill, tmp_path, *arguments).returncode == 2


def test_warnings_are_not_errors(skill: Path, write: Write) -> None:
    its_settings = settings()
    its_settings["flags"]["rained"] = "It has rained."
    result = run(skill, write(its_settings, scene()), "check")
    assert result.returncode == 0 and b"1 warning" in result.stdout
