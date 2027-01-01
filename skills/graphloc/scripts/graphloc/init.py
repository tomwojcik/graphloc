"""Creates a new project with a small example."""

from __future__ import annotations

from pathlib import Path

from graphloc import schema
from graphloc.files import write_text
from graphloc.project import SETTINGS

SAMPLE = Path(__file__).parent / "sample"


def init(root: Path) -> list[tuple[Path, str]]:
    """Returns every file with what happened to it: created, updated or kept. Nothing that somebody has written is ever replaced."""
    is_new = not (root / SETTINGS).exists()
    done = []
    for file in sorted(schema.FOLDER.glob("*.json")):
        # These belong to the tool, so a newer version brings its own
        done.append(_put(file, root / "schemas" / file.name, replace=True))
    done.append(_put(SAMPLE / "gitignore", root / ".gitignore"))
    done.append(_put(SAMPLE / "gitattributes", root / ".gitattributes"))
    done.append(_put(SAMPLE / SETTINGS, root / SETTINGS))
    if is_new:
        for file in sorted((SAMPLE / "scenes").glob("*.json")):
            done.append(_put(file, root / "scenes" / file.name))
    return done


def _put(source: Path, target: Path, replace: bool = False) -> tuple[Path, str]:
    text = source.read_text(encoding="utf-8")
    exists = target.exists()
    if exists and (not replace or target.read_text(encoding="utf-8") == text):
        return target, "kept"
    write_text(target, text)
    return target, "updated" if exists else "created"
