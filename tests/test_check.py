from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import Json, Write, scene, second_scene, settings

from graphloc.check import check


def found(root: Path) -> list[tuple[str, str | None]]:
    return [(problem.code, problem.id) for problem in check(root).problems]


def test_sound_project(write: Write) -> None:
    report = check(write(settings(), scene()))
    assert report.problems == [] and report.skipped == []
    assert (report.scenes, report.nodes) == (1, 5)


def node(index: int, **changes: Any) -> Callable[[Json, Json], None]:
    """Changes a node. None takes the field away."""

    def change(_: Json, scene: Json) -> None:
        for field, value in changes.items():
            if value is None:
                del scene["nodes"][index][field]
            else:
                scene["nodes"][index][field] = value

    return change


def put(where: str, value: Any) -> Callable[[Json, Json], None]:
    """Changes the settings: "characters.smith.gender"."""

    def change(settings: Json, _: Json) -> None:
        *path, last = where.split(".")
        for step in path:
            settings = settings[step]
        settings[last] = value

    return change


BROKEN = [
    ("duplicate ID", node(4, id="answer"), "duplicate-id", "answer"),
    ("duplicate ID with the usual namespace written out", node(4, id="Dialogue/answer"), "duplicate-id", "Dialogue/answer"),
    ("link to nowhere", node(3, next=["nowhere"]), "missing-node", "answer"),
    ("start that isn't there", lambda _, scene: scene.update(start=["hallo", "hello"]), "missing-start", None),
    ("unknown speaker", node(3, speaker="smit"), "unknown-speaker", "answer"),
    ("unknown listener", node(3, listener="nobody"), "unknown-listener", "answer"),
    ("narrator as listener", node(3, listener="narrator"), "unknown-listener", "answer"),
    ("unknown flag", node(4, requires=["payed"]), "unknown-flag", "thanks"),
    ("empty text", node(3, text=" "), "bad-value", "answer"),
    ("no text", node(3, text=None), "missing-field", "answer"),
    ("no speaker", node(3, speaker=None), "missing-field", "answer"),
    ("misspelled field", node(0, nxt=[]), "unknown-field", "hello"),
    ("text instead of a list", node(1, next="answer"), "wrong-type", "ask"),
    ("unknown kind", node(1, kind="button"), "bad-value", "ask"),
    ("length of nothing", node(3, max_length=0), "bad-value", "answer"),
    ("length as true", node(3, max_length=True), "wrong-type", "answer"),
    ("ID with a space", node(3, id="the answer"), "bad-value", "the answer"),
    ("scene without lines", lambda _, scene: (scene.pop("start"), scene.update(nodes=[])), "bad-value", None),
    ("newer version", put("schema_version", 2), "bad-value", None),
    ("wrong language code", put("languages.Polish", {}), "bad-value", None),
    ("source as target", put("languages.en", {}), "source-is-target", None),
    ("unknown gender", put("characters.smith.gender", "woman"), "bad-value", None),
    ("relationship with nobody", put("characters.smith.relationships", {"plyer": "Likes them."}), "unknown-character", None),
    ("character called narrator", put("characters.narrator", {"name": "N", "gender": "male"}), "reserved-name", None),
    ("pattern that is none", put("patterns", ["[a-z"]), "bad-pattern", None),
    ("one file for all languages", put("unreal", {"po": "Game.po"}), "bad-value", None),
]


@pytest.mark.parametrize(("change", "code", "node_id"), [each[1:] for each in BROKEN], ids=[each[0] for each in BROKEN])
def test_one_mistake_gives_one_error(write: Write, change: Callable[[Json, Json], None], code: str, node_id: str | None) -> None:
    its_settings, its_scene = settings(), scene()
    change(its_settings, its_scene)
    report = check(write(its_settings, its_scene))
    errors = [(problem.code, problem.id) for problem in report.problems if problem.level == "error"]
    assert (code, node_id) in errors
    # Whoever links to a line that now has another ID is told as well, and nothing else
    assert {each for each, _ in errors} <= {code, "missing-node"}
    assert report.warnings == 0


@pytest.mark.parametrize(
    ("content", "code", "line"),
    [
        (b'{\n  "id": "forge",\n  "scene": }', "invalid-json", 3),
        (b"", "invalid-json", 1),
        (b"[]", "wrong-type", None),
        ('{"scene": "Zażółć"}'.encode("cp1250"), "not-utf8", None),
        (b'{\n  "id": "forge",\n  "id": "forge"\n}', "duplicate-key", 3),
    ],
    ids=["broken", "empty", "list", "other encoding", "field twice"],
)
def test_unreadable_scene(write: Write, content: bytes, code: str, line: int | None) -> None:
    root = write(settings(), scene(), second_scene(next=["hello"]))
    (root / "scenes" / "forge.json").write_bytes(content)
    report = check(root)
    # The link from the other scene isn't called wrong, because nobody can know
    assert [(problem.code, problem.line) for problem in report.problems] == [(code, line)]
    assert any("links" in each for each in report.skipped)


def test_unreadable_settings(write: Write) -> None:
    root = write(settings(), scene())
    (root / "graphloc.json").write_text("{", encoding="utf-8")
    report = check(root)
    assert [problem.code for problem in report.problems] == ["invalid-json"]
    assert any("speakers" in each for each in report.skipped)


def test_byte_order_mark_is_fine(write: Write) -> None:
    root = write(settings(), scene())
    file = root / "scenes" / "forge.json"
    file.write_bytes(b"\xef\xbb\xbf" + file.read_bytes())
    assert found(root) == []


def test_file_and_scene_have_the_same_name(write: Write) -> None:
    root = write(settings(), scene())
    (root / "scenes" / "forge.json").rename(root / "scenes" / "smithy.json")
    assert found(root) == [("wrong-file-name", None)]


def test_the_line_is_right(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][4]["id"] = "answer"
    root = write(settings(), its_scene)
    lines = (root / "scenes" / "forge.json").read_text(encoding="utf-8").splitlines()
    problem = next(problem for problem in check(root).problems if problem.code == "duplicate-id")
    places = [number for number, text in enumerate(lines, 1) if '"id": "answer"' in text]
    assert problem.line == places[1] and f"line {places[0]}" in problem.message


def test_suggests_what_was_meant(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][0]["next"] = ["ask", "laeve"]
    assert "did you mean `leave`?" in check(write(settings(), its_scene)).problems[0].message


def test_a_misspelled_field_hides_nothing_else(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3] |= {"contxt": "Tired", "speaker": "Smith", "next": ["nowhere"]}
    assert {code for code, _ in found(write(settings(), its_scene))} == {"unknown-field", "unknown-speaker", "missing-node"}


def test_says_what_it_could_not_check(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3] |= {"text": "", "speaker": "Smith"}
    report = check(write(settings(), its_scene))
    assert [problem.code for problem in report.problems] == ["bad-value"]
    assert any("names and links in 1 of the lines" in each for each in report.skipped)


def test_a_conversation_may_return(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["next"] = ["hello"]
    assert found(write(settings(), its_scene)) == []


def test_a_line_may_follow_itself(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["next"] = ["answer"]
    assert found(write(settings(), its_scene)) == []


def test_link_into_another_scene(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["next"] = ["Yard/dog"]
    assert found(write(settings(), its_scene, second_scene(id="Yard/dog"))) == []


def test_alternatives_need_no_start(write: Write) -> None:
    its_scene = second_scene()
    its_scene["nodes"] += [{"id": "cat", "speaker": "narrator", "text": "A cat."}, {"id": "rain", "speaker": "narrator", "text": "Rain."}]
    assert found(write(settings(), scene(), its_scene)) == []


def test_ui_needs_neither_speaker_nor_link(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"].append({"id": "Menu/Quit", "kind": "ui", "text": "Quit"})
    assert found(write(settings(), its_scene)) == []


def test_unreachable(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][1]["next"] = ["answer"]
    assert found(write(settings(), its_scene)) == [("unreachable", "thanks")]


def test_unreachable_circle(write: Write) -> None:
    its_scene = second_scene(next=["cat"])
    its_scene["nodes"].append({"id": "cat", "speaker": "narrator", "text": "A cat.", "next": ["dog"]})
    assert found(write(settings(), scene(), its_scene)) == [("unreachable", "dog"), ("unreachable", "cat")]


def test_unused_and_unset(write: Write) -> None:
    its_settings = settings()
    its_settings["characters"]["cook"] = {"name": "The Cook"}
    its_settings["flags"]["rained"] = "It has rained."
    its_settings["glossary"] = [{"term": "forge", "translations": {"de": "Schmiede"}}]
    report = check(write(its_settings, scene()))
    assert sorted(problem.code for problem in report.problems) == ["no-gender", "unknown-language", "unused-character", "unused-flag"]
    assert report.errors == 0


def test_scenes_in_folders_are_not_missed(write: Write) -> None:
    root = write(settings(), scene())
    (root / "scenes" / "day_2").mkdir()
    (root / "scenes" / "day_2" / "yard.json").write_text("{}", encoding="utf-8")
    assert found(root) == [("ignored-file", None)]


def test_no_scenes(write: Write) -> None:
    its_settings: Json = settings() | {"characters": {}, "flags": {}}
    assert found(write(its_settings)) == [("no-scenes", None)]


def test_code_that_the_player_would_see(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["text"] = "You have {Count} {Count}|plural(one=coin,)"
    assert found(write(settings(), its_scene)) == [("broken-placeholder", "answer")] * 3


def translation(root: Path, **entry: str) -> Path:
    file = root / "translations" / "pl" / "forge.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    content = {"schema_version": 1, "scene": "forge", "language": "pl", "entries": {"hello": entry}}
    file.write_text(json.dumps(content, indent=2), encoding="utf-8")
    return file


def test_a_correction_that_breaks_something(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][0]["text"] = "Hello, {Name}"
    root = write(settings(), its_scene)
    file = translation(root, source="Hello, {Name}", text="Cześć")
    problem, = check(root).problems
    assert (problem.code, problem.id, problem.file, problem.line) == ("missing-placeholder", "hello", file, 6)
    assert check(root, "zh-Hans").problems == [] and len(check(root, "pl").problems) == 1
    translation(root, source="Hello", text="Cześć")      # out of date, so it needn't fit
    assert check(root).problems == []


def test_translation_files(write: Write) -> None:
    root = write(settings(), scene())
    file = translation(root, source="What do you want?", txt="Czego?")
    assert found(root) == [("missing-field", None), ("unknown-field", None)]
    translation(root, source="What do you want?", text="Czego?")
    file.rename(file.with_name("yard.json"))
    (root / "translations" / "de").mkdir()
    assert found(root) == [("wrong-file-name", None), ("unknown-language", None)]
