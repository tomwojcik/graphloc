"""The command line. Exit codes: 0 fine, 1 problems found, 2 wrong use, 3 nothing left to do."""

from __future__ import annotations

import argparse
import io
import json
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from graphloc import __version__, packets, upkeep
from graphloc.apply import Remark, Unusable, apply, language_of
from graphloc.check import Report, check
from graphloc.files import write_text
from graphloc.init import init
from graphloc.project import SETTINGS, Node, Problem, Project, find_root
from graphloc.proofread import serve
from graphloc.schema import suggest
from graphloc.translations import Changed, Line, Translations
from graphloc.unreal import export, look_at_code

FINE, PROBLEMS, WRONG_USE, NOTHING_LEFT = 0, 1, 2, 3


class Stop(Exception):
    """The command can't go on."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def main(arguments: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    options = parse(arguments)
    try:
        try:
            return int(options.run(options))
        except Changed as error:
            raise Stop(PROBLEMS, f"{error}.") from error
    except Stop as stop:
        if options.json:
            _print_json({"ok": False, "message": str(stop)})
        else:
            print(stop, file=sys.stderr)
        return stop.code


def parse(arguments: Sequence[str] | None) -> argparse.Namespace:
    """In `mark approved --lang pl <id>`, Python 3.11 doesn't see that the ID behind the option belongs to the command."""
    parser = _parser()
    options, rest = parser.parse_known_args(arguments)
    if rest and hasattr(options, "ids") and not any(each.startswith("-") for each in rest):
        options.ids, rest = [*options.ids, *rest], []
    if rest:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    return options


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the result as JSON")
    parser = argparse.ArgumentParser(prog="graphloc", description="Translates branching game dialogue together with an agent.")
    parser.add_argument("--version", action="version", version=f"graphloc {__version__}")
    commands = parser.add_subparsers(required=True, metavar="command")

    command = commands.add_parser("init", parents=[common], help="create a project with a small example")
    command.add_argument("folder", nargs="?", type=Path, default=Path("loc"), help="where (default: loc)")
    command.set_defaults(run=_init)

    common = argparse.ArgumentParser(add_help=False, parents=[common])
    common.add_argument("--project", type=Path, help=f"the folder with {SETTINGS} (default: look for it from here)")

    command = commands.add_parser("check", parents=[common], help="find mistakes in settings, scenes and translations, change nothing")
    command.set_defaults(run=_check)

    command = commands.add_parser("status", parents=[common], help="how far each language is, and what needs you")
    command.add_argument("--lang", help="only this language")
    command.set_defaults(run=_status)

    command = commands.add_parser("next", parents=[common], help="write the next packet of lines to translate")
    command.add_argument("--lang", required=True, help="the language, such as pl")
    command.add_argument("--scene", help="only this scene")
    task = command.add_mutually_exclusive_group()
    task.add_argument("--review", action="store_const", dest="task", const=packets.REVIEW, help="finished scenes, for a second look")
    task.add_argument("--context-changed", action="store_const", dest="task", const=packets.CONTEXT, help="lines whose notes have changed")
    task.add_argument("--redo", nargs="+", metavar="ID", help="exactly these lines of one scene, also if they are finished")
    command.add_argument("--lines", type=positive_number, default=40, help="at most so many lines to translate (default: 40)")
    command.add_argument("--around", type=int, default=5, help="so many lines before and after them, in long scenes (default: 5)")
    command.set_defaults(run=_next, task=packets.TRANSLATE)

    command = commands.add_parser("apply", parents=[common], help="check an answer and store its good lines")
    command.add_argument("file", type=Path, help="the answer")
    command.set_defaults(run=_apply)

    command = commands.add_parser("mark", parents=[common], help="approve lines, unlock them, or accept a changed context",
                                  description="approved: the text is right, and only you change it. unlocked: the agent may change it again. "
                                              "current: it also fits the source text and the notes as they are now.")
    command.add_argument("what", choices=upkeep.MARKS)
    command.add_argument("--lang", required=True, help="the language, such as pl")
    command.add_argument("--scene", help="every line of this scene")
    command.add_argument("ids", nargs="*", help="or these lines")
    command.set_defaults(run=_mark)

    command = commands.add_parser("proofread", parents=[common], help="open a page in the browser where a person reads and corrects",
                                  description="Every change on the page is saved at once. It runs only on this computer, until you press Ctrl+C or "
                                              "half an hour after the page was closed.")
    command.add_argument("--lang", help="begin with this language, or with the source language (default: the first one in languages)")
    command.add_argument("--scene", help="begin with this scene")
    command.add_argument("--port", type=int, default=0, help="always the same address (default: any that is free)")
    command.add_argument("--no-browser", action="store_true", help="only print the address")
    command.set_defaults(run=_proofread)

    command = commands.add_parser("clean", parents=[common], help="delete translations whose line is gone, and keep those of renamed lines")
    command.add_argument("--lang", help="only this language")
    command.set_defaults(run=_clean)

    command = commands.add_parser("export", parents=[common], help="write the files for Unreal: String Tables and .po")
    command.add_argument("--check", action="store_true", help="write nothing, only say whether they are up to date")
    command.set_defaults(run=_export)

    return parser


def positive_number(text: str) -> int:
    if (number := int(text)) < 1:
        raise ValueError
    return number


def _init(options: argparse.Namespace) -> int:
    if options.folder.exists() and not options.folder.is_dir():
        raise Stop(WRONG_USE, f"{options.folder} is a file, not a folder.")
    done = init(options.folder)
    if options.json:
        _print_json({"ok": True, "files": [{"file": _name(file), "result": result} for file, result in done]})
        return FINE
    for file, result in done:
        print(f"{result:8} {_name(file)}")
    print(f"\nNow run: {_command()} check")
    return FINE


def _command() -> str:
    """How this program was started, so that one can type it again."""
    started = Path(sys.argv[0])
    return f'{Path(sys.executable).stem} "{started.as_posix()}"' if started.suffix == ".py" else "graphloc"


def _root(options: argparse.Namespace) -> Path:
    root: Path | None = find_root(Path.cwd()) if options.project is None else options.project
    if root is None or not (root / SETTINGS).is_file():
        place = "here or further up" if options.project is None else f"in {options.project}"
        raise Stop(WRONG_USE, f"There is no {SETTINGS} {place}. Create a project with: graphloc init")
    return root


def _check(options: argparse.Namespace) -> int:
    report = check(_root(options))
    if options.json:
        problems = [
            {"level": each.level, "code": each.code, "file": _name(each.file), "line": each.line, "id": each.id, "message": each.message}
            for each in report.problems
        ]
        _print_json({
            "ok": report.errors == 0, "scenes": report.scenes, "nodes": report.nodes, "errors": report.errors, "warnings": report.warnings,
            "problems": problems, "not_checked": report.skipped,
        })
    else:
        for each in report.problems:
            print(_told(each))
        for what in report.skipped:
            print(f"not checked: {what}")
        print(f"{_count(report.nodes, 'line')} in {_count(report.scenes, 'scene')}: "
              f"{_count(report.errors, 'error')}, {_count(report.warnings, 'warning')}")
    return PROBLEMS if report.errors else FINE


def _told(problem: Problem) -> str:
    place = _name(problem.file) + (f":{problem.line}" if problem.line else "")
    return f"{problem.level} {place}: {f'{problem.id}: ' if problem.id else ''}{problem.message} [{problem.code}]"


def _sound(options: argparse.Namespace, language: str | None) -> Project:
    """The project, if nothing in it is broken. Only the files of this language count, or of all."""
    root = _root(options)
    report: Report = check(root, language)
    if language is not None and report.project.settings.readable:
        languages = list(report.project.setting("languages"))
        if language not in languages:
            raise Stop(WRONG_USE, f"`{language}` isn't in the languages of {SETTINGS}{suggest(language, languages)}")
    if report.errors:
        first = next(each for each in report.problems if each.level == "error")
        raise Stop(PROBLEMS, f"There are mistakes to mend first: {_count(report.errors, 'error')}. See: graphloc check\n{_told(first)}")
    return report.project


def _scene_or_stop(project: Project, scene: str | None) -> None:
    scenes = [document.file.stem for document in project.scenes]
    if scene is not None and scene not in scenes:
        raise Stop(WRONG_USE, f"There is no scene `{scene}`{suggest(scene, scenes)}")


def _lines_or_stop(translations: Translations, ids: Sequence[str]) -> list[Line]:
    full_id, lines = translations.project.full_id, translations.lines
    if unknown := [each for each in ids if full_id(each) not in lines]:
        raise Stop(WRONG_USE, f"There is no line `{unknown[0]}`{suggest(unknown[0], [line.node.id for line in lines.values()])}")
    return [lines[full_id(each)] for each in ids]


def _status(options: argparse.Namespace) -> int:
    project = _sound(options, options.lang)
    found = [upkeep.status(Translations(project, language)) for language in ([options.lang] if options.lang else project.setting("languages"))]
    if options.json:
        _print_json({"ok": True, "source_to_fix": [{"id": node.id, "why": node.fix} for node in _source_to_fix(project)], "languages": {
            each.language: {
                "lines": each.lines, "missing": each.missing, "stale": each.stale, "translated": each.translated, "reviewed": each.reviewed,
                "locked": each.locked,
                "flagged": [{"id": line.node.id, "why": line.flag} for line in each.flagged],
                "to_fix": [{"id": line.node.id, "why": line.fix} for line in each.to_fix],
                "fixed": [line.node.id for line in each.fixed],
                "locked_but_source_changed": [line.node.id for line in each.locked_stale],
                "context_changed": [line.node.id for line in each.context_changed],
                "renamed": [{"from": leftover.id, "to": line.node.id} for leftover, line in each.renamed],
                "leftovers": [{"id": leftover.id, "scene": leftover.scene} for leftover in each.leftovers],
            } for each in found
        }})
        return FINE
    for node in _source_to_fix(project):
        print(f"{project.settings.data['source_language']}: change {node.id}: {_row(node.fix or '')}")
    for each in found:
        done = each.lines - each.missing - each.stale - len(each.locked_stale)
        print(f"{each.language}: {done} of {_count(each.lines, 'line')} up to date. {each.missing} missing, {each.stale} out of date, "
              f"{each.translated} without a second look, {each.reviewed} reviewed, {each.locked} locked")
        for line in each.flagged:
            print(f"  look at {line.node.id}: {line.flag}")
        for line in each.to_fix:
            print(f"  change {line.node.id}: {_row(line.fix or '')}")
        _print_some("changed as asked, for a person to look at", [line.node.id for line in each.fixed])
        for line in each.locked_stale:
            old = line.entry.source if line.entry else ""
            print(f"  locked, but its source text has changed: {line.node.id}: {_short(old)} -> {_short(line.node.text)}")
        _print_some("the notes have changed", [line.node.id for line in each.context_changed])
        for leftover, line in each.renamed:
            print(f"  renamed? {leftover.id} -> {line.node.id}. `clean` takes the translation along")
        _print_some("left over, `clean` deletes them", [leftover.id for leftover in each.leftovers])
    return FINE


def _source_to_fix(project: Project) -> list[Node]:
    return [place.node for place in project.places() if place.node and place.node.fix]


def _next(options: argparse.Namespace) -> int:
    project = _sound(options, options.lang)
    _scene_or_stop(project, options.scene)
    translations = Translations(project, options.lang)
    redo = {project.full_id(line.node.id): line for line in _lines_or_stop(translations, options.redo or [])}
    if redo:
        options.task = packets.REDO
        if locked := [line.node.id for line in redo.values() if line.locked]:
            raise Stop(PROBLEMS, f"`{locked[0]}` is approved or was corrected by hand. Only the user decides about that: graphloc mark unlocked")
        if len({line.place.scene.file for line in redo.values()}) > 1:
            raise Stop(WRONG_USE, "These lines are in more than one scene. Name those of one scene at a time.")
    packet = packets.build(translations, options.task, options.scene, options.lines, max(0, options.around), redo)
    packets.write(project, options.lang, packet)
    notes = _notes(translations, options.task)
    if packet is None:
        if options.json:
            _print_json({"ok": True, "packet": None, "notes": notes})
        else:
            print(f"Nothing left to {'review' if options.task == packets.REVIEW else 'translate'} for {options.lang}.")
            for note in notes:
                print(note)
        return NOTHING_LEFT
    file, answer = _name(packets.packet_file(project, options.lang)), _name(packets.answer_file(project, options.lang))
    scene, asked = packet.data["scene"]["id"], len(packet.asked)
    if options.json:
        _print_json({
            "ok": True, "packet": file, "answer": answer, "task": options.task, "scene": scene, "lines": asked, "remaining": packet.remaining,
            "notes": notes,
        })
    else:
        print(f"{_count(asked, 'line')} of {scene} for {options.lang}, and {packet.remaining} more after that.")
        print(f"Packet: {file}\nWrite the answer to: {answer}")
    return FINE


def _notes(translations: Translations, task: str) -> list[str]:
    """What `next` leaves out, and why."""
    found = upkeep.status(translations)
    notes = []
    if found.renamed:
        notes.append(f"Left out, because only the ID seems to be new: {_count(len(found.renamed), 'line')}. `graphloc clean` takes the translations along.")
    if found.locked_stale:
        notes.append(f"Left out, because locked, although the source text has changed: {_count(len(found.locked_stale), 'line')}. See: graphloc status")
    if found.context_changed and task != packets.CONTEXT:
        notes.append(f"Only the notes have changed: {_count(len(found.context_changed), 'line')}. To look at them again: next --context-changed")
    if task == packets.REVIEW and (still_open := found.missing + found.stale - len(found.renamed)):
        notes.append(f"Scenes with open lines aren't reviewed yet. Still open: {_count(still_open, 'line')}.")
    return notes


def _row(text: str) -> str:
    """A text on one row, also if it has several."""
    return text.replace("\n", "\\n")


def _apply(options: argparse.Namespace) -> int:
    try:
        answer, language = language_of(options.file)
        project = _sound(options, language)
        result = apply(answer, Translations(project, language))
    except Unusable as error:
        raise Stop(PROBLEMS, str(error)) from error
    if options.json:
        def listed(remarks: list[Remark]) -> list[dict[str, str]]:
            return [{"id": each.id, "code": each.code, "message": each.message} for each in remarks]

        _print_json({
            "ok": result.complete, "language": language, "scene": result.scene, "stored": result.stored, "kept": result.kept,
            "changed": [{"id": line_id, "old": old, "new": new} for line_id, old, new in result.changed],
            "rejected": listed(result.rejected), "missing": result.missing, "flagged": listed(result.flagged), "warnings": listed(result.warnings),
        })
        return FINE if result.complete else PROBLEMS
    for each in result.rejected:
        print(f"rejected {each.id}: {each.message} [{each.code}]")
    for line_id in result.missing:
        print(f"missing {line_id}: isn't in the answer")
    for line_id, old, new in result.changed:
        print(f"changed {line_id}: {_row(old)} -> {_row(new)}")
    for each in result.warnings:
        print(f"warning {each.id}: {each.message} [{each.code}]")
    for each in result.flagged:
        print(f"flagged {each.id}: {each.message}")
        if each.code == "branch-conflict":
            print("        One line for each branch would solve it. That is a change in the scene, so a person decides.")
    print(f"{result.scene} for {language}: {len(result.stored)} stored, {len(result.kept)} kept, {len(result.rejected)} rejected, "
          f"{len(result.missing)} missing")
    return FINE if result.complete else PROBLEMS


def _mark(options: argparse.Namespace) -> int:
    if bool(options.ids) == bool(options.scene):
        raise Stop(WRONG_USE, "Name either lines or a --scene.")
    project = _sound(options, options.lang)
    _scene_or_stop(project, options.scene)
    translations = Translations(project, options.lang)
    if options.scene:
        lines: list[Line] = [line for line in translations.of_scene(options.scene).values() if line.entry]
    else:
        lines = _lines_or_stop(translations, options.ids)
    done, refused = upkeep.mark(translations, options.what, lines)
    if options.json:
        _print_json({
            "ok": not refused, "changed": [line.node.id for line in done],
            "refused": [{"id": line.node.id, "message": why} for line, why in refused],
        })
    else:
        for line, why in refused:
            print(f"not marked {line.node.id}: {why}")
        print(f"{_count(len(done), 'line')} marked as {options.what}")
    return PROBLEMS if refused else FINE


def _proofread(options: argparse.Namespace) -> int:
    project = _sound(options, None)
    source, languages = project.settings.data["source_language"], list(project.setting("languages"))
    language = options.lang or (languages[0] if languages else source)
    if language not in (source, *languages):
        raise Stop(WRONG_USE, f"`{language}` isn't in the languages of {SETTINGS}{suggest(language, languages)}")
    _scene_or_stop(project, options.scene)
    try:
        server = serve(project.root, options.port)
    except OSError as error:
        raise Stop(PROBLEMS, f"Port {options.port} can't be used: {error.strerror or error}. Leave out --port to take a free one.") from error
    address = f"http://127.0.0.1:{server.server_address[1]}/#{language}" + (f"/{options.scene}" if options.scene else "")
    if options.json:
        print(json.dumps({"ok": True, "address": address}), flush=True)
    else:
        print(f"{address}\nEvery change there is saved at once. To end it: Ctrl+C, or close the page and wait half an hour.", flush=True)
    if not options.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    done = server.desk.done
    if options.json:
        print(json.dumps({name: [{"language": where, "id": line_id} for where, line_id in sorted(lines)]
                          for name, lines in (("corrected", done.corrected), ("approved", done.approved), ("to_fix", done.asked))}))
    else:
        print(f"Corrected: {_count(len(done.corrected), 'line')}. Approved: {_count(len(done.approved), 'line')}. Left for the agent: {_count(len(done.asked), 'note')}.")
        if done.corrected and project.setting("unreal"):
            print("The game shows the corrections after `export`.")
    return FINE


def _clean(options: argparse.Namespace) -> int:
    project = _sound(options, options.lang)
    results = {}
    for language in [options.lang] if options.lang else project.setting("languages"):
        results[language] = upkeep.clean(Translations(project, language))
    if options.json:
        _print_json({"ok": True, "languages": {language: {
            "renamed": [{"from": leftover.id, "to": line.node.id} for leftover, line in renamed],
            "deleted": [{"id": each.id, "scene": each.scene, "text": each.entry.text} for each in deleted],
        } for language, (renamed, deleted) in results.items()}})
        return FINE
    for language, (renamed, deleted) in results.items():
        for leftover, line in renamed:
            print(f"{language} renamed {leftover.id} -> {line.node.id}")
        for each in deleted:
            print(f"{language} deleted {each.id}: {_short(each.entry.text)}")
        if not renamed and not deleted:
            print(f"{language}: nothing to clean")
    return FINE


def _export(options: argparse.Namespace) -> int:
    project = _sound(options, None)
    where = project.setting("unreal")
    if not where.get("po") and not where.get("string_tables"):
        raise Stop(WRONG_USE, f"{SETTINGS} doesn't say where the files go. Set `po` and `string_tables` in `unreal`.")
    result, code = export(project), look_at_code(project)
    changed = [] if result.problems else result.changed()
    if not options.check:
        for file in changed:
            write_text(file, result.files[file])
    problems = result.problems + code.problems
    fine = not problems and not (options.check and changed)
    if options.json:
        _print_json({
            "ok": fine, "written" if not options.check else "outdated": [_name(file) for file in changed],
            "languages": {language: {"ready": each.ready, "missing": each.missing, "stale": each.stale} for language, each in result.languages.items()},
            "problems": [{"code": each.code, "file": _name(each.file), "line": each.line, "id": each.id, "message": each.message} for each in problems],
            "text_still_in_code": code.plain, "not_in_code": code.unused,
        })
        return FINE if fine else PROBLEMS
    if result.problems:
        for problem in problems:
            print(_told(problem))
        print("Nothing was written.")
        return PROBLEMS
    for file in result.files:
        print(f"{('outdated' if options.check else 'written') if file in changed else 'the same':8} {_name(file)}")
    for language, each in result.languages.items():
        rest = each.missing + each.stale
        print(f"{language}: {_count(each.ready, 'line')}" + (
            f". The player reads the source text of {rest} more: {each.missing} missing, {each.stale} out of date" if rest else ""))
    if code.plain:
        print(f"  {_count(len(code.plain), 'line')} with the text in the code, as LOCTEXT. That works as long as both say the same")
    _print_some("not named in the code", code.unused)
    if code.problems:
        print("\nThe files are right, but the game's code doesn't fit them yet:")
        for problem in code.problems:
            print(_told(problem))
    elif changed and not options.check:
        print("\nUnreal has to read these files in before the game shows them: gather, import, compile. See references/unreal.md")
    return FINE if fine else PROBLEMS


def _print_some(what: str, ids: list[str]) -> None:
    if ids:
        print(f"  {what}: {', '.join(ids[:10])}{f' and {len(ids) - 10} more' if len(ids) > 10 else ''}")


def _short(text: str) -> str:
    text = " ".join(text.split())
    return f'"{text if len(text) <= 60 else text[:57] + "..."}"'


def _print_json(result: dict[str, Any]) -> None:
    """Only ASCII, because Windows' consoles may garble everything else on its way to another program."""
    print(json.dumps(result, indent=2))


def _name(file: Path) -> str:
    """As short as possible from here, and the same on every system."""
    try:
        return file.resolve().relative_to(Path.cwd()).as_posix()
    except ValueError:
        return file.as_posix()


def _count(number: int, what: str) -> str:
    return f"{number} {what}{'' if number == 1 else 's'}"
