"""Decides whether a translation may be stored."""

from __future__ import annotations

import re

from graphloc.project import Node, Project
from graphloc.tokens import Rules, compare, plural_forms, read, width, words_only

Finding = tuple[str, str]
"""Code and message."""


class Judge:
    def __init__(self, project: Project, language: str) -> None:
        self.project = project
        placeholders = project.setting("placeholders")
        patterns = project.settings.data.get("patterns", []) if project.settings.readable else []
        self.rules = Rules(
            language,
            may_drop=frozenset(name for name, about in placeholders.items() if about.get("may_drop")),
            may_add=frozenset(name for name, about in placeholders.items() if about.get("only_in_translation")),
            patterns=tuple(re.compile(pattern) for pattern in patterns),
        )
        glossary = project.settings.data.get("glossary", []) if project.settings.readable else []
        self.glossary = [(term["term"], term["translations"][language]) for term in glossary if language in term.get("translations", {})]

    def rejections(self, node: Node, text: str) -> list[Finding]:
        """Reasons not to store it."""
        if not text.strip():
            return [("empty", "the translation is empty")]
        found = compare(node.text, text, self.rules)
        if node.max_length is not None and (length := width(text)) > node.max_length:
            found.append(("too-long", f"is {length} characters long, but {node.max_length} are allowed"))
        return found

    def warnings(self, node: Node, text: str) -> list[Finding]:
        """What may be wrong, but needn't be."""
        found = []
        if text == node.text and any(sign.isalpha() for sign in words_only(text)):
            found.append(("same-as-source", "is the same as the source text"))
        if (node.text[0].isspace(), node.text[-1].isspace()) != (text[0].isspace(), text[-1].isspace()):
            found.append(("spaces", "begins or ends with a space, unlike the source text, or the other way round"))
        if _has_plural(node.text) and not _has_plural(text) and len(plural_forms(self.rules.language)) > 1:
            found.append(("no-plural", "has no plural, unlike the source text. That is right only if no word changes with the number"))
        if (added := read(text).names() & self.rules.may_add) and not read(node.text).names():
            named = ", ".join(f"`{{{name}}}`" for name in sorted(added))
            found.append(("placeholder-added", f"uses {named}, but the source text has no placeholder at all. If the game doesn't fill in this line, "
                                               "the player reads the code"))
        for term, translation in self.glossary:
            if mentions(node.text, term) and not _seems_to_contain(text, translation):
                found.append(("glossary", f"`{term}` should be `{translation}`, which doesn't seem to be there"))
        return found


def _has_plural(text: str) -> bool:
    return any(each.modifier == "plural" for each in read(text).changed())


def mentions(text: str, term: str) -> bool:
    """Only the beginning has to be a whole word, so that "sword" is found in "swords"."""
    return re.search(r"(?<![A-Za-z])" + re.escape(term), text, re.IGNORECASE) is not None


def _seems_to_contain(text: str, translation: str) -> bool:
    """Many languages change the ends of words, so the first part of each word is enough."""
    text = text.casefold()
    return all(word[:max(2, round(len(word) * 0.6))] in text for word in translation.casefold().split())
