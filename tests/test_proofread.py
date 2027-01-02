"""The page for people: what it saves, what it refuses, and how a note reaches the agent and comes back."""

from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import Json, Write, scene, second_scene, settings
from test_loop import answer, change, entries, fake, lines_of, load, node, take, translate

from graphloc.check import check
from graphloc.edit import set_field
from graphloc.packets import REDO, REVIEW
from graphloc.proofread import Desk, Refused, _Server, serve
from graphloc.translations import APPROVED, Changed
from graphloc.upkeep import mark, status

HELLO, ASK, LEAVE, ANSWER, THANKS = (f"Dialogue/{each}" for each in ("hello", "ask", "leave", "answer", "thanks"))


@pytest.fixture
def desk(root: Path) -> Desk:
    translate(root)
    return Desk(root)


def text_of(desk: Desk, name: str, language: str = "pl") -> str:
    return str(line_of(desk, name, language)["text"])


def line_of(desk: Desk, name: str, language: str = "pl") -> Json:
    found: Json = next(each for each in desk.texts(language)["scenes"][0]["lines"] if each["id"] == name)
    return found


# Correcting

def test_a_correction_is_saved_and_approved(root: Path, desk: Desk) -> None:
    done = desk.save("pl", HELLO, "Czego chcesz?", text_of(desk, HELLO))
    assert done["lines"][0]["state"] == "approved"
    entry = entries(root)["hello"]
    assert (entry["text"], entry["status"], entry["source"]) == ("Czego chcesz?", "approved", "What do you want?")
    assert "model" not in entry

    # The agent leaves it alone, also when the source text changes
    change(root, node(0, text="What now?"))
    assert take(root) is None
    assert line_of(desk, HELLO)["state"] == "stale" and line_of(desk, HELLO)["waits"]


def test_a_line_without_a_translation_can_be_written(root: Path) -> None:
    desk = Desk(root)
    assert line_of(desk, HELLO)["state"] == "missing"
    desk.save("pl", HELLO, "Czego chcesz?", "")
    assert entries(root)["hello"]["status"] == "approved"
    with pytest.raises(Refused, match="no translation yet"):
        desk.ask("pl", ASK, "shorter")


def test_what_could_break_the_game_is_refused(root: Path, desk: Desk) -> None:
    before = text_of(desk, HELLO)
    for wrong in ("", "Czego {chcesz?"):
        with pytest.raises(Refused):
            desk.save("pl", HELLO, wrong, before)
    assert entries(root)["hello"]["text"] == before


def test_nobody_overwrites_what_they_have_not_seen(root: Path, desk: Desk) -> None:
    before = text_of(desk, HELLO)
    Desk(root).save("pl", HELLO, "Słucham?", before)
    with pytest.raises(Refused) as refused:
        desk.save("pl", HELLO, "Czego?", before)
    assert refused.value.code == "changed" and refused.value.line and refused.value.line["text"] == "Słucham?"
    assert entries(root)["hello"]["text"] == "Słucham?"


def test_the_agent_does_not_overwrite_what_is_saved_while_it_writes(root: Path, desk: Desk) -> None:
    translations = load(root)
    desk.save("pl", HELLO, "Czego chcesz?", text_of(desk, HELLO))
    with pytest.raises(Changed):
        mark(translations, APPROVED, [translations.lines[ASK]])
    assert entries(root)["hello"]["text"] == "Czego chcesz?"


def test_changes_of_others_are_seen(root: Path, desk: Desk) -> None:
    version = desk.look()["version"]
    assert desk.look()["version"] == version
    change(root, node(0, text="What now?"))
    assert desk.look()["version"] > version
    assert line_of(desk, HELLO)["source"] == "What now?"

    change(root, lambda data: data["nodes"][0].update(next=["nobody"]))
    mistake = desk.look()["mistake"]
    assert "forge.json" in mistake and "nobody" in mistake
    with pytest.raises(Refused, match="mistake"):
        desk.save("pl", HELLO, "Czego?", "")


# Approving

def test_approve_and_take_it_back(root: Path, desk: Desk) -> None:
    assert desk.approve("pl", [HELLO], True)["lines"][0]["state"] == "approved"
    assert desk.approve("pl", [HELLO], False)["lines"][0]["state"] == "translated"
    change(root, node(0, text="What now?"))
    assert desk.approve("pl", [HELLO], True)["lines"][0]["state"] == "approved"
    assert entries(root)["hello"]["source"] == "What now?"


def test_approving_several(write: Write) -> None:
    its_settings = settings()
    its_settings["languages"]["pl"] = {"back_translation": False}
    root = write(its_settings, scene(), second_scene())
    translate(root)
    desk = Desk(root)
    assert [each["state"] for each in desk.approve("pl", [LEAVE, ASK], True)["lines"]] == ["approved"] * 2
    assert {name for name, entry in entries(root).items() if entry["status"] == "approved"} == {"leave", "ask"}
    for wrong in ([], [HELLO, "Dialogue/dog"], ["Dialogue/nobody"]):
        with pytest.raises(Refused):
            desk.approve("pl", wrong, True)


# Notes for the agent

def test_a_note_goes_to_the_agent_and_comes_back(root: Path, desk: Desk) -> None:
    desk.approve("pl", [HELLO], True)
    line = desk.ask("pl", HELLO, " too polite ")["lines"][0]
    assert line["fix"] == "too polite" and line["state"] == "translated"
    assert [each.node.id for each in status(load(root)).to_fix] == ["hello"]

    packet = take(root)
    assert packet and packet.asked == ["hello"]
    asked = lines_of(packet)["hello"]
    assert asked["fix"] == "too polite" and asked["translation"]

    # Saying nothing, or the same again, isn't enough
    for lazy in ({}, {"text": asked["translation"]}):
        assert answer(root, packet, {"id": "hello", **lazy}).rejected
    assert answer(root, packet, {"id": "hello", "text": "Czego?"}).complete
    assert take(root) is None
    line = line_of(desk, HELLO)
    assert (line["text"], line["fix"], line["fixed"], line["waits"]) == ("Czego?", None, "too polite", True)
    assert [each.node.id for each in status(load(root)).fixed] == ["hello"]

    assert desk.approve("pl", [HELLO], True)["lines"][0]["waits"] is False
    assert "fixed" not in entries(root)["hello"]


def test_the_agent_may_say_why_it_should_stay(root: Path, desk: Desk) -> None:
    desk.ask("pl", HELLO, "too polite")
    packet = take(root)
    assert packet and answer(root, packet, {"id": "hello", "flag": "She is always polite"}).complete
    line = line_of(desk, HELLO)
    assert (line["fix"], line["fixed"], line["flag"], line["waits"]) == (None, None, "She is always polite", True)
    assert take(root) is None


def test_who_corrects_it_needs_no_agent_any_more(root: Path, desk: Desk) -> None:
    desk.ask("pl", HELLO, "too polite")
    desk.save("pl", HELLO, "Czego?", text_of(desk, HELLO))
    assert "fix" not in entries(root)["hello"] and take(root) is None
    desk.ask("pl", ASK, "shorter")
    desk.ask("pl", ASK, "")
    assert "fix" not in entries(root)["ask"] and take(root) is None


def test_a_note_typed_into_the_file(root: Path, desk: Desk) -> None:
    desk.approve("pl", [HELLO], True)
    change(root, lambda data: data["entries"]["hello"].update(fix="too polite"), "translations/pl/forge.json")
    assert not check(root).errors
    packet = take(root)
    assert packet and packet.asked == ["hello"]
    assert answer(root, packet, {"id": "hello", "text": "Czego?"}).complete


def test_a_scene_with_notes_is_not_reviewed_yet(root: Path, desk: Desk) -> None:
    desk.ask("pl", HELLO, "too polite")
    assert take(root, task=REVIEW) is None


# The source text

def test_the_source_text_changes_only_there(root: Path, desk: Desk) -> None:
    file = root / "scenes" / "forge.json"
    lines = ['{"id": "forge", "scene": "At the forge.",', ' "start": ["hello"], "nodes": [']
    lines += ["  " + json.dumps(each, ensure_ascii=False) + "," for each in scene()["nodes"][:-1]]
    lines += ["  " + json.dumps(scene()["nodes"][-1]), "]}"]
    written = "\r\n".join(lines)
    file.write_bytes(written.encode("utf-8"))

    desk.save("en", ANSWER, 'Say "please", ż.', text_of(desk, ANSWER, "en"))
    assert file.read_bytes().decode("utf-8") == written.replace("Zażółć gęślą jaźń. 你好。", 'Say \\"please\\", ż.')
    assert line_of(desk, ANSWER)["state"] == "stale"

    before = file.read_bytes()
    desk.ask("en", HELLO, "ruder")
    assert json.loads(file.read_bytes())["nodes"][0]["fix"] == "ruder" and not check(root).errors
    assert line_of(desk, HELLO)["source_fix"] == "ruder"
    desk.ask("en", HELLO, "")
    assert file.read_bytes() == before
    desk.ask("en", HELLO, "ruder")
    desk.save("en", HELLO, "What?", "What do you want?")
    assert "fix" not in json.loads(file.read_bytes())["nodes"][0]


def test_a_wrong_source_text_is_refused(root: Path, desk: Desk) -> None:
    for wrong in (" ", "Hello {name"):
        with pytest.raises(Refused):
            desk.save("en", HELLO, wrong, "What do you want?")
    with pytest.raises(Refused):
        desk.approve("en", [HELLO], True)


@pytest.mark.parametrize(("text", "expected"), [
    ('{"a": [{"text": "x", "b": 1}]}', '{"a": [{"text": "x", "fix": "y", "b": 1}]}'),
    ('{"a": [{\n  "text": "x"\n}]}', '{"a": [{\n  "text": "x",\n  "fix": "y"\n}]}'),
    ('{"a" : [ { "text" : "x" } ] }', '{"a" : [ { "text" : "x", "fix": "y" } ] }'),
])
def test_a_new_field_looks_like_its_neighbour(text: str, expected: str) -> None:
    assert set_field(text, ("a", 0), "fix", "y", after="text") == expected
    assert set_field(expected, ("a", 0), "fix", None, after="text") == text


def test_taking_the_first_field_away() -> None:
    assert set_field('[{"fix": "y", "text": "x"}]', (0,), "fix", None, after="text") == '[{"text": "x"}]'
    assert set_field('[{"fix": "y"}]', (0,), "fix", None, after="text") == "[{}]"


# Reading

def test_everything_at_once(write: Write) -> None:
    its_settings, forge = settings(), scene()
    forge["nodes"][3]["next"] = ["dog"]
    told = Desk(write(its_settings, forge, second_scene())).texts("")
    assert (told["language"], told["source"], told["languages"]) == ("pl", "en", ["en", "pl", "zh-Hans"])
    assert [(each["id"], each["about"], each["start"], len(each["lines"])) for each in told["scenes"]] == [
        ("forge", "At the forge.", [HELLO], 5), ("yard", "In the yard.", [], 1)]
    lines = {each["id"]: each for each in told["scenes"][0]["lines"]}
    assert lines[THANKS]["requires"] == ["The player has paid."] and lines[HELLO]["speaker"] == "The Smith"
    assert lines[HELLO]["next"] == [ASK, LEAVE] and lines[ANSWER]["next"] == ["Dialogue/dog"]


# The server

@pytest.fixture
def server(root: Path) -> Iterator[_Server]:
    translate(root, how=fake)
    server = serve(root)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


def request(server: _Server, where: str, headers: dict[str, str], body: Json | None = None) -> tuple[int, Any, str]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    asked = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{where}", data, headers)
    try:
        with urllib.request.urlopen(asked, timeout=10) as got:
            return got.status, got.headers, got.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.headers, error.read().decode("utf-8")


def test_the_page_and_a_save(root: Path, server: _Server) -> None:
    code, headers, page = request(server, "/", {})
    assert code == 200 and "{{" not in page and "script-src 'self'" in headers["Content-Security-Policy"]
    for file in re.findall(r'(?:src|href)="(/[^"]+)"', page) + ["/graph.js", "/map.js", "/play.js"]:
        code, headers, text = request(server, file, {})
        assert code == 200 and headers["X-Content-Type-Options"] == "nosniff" and server.token not in text
    token = re.search(r'name="token" content="([^"]+)"', page)
    assert token
    key = {"X-Graphloc": token[1]}
    code, _, text = request(server, "/api/texts?language=", key)
    assert code == 200 and json.loads(text)["language"] == "pl"
    before = entries(root)["hello"]["text"]
    said = {"language": "pl", "id": HELLO, "text": "Czego, żono?", "before": before}
    assert request(server, "/api/save", key, said)[0] == 200
    assert entries(root)["hello"]["text"] == "Czego, żono?"
    code, _, text = request(server, "/api/save", key, said | {"text": "Inaczej"})
    assert code == 409 and json.loads(text)["line"]["text"] == "Czego, żono?"
    assert request(server, "/api/approve", key, {"language": "pl", "ids": [HELLO, ASK], "yes": True})[0] == 200
    assert entries(root)["ask"]["status"] == "approved"
    assert request(server, "/api/save", key, {"id": 1})[0] == 400
    assert request(server, "/api/nothing", key)[0] == 404


def test_other_pages_in_the_browser_get_nothing(root: Path, server: _Server) -> None:
    before = entries(root)
    said = {"language": "pl", "id": HELLO, "text": "Stolen", "before": before["hello"]["text"]}
    wrong: tuple[dict[str, str], ...] = ({}, {"X-Graphloc": "guess"}, {"X-Graphloc": server.token, "Host": "evil.example"})
    for headers in wrong:
        assert request(server, "/api/save", headers, said)[0] == 403
        assert request(server, "/api/texts?language=pl", headers)[0] == 403
    assert request(server, "/", {"Host": "evil.example"})[0] == 403
    assert entries(root) == before


def test_it_ends_when_nobody_needs_it(root: Path) -> None:
    server = serve(root, idle=0.1)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02))
    thread.start()
    thread.join(timeout=10)
    assert not thread.is_alive()
    server.server_close()


def test_only_the_fixes(root: Path) -> None:
    """Other lines are still open, and the user wants only what they have asked for."""
    desk = Desk(root)
    for name in (HELLO, ASK):
        desk.save("pl", name, "Tekst", "")
        desk.ask("pl", name, "nicer")
    packet = take(root, task=REDO, redo=[HELLO])
    assert packet and packet.asked == ["hello"] and lines_of(packet)["hello"]["fix"] == "nicer"
    assert answer(root, packet, {"id": "hello", "text": "Witaj"}).complete
    assert entries(root)["hello"]["fixed"] == "nicer" and entries(root)["ask"]["fix"] == "nicer"
