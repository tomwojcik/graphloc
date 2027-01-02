"""The project on the disk: its settings and its scenes."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphloc import schema
from graphloc.files import Unreadable, find_line, read_json

SETTINGS = "graphloc.json"
NARRATOR = "narrator"


@dataclass(frozen=True)
class Problem:
    level: str
    """error or warning"""
    code: str
    message: str
    file: Path
    line: int | None = None
    id: str | None = None


@dataclass(frozen=True)
class Node:
    """One line of a conversation."""

    id: str
    text: str
    speaker: str | None
    kind: str = "line"
    listener: str | None = None
    context: str | None = None
    requires: tuple[str, ...] = ()
    next: tuple[str, ...] = ()
    max_length: int | None = None
    fix: str | None = None
    """What a person wants changed in the source text."""

    @staticmethod
    def read(data: dict[str, Any]) -> Node:
        return Node(
            id=data["id"],
            text=data["text"],
            speaker=data.get("speaker"),
            kind=data.get("kind", "line"),
            listener=data.get("listener"),
            context=data.get("context"),
            requires=tuple(data.get("requires", ())),
            next=tuple(data.get("next", ())),
            max_length=int(data["max_length"]) if "max_length" in data else None,
            fix=data.get("fix"),
        )


@dataclass
class Document:
    """A JSON file with everything that is wrong about its form."""

    file: Path
    text: str = ""
    data: Any = None
    problems: list[Problem] = field(default_factory=list)
    flawed: set[int] = field(default_factory=set)
    """Which nodes can't be used, because a field is missing or has the wrong form."""

    @property
    def readable(self) -> bool:
        return isinstance(self.data, dict)

    def line(self, *path: str | int) -> int | None:
        return find_line(self.text, self.data, path)

    @staticmethod
    def read(file: Path, kind: str) -> Document:
        """kind is the name of its schema."""
        document = Document(file)
        try:
            document.data, document.text = read_json(file)
        except Unreadable as error:
            document.problems.append(Problem("error", error.code, error.message, file, error.line))
            return document
        for flaw in schema.validate(document.data, schema.load(kind)):
            node_id = None
            if len(flaw.path) >= 2 and flaw.path[0] == "nodes" and isinstance(flaw.path[1], int):
                if flaw.code != "unknown-field":
                    document.flawed.add(flaw.path[1])
                node = document.data["nodes"][flaw.path[1]]
                node_id = node.get("id") if isinstance(node, dict) else None
            document.problems.append(
                Problem("error", flaw.code, flaw.message, file, document.line(*flaw.path), node_id if isinstance(node_id, str) else None)
            )
        return document


@dataclass(frozen=True)
class Place:
    """A node and where it stands."""

    scene: Document
    index: int
    id: str
    node: Node | None
    """None if it can't be used, see Document.flawed."""

    @property
    def line(self) -> int | None:
        return self.scene.line("nodes", self.index)


@dataclass
class Project:
    root: Path
    settings: Document
    scenes: list[Document]

    @staticmethod
    def read(root: Path) -> Project:
        scenes = sorted((root / "scenes").glob("*.json"), key=lambda file: file.name)
        return Project(root, Document.read(root / SETTINGS, "graphloc"), [Document.read(file, "scene") for file in scenes])

    def setting(self, name: str) -> dict[str, Any]:
        """A group of the settings, or an empty one if it is missing or broken."""
        value = self.settings.data.get(name) if self.settings.readable else None
        return value if isinstance(value, dict) else {}

    def full_id(self, node_id: str) -> str:
        """With its namespace, as the engine knows it."""
        if "/" in node_id:
            return node_id
        return f"{self.setting('unreal').get('namespace', 'Dialogue')}/{node_id}"

    def places(self) -> list[Place]:
        """Every node that has at least an ID."""
        found = []
        for scene in self.scenes:
            nodes = scene.data.get("nodes") if scene.readable else None
            for index, data in enumerate(nodes if isinstance(nodes, list) else []):
                if isinstance(data, dict) and isinstance(data.get("id"), str):
                    found.append(Place(scene, index, data["id"], None if index in scene.flawed else Node.read(data)))
        return found


def find_root(start: Path) -> Path | None:
    """The folder with graphloc.json: here, in loc, or the same further up."""
    for folder in (start, *start.parents):
        for root in (folder, folder / "loc"):
            if (root / SETTINGS).is_file():
                return root
    return None
