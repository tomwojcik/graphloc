"""The files for Unreal: the source texts as String Tables, and a .po file for each language.

How Unreal reads them was looked up in the source of 5.9 (StringTableCore.cpp, PortableObjectFormatDOM.cpp, PortableObjectPipeline.cpp).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from graphloc.files import line_at
from graphloc.project import Problem, Project
from graphloc.schema import suggest
from graphloc.translations import FOLDER, Translations

_OURS = "X-Generator: graphloc"
_HEADER = f'''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"
"Language: {{language}}\\n"
"{_OURS}\\n"
'''
_USED = re.compile(r'\bLOCTABLE\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)')
_LOADED = re.compile(r'\bLOCTABLE_FROMFILE_GAME\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)')
_STRING = r'"(?:[^"\\]|\\.)*"'
_PLAIN = re.compile(rf'\b(?:NSLOCTEXT\(\s*"([^"]*)"\s*,|LOCTEXT\()\s*"([^"]+)"\s*,\s*({_STRING}(?:\s*{_STRING})*)\s*\)')
_NAMESPACE = re.compile(r'^\s*#\s*define\s+LOCTEXT_NAMESPACE\s+"([^"]*)"', re.M)
_SIGN = re.compile(r"\\(?:u([0-9a-fA-F]{4})|(.))")


@dataclass
class Language:
    """How many lines the player reads in it. For the others, Unreal shows the source text."""

    ready: int = 0
    missing: int = 0
    stale: int = 0


@dataclass
class Export:
    files: dict[Path, str] = field(default_factory=dict)
    """What each file has to say."""
    languages: dict[str, Language] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    """Why it can't be written."""

    def changed(self) -> list[Path]:
        """Git may have turned the ends of lines into Windows' own. That is no change."""
        return [file for file, text in self.files.items() if not file.is_file() or file.read_text(encoding="utf-8-sig") != text]


def export(project: Project) -> Export:
    result = Export()
    where = project.setting("unreal")
    if folder := where.get("string_tables"):
        for namespace, rows in _tables(project).items():
            result.files[project.root / folder / f"{namespace}.csv"] = "Key,SourceString\n" + "".join(rows)
    for language in project.setting("languages"):
        translations = Translations(project, language)
        text, result.languages[language] = _po(translations)
        result.problems += _backslashes(translations)
        if pattern := where.get("po"):
            file = project.root / pattern.replace("{lang}", language)
            if file.is_file() and _OURS not in file.read_text(encoding="utf-8-sig", errors="replace"):
                result.problems.append(Problem(
                    "error", "foreign-file", "wasn't written by graphloc, so it may hold translations that the graph doesn't have. "
                    "Move it away, or name another path in `unreal.po`", file,
                ))
            elif file.is_file() or result.languages[language].ready:
                result.files[file] = text
    for place in project.places():
        if place.node and "\\" in place.node.text + place.id:
            result.problems.append(Problem("error", "backslash", _NO_BACKSLASH, place.scene.file, place.line, place.id))
    return result


_NO_BACKSLASH = "has a backslash, and Unreal's files can't carry one reliably. For a line break, write a real one: `\\n` in JSON"


def _tables(project: Project) -> dict[str, list[str]]:
    """The rows of each namespace, in the order of the scenes."""
    found: dict[str, list[str]] = {}
    for place in project.places():
        if place.node:
            namespace, key = project.full_id(place.id).split("/")
            found.setdefault(namespace, []).append(f"{_cell(key)},{_cell(place.node.text)}\n")
    return found


def _cell(text: str) -> str:
    return '"' + _escaped(text).replace('"', '""') + '"'


def _escaped(text: str) -> str:
    return text.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")


def _po(translations: Translations) -> tuple[str, Language]:
    """Unreal takes a translation only if it belongs to the present source text, so the others stay out."""
    entries, counted = [_HEADER.format(language=translations.language)], Language()
    for name, line in translations.lines.items():
        if line.entry is None:
            counted.missing += 1
        elif line.stale:
            counted.stale += 1
        else:
            counted.ready += 1
            namespace, key = (part.replace(",", "\\\\,") for part in name.split("/"))
            context, source, text = (_escaped(each).replace('"', '\\"') for each in (f"{namespace},{key}", line.node.text, line.entry.text))
            entries.append(f'msgctxt "{context}"\nmsgid "{source}"\nmsgstr "{text}"\n')
    return "\n".join(entries), counted


def _backslashes(translations: Translations) -> Iterator[Problem]:
    for line in translations.lines.values():
        if line.entry and not line.stale and "\\" in line.entry.text:
            file = translations.project.root / FOLDER / translations.language / line.place.scene.file.name
            yield Problem("error", "backslash", _NO_BACKSLASH, file, id=line.node.id)


@dataclass
class Code:
    """What the game's C++ says about the lines."""

    problems: list[Problem] = field(default_factory=list)
    plain: list[str] = field(default_factory=list)
    """Lines whose text is still in the code. The .po works for them, too, as long as it is the same text."""
    unused: list[str] = field(default_factory=list)
    """Lines that it never names. It may put their keys together while it runs."""


def look_at_code(project: Project) -> Code:
    """A wrong key compiles without a word, and the player reads `MISSING STRING TABLE ENTRY`."""
    result = Code()
    where = project.setting("unreal")
    if not where.get("code"):
        return result
    folder = project.root / where["code"]
    if not folder.is_dir():
        result.problems.append(Problem("error", "no-code", "isn't a folder. See `unreal.code` in the settings", folder))
        return result
    texts = {file: file.read_text(encoding="utf-8-sig", errors="replace") for file in sorted(folder.rglob("*")) if file.suffix in (".cpp", ".h", ".inl")}
    loaded = {match[1]: (match[2], match[3]) for text in texts.values() for match in _LOADED.finditer(text)}
    lines = {project.full_id(place.id): place.node for place in project.places() if place.node}
    namespaces = {name.split("/")[0] for name in lines}

    used, plain = set(), set()
    for file, text in texts.items():
        for match in _USED.finditer(text):
            namespace = loaded.get(match[1], (match[1], ""))[0]
            name = f"{namespace}/{match[2]}"
            used.add(name)
            if namespace in namespaces and name not in lines:
                others = [each.split("/")[1] for each in lines if each.startswith(namespace + "/")]
                result.problems.append(Problem(
                    "error", "wrong-key", f"names `{match[2]}`, which isn't in the graph{suggest(match[2], others)}", file, line_at(text, match.start()),
                ))
        for name, says, start in _plain_texts(text):
            if name in lines:
                plain.add(name)
                if says != lines[name].text:
                    result.problems.append(Problem(
                        "error", "other-text", f"says {says!r}, but the graph says {lines[name].text!r}. The player reads what is here, and no translation. "
                        "Make them the same, or take the text out of the code with LOCTABLE", file, line_at(text, start), lines[name].id,
                    ))
    if tables := where.get("string_tables"):
        by_table, by_text = ({name.split("/")[0] for name in names} for names in (used, plain))
        needed = sorted(namespace for namespace in namespaces if namespace in by_table or namespace not in by_text)
        result.problems += _tables_not_loaded((project.root / tables).resolve().as_posix(), needed, set(loaded.values()), folder)
    result.plain = [node.id for name, node in lines.items() if name in plain]
    result.unused = [node.id for name, node in lines.items() if name not in used | plain]
    return result


def _plain_texts(code: str) -> Iterator[tuple[str, str, int]]:
    """Every LOCTEXT and NSLOCTEXT: namespace and key, what it says, and where."""
    defined = [(match.start(), match[1]) for match in _NAMESPACE.finditer(code)]
    for match in _PLAIN.finditer(code):
        namespace = match[1] or next((name for start, name in reversed(defined) if start < match.start()), "")
        yield f"{namespace}/{match[2]}", "".join(_SIGN.sub(_sign, part[1:-1]) for part in re.findall(_STRING, match[3])), match.start()


def _sign(match: re.Match[str]) -> str:
    return chr(int(match[1], 16)) if match[1] else {"n": "\n", "t": "\t", "r": "\r"}.get(match[2], match[2])


def _tables_not_loaded(tables: str, namespaces: list[str], loaded: set[tuple[str, str]], code: Path) -> Iterator[Problem]:
    if namespaces and "/Content/" not in tables + "/":
        yield Problem("error", "outside-content", "isn't below the game's folder `Content`, and Unreal finds String Tables only there. "
                                                  "Change `unreal.string_tables`, such as to `../Content/Words`", Path(tables))
        return
    for namespace in namespaces:
        table = f"{tables}/{namespace}.csv"
        if not any(its_namespace == namespace and table.endswith("/" + path) for its_namespace, path in loaded):
            yield Problem(
                "error", "table-not-loaded", f"never loads `{namespace}.csv`. At the start of the module's StartupModule: "
                f'LOCTABLE_FROMFILE_GAME("{namespace}", "{namespace}", "{table.rpartition("/Content/")[2]}");', code,
            )
