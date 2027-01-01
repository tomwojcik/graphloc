"""The files for Unreal, read back in the way Unreal 5.9 does it."""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest
from conftest import Json, Write, scene, second_scene, settings
from test_loop import change, correct, load, node, translate

from graphloc.files import write_text
from graphloc.project import Project
from graphloc.unreal import Code, Export, export, look_at_code

ODD = 'She said: "No, never."\nThen\tshe left, {Name} `{really`}. 50% — “gone”'


def unescaped(text: str) -> str:
    """PortableObjectPipeline::ConditionPOStringForArchive"""
    for sign, real in (("\\t", "\t"), ("\\n", "\n"), ("\\r", "\r"), ('\\"', '"'), ("\\\\", "\\")):
        text = text.replace(sign, real)
    return text


def read_po(text: str) -> dict[tuple[str, str], tuple[str, str]]:
    """FPortableObjectFormatDOM::FromString: an entry counts once an empty line follows, and a string goes from the first quote to the last."""
    found, entry = {}, dict[str, str]()
    for line in text.split("\n"):
        if match := re.fullmatch(r'(msgctxt|msgid|msgstr) "(.*)"', line):
            entry[match[1]] = match[2]
        elif not line and entry:
            if "msgctxt" in entry:
                name = re.fullmatch(r"((?:[^\\,]|\\.)*),(.*)", unescaped(entry["msgctxt"]))
                assert name
                found[name[1].replace("\\,", ","), name[2].replace("\\,", ",")] = unescaped(entry["msgid"]), unescaped(entry["msgstr"])
            entry = {}
    return found


def read_table(text: str) -> dict[str, str]:
    """FStringTable::ImportStringsFromCSVString"""
    rows = list(csv.reader(text.splitlines()))
    assert rows[0] == ["Key", "SourceString"]
    return {unescaped(key): unescaped(source) for key, source in rows[1:]}


def run(root: Path) -> Export:
    load(root)
    result = export(Project.read(root))
    if not result.problems:
        for file in result.changed():
            write_text(file, result.files[file])
    return result


def exporting(**more: str) -> Json:
    return settings() | {"languages": {"pl": {"back_translation": False}},
                         "unreal": {"po": "../Content/Localization/Game/{lang}/Game.po", "string_tables": "../Content/Words"} | more}


@pytest.fixture
def root(write: Write) -> Path:
    its_scene = scene()
    its_scene["nodes"][3]["text"] = ODD
    return write(exporting(), its_scene, second_scene(id="Yard/dog,cat"))


def po_of(root: Path) -> dict[tuple[str, str], tuple[str, str]]:
    return read_po((root.parent / "Content/Localization/Game/pl/Game.po").read_text(encoding="utf-8"))


def test_unreal_reads_what_the_graph_says(root: Path) -> None:
    translate(root, how=lambda line: {"text": f"Zażółć 你 {line['text']}"})
    assert run(root).languages["pl"].ready == 6
    words = root.parent / "Content" / "Words"
    assert sorted(file.name for file in words.iterdir()) == ["Dialogue.csv", "Yard.csv"]
    table = read_table((words / "Dialogue.csv").read_text(encoding="utf-8"))
    assert list(table) == ["hello", "ask", "leave", "answer", "thanks"] and table["answer"] == ODD
    assert read_table((words / "Yard.csv").read_text(encoding="utf-8")) == {"dog,cat": "A dog barks."}
    lines = po_of(root)
    assert lines["Dialogue", "answer"] == (ODD, f"Zażółć 你 {ODD}")
    assert lines["Yard", "dog,cat"] == ("A dog barks.", "Zażółć 你 A dog barks.") and len(lines) == 6


def test_a_second_run_changes_nothing(root: Path) -> None:
    translate(root)
    assert len(run(root).files) == 3
    for file in (root.parent / "Content").rglob("*.*"):
        if file.is_file():
            file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))         # as Git may leave it on Windows
    assert export(Project.read(root)).changed() == []


def test_lines_that_arent_ready_stay_out(root: Path) -> None:
    translate(root)
    correct(root, "hello", "Czego?")
    change(root, node(0, text="What now?"))
    change(root, lambda its_scene: its_scene["nodes"].append({"id": "new", "speaker": "smith", "text": "New.", "kind": "ui"}))
    told = run(root).languages["pl"]
    assert (told.ready, told.stale, told.missing) == (5, 1, 1)
    assert {key for _, key in po_of(root)} == {"ask", "leave", "answer", "thanks", "dog,cat"}


def test_no_file_for_a_language_without_translations(root: Path) -> None:
    assert [file.suffix for file in run(root).files] == [".csv", ".csv"]


def test_somebody_elses_po_stays(root: Path) -> None:
    translate(root)
    file = root.parent / "Content/Localization/Game/pl/Game.po"
    write_text(file, 'msgid ""\nmsgstr ""\n"Language: pl\\n"\n')
    assert [problem.code for problem in run(root).problems] == ["foreign-file"] and "graphloc" not in file.read_text(encoding="utf-8")


def test_backslashes(root: Path) -> None:
    change(root, node(0, text="One\\nTwo"))
    translate(root)
    assert [(problem.code, problem.id) for problem in run(root).problems] == [("backslash", "hello")] * 2


# What the C++ says


LOADS = '''LOCTABLE_FROMFILE_GAME("Dialogue", "Dialogue", "Words/Dialogue.csv");
LOCTABLE_FROMFILE_GAME("Dogs", "Yard", "Words/Yard.csv");
'''


def look(write: Write, code: str) -> Code:
    root = write(exporting(code="../Source"), scene(), second_scene(id="Yard/dog"))
    write_text(root.parent / "Source" / "Game" / "Words.cpp", code)
    return look_at_code(Project.read(root))


def test_every_key_is_right(write: Write) -> None:
    found = look(write, LOADS + 'Say(LOCTABLE("Dialogue", "hello"), LOCTABLE("Dogs", "dog"), LOCTABLE("Elsewhere", "thing"));')
    assert found.problems == [] and found.unused == ["ask", "leave", "answer", "thanks"]


def test_a_wrong_key(write: Write) -> None:
    problem, = look(write, LOADS + 'Say(LOCTABLE("Dialogue", "helo"));').problems
    assert (problem.code, problem.line) == ("wrong-key", 3) and "did you mean `hello`?" in problem.message


def test_texts_that_are_still_in_the_code(write: Write) -> None:
    """Nobody has to move them before the first translation. No table is needed for them."""
    found = look(write, '''#define LOCTEXT_NAMESPACE "Dialogue"
Say(LOCTEXT("hello", "What do"
    " you want?"), LOCTEXT("ask", "An axe."), LOCTEXT("other", "Not in the graph."));
#undef LOCTEXT_NAMESPACE
#define LOCTEXT_NAMESPACE "Yard"
Say(LOCTEXT("dog", "A dog barks."), NSLOCTEXT("Dialogue", "answer", "Za\\u017c\u00f3\u0142\u0107 g\u0119\u015bl\u0105 ja\u017a\u0144. \u4f60\u597d\u3002"));
''')
    assert [(problem.code, problem.line, problem.id) for problem in found.problems] == [("other-text", 3, "ask")]
    assert found.plain == ["hello", "ask", "answer", "Yard/dog"] and found.unused == ["leave", "thanks"]


def test_a_table_outside_of_content(write: Write) -> None:
    root = write(exporting(code="../Source", string_tables="exports"), scene())
    write_text(root.parent / "Source" / "Words.cpp", 'Say(LOCTABLE("Dialogue", "hello"));')
    problem, = look_at_code(Project.read(root)).problems
    assert problem.code == "outside-content" and "LOCTABLE_FROMFILE" not in problem.message


@pytest.mark.parametrize("code", ["", 'LOCTABLE_FROMFILE_GAME("Dialogue", "Dialogue", "Words/Dialog.csv");'])
def test_a_table_that_nobody_loads(write: Write, code: str) -> None:
    problems = look(write, code).problems
    assert [problem.code for problem in problems] == ["table-not-loaded"] * 2
    assert 'LOCTABLE_FROMFILE_GAME("Dialogue", "Dialogue", "Words/Dialogue.csv");' in problems[0].message
