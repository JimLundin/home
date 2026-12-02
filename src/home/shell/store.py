import os
import re
from dataclasses import dataclass
from string import ascii_letters, digits
from typing import TYPE_CHECKING
from urllib.parse import unquote_to_bytes
lazy from collections.abc import Sequence
lazy from pathlib import Path

from ordered import FrozenList

from home.core.backend.root import debug_quoted
from home.core.canvas.root import (
    BadName,
    CanvasEntry,
    CanvasFile,
    CanvasKey,
    CanvasName,
    canvas_entry_of,
    canvas_file_encode,
    canvas_file_parse,
    canvas_name,
)
from home.core.canvas.stray import Broken, Held, Stray, StrayReason
from home.core.ids import (
    Draws,
    ProjectId,
    Slug,
    project_id,
    slug_new,
    slug_read,
)
from home.core.layout import (
    ISSUES,
    issue_folder,
    issues,
    milestone_file,
    milestones,
)
from home.core.milestone.root import Milestone, Record, decode, encode, fresh
from home.core.refusal import Refused
from home.core.store import StoreInvalid, StoreUnavailable, Wrote
from home.core.tracker import MARKDOWN
from home.shell.files import os_failure
lazy from home.core.clock import UnixSecs

if TYPE_CHECKING:
    from home.core.issue_ids import IssueId, IssueKey

SUFFIX = ".json"

MARKDOWN_SUFFIX = ".md"

SAFE = ascii_letters + digits + "-_"

ESCAPED = re.compile(r"(?:[^%]|%[0-9A-Fa-f]{2})*", re.DOTALL)

LOCAL_ID_EPOCH = 1_767_225_600

LOCAL_ID_SPAN = 1 << 30

DRAW_MASK = 1023

DRAW_SHIFT = 10

NOT_UTF8 = "stream did not contain valid UTF-8"


@dataclass(frozen=True, slots=True)
class Found:
    name: str
    folder: bool


def segment(issue: IssueId) -> str:
    return "".join(
        chr(byte) if chr(byte) in SAFE else f"%{byte:02X}"
        for byte in issue.text.encode()
    )


def unsegment(text: str) -> IssueId | None:
    if ESCAPED.fullmatch(text) is None:
        return None
    try:
        decoded = unquote_to_bytes(text).decode()
    except UnicodeDecodeError:
        return None
    return MARKDOWN.read(decoded)


def _unavailable(path: Path, error: OSError) -> StoreUnavailable:
    return StoreUnavailable(f"{path}: {os_failure(error)}")


def _issue_folder(project: ProjectId, issue: IssueId) -> str:
    return f"{issues(project)}/{segment(issue)}"


def _place(key: CanvasKey) -> str:
    return f"{_issue_folder(key.project, key.issue)}/{key.name}{SUFFIX}"


def _stray(folder: str, found: Found, reason: StrayReason) -> Stray:
    return Stray(f"{folder}/{found.name}", reason)


def _canvas_stem(name: str) -> CanvasName | None:
    if not name.endswith(SUFFIX):
        return None
    named = canvas_name(name.removesuffix(SUFFIX))
    return None if isinstance(named, BadName) else named


def _sorted_names(names: Sequence[CanvasName]) -> FrozenList[CanvasName]:
    return FrozenList(sorted(names))


def _candidates(now: UnixSecs, draws: Draws) -> FrozenList[Slug]:
    elapsed = now.value - LOCAL_ID_EPOCH
    if not 0 <= elapsed < LOCAL_ID_SPAN:
        return FrozenList()
    return FrozenList(
        slug_new((elapsed << DRAW_SHIFT) | (draw & DRAW_MASK)) for draw in draws
    )


def _lossy(name: str) -> str:
    return os.fsencode(name).decode("utf-8", errors="replace")


def _found_name(found: Found) -> str:
    return found.name


def canvas_touches(key: CanvasKey) -> FrozenList[str]:
    return FrozenList((_place(key),))


def milestone_touches(project: ProjectId, key: str) -> FrozenList[str]:
    slug = slug_read(key)
    if slug is None:
        return FrozenList()
    return FrozenList((milestone_file(project, slug),))


@dataclass(frozen=True, slots=True)
class FolderStore:
    root: Path
    now: UnixSecs
    draws: Draws

    def _found(self, folder: str) -> FrozenList[Found] | StoreUnavailable:
        path = self.root / folder
        try:
            return FrozenList(
                sorted(
                    (
                        Found(_lossy(entry.name), entry.is_dir())
                        for entry in path.iterdir()
                    ),
                    key=_found_name,
                )
            )
        except FileNotFoundError:
            return FrozenList()
        except OSError as error:
            return _unavailable(path, error)

    def _named(
        self, project: ProjectId, issue: IssueId
    ) -> Held[CanvasName] | StoreUnavailable:
        folder = _issue_folder(project, issue)
        found = self._found(folder)
        if isinstance(found, StoreUnavailable):
            return found
        names: list[CanvasName] = []
        strays: list[Stray] = []
        for entry in found:
            name = _canvas_stem(entry.name)
            if entry.folder:
                strays.append(_stray(folder, entry, StrayReason.FOLDER))
            elif name is not None:
                names.append(name)
            else:
                strays.append(_stray(folder, entry, StrayReason.UNNAMED))
        return Held(_sorted_names(names), FrozenList(strays))

    def _issue_keys(
        self, project: ProjectId, entry: Found
    ) -> Held[CanvasKey] | StoreUnavailable | Stray:
        issue = unsegment(entry.name)
        if issue is None or segment(issue) != entry.name:
            return _stray(issues(project), entry, StrayReason.NOT_AN_ISSUE)
        named = self._named(project, issue)
        if isinstance(named, StoreUnavailable):
            return named
        return Held(
            FrozenList(
                CanvasKey(project, issue, name) for name in named.canvases
            ),
            named.strays,
        )

    def _keys(self, project: ProjectId) -> Held[CanvasKey] | StoreUnavailable:
        found = self._found(issues(project))
        if isinstance(found, StoreUnavailable):
            return found
        keys: list[CanvasKey] = []
        strays: list[Stray] = []
        for entry in found:
            if not issue_folder(entry.name, folder=entry.folder):
                continue
            kept = self._issue_keys(project, entry)
            match kept:
                case StoreUnavailable():
                    return kept
                case Stray():
                    strays.append(kept)
                case Held():
                    keys.extend(kept.canvases)
                    strays.extend(kept.strays)
        return Held(FrozenList(keys), FrozenList(strays))

    def canvases_all(self) -> Held[CanvasKey] | StoreUnavailable:
        found = self._found(ISSUES)
        if isinstance(found, StoreUnavailable):
            return found
        keys: list[CanvasKey] = []
        strays: list[Stray] = []
        for entry in found:
            project = project_id(entry.name) if entry.folder else None
            if project is None:
                continue
            kept = self._keys(project)
            if isinstance(kept, StoreUnavailable):
                return kept
            keys.extend(kept.canvases)
            strays.extend(kept.strays)
        return Held(FrozenList(sorted(keys)), FrozenList(strays))

    def canvases(
        self, issue: IssueKey
    ) -> Held[CanvasEntry | Broken] | StoreUnavailable:
        named = self._named(issue.project, issue.id)
        if isinstance(named, StoreUnavailable):
            return named
        listed: list[CanvasEntry | Broken] = []
        for name in named.canvases:
            key = CanvasKey(issue.project, issue.id, name)
            file = self.canvas(key)
            match file:
                case CanvasFile():
                    listed.append(canvas_entry_of(name, file))
                case StoreInvalid(error=error):
                    listed.append(Broken(name, error))
                case None:
                    return StoreUnavailable(
                        f"{self.root / _place(key)}: gone while read"
                    )
                case StoreUnavailable():
                    return file
        return Held(FrozenList(listed), named.strays)

    def canvas(
        self, key: CanvasKey
    ) -> CanvasFile | StoreInvalid | StoreUnavailable | None:
        path = self.root / _place(key)
        try:
            text = path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            return None
        except UnicodeDecodeError:
            return StoreUnavailable(f"{path}: {NOT_UTF8}")
        except OSError as error:
            return _unavailable(path, error)
        parsed = canvas_file_parse(text)
        if isinstance(parsed, CanvasFile):
            return parsed
        return StoreInvalid(key, parsed)

    def put_canvas(
        self, key: CanvasKey, file: CanvasFile
    ) -> Wrote | StoreUnavailable:
        return self._written(_place(key), canvas_file_encode(file))

    def _written(self, place: str, content: str) -> Wrote | StoreUnavailable:
        path = self.root / place
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            _ = path.write_bytes(content.encode())
        except OSError as error:
            return _unavailable(path, error)
        return Wrote(place)

    def _milestone_record(
        self, project: ProjectId, entry: Found
    ) -> Record | StoreUnavailable:
        place = f"{milestones(project)}/{entry.name}"
        slug = slug_read(entry.name.removesuffix(MARKDOWN_SUFFIX))
        if (
            not entry.name.endswith(MARKDOWN_SUFFIX)
            or slug is None
            or entry.folder
        ):
            return StoreUnavailable(f"{place}: isn't a milestone file")
        try:
            text = (self.root / place).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            return StoreUnavailable(f"{place}: {NOT_UTF8}")
        except OSError as error:
            return StoreUnavailable(f"{place}: {os_failure(error)}")
        decoded = decode(text)
        if isinstance(decoded, Refused):
            return StoreUnavailable(f"{place}: {decoded.reason}")
        return Record(slug.text, decoded)

    def milestones(
        self, project: ProjectId
    ) -> FrozenList[Record] | StoreUnavailable:
        found = self._found(milestones(project))
        if isinstance(found, StoreUnavailable):
            return found
        held: list[Record] = []
        for entry in found:
            record = self._milestone_record(project, entry)
            if isinstance(record, StoreUnavailable):
                return record
            held.append(record)
        return FrozenList(held)

    def _minted(self, project: ProjectId) -> Slug | StoreUnavailable:
        held = self.milestones(project)
        if isinstance(held, StoreUnavailable):
            return held
        return fresh(_candidates(self.now, self.draws), held) or (
            StoreUnavailable("no slug is free for the milestone")
        )

    def _saved(
        self, project: ProjectId, slug: Slug, milestone: Milestone
    ) -> Wrote | StoreUnavailable:
        return self._written(milestone_file(project, slug), encode(milestone))

    def open_milestone(
        self, project: ProjectId, milestone: Milestone
    ) -> Record | StoreUnavailable:
        slug = self._minted(project)
        if isinstance(slug, StoreUnavailable):
            return slug
        wrote = self._saved(project, slug, milestone)
        if isinstance(wrote, StoreUnavailable):
            return wrote
        return Record(slug.text, milestone)

    def save_milestone(
        self, project: ProjectId, record: Record
    ) -> Wrote | StoreUnavailable:
        slug = slug_read(record.key)
        if slug is None:
            return StoreUnavailable(
                f"{debug_quoted(record.key)} isn't a milestone slug"
            )
        return self._saved(project, slug, record.milestone)
