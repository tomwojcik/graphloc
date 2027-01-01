"""What people do: look at the state, approve, unlock, tidy up."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import Json, Write, scene, second_scene, settings
from test_loop import answer, change, correct, entries, lines_of, load, node, take, translate

from graphloc.packets import REVIEW
from graphloc.translations import APPROVED, Line, Translations
from graphloc.upkeep import CURRENT, UNLOCKED, Status, clean, mark, status


def state(root: Path) -> Status:
    return status(load(root))


def marked(root: Path, what: str, *ids: str) -> tuple[list[str], list[str]]:
    translations = load(root)
    done, refused = mark(translations, what, [translations.lines[f"Dialogue/{each}"] for each in ids])
    return [line.node.id for line in done], [line.node.id for line, _ in refused]


def ids(lines: list[Line]) -> list[str]:
    return [line.node.id for line in lines]


def test_every_line_counts_once(root: Path) -> None:
    packet = take(root, size=3)
    assert packet
    answer(root, packet, {"id": "hello", "text": "Czego?"}, {"id": "ask", "text": "Miecza.", "flag": "odd"}, {"id": "thanks", "text": "Proszę."})
    correct(root, "thanks", "Proszę bardzo.")
    change(root, node(0, text="What?"))
    found = state(root)
    assert (found.lines, found.missing, found.stale, found.translated, found.reviewed, found.locked) == (5, 2, 1, 1, 0, 1)
    assert ids(found.flagged) == ["ask"]


def test_an_approved_line_goes_out_of_date(root: Path) -> None:
    translate(root)
    assert marked(root, APPROVED, "hello") == (["hello"], [])
    change(root, node(0, text="What now?"))
    assert take(root) is None
    assert ids(state(root).locked_stale) == ["hello"] and entries(root)["hello"]["text"] == "Zażółć 你 What do you want?"

    # It can't be approved for a text that nobody has compared it with. Either it still fits, or the agent may have it
    assert marked(root, APPROVED, "hello") == ([], ["hello"])
    assert marked(root, CURRENT, "hello") == (["hello"], [])
    assert state(root).locked_stale == [] and entries(root)["hello"]["status"] == "approved"
    change(root, node(0, text="What else?"))
    marked(root, UNLOCKED, "hello")
    packet = take(root)
    assert packet and packet.asked == ["hello"]


def test_corrected_by_hand(root: Path) -> None:
    translate(root, how=lambda line: {"text": "T", "flag": "unsure"})
    assert len(state(root).flagged) == 5
    correct(root, "hello", "Czego chcesz?")
    assert "hello" not in ids(state(root).flagged) and state(root).locked == 1
    marked(root, APPROVED, "hello", "ask")
    assert [entries(root)[each].get("flag") for each in ("hello", "ask", "leave")] == [None, None, "unsure"]
    assert state(root).locked == 2
    marked(root, UNLOCKED, "hello")
    packet = take(root, task=REVIEW)
    assert packet and packet.asked == ["hello", "thanks", "leave", "answer"]


def test_a_question_about_a_locked_line(root: Path) -> None:
    """The source has changed after a correction by hand. The agent can only ask, and there are three answers to it."""
    translate(root)
    correct(root, "hello", "Czego chcesz?")
    change(root, node(0, text="What now?"))
    change(root, node(3, text="New."))
    packet = take(root)
    assert packet and packet.asked == ["answer"] and lines_of(packet)["hello"]["locked"]
    answer(root, packet, {"id": "answer", "text": "Nowe."}, {"id": "hello", "flag": "Shorter now?"})
    assert ids(state(root).flagged) == ids(state(root).locked_stale) == ["hello"]
    file = root / "translations" / "pl" / "forge.json"
    before = file.read_bytes()

    marked(root, CURRENT, "hello")                                      # "it still fits"
    assert state(root).flagged == state(root).locked_stale == [] and state(root).locked == 1

    file.write_bytes(before)
    correct(root, "hello", "Co teraz?")                                 # "I'll do it myself"
    assert state(root).flagged == []
    marked(root, CURRENT, "hello")
    assert state(root).locked_stale == [] and state(root).locked == 1

    file.write_bytes(before)
    marked(root, UNLOCKED, "hello")                                     # "change it"
    packet = take(root)
    assert packet and packet.asked == ["hello"] and state(root).flagged == []


def test_accepting_changed_notes(root: Path) -> None:
    translate(root)
    change(root, node(0, context="Angry"))
    assert ids(state(root).context_changed) == ["hello"]
    assert marked(root, CURRENT, "hello", "ask") == (["hello"], [])
    assert state(root).context_changed == []


def test_current_still_has_to_fit(root: Path) -> None:
    translate(root)
    change(root, node(0, text="What, {Name}?"))
    assert marked(root, CURRENT, "hello") == ([], ["hello"])


def test_marking_twice_changes_nothing(root: Path) -> None:
    translate(root)
    marked(root, APPROVED, "hello")
    assert marked(root, APPROVED, "hello") == ([], [])


def test_deleted_and_renamed(root: Path) -> None:
    translate(root)
    marked(root, APPROVED, "thanks")
    before = entries(root)["thanks"]

    def edit(scene: Json) -> None:
        scene["nodes"][4]["id"] = "thank_you"
        scene["nodes"][1]["next"] = ["answer", "thank_you"]
        scene["nodes"][0]["next"] = ["ask"]
        del scene["nodes"][2]

    change(root, edit)
    found = state(root)
    assert [(old.id, new.node.id) for old, new in found.renamed] == [("thanks", "thank_you")]
    assert [each.id for each in found.leftovers] == ["leave"]
    assert "leave" in entries(root)

    renamed, deleted = clean(load(root))
    assert len(renamed) == 1 and [each.id for each in deleted] == ["leave"]
    assert list(entries(root)) == ["hello", "ask", "answer", "thank_you"] and entries(root)["thank_you"] == before
    assert clean(load(root)) == ([], [])


def test_a_renamed_line_doesnt_hold_up_the_second_look(root: Path) -> None:
    translate(root)
    change(root, lambda scene: [scene["nodes"][4].update(id="thank_you"), scene["nodes"][1].update(next=["answer", "thank_you"])])
    assert take(root) is None
    packet = take(root, task=REVIEW)
    assert packet and packet.asked == ["hello", "ask", "leave", "answer"]
    line = lines_of(packet)["thank_you"]
    assert (line["renamed_from"], line["translation"]) == ("thanks", "Zażółć 你 You paid. Here.")


def test_the_same_text_twice_is_no_rename(root: Path) -> None:
    translate(root)
    change(root, lambda scene: [scene["nodes"][4].update(id="thank_you"), scene["nodes"][1].update(next=["answer", "thank_you"]),
                                scene["nodes"].append({"id": "again", "speaker": "smith", "text": scene["nodes"][4]["text"]})])
    assert state(root).renamed == [] and state(root).missing == 2


def test_a_deleted_scene(write: Write) -> None:
    its_settings = settings() | {"languages": {"pl": {"back_translation": False}}}
    root = write(its_settings, scene(), second_scene())
    translate(root)
    (root / "scenes" / "yard.json").unlink()
    assert [each.id for each in state(root).leftovers] == ["dog"]
    clean(load(root))
    assert not (root / "translations" / "pl" / "yard.json").exists() and len(entries(root)) == 5


def test_a_line_that_is_there_twice(root: Path) -> None:
    """After an interruption while it moved, or a merge in Git. The one beside its scene counts."""
    translate(root)
    other = {"schema_version": 1, "scene": "a", "language": "pl", "entries": {"hello": {"source": "What do you want?", "text": "stary"}}}
    (root / "translations" / "pl" / "a.json").write_text(json.dumps(other), encoding="utf-8")
    translations = load(root)
    line = translations.lines["Dialogue/hello"]
    assert line.entry and line.entry.text == "Zażółć 你 What do you want?" and [each.scene for each in translations.leftovers] == ["a"]


@pytest.mark.parametrize("line_id", ["Dialogue/hello", "hello"])
def test_ids_with_and_without_their_namespace_are_the_same(root: Path, line_id: str) -> None:
    translate(root)
    change(root, lambda scene: [scene["nodes"][0].update(id="Dialogue/hello"), scene.update(start=[line_id])])
    assert take(root) is None and state(root).leftovers == []


def test_only_changed_files_are_written(write: Write) -> None:
    root = write(settings() | {"languages": {"pl": {"back_translation": False}}}, scene(), second_scene())
    translate(root)
    other = root / "translations" / "pl" / "yard.json"
    other.write_bytes(other.read_bytes().replace(b"\n", b"\r\n"))      # as Git may leave it on Windows
    before = other.read_bytes()
    marked(root, APPROVED, "hello")
    assert other.read_bytes() == before
    translations: Translations = load(root)
    translations.put(translations.lines["Dialogue/dog"], translations.lines["Dialogue/dog"].entry)      # type: ignore[arg-type]
    assert translations.save() == []
