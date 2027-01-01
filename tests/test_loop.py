"""The whole loop with a translator that only pretends: next, answer, apply, until nothing is left."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import Json, Write, scene, second_scene, settings

from graphloc import packets
from graphloc.apply import Result, Unusable, apply, language_of
from graphloc.check import check
from graphloc.packets import CONTEXT, REDO, REVIEW, TRANSLATE, Packet
from graphloc.project import Project
from graphloc.translations import Translations

Translate = Callable[[Json], Json]


def fake(line: Json) -> Json:
    return {"text": f"Zażółć 你 {line['text']}"}


def load(root: Path, language: str = "pl") -> Translations:
    assert [problem.message for problem in check(root).problems if problem.level == "error"] == []
    return Translations(Project.read(root), language)


def take(root: Path, language: str = "pl", task: str = TRANSLATE, **options: Any) -> Packet | None:
    translations = load(root, language)
    packet = packets.build(translations, task, **options)
    packets.write(translations.project, language, packet)
    return packet


def answer(root: Path, packet: Packet, *lines: Json, language: str = "pl") -> Result:
    file = root / "work" / language / "answer.json"
    file.write_text(json.dumps({"packet": packet.data["packet"], "language": language, "model": "fake", "translations": lines}), encoding="utf-8")
    data, its_language = language_of(file)
    return apply(data, load(root, its_language))


def translate(root: Path, language: str = "pl", how: Translate = fake, task: str = TRANSLATE, **options: Any) -> list[list[str]]:
    """Until nothing is left. Returns what was asked for each time."""
    asked = []
    while packet := take(root, language, task, **options):
        asked.append(packet.asked)
        lines = [line for line in packet.data["lines"] if packets.is_asked(line)]
        assert answer(root, packet, *({"id": line["id"]} | how(line) for line in lines), language=language).complete
        assert len(asked) < 50
    return asked


def entries(root: Path, scene: str = "forge", language: str = "pl") -> dict[str, Json]:
    found: dict[str, Json] = json.loads((root / "translations" / language / f"{scene}.json").read_text(encoding="utf-8"))["entries"]
    return found


def change(root: Path, edit: Callable[[Json], Any], file: str = "scenes/forge.json") -> None:
    data = json.loads((root / file).read_text(encoding="utf-8"))
    edit(data)
    (root / file).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def node(index: int, **fields: Any) -> Callable[[Json], None]:
    return lambda scene: scene["nodes"][index].update(fields)


def correct(root: Path, line_id: str, text: str) -> None:
    change(root, lambda file: file["entries"][line_id].update(text=text), "translations/pl/forge.json")


def lines_of(packet: Packet | None) -> dict[str, Json]:
    assert packet is not None
    return {line["id"]: line for line in packet.data["lines"]}


# A whole run


def test_from_nothing_to_done(root: Path) -> None:
    assert translate(root) == [["hello", "ask", "thanks", "leave", "answer"]]       # in the order of reading
    done = entries(root)
    assert list(done) == ["hello", "ask", "leave", "answer", "thanks"]              # in the order of the scene
    assert done["answer"]["text"] == "Zażółć 你 Zażółć gęślą jaźń. 你好。" and done["answer"]["status"] == "translated"
    assert take(root) is None
    assert check(root).errors == 0


def test_a_packet_says_what_one_has_to_know(root: Path) -> None:
    packet = take(root)
    lines = lines_of(packet)
    assert lines["answer"]["after"] == ["ask", "leave"] and lines["ask"]["next"] == ["answer", "thanks"]
    assert lines["ask"]["kind"] == "choice" and "kind" not in lines["hello"]
    assert packet and packet.data["flags"] == {"paid": "The player has paid."}
    assert packet.data["placeholders"] == {"Gender": {"only_in_translation": True}}


def test_interrupted(root: Path) -> None:
    """The agent stops halfway. Whoever comes next goes on with the rest."""
    first = take(root, size=3)
    assert first and first.asked == ["hello", "ask", "thanks"] and first.remaining == 2
    again = take(root, size=3)
    assert again and again.data == first.data
    result = answer(root, again, {"id": "hello", "text": "Czego?"}, {"id": "ask", "text": "Miecza."})
    assert (result.stored, result.missing, result.complete) == (["hello", "ask"], ["thanks"], False)
    assert translate(root) == [["thanks", "leave", "answer"]]
    assert entries(root)["hello"]["text"] == "Czego?"


def test_nothing_new_gives_no_diff(root: Path) -> None:
    packet = take(root)
    assert packet
    lines = [{"id": line["id"]} | fake(line) for line in packet.data["lines"]]
    answer(root, packet, *lines)
    file = root / "translations" / "pl" / "forge.json"
    before, time = file.read_bytes(), file.stat().st_mtime_ns
    assert answer(root, packet, *reversed(lines)).complete
    assert (file.read_bytes(), file.stat().st_mtime_ns) == (before, time)
    assert b"\r" not in before and before.endswith(b"}\n")


def test_one_changed_line_changes_one_entry(root: Path) -> None:
    """In Git, as people see it."""
    def git(*arguments: str) -> str:
        command = ["git", "-c", "user.name=x", "-c", "user.email=x@x", "-c", "core.autocrlf=false", *arguments]
        return subprocess.run(command, cwd=root, check=True, capture_output=True, encoding="utf-8").stdout

    with_back: Translate = lambda line: {"text": f"T {line['text']}", "back_translation": line["text"]}
    translate(root), translate(root, "zh-Hans", with_back)
    git("init", "-q"), git("add", "scenes", "translations"), git("commit", "-qm", "before")
    change(root, node(1, text="A long sword."))
    git("add", "scenes"), git("commit", "-qm", "English")
    translate(root), translate(root, "zh-Hans", with_back)

    changed = [line for line in git("diff", "-U0", "translations").splitlines() if re_line(line)]
    assert sorted({line.split('"')[1] for line in changed}) == ["back_translation", "source", "text", "text_hash"]
    assert len(changed) == 2 * 3 + 2 * 4
    assert all("sword" in line.lower() for line in changed if "text_hash" not in line)


def re_line(line: str) -> bool:
    return line[:1] in "+-" and line[:3] not in ("+++", "---")


# What the agent sees when something has changed


def test_a_changed_line(root: Path) -> None:
    translate(root)
    change(root, node(0, text="What do you need?"))
    packet = take(root)
    lines = lines_of(packet)
    assert packet and packet.asked == ["hello"]
    assert (lines["hello"]["old_text"], lines["hello"]["text"]) == ("What do you want?", "What do you need?")
    assert lines["ask"]["translation"] == "Zażółć 你 A sword." and "translate" not in lines["ask"]

    # It still fits, so only the source is brought up to date
    result = answer(root, packet, {"id": "hello"})
    assert result.kept == ["hello"] and result.complete
    assert entries(root)["hello"]["source"] == "What do you need?" and entries(root)["hello"]["text"] == "Zażółć 你 What do you want?"
    assert take(root) is None


def test_links_to_another_scene(write: Write) -> None:
    its_scene = scene()
    its_scene["nodes"][3]["next"] = ["dog"]
    root = write(settings(), its_scene, second_scene(next=["hello"]))
    packet = take(root)
    assert packet and packet.data["scene"]["id"] == "forge"
    assert packet.data["other_scenes"] == [
        {"id": "dog", "speaker": "narrator", "after": ["answer"], "text": "A dog barks.", "next": ["hello"], "scene": "yard"}
    ]
    assert lines_of(packet)["hello"]["after"] == ["dog"]


def test_a_menu_that_one_returns_to(root: Path) -> None:
    change(root, node(3, next=["hello"]))
    lines = lines_of(take(root))
    assert lines["answer"]["returns_to"] == ["hello"] and "next" not in lines["answer"]
    assert lines["hello"]["after"] == ["answer"] and lines["hello"]["can_be_first"]
    assert not any("can_be_first" in lines[name] for name in ("ask", "answer"))


def test_a_long_scene_is_split_between_conversations(write: Write) -> None:
    """Six conversations of seven lines. Ten would cut into the second one, so the packet ends after the first."""
    nodes = [{"id": f"{talk}_{line}", "speaker": "smith", "text": f"{talk} {line}", "next": [f"{talk}_{line + 1}"] if line < 6 else []}
             for talk in "abcdef" for line in range(7)]
    root = write(settings() | {"languages": {"pl": {"back_translation": False}}}, {"id": "long", "scene": "Long.", "nodes": nodes})
    packet = take(root, size=10, around=2)
    assert packet and packet.asked == [f"a_{line}" for line in range(7)] and packet.remaining == 35
    assert list(lines_of(packet))[7:] == ["b_0", "b_1"]
    asked = translate(root, size=10, around=2)
    assert [len(each) for each in asked] == [7] * 6 and len({line for each in asked for line in each}) == 42

    change(root, node(24, text="new"), "scenes/long.json")
    lines = lines_of(take(root, size=10, around=2))
    assert list(lines) == ["d_1", "d_2", "d_3", "d_4", "d_5"] and lines["d_3"]["translate"]


# What apply rejects


def test_bad_lines_are_rejected_and_good_ones_stored(root: Path) -> None:
    change(root, node(0, text="Hello, {Name}.", max_length=20))
    packet = take(root)
    assert packet
    result = answer(
        root, packet,
        {"id": "hello", "text": "Cześć, {Imię}."}, {"id": "ask", "text": " "}, {"id": "answr", "text": "Miecza."},
        {"id": "leave", "text": "Nic."}, {"id": "leave", "text": "Niczego."}, {"id": "answer", "txt": "Dobrze."}, {"id": "thanks", "text": "Proszę."},
    )
    assert result.stored == ["thanks"] and result.missing == []
    assert [(each.id, each.code) for each in result.rejected] == [
        ("hello", "missing-placeholder"), ("hello", "added-placeholder"), ("ask", "wrong-form"), ("answr", "unknown-id"),
        ("leave", "duplicate-id"), ("answer", "wrong-form"),
    ]
    assert "`answer`" in result.rejected[3].message
    assert answer(root, packet, {"id": "hello", "text": "Witam serdecznie, {Name}!"}).rejected[0].code == "too-long"
    assert list(entries(root)) == ["thanks"]


def test_a_language_with_back_translations(root: Path) -> None:
    packet = take(root, "zh-Hans")
    assert packet and packet.data["back_translation"]
    result = answer(root, packet, {"id": "hello", "text": "你要什么？"}, {"id": "ask", "text": "剑。", "back_translation": "Sword."}, language="zh-Hans")
    assert [(each.id, each.code) for each in result.rejected] == [("hello", "no-back-translation")]
    assert entries(root, language="zh-Hans")["ask"]["back_translation"] == "Sword."


def test_warnings_do_not_stop_a_line(root: Path) -> None:
    change(root, lambda data: data.update(glossary=[{"term": "sword", "translations": {"pl": "miecz"}}]), "graphloc.json")
    change(root, lambda data: data["nodes"].append({"id": "two", "speaker": "player", "text": "Two swords."}))
    packet = take(root)
    assert packet and packet.data["glossary"] == [{"term": "sword", "translation": "miecz"}]
    result = answer(root, packet, {"id": "ask", "text": "Szabla."}, {"id": "two", "text": "Dwa miecze."}, {"id": "leave", "text": "Nothing."})
    assert [(each.id, each.code) for each in result.warnings] == [("ask", "glossary"), ("leave", "same-as-source")]
    assert result.stored == ["ask", "two", "leave"]


def test_a_placeholder_that_the_game_may_not_fill_in(root: Path) -> None:
    change(root, lambda data: data["nodes"].append({"id": "filled", "speaker": "player", "text": "{Gender}|gender(He,She) waits."}))
    form = "{Gender}|gender(On,Ona) czeka."
    packet = take(root)
    assert packet
    result = answer(root, packet, {"id": "ask", "text": form}, {"id": "filled", "text": form})
    assert [(each.id, each.code) for each in result.warnings] == [("ask", "placeholder-added")] and result.stored == ["ask", "filled"]


def test_an_answer_to_an_older_packet(root: Path) -> None:
    first = take(root, size=3)
    assert first
    answer(root, first, *({"id": line, "text": "x"} for line in first.asked))
    take(root)
    assert not (root / "work" / "pl" / "answer.json").exists()
    with pytest.raises(Unusable, match="belongs to the packet"):
        answer(root, first, {"id": "hello", "text": "y"})


@pytest.mark.parametrize("text", ["", "[]", '{"packet": "x"}', '{"packet": "x", "language": "pl", "translations": {}}'])
def test_an_answer_that_is_none(root: Path, text: str) -> None:
    (root / "answer.json").write_text(text, encoding="utf-8")
    with pytest.raises(Unusable):
        language_of(root / "answer.json")


def test_the_scene_changes_while_the_agent_works(root: Path) -> None:
    packet = take(root)
    assert packet
    change(root, node(0, text="Go away!"))
    change(root, node(1, context="Very politely"))
    change(root, lambda scene: scene["nodes"][1]["next"].pop())
    change(root, lambda scene: scene["nodes"].pop())
    result = answer(root, packet, *({"id": line, "text": f"T {line}"} for line in packet.asked))
    assert [(each.id, each.code) for each in result.rejected] == [("hello", "source-changed"), ("thanks", "unknown-id")]
    assert result.stored == ["ask", "leave", "answer"]
    later = take(root, task=CONTEXT)
    assert later and later.asked == ["ask"]


# People come first


def test_a_correction_by_hand_is_never_overwritten(root: Path) -> None:
    packet = take(root)
    assert packet
    answer(root, packet, *({"id": line, "text": f"T {line}"} for line in packet.asked))
    correct(root, "hello", "Czego chcesz?")
    result = answer(root, packet, {"id": "hello", "text": "Czego?"})
    assert [each.code for each in result.rejected] == ["locked"] and entries(root)["hello"]["text"] == "Czego chcesz?"

    change(root, node(0, text="What now?"))
    assert take(root) is None and take(root, task=REVIEW) is not None
    assert "hello" not in (take(root, task=REVIEW) or packet).asked


def test_an_entry_written_by_hand(root: Path) -> None:
    file = root / "translations" / "pl" / "forge.json"
    file.parent.mkdir(parents=True)
    its_entries = {"hello": {"source": "What do you want?", "text": "Czego?"}}
    file.write_text(json.dumps({"schema_version": 1, "scene": "forge", "language": "pl", "entries": its_entries}), encoding="utf-8")
    assert translate(root) == [["ask", "thanks", "leave", "answer"]]
    assert entries(root)["hello"] == its_entries["hello"]


def test_flags(root: Path) -> None:
    packet = take(root, size=2)
    assert packet
    result = answer(root, packet, {"id": "hello", "text": "Czego?", "branch_conflict": "too polite"}, {"id": "ask", "text": "Miecza.", "note": "short"})
    assert [(each.id, each.code) for each in result.flagged] == [("hello", "branch-conflict")]
    correct(root, "ask", "Poproszę miecz.")

    # A line that is only there to read can be flagged, but not changed. Its lock stays
    packet = take(root)
    assert packet and "translate" not in lines_of(packet)["ask"]
    result = answer(root, packet, {"id": "ask", "text": "Miecz."}, {"id": "hello", "flag": ""})
    assert [each.code for each in result.rejected] == ["not-asked"] and result.flagged == []
    result = answer(root, packet, {"id": "ask", "flag": "doesn't fit any more"}, *({"id": line, "text": "T"} for line in packet.asked))
    assert result.complete and entries(root)["ask"]["flag"] == "doesn't fit any more"
    line = load(root).lines["Dialogue/ask"]
    assert line.locked and line.flag and entries(root)["ask"]["text"] == "Poproszę miecz."


# The second look


def test_review(root: Path) -> None:
    translate(root, how=lambda line: {"text": "T"}, size=4)
    assert take(root, task=REVIEW, scene="forge") is not None
    packet = take(root, task=REVIEW)
    assert packet and packet.asked == ["hello", "ask", "thanks", "leave", "answer"] and lines_of(packet)["hello"]["review"]
    result = answer(root, packet, {"id": "hello"}, {"id": "ask", "text": "Miecza."}, {"id": "leave", "flag": "odd"})
    assert (result.stored, result.kept, result.missing) == (["ask"], ["hello", "leave"], ["thanks", "answer"])
    assert result.changed == [("ask", "T", "Miecza.")]
    assert entries(root)["hello"]["status"] == entries(root)["ask"]["status"] == "reviewed"
    assert translate(root, task=REVIEW, how=lambda line: {}) == [["thanks", "answer"]]


def test_a_flagged_line_gets_its_second_look_too(root: Path) -> None:
    translate(root, how=lambda line: {"text": "T", "flag": "unsure", "note": "because"})
    packet = take(root, task=REVIEW)
    assert packet and len(packet.asked) == 5
    hello = lines_of(packet)["hello"]
    assert (hello["flag"], hello["note"]) == ("unsure", "because")
    answer(root, packet, {"id": "hello"}, {"id": "ask", "text": "Miecza."}, {"id": "leave", "text": "Nic.", "note": ""})
    done = entries(root)
    # Without a text the question stays open. A note stays until somebody replaces it
    assert [done[each].get("flag") for each in ("hello", "ask", "leave")] == ["unsure", None, None]
    assert [done[each].get("note") for each in ("hello", "ask", "leave")] == ["because", "because", None]
    assert done["hello"]["status"] == "reviewed"


def test_the_second_look_sees_the_back_translation(root: Path) -> None:
    translate(root, "zh-Hans", how=lambda line: {"text": "好", "back_translation": "Good"})
    assert lines_of(take(root, "zh-Hans", REVIEW))["hello"]["back_translation"] == "Good"


def test_redo(root: Path) -> None:
    translate(root, how=lambda line: {"text": "T", "flag": "unsure"})
    translate(root, task=REVIEW, how=lambda line: {})
    packet = take(root, task=REDO, redo=["Dialogue/hello", "Dialogue/ask"])
    assert packet and packet.asked == ["hello", "ask"] and packet.data["task"] == "redo" and packet.remaining == 0
    result = answer(root, packet, {"id": "hello", "text": "Czego?"})
    assert (result.stored, result.missing) == (["hello"], ["ask"])
    # The same text again settles the question, and a changed one gets a second look
    assert answer(root, packet, {"id": "hello", "text": "Czego?"}, {"id": "ask", "text": "T"}).complete
    assert "flag" not in entries(root)["ask"] and entries(root)["ask"]["status"] == "reviewed"
    assert translate(root, task=REVIEW, how=lambda line: {}) == [["hello"]]


def test_a_plural_that_got_lost(root: Path) -> None:
    change(root, node(0, text="{N} {N}|plural(one=day,other=days)"))
    packet = take(root, size=1)
    assert packet and packet.data["plural_forms"] == ["one", "few", "many", "other"]
    assert [each.code for each in answer(root, packet, {"id": "hello", "text": "{N} dni"}).warnings] == ["no-plural"]
    packet = take(root, "zh-Hans", size=1)
    assert packet and "plural_forms" not in packet.data
    assert answer(root, packet, {"id": "hello", "text": "{N}天", "back_translation": "{N} days"}, language="zh-Hans").warnings == []


def test_unfinished_scenes_are_not_reviewed(root: Path) -> None:
    packet = take(root, size=2)
    assert packet
    answer(root, packet, *({"id": line, "text": "T"} for line in packet.asked))
    assert take(root, task=REVIEW) is None


def test_changed_notes(root: Path) -> None:
    translate(root)
    change(root, node(0, context="Angry"))
    change(root, node(4, requires=[]))
    assert take(root) is None
    packet = take(root, task=CONTEXT)
    assert packet and packet.asked == ["hello", "thanks"]
    assert answer(root, packet, {"id": "hello"}, {"id": "thanks", "text": "Zapłacone."}).complete
    assert take(root, task=CONTEXT) is None


# Lines that move


def test_a_line_moves_to_another_scene(root: Path) -> None:
    translate(root)
    before = entries(root)["thanks"]
    moved: list[Json] = []
    change(root, lambda scene: moved.append(scene["nodes"].pop()))
    (root / "scenes" / "yard.json").write_text(json.dumps({"id": "yard", "scene": "Yard.", "nodes": [*moved, {"id": "dog", "speaker": "narrator", "text": "Woof."}]}), encoding="utf-8")
    assert translate(root) == [["dog"]]
    assert list(entries(root, "yard")) == ["thanks", "dog"] and entries(root, "yard")["thanks"] == before
    assert "thanks" not in entries(root)


def test_a_renamed_line_is_not_translated_again(root: Path) -> None:
    translate(root)
    change(root, lambda scene: scene["nodes"][4].update(id="thank_you") or scene["nodes"][1].update(next=["answer", "thank_you"]))
    assert take(root) is None
