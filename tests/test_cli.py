"""The program as an agent starts it: from a copied folder, in a process of its own, with Windows' own encoding."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
from conftest import Write, scene, settings
from graphloc.cli import parse

SKILL = Path(__file__).parent.parent / "skills" / "graphloc"


@pytest.fixture(scope="module")
def skill(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("with a space") / "graphloc"
    shutil.copytree(SKILL, target, ignore=shutil.ignore_patterns("__pycache__"))
    return target


def environment() -> dict[str, str]:
    kept = {name: value for name, value in os.environ.items() if name not in ("PYTHONUTF8", "PYTHONIOENCODING", "PYTHONPATH")}
    return kept | {"PYTHONIOENCODING": "cp1250"}


def command(skill: Path, *arguments: str) -> list[str]:
    # -S: without anything that is installed, so the standard library has to be enough
    return [sys.executable, "-S", str(skill / "scripts" / "run.py"), *arguments]


def run(skill: Path, folder: Path, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(command(skill, *arguments), cwd=folder, env=environment(), capture_output=True, timeout=60)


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


def test_the_loop_as_an_agent_runs_it(skill: Path, tmp_path: Path) -> None:
    """Every command of the loop in a process of its own, and nothing but files and exit codes between them."""
    assert b'run.py" check' in run(skill, tmp_path, "init").stdout
    for turn, task in enumerate([["--lines", "3"], [], ["--review"]]):
        result = run(skill, tmp_path, "next", "--lang", "pl", "--json", *task)
        assert result.returncode == 0 and result.stdout.isascii()
        told = json.loads(result.stdout)
        packet = json.loads((tmp_path / told["packet"]).read_text(encoding="utf-8"))
        asked = [line for line in packet["lines"] if line.get("translate") or line.get("review")]
        assert len(asked) == told["lines"] == [2, 3, 5][turn]
        lines = [{"id": line["id"]} | ({} if "--review" in task else {"text": f"Zażółć 你 {line['text']} poty"}) for line in asked]
        answer = tmp_path / told["answer"]
        answer.write_text(json.dumps({"packet": packet["packet"], "language": "pl", "translations": lines[1:]}), encoding="utf-8")
        result = run(skill, tmp_path, "apply", str(answer), "--json")
        assert result.returncode == 1 and json.loads(result.stdout)["missing"] == [asked[0]["id"]]
        answer.write_text(json.dumps({"packet": packet["packet"], "language": "pl", "translations": lines}), encoding="utf-8")
        result = run(skill, tmp_path, "apply", str(answer))
        assert (result.returncode, result.stderr) == (0, b"")
    assert run(skill, tmp_path, "next", "--lang", "pl").returncode == run(skill, tmp_path, "next", "--lang", "pl", "--review").returncode == 3
    assert not list((tmp_path / "loc" / "work").rglob("*.json"))
    assert not list(skill.rglob("__pycache__"))      # the skill lies in somebody's repository

    result = run(skill, tmp_path, "mark", "approved", "--lang", "pl", "--scene", "miller_arrives")
    assert result.returncode == 0 and b"5 lines marked as approved" in result.stdout
    result = run(skill, tmp_path, "next", "--lang", "pl", "--redo", "miller_01")
    assert result.returncode == 1 and b"Only the user decides" in result.stderr
    run(skill, tmp_path, "mark", "unlocked", "--lang", "pl", "miller_01")
    result = run(skill, tmp_path, "next", "--lang", "pl", "--redo", "miller_01")
    assert result.returncode == 0 and b"1 line of miller_arrives for pl, and 0 more" in result.stdout
    packet = json.loads((tmp_path / told["packet"]).read_text(encoding="utf-8"))
    new = {"packet": packet["packet"], "language": "pl", "translations": [{"id": "miller_01", "text": "Ziąb. Wejdź."}]}
    answer.write_text(json.dumps(new), encoding="utf-8")
    result = run(skill, tmp_path, "apply", str(answer))
    assert result.returncode == 0 and "changed miller_01: Zażółć 你 " in result.stdout.decode() and " -> Ziąb. Wejdź." in result.stdout.decode()
    result = run(skill, tmp_path, "status")
    assert result.returncode == 0 and b"pl: 5 of 5 lines up to date. 0 missing, 0 out of date, 1 without a second look, 0 reviewed, 4 locked" in result.stdout
    assert json.loads(run(skill, tmp_path, "status", "--json").stdout)["languages"]["zh-Hans"]["missing"] == 5
    assert b"pl: nothing to clean" in run(skill, tmp_path, "clean").stdout

    assert run(skill, tmp_path, "export", "--check").returncode == 1 and not (tmp_path / "loc" / "exports").exists()
    result = run(skill, tmp_path, "export")
    assert result.returncode == 0 and b"written  loc/exports/unreal/pl/Game.po" in result.stdout
    assert b"zh-Hans: 0 lines. The player reads the source text of 5 more: 5 missing, 0 out of date" in result.stdout
    told = json.loads(run(skill, tmp_path, "export", "--check", "--json").stdout)
    assert told["ok"] and told["outdated"] == [] and told["languages"]["pl"] == {"ready": 5, "missing": 0, "stale": 0}


def test_lines_may_stand_on_both_sides_of_an_option() -> None:
    assert parse(["mark", "approved", "--lang", "pl", "one", "two"]).ids == ["one", "two"]
    assert parse(["mark", "approved", "one", "--lang", "pl", "two"]).ids == ["one", "two"]
    for wrong in (["mark", "approved", "--lang", "pl", "one", "--nonsense"], ["check", "one"]):
        with pytest.raises(SystemExit):
            parse(wrong)


def test_a_game_whose_code_stays_as_it_is(skill: Path, write: Write) -> None:
    its_scene, its_settings = scene(), settings() | {"unreal": {"po": "../Content/{lang}.po", "code": "../Source"}}
    its_scene["nodes"] = its_scene["nodes"][:1] + [{"id": "ask", "speaker": "player", "text": "A sword."}]
    its_scene["nodes"][0]["next"] = ["ask"]
    del its_settings["flags"]
    root = write(its_settings, its_scene)
    (root / "translations" / "pl").mkdir(parents=True)
    entry = {"source": "A sword.", "text": "Miecz."}
    (root / "translations" / "pl" / "forge.json").write_text(
        json.dumps({"schema_version": 1, "scene": "forge", "language": "pl", "entries": {"ask": entry}}), encoding="utf-8")
    source = root.parent / "Source" / "Forge.cpp"
    source.parent.mkdir()
    source.write_text('#define LOCTEXT_NAMESPACE "Dialogue"\nSay(LOCTEXT("ask", "A sword."));', encoding="utf-8")
    result = run(skill, root, "export")
    assert result.returncode == 0 and b"1 line with the text in the code" in result.stdout and b"Unreal has to read these files in" in result.stdout
    source.write_text('#define LOCTEXT_NAMESPACE "Dialogue"\nSay(LOCTEXT("ask", "An axe."));', encoding="utf-8")
    result = run(skill, root, "export")
    assert result.returncode == 1 and b"[other-text]" in result.stdout and b"Unreal has to" not in result.stdout


@pytest.mark.parametrize(("arguments", "code", "message"), [
    (["next"], 2, "--lang"),
    (["next", "--lang", "de"], 2, "isn't in the languages"),
    (["next", "--lang", "zh-hans"], 2, "did you mean `zh-Hans`?"),
    (["next", "--lang", "pl", "--scene", "miller"], 2, "There is no scene `miller`"),
    (["next", "--lang", "pl", "--lines", "0"], 2, "--lines"),
    (["next", "--lang", "pl", "--review", "--context-changed"], 2, "not allowed with"),
    (["next", "--lang", "pl", "--redo", "miller_1"], 2, "did you mean `miller_01`?"),
    (["apply", "nothing.json"], 1, "can't be read"),
    (["proofread", "--lang", "zh-hans"], 2, "did you mean `zh-Hans`?"),
    (["proofread", "--scene", "miller"], 2, "There is no scene `miller`"),
    (["mark", "approved", "--lang", "pl"], 2, "Name either"),
    (["mark", "approved", "--lang", "pl", "miller_1"], 2, "did you mean `miller_01`?"),
    (["mark", "approved", "--lang", "pl", "miller_01"], 1, "has no translation yet"),
])
def test_what_goes_wrong_is_explained(skill: Path, tmp_path: Path, arguments: list[str], code: int, message: str) -> None:
    run(skill, tmp_path, "init")
    result = run(skill, tmp_path, *arguments)
    assert result.returncode == code and message in (result.stdout + result.stderr).decode()
    assert b"Traceback" not in result.stderr


def test_the_page_for_people(skill: Path, tmp_path: Path) -> None:
    run(skill, tmp_path, "init")
    started = subprocess.Popen(command(skill, "proofread", "--no-browser", "--json"), cwd=tmp_path, env=environment(), stdout=subprocess.PIPE)
    try:
        assert started.stdout
        address = json.loads(started.stdout.readline())["address"]
        assert address.endswith("/#pl")
        with urllib.request.urlopen(address, timeout=10) as page:
            assert b"<title>graphloc</title>" in page.read()
        port = address.split(":")[2].split("/")[0]
        taken = run(skill, tmp_path, "proofread", "--no-browser", "--port", port)
        assert taken.returncode == 1 and b"Leave out --port" in taken.stderr
    finally:
        started.kill()
        started.communicate()


def test_notes_of_people_in_the_status(skill: Path, write: Write) -> None:
    forge = scene()
    forge["nodes"][0]["fix"] = "ruder"
    root = write(settings(), forge)
    assert b"en: change hello: ruder" in run(skill, root, "status").stdout
    assert json.loads(run(skill, root, "status", "--json").stdout)["source_to_fix"] == [{"id": "hello", "why": "ruder"}]


def test_no_work_on_a_broken_project(skill: Path, write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["speaker"] = "nobody"
    root = write(settings(), its_scene)
    for command in (["next", "--lang", "pl"], ["status"], ["clean"]):
        result = run(skill, root, *command)
        assert result.returncode == 1 and b"graphloc check" in result.stderr and b"nobody" in result.stderr
    assert not (root / "work").exists()
