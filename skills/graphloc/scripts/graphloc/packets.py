"""Packs the next piece of work for the agent: a few lines, and everything one has to know to translate them."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graphloc.files import Unreadable, read_json, write_text
from graphloc.judge import mentions
from graphloc.order import reading_order
from graphloc.project import Project
from graphloc.tokens import plural_forms, read
from graphloc.translations import TRANSLATED, Line, Translations, fingerprint

TRANSLATE, CONTEXT, REVIEW, REDO = "translate", "context", "review", "redo"
WORK = "work"

Json = dict[str, Any]


@dataclass(frozen=True)
class Packet:
    data: Json
    remaining: int
    """Lines of the same kind that aren't in it."""

    @property
    def asked(self) -> list[str]:
        return [line["id"] for line in self.data["lines"] if is_asked(line)]


def is_asked(line: Json) -> bool:
    return line.get("translate") is True or line.get("review") is True


def packet_file(project: Project, language: str) -> Path:
    return project.root / WORK / language / "packet.json"


def answer_file(project: Project, language: str) -> Path:
    return project.root / WORK / language / "answer.json"


def asks(task: str, translations: Translations) -> Callable[[Line], bool]:
    """Which lines belong to a task."""
    if task == CONTEXT:
        return lambda line: line.context_changed and not line.open and not line.locked
    # Who renames a line wouldn't want it translated again. `clean` takes the translation along
    renamed = {id(line) for _, line in translations.renamed()}
    if task == TRANSLATE:
        return lambda line: (line.open or line.fix is not None) and id(line) not in renamed
    unfinished = {line.place.scene.file for line in translations.lines.values() if (line.open or line.fix) and id(line) not in renamed}
    return lambda line: (
        line.entry is not None and line.entry.status == TRANSLATED and not line.locked and line.place.scene.file not in unfinished
    )


def build(
    translations: Translations, task: str, scene: str | None = None, size: int = 40, around: int = 5, redo: Collection[str] = (),
) -> Packet | None:
    """The first lines that need work, or nothing. It depends only on the files, so after an interruption it simply goes on.

    `redo` names the lines for the task of that name, all from one scene.
    """
    if task == REDO:
        waiting, size = set(redo), len(redo)
    else:
        wanted = asks(task, translations)
        waiting = {name for name, line in translations.lines.items() if wanted(line) and scene in (None, line.place.scene.file.stem)}
    for document in translations.project.scenes:
        own = translations.of_scene(document.file.stem)
        if waiting & own.keys():
            return _Builder(translations, task, document.data, own, waiting).build(size, around)
    return None


class _Builder:
    def __init__(self, translations: Translations, task: str, scene: Json, own: dict[str, Line], waiting: set[str]) -> None:
        self.project, self.translations, self.task, self.scene, self.own, self.waiting = translations.project, translations, task, scene, own, waiting
        self.renamed = {id(line): leftover for leftover, line in translations.renamed()}
        full_id = self.project.full_id
        self.next = {name: [full_id(target) for target in line.node.next] for name, line in translations.lines.items()}
        self.after: dict[str, list[str]] = {name: [] for name in translations.lines}
        for name, targets in self.next.items():
            for target in targets:
                self.after[target].append(name)
        inside = {name: [target for target in self.next[name] if target in own] for name in own}
        self.starts = {full_id(name) for name in scene.get("start", ())}
        self.order, self.returns = reading_order(inside, map(full_id, scene.get("start", ())))

    def build(self, size: int, around: int) -> Packet:
        place = {name: index for index, name in enumerate(self.order)}
        asked = self._cut([name for name in self.order if name in self.waiting], size, place)
        beside = {name for each in asked for name in (*self.after[each], *self.next[each])}
        shown = set(self.order)
        if len(self.order) > size + 2 * around:
            near = {self.order[index] for each in asked for index in range(max(0, place[each] - around), min(len(self.order), place[each] + around + 1))}
            shown = near | (beside & self.own.keys())
        lines = [self._line(name, name in asked, shown | beside) for name in self.order if name in shown]
        elsewhere = [self._line(name, False, shown) | {"scene": self.translations.lines[name].place.scene.file.stem}
                     for name in self.translations.lines if name in beside and name not in self.own]
        data = self._frame(asked, [self.translations.lines[name] for name in self.translations.lines if name in shown | beside])
        data |= {"lines": lines} | ({"other_scenes": elsewhere} if elsewhere else {})
        return Packet({"packet": fingerprint(json.dumps(data, ensure_ascii=False))} | data, len(self.waiting) - len(asked))

    def _cut(self, names: list[str], size: int, place: dict[str, int]) -> list[str]:
        """Not in the middle of a conversation if there is a better point: where the fewest links go across."""
        if len(names) <= size:
            return names
        links = [(place[name], place[target]) for name in self.own for target in self.next[name] if target in self.own]

        def across(count: int) -> int:
            border = place[names[count]]
            return sum(start < border <= end for start, end in links)

        return names[:min(range(size, size // 2, -1), key=across)]

    def _frame(self, asked: list[str], lines: list[Line]) -> Json:
        settings, project = self.project.settings.data, self.project
        language = self.translations.language
        about = project.setting("languages")[language]
        people = [who for who in project.setting("characters") if any(who in (line.node.speaker, line.node.listener) for line in lines)]
        flags = {flag for line in lines for flag in line.node.requires}
        texts = [line.node.text for line in lines]
        names = {name for text in texts for name in read(text).names()}
        forms = plural_forms(language)
        data: Json = {
            "task": self.task,
            "language": language,
            "source_language": settings["source_language"],
            "brief": settings["brief"],
            "style": about.get("style"),
            "back_translation": about.get("back_translation", True),
            "scene": {"id": self.scene["id"], "about": self.scene["scene"]},
            "characters": {who: self._character(who, people) for who in people},
            "flags": {flag: meaning for flag, meaning in project.setting("flags").items() if flag in flags},
            "glossary": [
                {"term": term["term"], "note": term.get("note"), "translation": term.get("translations", {}).get(language)}
                for term in settings.get("glossary", []) if any(mentions(text, term["term"]) for text in texts)
            ],
            "placeholders": {
                name: about for name, about in project.setting("placeholders").items() if name in names or about.get("only_in_translation")
            },
            "plural_forms": list(forms) if len(forms) > 1 and any("|plural(" in self.own[name].node.text for name in asked) else None,
        }
        data["glossary"] = [_filled(term) for term in data["glossary"]]
        return _filled(data)

    def _character(self, who: str, people: list[str]) -> Json:
        about: Json = dict(self.project.setting("characters")[who])
        about["relationships"] = {other: what for other, what in about.get("relationships", {}).items() if other in people}
        return _filled(about)

    def _line(self, name: str, asked: bool, known: set[str]) -> Json:
        line = self.translations.lines[name]
        node, entry, old = line.node, line.entry, None if asked else self.renamed.get(id(line))
        onward = [target for target in self.next[name] if (name, target) not in self.returns]
        return _filled({
            "id": node.id,
            REVIEW if self.task == REVIEW else TRANSLATE: asked,
            "kind": None if node.kind == "line" else node.kind,
            "speaker": node.speaker,
            "listener": node.listener,
            "after": self._ids(self.after[name], known),
            "can_be_first": name in self.starts and bool(self.after[name]),
            "text": node.text,
            "old_text": entry.source if entry and line.stale else None,
            "translation": entry.text if entry else old.entry.text if old else None,
            "renamed_from": old.id if old else None,
            "locked": line.locked,
            "context": node.context,
            "requires": list(node.requires),
            "max_length": node.max_length,
            "back_translation": entry.back_translation if entry and asked and self.task == REVIEW else None,
            "note": entry.note if entry else None,
            "flag": line.flag,
            "fix": line.fix,
            "fixed": entry.fixed if entry and asked else None,
            "next": self._ids(onward, known),
            "returns_to": self._ids([target for target in self.next[name] if target not in onward], known),
        })

    def _ids(self, names: list[str], known: set[str]) -> list[str]:
        return [self.translations.lines[name].node.id for name in names if name in known]


def _filled(data: Json) -> Json:
    """Without what is empty or says nothing. `back_translation: false` does say something."""
    return {key: value for key, value in data.items() if value or (value is False and key == "back_translation")}


def write(project: Project, language: str, packet: Packet | None) -> None:
    """Replaces the packet, and takes away the answer to an older one, so that nobody hands it in again."""
    answer = answer_file(project, language)
    if packet is None:
        packet_file(project, language).unlink(missing_ok=True)
        answer.unlink(missing_ok=True)
        return
    write_text(packet_file(project, language), _compact(packet.data))
    try:
        answered = read_json(answer)[0]
    except Unreadable:
        return      # there is none, or one with a mistake that the agent may still mend
    if not isinstance(answered, dict) or answered.get("packet") != packet.data["packet"]:
        answer.unlink()


def _compact(data: Json) -> str:
    """Every line of dialogue on a row of its own. Spread out, a packet would be twice as long for the agent."""
    rows = []
    for name, value in data.items():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            inside = ",\n".join("    " + json.dumps(each, ensure_ascii=False) for each in value)
            rows.append(f"  {json.dumps(name)}: [\n{inside}\n  ]")
        else:
            rows.append(f"  {json.dumps(name)}: {json.dumps(value, ensure_ascii=False)}")
    return "{\n" + ",\n".join(rows) + "\n}\n"
