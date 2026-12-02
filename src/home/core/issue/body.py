from dataclasses import dataclass, replace
from enum import Enum

from ordered import FrozenList

from home.core.backend.root import RUST_WHITESPACE
from home.core.issue.model import ChecklistItem, Entry, Section, entry_of
from home.core.refusal import Refused

HEADING_PREFIX = "## "

FENCE_MARKERS = "`~"

MAX_FENCE_INDENT = 3

MIN_FENCE_WIDTH = 3

CONTINUATION = "  "

ITEM_PREFIXES = (("- [x] ", True), ("- [X] ", True), ("- [ ] ", False))


class _Part(Enum):
    SECTION = ""
    CHECKLIST = "Checklist"
    NOTES = "Notes"


@dataclass(frozen=True, slots=True)
class _Place:
    part: _Part
    is_section_heading: bool
    outside_code_fence: bool


@dataclass(frozen=True, slots=True)
class _Open:
    marker: str
    width: int


@dataclass(frozen=True, slots=True)
class _Prose:
    pass


@dataclass(frozen=True, slots=True)
class _Opening:
    info: str


@dataclass(frozen=True, slots=True)
class _Fenced:
    pass


@dataclass(frozen=True, slots=True)
class _Closing:
    pass


type _Line = _Prose | _Opening | _Fenced | _Closing


def _trimmed(text: str) -> str:
    return text.strip(RUST_WHITESPACE)


def _lines(text: str) -> FrozenList[str]:
    *terminated, last = text.split("\n")
    return FrozenList((
        *(line.removesuffix("\r") for line in terminated),
        *([last] if last else []),
    ))


def _split_inclusive(text: str) -> FrozenList[str]:
    *terminated, last = text.split("\n")
    return FrozenList((
        *(f"{line}\n" for line in terminated),
        *([last] if last else []),
    ))


def checklist_line(item: ChecklistItem) -> str:
    mark = "x" if item.done else " "
    return f"- [{mark}] {item.text}"


def _log_lines(entry: Entry) -> FrozenList[str]:
    first, *others = str(entry).split("\n")
    return FrozenList((
        f"- {first}",
        *(f"{CONTINUATION}{line}" for line in others),
    ))


def log_line(entry: Entry) -> str:
    return "\n".join(_log_lines(entry))


def _item(line: str) -> ChecklistItem | None:
    return next(
        (
            ChecklistItem(done, line.removeprefix(prefix))
            for prefix, done in ITEM_PREFIXES
            if line.startswith(prefix)
        ),
        None,
    )


def _heading_of(line: str) -> str:
    return _trimmed(line.removeprefix(HEADING_PREFIX))


def _fence_line(line: str) -> tuple[str, int, str] | None:
    rest = line.lstrip(" ")
    marker = rest[:1]
    width = len(rest) - len(rest.lstrip(marker)) if marker else 0
    if (
        len(line) - len(rest) > MAX_FENCE_INDENT
        or width < MIN_FENCE_WIDTH
        or marker not in FENCE_MARKERS
    ):
        return None
    return marker, width, rest[width:]


def _fence_step(
    open_fence: _Open | None, line: str
) -> tuple[_Open | None, _Line]:
    fence = _fence_line(line)
    if fence is not None:
        marker, width, suffix = fence
        match open_fence:
            case _Open(open_marker, minimum) if (
                open_marker == marker
                and width >= minimum
                and not _trimmed(suffix)
            ):
                return None, _Closing()
            case None if marker == "~" or "`" not in suffix:
                return _Open(marker, width), _Opening(_trimmed(suffix))
            case _:
                pass
    return open_fence, _Fenced() if open_fence is not None else _Prose()


def _markdown(rest: FrozenList[str]) -> FrozenList[tuple[str, bool]]:
    marked: list[tuple[str, bool]] = []
    open_fence: _Open | None = None
    for line in rest:
        open_fence, kind = _fence_step(open_fence, line)
        marked.append((line, isinstance(kind, _Prose)))
    return FrozenList(marked)


def _part_named(heading: str) -> _Part:
    try:
        return _Part(_trimmed(heading))
    except ValueError:
        return _Part.SECTION


def _placed(rest: FrozenList[str]) -> FrozenList[tuple[str, _Place]]:
    part = _Part.SECTION
    placed: list[tuple[str, _Place]] = []
    for line, outside_code_fence in _markdown(rest):
        is_heading = outside_code_fence and line.startswith(HEADING_PREFIX)
        if is_heading:
            part = _part_named(line.removeprefix(HEADING_PREFIX))
        placed.append((line, _Place(part, is_heading, outside_code_fence)))
    return FrozenList(placed)


def _items(rest: FrozenList[str]) -> FrozenList[tuple[int, ChecklistItem]]:
    return FrozenList(
        (at, found)
        for at, (line, place) in enumerate(_placed(rest))
        if place.part is _Part.CHECKLIST
        and not place.is_section_heading
        and place.outside_code_fence
        and (found := _item(line)) is not None
    )


def _body_end(rest: FrozenList[str]) -> int:
    return next(
        (
            at
            for at, (_, place) in enumerate(_placed(rest))
            if place.is_section_heading and place.part is not _Part.SECTION
        ),
        len(rest),
    )


def _section(rest: FrozenList[str], part: _Part) -> tuple[int, int] | None:
    headings = [
        (at, place.part)
        for at, (_, place) in enumerate(_placed(rest))
        if place.is_section_heading
    ]
    for position, (start, found) in enumerate(headings):
        if found is part:
            following = headings[position + 1 :]
            end = next((at for at, _ in following), len(rest))
            return start, end
    return None


def _append(
    rest: FrozenList[str],
    part: _Part,
    before: _Part | None,
    lines: FrozenList[str],
) -> FrozenList[str]:
    span = _section(rest, part)
    if span is not None:
        start, end = span
        last = next(
            (
                at
                for at, line in reversed(list(enumerate(rest))[start:end])
                if _trimmed(line)
            ),
            start,
        )
        return FrozenList((*rest[: last + 1], *lines, *rest[last + 1 :]))
    section = (f"{HEADING_PREFIX}{part.value}", *lines)
    other = _section(rest, before) if before is not None else None
    if other is not None:
        at, _ = other
        return FrozenList((*rest[:at], *section, "", *rest[at:]))
    spacer = ("",) if any(_trimmed(line) for line in rest[-1:]) else ()
    return FrozenList((*rest, *spacer, *section))


def _sections(rest: FrozenList[str]) -> FrozenList[Section]:
    groups: list[tuple[str, list[str]]] = []
    in_sections = (
        (line, place.is_section_heading)
        for line, place in _placed(rest)
        if place.part is _Part.SECTION
    )
    for line, is_heading in in_sections:
        if is_heading:
            groups.append((_heading_of(line), []))
            continue
        if not groups:
            groups.append(("", []))
        *_, (_, lines) = groups
        lines.append(line)
    drafts = (
        Section(heading, _trimmed("\n".join(lines)))
        for heading, lines in groups
    )
    return FrozenList(draft for draft in drafts if draft.heading or draft.text)


def _logged(entries: FrozenList[Entry], line: str) -> FrozenList[Entry]:
    if line.startswith("- "):
        return FrozenList((*entries, entry_of(line.removeprefix("- "))))
    if line.startswith(CONTINUATION) and entries:
        *earlier, last = entries
        more = line.removeprefix(CONTINUATION)
        return FrozenList((
            *earlier,
            replace(last, text=f"{last.text}\n{more}"),
        ))
    return entries


def _log(rest: FrozenList[str]) -> FrozenList[Entry]:
    entries: FrozenList[Entry] = FrozenList()
    for line, place in _placed(rest):
        if (
            place.part is _Part.NOTES
            and not place.is_section_heading
            and place.outside_code_fence
        ):
            entries = _logged(entries, line)
    return entries


@dataclass(frozen=True, slots=True)
class Body:
    rest: FrozenList[str]

    def text(self) -> str:
        return "".join(f"{line}\n" for line in self.rest)

    def sections(self) -> FrozenList[Section]:
        return _sections(self.rest)

    def body_text(self) -> str:
        return _trimmed("\n".join(self.rest[: _body_end(self.rest)]))

    def checklist(self) -> FrozenList[ChecklistItem]:
        return FrozenList(found for _, found in _items(self.rest))

    def log(self) -> FrozenList[Entry]:
        return _log(self.rest)

    def body(self, body: str) -> Body:
        end = _body_end(self.rest)
        spacer = ("",) if end < len(self.rest) else ()
        return Body(FrozenList(("", *_lines(body), *spacer, *self.rest[end:])))

    def add_item(self, text: str) -> Body:
        line = checklist_line(ChecklistItem(done=False, text=text))
        return Body(
            _append(
                self.rest, _Part.CHECKLIST, _Part.NOTES, FrozenList((line,))
            )
        )

    def check(self, index: int, *, done: bool) -> Body | None:
        found = _items(self.rest)[index : index + 1] if index >= 0 else ()
        match found:
            case [(at, item)]:
                line = checklist_line(ChecklistItem(done, item.text))
                return Body(
                    FrozenList((*self.rest[:at], line, *self.rest[at + 1 :]))
                )
            case _:
                return None

    def remove_item(self, index: int) -> Body | None:
        found = _items(self.rest)[index : index + 1] if index >= 0 else ()
        match found:
            case [(at, _)]:
                return Body(FrozenList((*self.rest[:at], *self.rest[at + 1 :])))
            case _:
                return None

    def log_entry(self, entry: Entry) -> Body:
        return Body(_append(self.rest, _Part.NOTES, None, _log_lines(entry)))


def body_new(sections: FrozenList[str], first: Entry) -> Body:
    headings = (
        line
        for heading in sections
        for line in (f"{HEADING_PREFIX}{heading}", "")
    )
    return Body(
        FrozenList((
            "",
            *headings,
            f"{HEADING_PREFIX}Notes",
            "",
            *_log_lines(first),
        ))
    )


def body_of(text: str) -> Body:
    return Body(_lines(text))


@dataclass(frozen=True, slots=True)
class _Footer:
    open_fence: _Open | None
    opened: tuple[int, int] | None
    closed: tuple[int, int, int, int] | None
    offset: int


def _footer_step(state: _Footer, raw: str, info: str) -> _Footer | Refused:
    end = state.offset + len(raw)
    open_fence, kind = _fence_step(state.open_fence, raw.rstrip("\r\n"))
    moved = replace(state, open_fence=open_fence, offset=end)
    match kind:
        case _Opening(name) if name == info:
            if state.closed is not None:
                return Refused(f"duplicate {info} footer")
            return replace(moved, opened=(state.offset, end))
        case _Closing() if state.opened is not None:
            start, contents = state.opened
            return replace(
                moved, opened=None, closed=(start, contents, state.offset, end)
            )
        case _:
            return moved


def footer(text: str, info: str) -> tuple[str, str] | Refused | None:
    state = _Footer(None, None, None, 0)
    for raw in _split_inclusive(text):
        stepped = _footer_step(state, raw, info)
        if isinstance(stepped, Refused):
            return stepped
        state = stepped
    if state.opened is not None:
        return Refused(f"unclosed {info} footer")
    if state.closed is None:
        return None
    start, contents_start, contents_end, end = state.closed
    if _trimmed(text[end:]):
        return Refused(f"the {info} footer must be the final block")
    return text[:start], text[contents_start:contents_end]
