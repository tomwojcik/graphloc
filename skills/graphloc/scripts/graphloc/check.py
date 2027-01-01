"""Finds what is wrong with a project, without changing it."""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from graphloc.judge import Judge
from graphloc.project import NARRATOR, Place, Problem, Project
from graphloc.schema import suggest
from graphloc.tokens import broken
from graphloc.translations import FOLDER, Translations


@dataclass
class Report:
    project: Project
    scenes: int = 0
    nodes: int = 0
    problems: list[Problem] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    """What couldn't be checked because of another error."""

    @property
    def errors(self) -> int:
        return sum(problem.level == "error" for problem in self.problems)

    @property
    def warnings(self) -> int:
        return len(self.problems) - self.errors


def check(root: Path, language: str | None = None) -> Report:
    """language: look only at the translations into this one, because nobody should wait for a mistake in another."""
    project = Project.read(root)
    places = project.places()
    report = Report(project, scenes=len(project.scenes), nodes=len(places))
    for document in (project.settings, *project.scenes):
        report.problems += document.problems

    _check_settings(project, report)
    _check_scene_files(project, report)
    _check_ids(project, places, report)
    if project.settings.readable:
        _check_names(project, places, report)
    else:
        report.skipped.append("speakers and flags, because graphloc.json can't be read")
    if all(scene.readable for scene in project.scenes):
        _check_links(project, places, report)
    else:
        report.skipped.append("links, because a scene can't be read")
    if flawed := sum(place.node is None for place in places):
        report.skipped.append(f"names and links in {flawed} of the lines, until their own errors are gone")
    if report.errors == 0:
        _look_for_unreachable(project, places, report)
        _look_for_unused(project, places, report)
        _look_at_placeholders(project, places, report)
        _check_translations(project, language, report)
    else:
        report.skipped.append("unreachable lines, unused names, placeholders and translations, until the errors are gone")

    report.problems.sort(key=lambda problem: (problem.level, problem.file != project.settings.file, problem.file.name, problem.line or 0))
    return report


def _check_settings(project: Project, report: Report) -> None:
    settings = project.settings

    def add(level: str, code: str, message: str, *path: str | int) -> None:
        report.problems.append(Problem(level, code, message, settings.file, settings.line(*path)))

    characters = project.setting("characters")
    if NARRATOR in characters:
        add("error", "reserved-name", f"`{NARRATOR}` exists already, so no character can have this name", "characters", NARRATOR)
    for key, character in characters.items():
        if not isinstance(character, dict):
            continue
        if "gender" not in character:
            add("warning", "no-gender", f"`{key}` has no gender. Many languages need it. If nobody knows it, write unknown", "characters", key)
        relationships = character.get("relationships")
        for other in relationships if isinstance(relationships, dict) else {}:
            if other not in characters:
                message = f"`{key}` has a relationship with `{other}`, who isn't in characters{suggest(other, list(characters))}"
                add("error", "unknown-character", message, "characters", key, "relationships", other)

    languages = project.setting("languages")
    source = settings.data.get("source_language") if settings.readable else None
    if isinstance(source, str) and source in languages:
        add("error", "source-is-target", f"`{source}` is the source language, so it can't be translated into", "languages", source)
    patterns = settings.data.get("patterns") if settings.readable else None
    for pattern in patterns if isinstance(patterns, list) else []:
        try:
            re.compile(pattern if isinstance(pattern, str) else "")
        except re.error as error:
            add("error", "bad-pattern", f"`{pattern}` isn't a regular expression: {error}", "patterns")
    glossary = settings.data.get("glossary") if settings.readable else None
    for term in glossary if isinstance(glossary, list) else []:
        translations = term.get("translations") if isinstance(term, dict) else None
        for language in translations if isinstance(translations, dict) else {}:
            if language not in languages:
                add("warning", "unknown-language", f"`{term.get('term')}` is translated into `{language}`, which isn't in languages", "glossary")


def _check_scene_files(project: Project, report: Report) -> None:
    if not project.scenes:
        report.problems.append(Problem("warning", "no-scenes", "has no scenes yet", project.root / "scenes"))
    for scene in project.scenes:
        name = scene.data.get("id") if scene.readable else None
        if isinstance(name, str) and name != scene.file.stem:
            message = f"the scene is called `{name}`, but the file {scene.file.name}. Both must be the same"
            report.problems.append(Problem("error", "wrong-file-name", message, scene.file, scene.line("id")))
    for file in sorted((project.root / "scenes").glob("*/**/*.json")):
        report.problems.append(Problem("warning", "ignored-file", "is ignored, because scenes can't be in folders of their own", file))


def _check_ids(project: Project, places: list[Place], report: Report) -> None:
    first: dict[str, Place] = {}
    for place in places:
        known = first.setdefault(project.full_id(place.id), place)
        if known is not place:
            message = f"the ID `{place.id}` is already used in {known.scene.file.name}, line {known.line}"
            report.problems.append(Problem("error", "duplicate-id", message, place.scene.file, place.line, place.id))


def _check_names(project: Project, places: list[Place], report: Report) -> None:
    characters, flags = list(project.setting("characters")), list(project.setting("flags"))
    for place in places:
        node = place.node
        if node is None:
            continue

        def add(code: str, message: str) -> None:
            report.problems.append(Problem("error", code, message, place.scene.file, place.line, place.id))

        if node.speaker is not None and node.speaker not in (*characters, NARRATOR):
            add("unknown-speaker", f"the speaker `{node.speaker}` isn't in characters{suggest(node.speaker, [*characters, NARRATOR])}")
        if node.listener is not None and node.listener not in characters:
            add("unknown-listener", f"the listener `{node.listener}` isn't in characters{suggest(node.listener, characters)}")
        for flag in node.requires:
            if flag not in flags:
                add("unknown-flag", f"the flag `{flag}` isn't in flags{suggest(flag, flags)}")


def _check_links(project: Project, places: list[Place], report: Report) -> None:
    known = {project.full_id(place.id) for place in places}
    names = [place.id for place in places]
    for place in places:
        for target in place.node.next if place.node else ():
            if project.full_id(target) not in known:
                message = f"leads to `{target}`, which doesn't exist{suggest(target, names)}"
                report.problems.append(Problem("error", "missing-node", message, place.scene.file, place.line, place.id))
    for scene in project.scenes:
        own = [place.id for place in places if place.scene is scene]
        start = scene.data.get("start")
        for target in start if isinstance(start, list) else []:
            if isinstance(target, str) and project.full_id(target) not in {project.full_id(each) for each in own}:
                message = f"starts with `{target}`, which isn't in this scene{suggest(target, own)}"
                report.problems.append(Problem("error", "missing-start", message, scene.file, scene.line("start")))


def _look_for_unreachable(project: Project, places: list[Place], report: Report) -> None:
    """Follows all links at once. Conversations may return to an earlier line, so every line is visited only once."""
    nodes = {project.full_id(place.id): place for place in places}
    led_to = {project.full_id(target) for place in places if place.node for target in place.node.next}
    waiting: deque[str] = deque()
    for name, place in nodes.items():
        start = place.scene.data.get("start")
        begins = name not in led_to if start is None else name in map(project.full_id, start)
        if begins or (place.node and place.node.kind == "ui"):
            waiting.append(name)
    reached = set(waiting)
    while waiting:
        place = nodes[waiting.popleft()]
        for target in map(project.full_id, place.node.next if place.node else ()):
            if target not in reached:
                reached.add(target)
                waiting.append(target)
    for name, place in nodes.items():
        if name not in reached:
            message = "no conversation ever gets here. Link to it, or add it to start"
            report.problems.append(Problem("warning", "unreachable", message, place.scene.file, place.line, place.id))


def _look_for_unused(project: Project, places: list[Place], report: Report) -> None:
    nodes = [place.node for place in places if place.node]
    people = {name for node in nodes for name in (node.speaker, node.listener)}
    flags = {flag for node in nodes for flag in node.requires}
    for group, code, used in (("characters", "unused-character", people), ("flags", "unused-flag", flags)):
        for name in project.setting(group):
            if name not in used:
                line = project.settings.line(group, name)
                report.problems.append(Problem("warning", code, f"no line uses `{name}`", project.settings.file, line))


def _look_at_placeholders(project: Project, places: list[Place], report: Report) -> None:
    for place in places:
        for message in broken(place.node.text, project.settings.data["source_language"]) if place.node else ():
            report.problems.append(Problem("warning", "broken-placeholder", message, place.scene.file, place.line, place.id))


def _check_translations(project: Project, language: str | None, report: Report) -> None:
    """Also finds what somebody has broken while correcting a text by hand."""
    languages = project.setting("languages")
    folders = sorted(each for each in (project.root / FOLDER).glob("*") if each.is_dir())
    for folder in folders:
        if folder.name not in languages:
            report.problems.append(Problem("warning", "unknown-language", "isn't in languages, so nobody uses it", folder))
        elif language in (None, folder.name):
            translations = Translations(project, folder.name)
            report.problems += translations.problems()
            judge = Judge(project, folder.name)
            for line in translations.lines.values():
                # If the source text has changed, the translation doesn't have to fit it
                for code, message in judge.rejections(line.node, line.entry.text) if line.entry and not line.stale else ():
                    file, number = translations.where(line)
                    report.problems.append(Problem("error", code, message, file, number, line.place.id))
