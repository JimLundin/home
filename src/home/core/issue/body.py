from dataclasses import dataclass, replace

from ordered import FrozenList

from home.core.issue.model import Section
from home.core.refusal import Refused

HEADING_PREFIX = "## "

FENCE_MARKERS = "`~"

MAX_FENCE_INDENT = 3

MIN_FENCE_WIDTH = 3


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
    return text.strip()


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


def _sections(rest: FrozenList[str]) -> FrozenList[Section]:
    groups: list[tuple[str, list[str]]] = []
    for line, outside_code_fence in _markdown(rest):
        if outside_code_fence and line.startswith(HEADING_PREFIX):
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


@dataclass(frozen=True, slots=True)
class Body:
    rest: FrozenList[str]

    def text(self) -> str:
        return "".join(f"{line}\n" for line in self.rest)

    def sections(self) -> FrozenList[Section]:
        return _sections(self.rest)

    def body_text(self) -> str:
        return _trimmed("\n".join(self.rest))


def body_given(text: str) -> Body:
    return Body(FrozenList(("", *_lines(text))))


def body_new(sections: FrozenList[str]) -> Body:
    headings = (
        line
        for heading in sections
        for line in (f"{HEADING_PREFIX}{heading}", "")
    )
    return Body(FrozenList(("", *headings)))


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
