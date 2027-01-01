"""The command line. Exit codes: 0 fine, 1 problems found, 2 wrong use."""

from __future__ import annotations

import argparse
import io
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from graphloc import __version__
from graphloc.check import check
from graphloc.init import init
from graphloc.project import SETTINGS, find_root

FINE, PROBLEMS, WRONG_USE = 0, 1, 2


def main(arguments: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    options = _parser().parse_args(arguments)
    return int(options.run(options))


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the result as JSON")
    parser = argparse.ArgumentParser(prog="graphloc", description="Translates branching game dialogue together with an agent.")
    parser.add_argument("--version", action="version", version=f"graphloc {__version__}")
    commands = parser.add_subparsers(required=True, metavar="command")

    command = commands.add_parser("init", parents=[common], help="create a project with a small example")
    command.add_argument("folder", nargs="?", type=Path, default=Path("loc"), help="where (default: loc)")
    command.set_defaults(run=_init)

    command = commands.add_parser("check", parents=[common], help="find mistakes in the settings and scenes, change nothing")
    command.add_argument("--project", type=Path, help=f"the folder with {SETTINGS} (default: look for it from here)")
    command.set_defaults(run=_check)
    return parser


def _init(options: argparse.Namespace) -> int:
    if options.folder.exists() and not options.folder.is_dir():
        return _wrong_use(f"{options.folder} is a file, not a folder.", options)
    done = init(options.folder)
    if options.json:
        _print_json({"ok": True, "files": [{"file": _name(file), "result": result} for file, result in done]})
        return FINE
    for file, result in done:
        print(f"{result:8} {_name(file)}")
    print("\nNow run: graphloc check")
    return FINE


def _check(options: argparse.Namespace) -> int:
    root = find_root(Path.cwd()) if options.project is None else options.project
    if root is None or not (root / SETTINGS).is_file():
        place = "here or further up" if options.project is None else f"in {options.project}"
        return _wrong_use(f"There is no {SETTINGS} {place}. Create a project with: graphloc init", options)
    report = check(root)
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
            place = _name(each.file) + (f":{each.line}" if each.line else "")
            print(f"{each.level} {place}: {f'{each.id}: ' if each.id else ''}{each.message} [{each.code}]")
        for what in report.skipped:
            print(f"not checked: {what}")
        print(f"{_count(report.nodes, 'line')} in {_count(report.scenes, 'scene')}: "
              f"{_count(report.errors, 'error')}, {_count(report.warnings, 'warning')}")
    return PROBLEMS if report.errors else FINE


def _wrong_use(message: str, options: argparse.Namespace) -> int:
    if options.json:
        _print_json({"ok": False, "message": message})
    else:
        print(message, file=sys.stderr)
    return WRONG_USE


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
