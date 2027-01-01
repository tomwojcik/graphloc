"""Reads what the game fills in or uses inside a text, and compares it with the translation.

{Name} and {Count}|plural(one=day,other=days) follow Unreal's rules (TextFormatter.cpp). A mistake in them isn't an error there: the player sees
the code. Besides them: tags such as <b> or <Style>...</>, %s, and line breaks.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

ALL_FORMS = ("zero", "one", "two", "few", "many", "other")
_MODIFIERS = ("plural", "ordinal", "gender", "hpp")
_TAG = re.compile(r"</?[A-Za-z][^<>]*>|</>")
_PRINTF = re.compile(r"%(?:\d+\$)?[-+0#]*\d*(?:\.\d+)?[sdifuxXcg]")
_LINE_BREAK = re.compile(r"\r?\n|\\n")
_START_OF_MODIFIER = re.compile(r"\|(\w+)\(")

# Which forms a language needs for whole numbers, from Unicode's plural rules. What isn't here only needs `other`, and the rest isn't checked
_FORMS = {
    "other": "ja ko zh vi th id ms my lo",
    "one other": "en de nl sv da nb nn no fi et hu el tr bg es it pt fr ca gl eu hi bn fa ur ka kk az sq mk is af sw ta te",
    "one few other": "cs sk lt ro hr sr bs",
    "one few many other": "pl ru uk be",
    "zero one other": "lv",
    "one two other": "he",
    "one two few other": "sl",
    "one two few many other": "ga",
    "zero one two few many other": "ar cy",
}
_NEEDED = {language: tuple(forms.split()) for forms, languages in _FORMS.items() for language in languages.split()}


def plural_forms(language: str) -> tuple[str, ...]:
    return _NEEDED.get(language.split("-")[0], ("other",))


@dataclass(frozen=True)
class Changed:
    """A placeholder with forms to choose from: {Name}|gender(he,she)."""

    name: str
    modifier: str
    forms: tuple[tuple[str | None, Text], ...]


@dataclass
class Text:
    pieces: list[str | Placeholder | Changed] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    """What the player would see as code."""

    def changed(self) -> list[Changed]:
        found = []
        for piece in self.pieces:
            if isinstance(piece, Changed):
                found += [piece, *(inner for _, form in piece.forms for inner in form.changed())]
        return found

    def names(self) -> set[str]:
        return {name for shown in self.ways() for name in shown.names} | {piece.name for piece in self.changed()}

    def ways(self) -> list[Shown]:
        """The text with the first form of everything, with the second, and so on. So every form is there at least once."""
        return [self._way(index) for index in range(max((len(piece.forms) for piece in self.changed()), default=1))]

    def _way(self, index: int) -> Shown:
        text, names = "", Counter[str]()
        for piece in self.pieces:
            if isinstance(piece, str):
                text += piece
            elif isinstance(piece, Placeholder):
                text += f"{{{piece.name}}}"
                names[piece.name] += 1
            else:
                inside = piece.forms[min(index, len(piece.forms) - 1)][1]._way(index)
                text += inside.text
                names += inside.names
        return Shown(text, names)


@dataclass(frozen=True)
class Placeholder:
    name: str


@dataclass(frozen=True)
class Shown:
    """One way the text can look."""

    text: str
    names: Counter[str]


@dataclass(frozen=True)
class Rules:
    language: str
    may_drop: frozenset[str] = frozenset()
    may_add: frozenset[str] = frozenset()
    patterns: tuple[re.Pattern[str], ...] = ()


def read(text: str) -> Text:
    result = Text()
    literal = ""
    position = 0
    while position < len(text):
        sign = text[position]
        if sign == "`" and text[position + 1:position + 2] in ("`", "{", "}", "|"):
            literal += text[position + 1]
            position += 2
            continue
        end = text.find("}", position) if sign == "{" else -1
        if end > position + 1:
            if literal:
                result.pieces.append(literal)
                literal = ""
            name = text[position + 1:end]
            position = end + 1
            if start := _START_OF_MODIFIER.match(text, position):
                piece, position = _read_forms(text, name, start, result)
                result.pieces.append(piece)
            else:
                result.pieces.append(Placeholder(name))
            continue
        if sign in "{}":
            result.broken.append(f"a `{sign}` without its partner")
        elif (start := _START_OF_MODIFIER.match(text, position)) and start[1] in _MODIFIERS:
            result.broken.append(f"`{start[0]}...)` must stand directly behind a placeholder")
        literal += sign
        position += 1
    if literal:
        result.pieces.append(literal)
    return result


def _read_forms(text: str, name: str, start: re.Match[str], result: Text) -> tuple[Changed | Placeholder, int]:
    """Gives back the placeholder with its forms and where the text goes on."""
    modifier = start[1]
    whole = f"`{{{name}}}|{modifier}(...)`"
    parts, end = _split(text, start.end())
    if modifier not in _MODIFIERS:
        result.broken.append(f"{whole} doesn't exist. There are: {', '.join(_MODIFIERS)}")
        return Placeholder(name), start.start() + 1
    if end is None:
        result.broken.append(f"{whole} has no closing bracket")
        return Placeholder(name), start.start() + 1

    forms: list[tuple[str | None, Text]] = []
    for part in parts:
        key = None
        if modifier in ("plural", "ordinal"):
            named, _, part = part.partition("=")
            key = named.strip()
            if key not in ALL_FORMS:
                result.broken.append(f"{whole}: `{key}` isn't a form. There are: {', '.join(ALL_FORMS)}. A form with a comma needs quotes")
        part = part.strip()
        quoted = len(part) > 1 and part[0] == part[-1] == '"'
        if quoted:
            part = re.sub(r"\\(.)", r"\1", part[1:-1])
        if not part:
            result.broken.append(f"{whole} has an empty form, and then the player sees the code. Write whole words into the forms")
        inside = read(part)
        result.broken += inside.broken
        forms.append((key, inside))
    if (modifier == "gender" and len(forms) not in (2, 3)) or (modifier == "hpp" and len(forms) != 2):
        needs = "two or three forms: masculine, feminine, neuter" if modifier == "gender" else "two forms"
        result.broken.append(f"{whole} has {len(forms)} forms, but needs {needs}. A form with a comma needs quotes")
    if len({key for key, _ in forms}) < len(forms) and modifier in ("plural", "ordinal"):
        result.broken.append(f"{whole} has the same form twice")
    return Changed(name, modifier, tuple(forms)), end


def _split(text: str, position: int) -> tuple[list[str], int | None]:
    """The parts between the brackets, and where the text goes on behind them. Commas and brackets in quotes don't count."""
    parts = [""]
    in_quotes = False
    while position < len(text):
        sign = text[position]
        if sign == "\\" and in_quotes:
            parts[-1] += text[position:position + 2]
            position += 2
            continue
        if sign == '"':
            in_quotes = not in_quotes
        if sign == ")" and not in_quotes:
            return parts, position + 1
        if sign == "," and not in_quotes:
            parts.append("")
        else:
            parts[-1] += sign
        position += 1
    return parts, None


def broken(text: str, language: str) -> list[str]:
    """Mistakes in a text on its own."""
    found = read(text)
    return found.broken + _wrong_plurals(found, language)


def _wrong_plurals(text: Text, language: str) -> list[str]:
    found = []
    needed = plural_forms(language)
    for piece in text.changed():
        keys = [key for key, _ in piece.forms]
        # Ordinal numbers (1st, 2nd) have forms of their own, which aren't in our list
        missing = [form for form in (needed if piece.modifier == "plural" else ("other",)) if form not in keys]
        if piece.modifier in ("plural", "ordinal") and missing:
            found.append(f"`{{{piece.name}}}|{piece.modifier}(...)` needs in `{language}` the forms {', '.join(needed)}. Missing: {', '.join(missing)}")
    return found


def compare(source: str, text: str, rules: Rules) -> list[tuple[str, str]]:
    """What is wrong with a translation, as code and message."""
    before, after = read(source), read(text)
    found: list[tuple[str, str]] = []
    if not before.broken:
        found += [("broken-placeholder", message) for message in after.broken]
    found += [("plural-forms", message) for message in _wrong_plurals(after, rules.language)]
    if found:
        return found

    known = before.names()
    for name in sorted(known - after.names() - rules.may_drop):
        found.append(("missing-placeholder", f"`{{{name}}}` is missing"))
    for name in sorted(after.names() - known - rules.may_add):
        found.append(("added-placeholder", f"`{{{name}}}` isn't in the source text"))
    if found:
        return found

    sources, translations = before.ways(), after.ways()
    for name in sorted(known - rules.may_add):
        least = 0 if name in rules.may_drop else min(way.names[name] for way in sources)
        most = max(way.names[name] for way in sources)
        for way in translations:
            if not least <= way.names[name] <= most:
                found.append(("wrong-number", f"`{{{name}}}` is there {way.names[name]} times instead of {_range(least, most)}"))
                break
    for code, pattern in (("tags", _TAG), ("printf", _PRINTF), ("line-breaks", _LINE_BREAK), *(("pattern", each) for each in rules.patterns)):
        found += _compare_pattern(code, pattern, sources, translations)
    if not found and all(_nested(way.text) for way in sources) and not all(_nested(way.text) for way in translations):
        found.append(("tags", "the tags aren't opened and closed in the right order"))
    return found


def _compare_pattern(code: str, pattern: re.Pattern[str], sources: list[Shown], translations: list[Shown]) -> list[tuple[str, str]]:
    def listed(way: Shown) -> list[str]:
        return [match[0] for match in pattern.finditer(way.text)]

    before, after = [Counter(listed(way)) for way in sources], [Counter(listed(way)) for way in translations]
    found = []
    for token in sorted({token for way in (*before, *after) for token in way}):
        least, most = min(way[token] for way in before), max(way[token] for way in before)
        for way in after:
            if not least <= way[token] <= most:
                shown = "a line break" if code == "line-breaks" else f"`{token}`"
                found.append((code, f"{shown} is there {way[token]} times instead of {_range(least, most)}"))
                break
    if code == "printf" and not found and "$" not in "".join(before[0]) and listed(sources[0]) != listed(translations[0]):
        found.append((code, "%s and the like are filled in by their order, so they must stay in it"))
    return found


def _nested(text: str) -> bool:
    """</> closes whatever is open. <br> and <img/> may stand alone, because some games use them."""
    opened: list[str] = []
    for match in _TAG.finditer(text):
        tag = match[0]
        if tag.endswith("/>") or re.fullmatch(r"<(br|img|hr)\b[^>]*>", tag, re.IGNORECASE):
            continue
        name = re.split(r"[\s>=]", tag.lstrip("</"))[0]
        if not tag.startswith("</"):
            opened.append(name)
        elif not opened or (tag != "</>" and opened[-1] != name):
            return False
        else:
            opened.pop()
    return not opened


def _range(least: int, most: int) -> str:
    return str(most) if least == most else f"{least} to {most}"


def width(text: str) -> int:
    """How long the longest way of a text is, without tags. Chinese, Japanese and Korean signs count as two, because they are about twice as wide."""
    return max(sum(_width_of_sign(sign) for sign in _TAG.sub("", way.text)) for way in read(text).ways())


def _width_of_sign(sign: str) -> int:
    if unicodedata.combining(sign):
        return 0
    return 2 if unicodedata.east_asian_width(sign) in "WF" else 1


def words_only(text: str) -> str:
    """Without everything that isn't language."""
    shown = read(text).ways()[0].text
    return _LINE_BREAK.sub(" ", _PRINTF.sub("", _TAG.sub("", re.sub(r"\{[^}]*\}", "", shown))))
