"""A page in the browser for people: find a line on the map of all conversations, read it as a play, correct it, or say what should change.

It runs only on this computer. Every change goes into the project's files at once, and changes made there show up on the page.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from graphloc import upkeep
from graphloc.check import check
from graphloc.edit import set_field
from graphloc.files import write_text
from graphloc.judge import Judge
from graphloc.project import SETTINGS, Project
from graphloc.tokens import broken
from graphloc.translations import APPROVED, FOLDER, REVIEWED, Changed, Line, Translations

PAGE = Path(__file__).parent / "page"
FILES = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
         **{f"/{name}.js": (f"{name}.js", "text/javascript") for name in ("page", "graph", "map", "play")}}
IDLE = 30 * 60
"""Seconds without an open page until the server ends by itself."""

Json = dict[str, Any]
Seen = dict[Path, tuple[int, int]]


class Refused(Exception):
    """It wasn't saved. `line` is how the line looks now, if somebody else has changed it."""

    def __init__(self, code: str, message: str, line: Json | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.line = line


@dataclass
class Done:
    """What was done on the page, by the line. So a line that was corrected twice counts once."""

    corrected: set[tuple[str, str]]
    approved: set[tuple[str, str]]
    asked: set[tuple[str, str]]


class Desk:
    """The project as the page sees it. One request at a time."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.done = Done(set(), set(), set())
        self.version = 0
        """Goes up with every change, also with those made by others."""
        self._lock = threading.RLock()
        self._seen: Seen = {}
        self._project: Project | None = None
        self._mistake: str | None = None
        self._languages: dict[str, Translations] = {}

    # Reading

    def look(self) -> Json:
        """Only asks the disk for dates, so the page may do it all the time."""
        with self._lock:
            self._refresh()
            return {"version": self.version, "mistake": self._mistake}

    def texts(self, language: str) -> Json:
        """Everything at once: the map shows it all, and then the page can search and walk about without asking again."""
        with self._lock:
            self._refresh()
            if not language and self._project:
                language = next(iter(self._project.setting("languages")), self.source)
            project, translations = self._open(language)
            judge, full_id = self._judge(language), project.full_id
            lines: dict[str, list[Json]] = {document.file.stem: [] for document in project.scenes}
            for line in translations.lines.values():
                lines[line.place.scene.file.stem].append(self._told(line, judge) | {"next": [full_id(each) for each in line.node.next]})
            return {
                "version": self.version, "language": language, "source": self.source, "languages": [self.source, *project.setting("languages")],
                "scenes": [{
                    "id": document.file.stem, "about": document.data["scene"], "start": [full_id(each) for each in document.data.get("start", ())],
                    "lines": lines[document.file.stem],
                } for document in project.scenes],
            }

    # Changing

    def save(self, language: str, name: str, text: str, before: str) -> Json:
        """`before` is the text that the page has shown, so nobody overwrites what they haven't seen."""
        with self._lock:
            project, translations = self._open(language)
            line = self._line(translations, name)
            now = self._text(line, language)
            if now not in (before, text):
                raise Refused("changed", "Somebody else has changed this line in the meantime", self._told(line, self._judge(language)))
            if language == self.source:
                if not text.strip():
                    raise Refused("empty", "The text is empty")
                if wrong := broken(text, language):
                    raise Refused("broken-placeholder", "; ".join(wrong))
                if text != line.node.text:
                    self._write_source(line, text=text, fix=None)
            else:
                if problems := Judge(project, language).rejections(line.node, text):
                    raise Refused(problems[0][0], "; ".join(message for _, message in problems))
                self._put(translations, line, lambda: upkeep.correct(translations, line, text))
            self.done.corrected.add((language, name))
            return self._answer(language, name)

    def ask(self, language: str, name: str, wish: str) -> Json:
        with self._lock:
            _, translations = self._open(language)
            line, wish = self._line(translations, name), wish.strip()
            if language == self.source:
                self._write_source(line, text=None, fix=wish or None)
            elif line.entry is None:
                raise Refused("no-translation", "It has no translation yet, so there is nothing to change")
            else:
                self._put(translations, line, lambda: upkeep.ask(translations, line, wish))
            (self.done.asked.add if wish else self.done.asked.discard)((language, name))
            return self._answer(language, name)

    def approve(self, language: str, names: list[str], yes: bool) -> Json:
        """One line, or several of one conversation."""
        with self._lock:
            _, translations = self._open(language)
            if language == self.source:
                raise Refused("unknown", "The source text needs no approval")
            lines = [self._line(translations, name) for name in names]
            if len({line.place.scene.file for line in lines}) != 1:
                raise Refused("unknown", "They have to be lines of one conversation")
            refused: list[tuple[Line, str]] = []

            def do() -> None:
                # Whoever approves it here has seen the source text and the notes as they are now
                for what in (upkeep.CURRENT, APPROVED) if yes else (upkeep.UNLOCKED,):
                    if not refused:
                        refused.extend(upkeep.mark(translations, what, lines)[1])

            self._put(translations, lines[0], do)
            if refused:
                raise Refused("not-marked", refused[0][1])
            (self.done.approved.update if yes else self.done.approved.difference_update)((language, name) for name in names)
            return self._answer(language, *names)

    # What the page gets

    @property
    def source(self) -> str:
        assert self._project
        return str(self._project.settings.data["source_language"])

    def _judge(self, language: str) -> Judge | None:
        return None if language == self.source or self._project is None else Judge(self._project, language)

    def _answer(self, language: str, *names: str) -> Json:
        """How the lines look now."""
        _, translations = self._open(language)
        judge = self._judge(language)
        return {"version": self.version, "lines": [self._told(self._line(translations, name), judge) for name in names]}

    def _text(self, line: Line, language: str) -> str:
        return line.node.text if language == self.source else line.entry.text if line.entry else ""

    def _state(self, line: Line) -> str:
        if line.entry is None:
            return "missing"
        if line.stale:
            return "stale"
        return APPROVED if line.locked else REVIEWED if line.entry.status == REVIEWED else "translated"

    @staticmethod
    def _waits(line: Line) -> bool:
        """For a person."""
        fixed = line.entry is not None and line.entry.fixed is not None and not line.locked
        return line.fix is None and (line.flag is not None or fixed or (line.stale and line.locked))

    def _name(self, line: Line) -> str:
        assert self._project
        return self._project.full_id(line.node.id)

    def _person(self, who: str | None) -> str | None:
        assert self._project
        return str(self._project.setting("characters").get(who, {}).get("name", who)) if who else None

    def _told(self, line: Line, judge: Judge | None) -> Json:
        """Everything about one line. Without a judge it is about the source text."""
        assert self._project
        node, entry, flags = line.node, line.entry, self._project.setting("flags")
        told: Json = {
            "id": self._name(line), "kind": node.kind, "speaker": self._person(node.speaker), "listener": self._person(node.listener),
            "source": node.text, "context": node.context, "requires": [flags.get(flag, flag) for flag in node.requires],
            "max_length": node.max_length, "waits": False,
        }
        if judge is None:
            return told | {"text": node.text, "fix": node.fix, "warnings": []}
        return told | {
            "text": entry.text if entry else "", "state": self._state(line), "locked": line.locked, "fix": line.fix, "source_fix": node.fix,
            "flag": line.flag, "fixed": entry.fixed if entry and not line.locked else None, "note": entry.note if entry else None,
            "back": entry.back_translation if entry and not entry.by_hand else None, "old_source": entry.source if entry and line.stale else None,
            "warnings": [message for _, message in judge.warnings(node, entry.text)] if entry else [], "waits": self._waits(line),
        }

    # The files

    def _files(self) -> Iterator[Path]:
        yield self.root / SETTINGS
        yield from (self.root / "scenes").glob("*.json")
        yield from (self.root / FOLDER).glob("*/*.json")

    def _dates(self, files: Iterable[Path] | None = None) -> Seen:
        found: Seen = {}
        for file in self._files() if files is None else files:
            try:
                about = file.stat()
            except OSError:
                continue        # it is being replaced right now
            found[file] = (about.st_mtime_ns, about.st_size)
        return found

    def _refresh(self) -> None:
        dates = self._dates()
        if dates == self._seen:
            return
        report = check(self.root)
        mistakes = [each for each in report.problems if each.level == "error"]
        self._mistake = None
        if mistakes:
            first = mistakes[0]
            self._mistake = f"{first.file.name}{f', line {first.line}' if first.line else ''}: {f'{first.id} ' if first.id else ''}{first.message}"
        self._take(report.project, dates)

    def _take(self, project: Project, dates: Seen) -> None:
        self._project, self._languages, self._seen = project, {}, dates
        self.version += 1

    def _open(self, language: str) -> tuple[Project, Translations]:
        self._refresh()
        if self._mistake or self._project is None:
            raise Refused("mistake", f"There is a mistake to mend first. {self._mistake}")
        if language != self.source and language not in self._project.setting("languages"):
            raise Refused("unknown", f"There is no language `{language}`")
        if language not in self._languages:
            # For the source language nothing is found there, and that is right: it is in the scenes
            self._languages[language] = Translations(self._project, language)
        return self._project, self._languages[language]

    def _line(self, translations: Translations, name: str) -> Line:
        if name not in translations.lines:
            raise Refused("unknown", f"There is no line `{name}` any more")
        return translations.lines[name]

    def _put(self, translations: Translations, line: Line, change: Callable[[], None]) -> None:
        """Our own change needs no second reading of the whole project. Of the dates, only that of our file is new: another may have changed too."""
        try:
            change()
        except Changed as error:
            self._seen = {}
            raise Refused("busy", "Somebody else is writing this file right now. Try again") from error
        self._seen |= self._dates([translations.folder / line.place.scene.file.name])
        self.version += 1

    def _write_source(self, line: Line, text: str | None, fix: str | None) -> None:
        """Only these fields change in the file, because a person has written it."""
        file, known = line.place.scene.file, line.place.scene.text
        raw = file.read_bytes().decode("utf-8-sig")
        if raw.replace("\r\n", "\n") != known:
            self._seen = {}
            raise Refused("busy", "Somebody else is writing this file right now. Try again")
        where = ("nodes", line.place.index)
        if text is not None:
            raw = set_field(raw, where, "text", text, after="text")
        raw = set_field(raw, where, "fix", fix, after="text")
        if raw.replace("\r\n", "\n") != known:
            write_text(file, raw)
            self._take(Project.read(self.root), self._seen | self._dates([file]))


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # on Windows it would let two programs share a port

    def __init__(self, desk: Desk, port: int, idle: float) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.desk, self.idle = desk, idle
        self.token = secrets.token_urlsafe(24)
        self.last = time.monotonic()

    def service_actions(self) -> None:
        if time.monotonic() - self.last > self.idle:
            threading.Thread(target=self.shutdown, daemon=True).start()
            self.last = time.monotonic()


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if not self._is_from_here(needs_token=url.path not in FILES):
            return
        if url.path in FILES:
            return self._send_file(*FILES[url.path])
        asked = {name: values[0] for name, values in parse_qs(url.query).items()}
        desk, language = self.server.desk, asked.get("language", "")
        self._answer({
            "/api/version": desk.look,
            "/api/texts": lambda: desk.texts(language),
        }.get(url.path))

    def do_POST(self) -> None:
        if not self._is_from_here():
            self.close_connection = True        # what it has sent stays unread
            return
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            said = json.loads(raw)
            language, name, names = str(said["language"]), str(said.get("id", "")), [str(each) for each in said.get("ids", ())]
        except (ValueError, KeyError, TypeError, AttributeError):
            return self._send(HTTPStatus.BAD_REQUEST, {"error": "wrong-form", "message": "The request can't be read"})
        desk = self.server.desk
        self._answer({
            "/api/save": lambda: desk.save(language, name, str(said.get("text", "")), str(said.get("before", ""))),
            "/api/ask": lambda: desk.ask(language, name, str(said.get("wish", ""))),
            "/api/approve": lambda: desk.approve(language, names, said.get("yes") is True),
        }.get(urlsplit(self.path).path))

    def _is_from_here(self, needs_token: bool = True) -> bool:
        """Other pages in the same browser can reach this port too. They don't know the token, and can't read our page to find it."""
        port = self.server.server_address[1]
        fine = self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")
        if needs_token:
            fine = fine and secrets.compare_digest(self.headers.get("X-Graphloc") or "", self.server.token)
        if not fine:
            self._send(HTTPStatus.FORBIDDEN, {"error": "forbidden", "message": "This page belongs to an earlier start. Load it again"})
        self.server.last = time.monotonic()
        return fine

    def _answer(self, do: Callable[[], Json] | None) -> None:
        if do is None:
            return self._send(HTTPStatus.NOT_FOUND, {"error": "unknown", "message": "There is nothing here"})
        try:
            self._send(HTTPStatus.OK, do())
        except Refused as error:
            self._send(HTTPStatus.CONFLICT, {"error": error.code, "message": str(error), "line": error.line})

    def _send_file(self, name: str, kind: str) -> None:
        self._write(HTTPStatus.OK, kind, (PAGE / name).read_text(encoding="utf-8").replace("{{token}}", self.server.token), {
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; "
                                       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        })

    def _send(self, status: HTTPStatus, data: Json) -> None:
        self._write(status, "application/json", json.dumps(data, ensure_ascii=False), {})

    def _write(self, status: HTTPStatus, kind: str, text: str, headers: dict[str, str]) -> None:
        body = text.encode("utf-8")
        try:
            self.send_response(status)
            for name, value in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store",
                                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass        # the page was closed in the meantime

    def log_message(self, format: str, *arguments: Any) -> None:
        """Nobody wants a row for each request."""


def serve(root: Path, port: int = 0, idle: float = IDLE) -> _Server:
    """Ready, but it answers only after serve_forever. Port 0 means any that is free."""
    return _Server(Desk(root), port, idle)
