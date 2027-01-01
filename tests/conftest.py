"""Small projects for the tests. A test starts with a sound one and breaks a single thing."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

Json = dict[str, Any]


def settings() -> Json:
    return {
        "schema_version": 1,
        "source_language": "en",
        "languages": {"pl": {}, "zh-Hans": {}},
        "brief": "A village in winter.",
        "characters": {"player": {"name": "You", "gender": "unknown"}, "smith": {"name": "The Smith", "gender": "female"}},
        "flags": {"paid": "The player has paid."},
    }


def scene() -> Json:
    """Two choices that lead to the same line, and one that needs a flag."""
    return {
        "id": "forge",
        "scene": "At the forge.",
        "start": ["hello"],
        "nodes": [
            {"id": "hello", "speaker": "smith", "text": "What do you want?", "next": ["ask", "leave"]},
            {"id": "ask", "kind": "choice", "speaker": "player", "text": "A sword.", "next": ["answer", "thanks"]},
            {"id": "leave", "kind": "choice", "speaker": "player", "text": "Nothing.", "next": ["answer"]},
            {"id": "answer", "speaker": "smith", "listener": "player", "text": "Zażółć gęślą jaźń. 你好。"},
            {"id": "thanks", "speaker": "smith", "text": "You paid. Here.", "requires": ["paid"]},
        ],
    }


def second_scene(**node: Any) -> Json:
    return {"id": "yard", "scene": "In the yard.", "nodes": [{"id": "dog", "speaker": "narrator", "text": "A dog barks.", **node}]}


Write = Callable[..., Path]


@pytest.fixture
def write(tmp_path: Path) -> Write:
    """Writes a project and returns its folder."""

    def write(settings: Json, *scenes: Json) -> Path:
        root = tmp_path / "loc"
        (root / "scenes").mkdir(parents=True, exist_ok=True)
        (root / "graphloc.json").write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
        for each in scenes:
            (root / "scenes" / f"{each['id']}.json").write_text(json.dumps(each, indent=2, ensure_ascii=False), encoding="utf-8")
        return root

    return write


@pytest.fixture
def root(write: Write) -> Path:
    """Polish without back-translations, Chinese with them."""
    its_settings = settings()
    its_settings["languages"]["pl"] = {"back_translation": False}
    its_settings["placeholders"] = {"Gender": {"only_in_translation": True}}
    return write(its_settings, scene())
