"""Takes the agent's answer to a packet and stores the good lines."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphloc import schema
from graphloc.files import Unreadable, read_json
from graphloc.judge import Judge
from graphloc.packets import CONTEXT, REDO, REVIEW, is_asked, packet_file
from graphloc.project import Project
from graphloc.translations import APPROVED, REVIEWED, TRANSLATED, Entry, Line, Translations, context_of, fingerprint


class Unusable(Exception):
    """Nothing in the answer can be stored."""


@dataclass(frozen=True)
class Remark:
    id: str
    code: str
    message: str


@dataclass
class Result:
    language: str
    scene: str
    stored: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    """Looked at, and the translation stays as it is."""
    flagged: list[Remark] = field(default_factory=list)
    rejected: list[Remark] = field(default_factory=list)
    warnings: list[Remark] = field(default_factory=list)
    changed: list[tuple[str, str, str]] = field(default_factory=list)
    """Lines that had a translation before: the ID, the old text and the new one."""
    missing: list[str] = field(default_factory=list)
    """Asked for, but not in the answer and not done either."""

    @property
    def complete(self) -> bool:
        return not self.rejected and not self.missing


def language_of(file: Path) -> tuple[dict[str, Any], str]:
    """The answer and its language."""
    try:
        answer, _ = read_json(file)
    except Unreadable as error:
        raise Unusable(f"The answer {error.message}{f' (line {error.line})' if error.line else ''}.") from error
    flaws = [flaw for flaw in schema.validate(answer, schema.load("answer")) if flaw.path[:1] != ("translations",) or len(flaw.path) < 2]
    if flaws:
        raise Unusable("The answer has the wrong form: " + "; ".join(flaw.message for flaw in flaws) + ".")
    return answer, answer["language"]


def apply(answer: dict[str, Any], translations: Translations) -> Result:
    packet = _packet_of(answer, translations.project, translations.language)
    lines = {line["id"]: line for line in packet["lines"]}
    result = Result(translations.language, packet["scene"]["id"])
    judge = Judge(translations.project, translations.language)
    model = (answer.get("model") or "").strip() or None

    broken: dict[int, list[str]] = {}
    for flaw in schema.validate(answer, schema.load("answer")):
        broken.setdefault(int(flaw.path[1]), []).append(flaw.message)
    times = Counter(_id_of(item) for item in answer["translations"])
    for index, item in enumerate(answer["translations"]):
        line_id = _id_of(item)
        if index in broken:
            result.rejected.append(Remark(line_id, "wrong-form", "; ".join(broken[index])))
        elif times[line_id] > 1:
            if line_id not in {each.id for each in result.rejected}:
                result.rejected.append(Remark(line_id, "duplicate-id", f"is in the answer {times[line_id]} times"))
        elif line_id not in lines:
            result.rejected.append(Remark(line_id, "unknown-id", "isn't in this packet" + schema.suggest(line_id, list(lines))))
        else:
            _take(item, lines[line_id], packet, model, translations, judge, result)
    translations.save()

    answered = {*result.stored, *result.kept, *(each.id for each in result.rejected)}
    for line_id, asked in lines.items():
        if is_asked(asked) and line_id not in answered and not _is_done(asked, packet, translations):
            result.missing.append(line_id)
    return result


def _packet_of(answer: dict[str, Any], project: Project, language: str) -> dict[str, Any]:
    again = f"Run `next --lang {language}` again and answer that one."
    try:
        packet: dict[str, Any] = read_json(packet_file(project, language))[0]
        known = packet["packet"]
    except (Unreadable, KeyError, TypeError) as error:
        raise Unusable(f"There is no packet for `{language}` to answer. {again}") from error
    if answer["packet"] != known:
        raise Unusable(f"The answer belongs to the packet `{answer['packet']}`, but the current one is `{known}`. {again}")
    return packet


def _id_of(item: Any) -> str:
    return str(item.get("id", "?")) if isinstance(item, dict) else "?"


def _is_done(asked: dict[str, Any], packet: dict[str, Any], translations: Translations) -> bool:
    """Stored by an earlier try with the same packet, or settled by somebody else."""
    line = translations.lines.get(translations.project.full_id(asked["id"]))
    if line is None or line.locked:
        return True
    if line.open or line.fix or line.entry is None:
        return False
    if packet["task"] == REVIEW:
        return line.entry.status == REVIEWED
    if packet["task"] == REDO:
        return False
    return packet["task"] != CONTEXT or not line.context_changed


def _take(
    item: dict[str, Any], asked: dict[str, Any], packet: dict[str, Any], model: str | None,
    translations: Translations, judge: Judge, result: Result,
) -> None:
    line_id = item["id"]
    line = translations.lines.get(translations.project.full_id(line_id))
    text: str | None = item.get("text")
    flag = _flag_of(item)

    def reject(code: str, message: str) -> None:
        result.rejected.append(Remark(line_id, code, message))

    if line is None:
        return reject("unknown-id", "isn't in the scene any more")
    if line.node.text != asked["text"]:
        return reject("source-changed", "the source text has changed since the packet was made. Run `next` again")
    if not is_asked(asked):
        if text is not None and not (line.entry and line.entry.text == text):
            return reject("not-asked", "is only there to read. If it is wrong now, leave out `text` and say why in `flag`")
        if flag is None:
            return None
        if line.entry is None:
            return reject("no-translation", "has no translation yet that could be flagged")
        return _flag(line, line.entry, flag, translations, result)
    if line.entry and line.locked:
        return reject("locked", "somebody has approved or corrected it in the meantime, so it stays")
    if text is None and line.entry is None:
        return reject("no-text", "has no translation yet, so it needs a `text`")
    if line.fix and flag is None and text in (None, line.entry.text if line.entry else None):
        return reject("not-fixed", f"somebody wants it changed: {line.fix}. Send another `text`, or say in `flag` why it should stay")

    final = text if text is not None else line.entry.text if line.entry else ""
    if problems := judge.rejections(line.node, final):
        for code, message in problems:
            reject(code, message)
        return None
    back = item.get("back_translation")
    wants_back = packet.get("back_translation", False)
    if wants_back and text is not None and not (back and back.strip()):
        return reject("no-back-translation", "`back_translation` is missing. This language needs it")
    result.warnings += [Remark(line_id, code, message) for code, message in judge.warnings(line.node, final)]

    old = line.entry
    is_new = old is None or final != old.text
    status = REVIEWED if packet["task"] == REVIEW else TRANSLATED if is_new or old is None else old.status
    entry = Entry(
        source=line.node.text,
        text=final,
        back_translation=(back if text is not None else old.back_translation if old else None) if wants_back else None,
        status=status,
        flag=flag if text is not None or flag else old.flag if old else None,
        fixed=((old.fix if is_new else None) or old.fixed) if old else None,
        # It may say why the text is as it is, so it stays until somebody replaces it. An empty one takes it away
        note=(item["note"] or None) if "note" in item else old.note if old else None,
        # As the agent has seen it. If it has changed in the meantime, the line shows up as changed
        context_hash=context_of(asked),
        text_hash=fingerprint(final),
        model=model if is_new or old is None else old.model,
    )
    translations.put(line, entry)
    (result.stored if is_new else result.kept).append(line_id)
    if old and is_new:
        result.changed.append((line_id, old.text, final))
    if entry.flag:
        result.flagged.append(Remark(line_id, "branch-conflict" if item.get("branch_conflict") else "flag", entry.flag))
    return None


def _flag_of(item: dict[str, Any]) -> str | None:
    conflict, flag = (str(item.get(name) or "").strip() for name in ("branch_conflict", "flag"))
    parts = ([f"Doesn't fit after every branch: {conflict}"] if conflict else []) + ([flag] if flag else [])
    return " ".join(parts) or None


def _flag(line: Line, entry: Entry, flag: str, translations: Translations, result: Result) -> None:
    """The text stays. Who has corrected a line by hand has approved it, and the flag must not look settled by that."""
    if entry.by_hand:
        entry.status, entry.text_hash = APPROVED, fingerprint(entry.text)
    entry.flag = flag
    translations.put(line, entry)
    result.flagged.append(Remark(line.node.id, "flag", flag))
