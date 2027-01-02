"""What people do with translations: look at how far they are, approve lines, tidy up."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from graphloc.judge import Judge
from graphloc.translations import APPROVED, REVIEWED, TRANSLATED, Entry, Leftover, Line, Translations, context_of, fingerprint

UNLOCKED, CURRENT = "unlocked", "current"
MARKS = (APPROVED, UNLOCKED, CURRENT)


@dataclass
class Status:
    """How far a language is. Every line counts once in the first five numbers."""

    language: str
    lines: int = 0
    missing: int = 0
    stale: int = 0
    translated: int = 0
    reviewed: int = 0
    locked: int = 0
    flagged: list[Line] = field(default_factory=list)
    to_fix: list[Line] = field(default_factory=list)
    """A person has written what should change."""
    fixed: list[Line] = field(default_factory=list)
    """The agent has changed it, and the person hasn't looked at it yet."""
    locked_stale: list[Line] = field(default_factory=list)
    context_changed: list[Line] = field(default_factory=list)
    leftovers: list[Leftover] = field(default_factory=list)
    renamed: list[tuple[Leftover, Line]] = field(default_factory=list)


def status(translations: Translations) -> Status:
    found = Status(translations.language, lines=len(translations.lines))
    for line in translations.lines.values():
        if line.entry is None:
            found.missing += 1
        elif line.locked:
            found.locked += 1
        elif line.stale:
            found.stale += 1
        elif line.entry.status == REVIEWED:
            found.reviewed += 1
        else:
            found.translated += 1
        if line.fix:
            found.to_fix.append(line)
        elif line.flag:
            found.flagged.append(line)
        elif line.entry and line.entry.fixed and not line.locked:
            found.fixed.append(line)
        if line.stale and line.locked:
            found.locked_stale.append(line)
        elif line.context_changed and not line.stale:
            found.context_changed.append(line)
    found.renamed = translations.renamed()
    renamed = {id(leftover) for leftover, _ in found.renamed}
    found.leftovers = [leftover for leftover in translations.leftovers if id(leftover) not in renamed]
    return found


def mark(translations: Translations, what: str, lines: Sequence[Line]) -> tuple[list[Line], list[tuple[Line, str]]]:
    """Returns the changed lines, and the others with the reason.

    approved: the text is right, and nobody but you changes it. unlocked: the agent may change it again.
    current: the translation also fits the source text and the context as they are now.
    """
    judge = Judge(translations.project, translations.language)
    done, refused = [], []
    for line in lines:
        entry = line.entry
        if entry is None:
            refused.append((line, "has no translation yet"))
            continue
        before = entry.written()
        if what == CURRENT:
            if problems := judge.rejections(line.node, entry.text):
                refused.append((line, "; ".join(message for _, message in problems)))
                continue
            if line.stale:
                entry.flag = None      # somebody has looked at it just now
            entry.source, entry.context_hash = line.node.text, context_of(line.node)
        elif what == APPROVED and line.stale:
            refused.append((line, f"was translated from an older text. If it still fits, mark it as {CURRENT} first"))
            continue
        else:
            entry.status = APPROVED if what == APPROVED else TRANSLATED
            entry.text_hash, entry.flag = fingerprint(entry.text), None
            if what == APPROVED:
                entry.fix = entry.fixed = None
        if entry.written() != before:
            translations.put(line, entry)
            done.append(line)
    translations.save()
    return done, refused


def correct(translations: Translations, line: Line, text: str) -> None:
    """A person has written this translation, with the source text in front of them. So it is approved."""
    translations.put(line, Entry(
        source=line.node.text, text=text, status=APPROVED, note=line.entry.note if line.entry else None,
        context_hash=context_of(line.node), text_hash=fingerprint(text),
    ))
    translations.save()


def ask(translations: Translations, line: Line, wish: str) -> None:
    """A person says what should change, and leaves it to the agent. An empty wish takes the last one back."""
    entry = line.entry
    if entry is None:
        raise ValueError("has no translation yet")
    if wish and entry.locked:
        entry.status, entry.text_hash = TRANSLATED, fingerprint(entry.text)
    entry.fix = wish or None
    if wish:
        entry.fixed = None
    translations.put(line, entry)
    translations.save()


def clean(translations: Translations) -> tuple[list[tuple[Leftover, Line]], list[Leftover]]:
    """Gives translations to lines that only have a new ID, and deletes the other leftovers. Returns both."""
    renamed = translations.renamed()
    for leftover, line in renamed:
        translations.put(line, leftover.entry)
        translations.drop(leftover)
    deleted = list(translations.leftovers)
    for leftover in deleted:
        translations.drop(leftover)
    translations.save()
    return renamed, deleted
