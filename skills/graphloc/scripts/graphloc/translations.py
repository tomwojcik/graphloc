"""The finished translations of one language, and what has changed since they were made."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from graphloc.files import write_text
from graphloc.project import Document, Node, Place, Problem, Project

FOLDER = "translations"
APPROVED, REVIEWED, TRANSLATED = "approved", "reviewed", "translated"


class Changed(Exception):
    """Somebody else has written a file after it was read."""

    def __init__(self, file: Path) -> None:
        super().__init__(f"{file.name} ({file.parent.name}) has been changed at the same moment by somebody else. Nothing of theirs was overwritten. Try again")


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def context_of(line: Node | Mapping[str, Any]) -> str:
    """Changes with everything that the scene says about a line, except its text. Takes a node, or the same line in a packet.

    Only what is there counts. So a field that a later version adds doesn't make every line look changed.
    """
    data = {each.name: getattr(line, each.name) for each in fields(line)} if isinstance(line, Node) else line
    said = {name: data.get(name) for name in ("speaker", "listener", "context", "max_length")}
    said["kind"] = None if data.get("kind") == "line" else data.get("kind")
    said["requires"] = sorted(data.get("requires") or ()) or None
    return fingerprint(json.dumps({name: value for name, value in said.items() if value}, sort_keys=True))


@dataclass
class Entry:
    """A translated line. The fields are in the order of the file."""

    source: str
    text: str
    back_translation: str | None = None
    status: str | None = None
    """Missing if somebody has written the entry by hand."""
    flag: str | None = None
    fix: str | None = None
    """What a person wants changed. The agent does it."""
    fixed: str | None = None
    """The same, after the agent has done it and until a person has looked at it."""
    note: str | None = None
    context_hash: str | None = None
    text_hash: str | None = None
    model: str | None = None

    @property
    def by_hand(self) -> bool:
        """Somebody has corrected the text in the file, or written the whole entry."""
        return self.text_hash != fingerprint(self.text)

    @property
    def locked(self) -> bool:
        """The agent leaves it alone. A wish gives an approved line back to the agent, also if somebody has typed it into the file."""
        return self.by_hand or (self.status == APPROVED and self.fix is None)

    def written(self) -> dict[str, str]:
        return {each.name: getattr(self, each.name) for each in fields(self) if getattr(self, each.name) is not None}


@dataclass
class Line:
    """A line of the scene together with its translation."""

    place: Place
    node: Node
    entry: Entry | None

    @property
    def stale(self) -> bool:
        """The source text has changed since."""
        return self.entry is not None and self.entry.source != self.node.text

    @property
    def locked(self) -> bool:
        return self.entry is not None and self.entry.locked

    @property
    def open(self) -> bool:
        """The agent has to translate it."""
        return self.entry is None or (self.stale and not self.locked)

    @property
    def context_changed(self) -> bool:
        """Entries written by hand don't say what the context was."""
        return self.entry is not None and self.entry.context_hash not in (None, context_of(self.node))

    @property
    def flag(self) -> str | None:
        """Who corrects a flagged line by hand has settled it."""
        return self.entry.flag if self.entry and not self.entry.by_hand else None

    @property
    def fix(self) -> str | None:
        """Who then corrects the line by hand has done it."""
        return self.entry.fix if self.entry and not self.entry.by_hand else None


@dataclass
class Leftover:
    """A translation whose line doesn't exist any more."""

    scene: str
    id: str
    entry: Entry


class Translations:
    def __init__(self, project: Project, language: str) -> None:
        self.project = project
        self.language = language
        self.folder = project.root / FOLDER / language
        self.documents = {file.stem: Document.read(file, "translation") for file in sorted(self.folder.glob("*.json"))}
        self.lines: dict[str, Line] = {}
        self.leftovers: list[Leftover] = []
        self._home: dict[str, str] = {}
        """In which file a translation lies. It isn't the one of its scene if the line has moved."""
        self._touched: list[str] = []
        self._known = {scene: document.text for scene, document in self.documents.items()}
        """What each file says, as far as we know."""

        for place in project.places():
            if place.node:
                self.lines[project.full_id(place.id)] = Line(place, place.node, None)
        for scene, document in self.documents.items():
            if document.problems:
                continue
            for line_id, data in document.data["entries"].items():
                self._add(scene, line_id, Entry(**data))

    def _add(self, scene: str, line_id: str, entry: Entry) -> None:
        name = self.project.full_id(line_id)
        line = self.lines.get(name)
        if line is None:
            self.leftovers.append(Leftover(scene, line_id, entry))
        elif line.entry is None:
            line.entry, self._home[name] = entry, scene
        elif scene == line.place.scene.file.stem:
            # There twice, after an interruption or a merge in Git. The one in the right place counts
            self.leftovers.append(Leftover(self._home[name], line_id, line.entry))
            line.entry, self._home[name] = entry, scene
        else:
            self.leftovers.append(Leftover(scene, line_id, entry))

    def problems(self) -> list[Problem]:
        found = []
        for scene, document in self.documents.items():
            found += document.problems
            for field, expected in (("scene", scene), ("language", self.language)):
                said = document.data.get(field) if document.readable else expected
                if isinstance(said, str) and said != expected:
                    found.append(Problem("error", "wrong-file-name", f"`{field}` must be `{expected}`, as the file's place says", document.file, document.line(field)))
        return found

    def where(self, line: Line) -> tuple[Path, int | None]:
        """The file and line number of a translation on the disk."""
        document = self.documents[self._home[self.project.full_id(line.place.id)]]
        names = [name for name in document.data["entries"] if self.project.full_id(name) == self.project.full_id(line.place.id)]
        return document.file, document.line("entries", names[0])

    def of_scene(self, scene: str) -> dict[str, Line]:
        return {name: line for name, line in self.lines.items() if line.place.scene.file.stem == scene}

    def renamed(self) -> list[tuple[Leftover, Line]]:
        """Leftovers that most likely belong to a line with a new ID: the same source text, and only one of each."""
        missing = Counter(line.node.text for line in self.lines.values() if line.entry is None)
        left = Counter(leftover.entry.source for leftover in self.leftovers)
        new = {line.node.text: line for line in self.lines.values() if line.entry is None}
        return [(each, new[each.entry.source]) for each in self.leftovers if left[each.entry.source] == 1 and missing[each.entry.source] == 1]

    def put(self, line: Line, entry: Entry) -> None:
        line.entry = entry
        self._touch(line.place.scene.file.stem)

    def drop(self, leftover: Leftover) -> None:
        self.leftovers.remove(leftover)
        self._touch(leftover.scene)

    def _touch(self, scene: str) -> None:
        if scene not in self._touched:
            self._touched.append(scene)

    def save(self) -> list[Path]:
        """Writes the files in which something has changed, and no others. Translations move along with their lines."""
        for scene in self._touched:
            for name, line in self.of_scene(scene).items():
                if line.entry and self._home.get(name, scene) != scene:
                    self._touch(self._home[name])       # also lengthens this loop
                self._home[name] = scene
        written = []
        for scene in self._touched:
            own = self.of_scene(scene)
            entries = {line.place.id: line.entry.written() for line in own.values() if line.entry}
            # A line that lies here but belongs elsewhere stays, until its own scene is written
            entries |= {line.place.id: line.entry.written() for name, line in self.lines.items()
                        if line.entry and name not in own and self._home.get(name) == scene}
            entries |= {each.id: each.entry.written() for each in self.leftovers if each.scene == scene and each.id not in entries}
            if self._write(scene, entries):
                written.append(self.folder / f"{scene}.json")
        self._touched = []
        return written

    def _write(self, scene: str, entries: dict[str, dict[str, str]]) -> bool:
        file = self.folder / f"{scene}.json"
        if (file.read_text(encoding="utf-8-sig") if file.exists() else None) != self._known.get(scene):
            raise Changed(file)
        if not entries:
            file.unlink(missing_ok=True)
            return self._known.pop(scene, None) is not None
        text = json.dumps({
            "$schema": "../../schemas/translation.schema.json", "schema_version": 1, "scene": scene, "language": self.language, "entries": entries,
        }, indent=2, ensure_ascii=False) + "\n"
        if self._known.get(scene) == text:
            return False
        write_text(file, text)
        self._known[scene] = text
        return True
