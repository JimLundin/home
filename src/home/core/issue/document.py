import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import tomlkit
from ordered import FrozenList, FrozenOrderedDict
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import AoT, InlineTable, Table

from home.core.backend.root import debug_quoted
from home.core.decoding import Invalid, TomlValue, decode_toml
from home.core.ids import ProjectId, project_id
from home.core.issue.body import Body, body_of
from home.core.issue.model import STAGE
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
lazy from home.core.flow.vocabulary import Relation
lazy from home.core.tracker import Ids

LAST_C0_CONTROL = 0x1F

DELETE = 0x7F

ID = "id"

TITLE = "title"

KIND = "kind"

STATUS = "status"

PROJECT = "project"

TARGET = "id"

FENCE = "+++"

COMMENT_INDENT = "    "

MAX_BASIC_SINGLE_LINE_QUOTES = 0

MAX_BASIC_MULTILINE_QUOTES = 2

MAX_LITERAL_MULTILINE_QUOTES = 2

QUOTED_OR_COMMENT = re.compile(
    r"""\"\"\"(?:\\.|[^\\])*?\"\"\"|'''.*?'''|\"(?:\\.|[^\"\\\n])*\"|'[^'\n]*'|#[^\n]*""",
    re.DOTALL,
)

_BASIC_ESCAPES: Final = FrozenOrderedDict({
    "\b": "\\b",
    "\t": "\\t",
    "\f": "\\f",
    "\r": "\\r",
    "\\": "\\\\",
})


@dataclass(frozen=True, slots=True)
class Front:
    id: str | None
    title: str | None
    kind: str | None
    status: str | None
    stage: str | None
    rest: FrozenOrderedDict[str, TomlValue]


@dataclass(frozen=True, slots=True)
class _Span:
    start: int
    end: int
    is_table: bool


type _Spans = FrozenOrderedDict[str, _Span]


def _is_control(character: str) -> bool:
    return ord(character) <= LAST_C0_CONTROL or ord(character) == DELETE


def _longest_run(text: str, character: str) -> int:
    return max(
        (
            len(run.group())
            for run in re.finditer(f"{re.escape(character)}+", text)
        ),
        default=0,
    )


def _escaped_in_basic(character: str, *, multiline: bool) -> str:
    if character == "\n" and multiline:
        return character
    if character == "\n":
        return "\\n"
    named = _BASIC_ESCAPES.get(character)
    if named is not None:
        return named
    if _is_control(character):
        return f"\\u{ord(character):04X}"
    return character


def _basic_body(text: str, *, multiline: bool) -> str:
    longest = (
        MAX_BASIC_MULTILINE_QUOTES
        if multiline
        else MAX_BASIC_SINGLE_LINE_QUOTES
    )
    pieces: list[str] = []
    quotes = 0
    for character in text:
        quotes = quotes + 1 if character == '"' else 0
        if quotes > longest:
            pieces.append('\\"')
            quotes = 0
        else:
            pieces.append(_escaped_in_basic(character, multiline=multiline))
    return "".join(pieces)


def _basic(text: str, *, multiline: bool) -> str:
    delimiter = '"""' if multiline else '"'
    prefix = "\n" if multiline and "\n" in text else ""
    return f"{delimiter}{prefix}{_basic_body(text, multiline=multiline)}{delimiter}"


def _multiline_literal(text: str) -> str:
    prefix = "\n" if "\n" in text else ""
    return f"'''{prefix}{text}'''"


@dataclass(frozen=True, slots=True)
class _Metrics:
    codes: bool
    backslash: bool
    newline: bool
    double: int
    single: int


def _metrics(text: str) -> _Metrics:
    return _Metrics(
        codes=any(_is_control(c) and c not in {"\t", "\n"} for c in text),
        backslash="\\" in text,
        newline="\n" in text,
        double=_longest_run(text, '"'),
        single=_longest_run(text, "'"),
    )


def _basic_pretty(text: str, metrics: _Metrics) -> str | None:
    if metrics.codes or metrics.backslash or metrics.double or metrics.newline:
        return None
    return _basic(text, multiline=False)


def _literal(text: str, metrics: _Metrics) -> str | None:
    if metrics.codes or metrics.single or metrics.newline:
        return None
    return f"'{text}'"


def _multiline_basic_pretty(text: str, metrics: _Metrics) -> str | None:
    if (
        metrics.codes
        or metrics.backslash
        or metrics.double > MAX_BASIC_MULTILINE_QUOTES
    ):
        return None
    return _basic(text, multiline=True)


def _multiline_literal_pretty(text: str, metrics: _Metrics) -> str | None:
    if metrics.codes or metrics.single > MAX_LITERAL_MULTILINE_QUOTES:
        return None
    return _multiline_literal(text)


def toml_string(text: str) -> str:
    metrics = _metrics(text)
    preferred = (
        _basic_pretty(text, metrics),
        _literal(text, metrics),
        _multiline_basic_pretty(text, metrics),
        _multiline_literal_pretty(text, metrics),
    )
    return next(
        (found for found in preferred if found is not None),
        _basic(text, multiline=metrics.newline),
    )


def _bare(key: str) -> bool:
    return bool(key) and all(
        character.isascii() and (character.isalnum() or character in "_-")
        for character in key
    )


def key_text(key: str) -> str:
    return key if _bare(key) else toml_string(key)


def _array_with_comments(previous: str, value: str) -> str | None:
    if not (value.startswith("[") and value.endswith("]")):
        return None
    elements = value.removeprefix("[").removesuffix("]")
    comments = "".join(
        f"{COMMENT_INDENT}{found.group()}\n"
        for found in QUOTED_OR_COMMENT.finditer(previous)
        if found.group().startswith("#")
    )
    if not comments:
        return None
    kept = f"{COMMENT_INDENT}{elements}\n" if elements else ""
    return f"[\n{comments}{kept}]"


def _value_spans(front: str) -> _Spans | None:
    try:
        document = tomlkit.parse(front)
    except TOMLKitError:
        return None
    cursor = 0
    spans: list[tuple[str, _Span]] = []
    for key, item in document.body:
        if key is None or isinstance(item, AoT) or type(item) is Table:
            continue
        found = re.compile(
            rf"^[ \t]*{re.escape(key.as_string().strip())}[ \t]*=[ \t]*",
            re.MULTILINE,
        ).search(front, cursor)
        if found is None:
            return None
        end = found.end() + len(item.as_string())
        cursor = end
        spans.append((
            key.key,
            _Span(found.end(), end, is_table=isinstance(item, InlineTable)),
        ))
    return FrozenOrderedDict(spans)


@dataclass(frozen=True, slots=True)
class Document:
    front: FrozenList[str]
    body: Body

    def text(self) -> str:
        return f"{FENCE}\n{'\n'.join(self.front)}\n{FENCE}\n{self.body.text()}"

    def _front_text(self) -> str:
        return "\n".join(self.front)

    def front_matter(self) -> Front | Refused:
        table = decode_toml(self._front_text(), Mapping[str, TomlValue])
        if isinstance(table, Invalid):
            return Refused(f"its front matter: {table.reason}")
        rest = dict(table)
        words = {
            name: found
            if isinstance(found := rest.pop(name, None), str)
            else None
            for name in (ID, TITLE, KIND, STATUS, STAGE)
        }
        return Front(
            words.get(ID),
            words.get(TITLE),
            words.get(KIND),
            words.get(STATUS),
            words.get(STAGE),
            FrozenOrderedDict(sorted(rest.items(), key=_entry_key)),
        )

    def set(self, key: str, value: str) -> Document | None:
        front = self._front_text()
        spans = _value_spans(front)
        if spans is None:
            return None
        found = spans.get(key)
        if found is not None:
            replaced = _array_with_comments(
                front[found.start : found.end], value
            )
            edited = (
                front[: found.start]
                + (replaced if replaced is not None else value)
                + front[found.end :]
            )
        else:
            edited = _inserted(front, spans, key, value)
        return Document(FrozenList(edited.split("\n")), self.body)


def _entry_key(entry: tuple[str, TomlValue]) -> str:
    name, _ = entry
    return name


def _inserted(front: str, spans: _Spans, key: str, value: str) -> str:
    ends = [span.end for span in spans.values() if not span.is_table]
    if not ends:
        return f"{key_text(key)} = {value}\n{front}"
    end = max(ends)
    newline = front.find("\n", end)
    at = newline if newline >= 0 else len(front)
    return f"{front[:at]}\n{key_text(key)} = {value}{front[at:]}"


def document_of(text: str) -> Document | Refused:
    unix = text.removeprefix("﻿").replace("\r\n", "\n")
    first, *lines = unix.split("\n")
    missing = Refused("it has no +++ front matter")
    if first != FENCE:
        return missing
    try:
        closing = lines.index(FENCE)
    except ValueError:
        return missing
    return Document(
        FrozenList(lines[:closing]), body_of("\n".join(lines[closing + 1 :]))
    )


def document_new(front: FrozenList[tuple[str, str]], body: Body) -> Document:
    return Document(
        FrozenList(f"{key_text(key)} = {value}" for key, value in front), body
    )


def _target(
    value: TomlValue, origin: ProjectId, ids: Ids
) -> IssueKey | Refused:
    match value:
        case str() as text:
            return _read_in(origin, text, ids)
        case Mapping() as named:
            return _named_target(named, origin, ids)
        case _:
            return Refused("is not an issue")


def _read_in(project: ProjectId, text: str, ids: Ids) -> IssueKey | Refused:
    read = ids.read(project, text)
    if isinstance(read, IssueId):
        return IssueKey(project, read)
    return Refused(read.said(project, text))


def _named_project(
    named: Mapping[str, TomlValue], origin: ProjectId
) -> ProjectId | Refused:
    if PROJECT not in named:
        return origin
    match named.get(PROJECT):
        case str() as text:
            parsed = project_id(text)
            return (
                parsed
                if parsed is not None
                else Refused(f"{debug_quoted(text)} is no project ID")
            )
        case _:
            return Refused("its project is no project ID")


def _named_target(
    named: Mapping[str, TomlValue], origin: ProjectId, ids: Ids
) -> IssueKey | Refused:
    project = _named_project(named, origin)
    if isinstance(project, Refused):
        return project
    match named.get(TARGET):
        case str() as text:
            pass
        case _:
            return Refused("names no issue ID")
    extra = next(
        iter(sorted(key for key in named if key not in {PROJECT, TARGET})), None
    )
    if extra is not None:
        return Refused(f"{debug_quoted(extra)} is not a project or an id")
    return _read_in(project, text, ids)


def _all_targets(
    values: FrozenList[TomlValue], origin: ProjectId, ids: Ids
) -> FrozenList[IssueKey] | Refused:
    found: list[IssueKey] = []
    for value in values:
        target = _target(value, origin, ids)
        if isinstance(target, Refused):
            return target
        found.append(target)
    return FrozenList(found)


def targets(
    relation: Relation, value: TomlValue, origin: ProjectId, ids: Ids
) -> FrozenList[IssueKey] | Refused:
    match (relation.many, value):
        case (True, [*values]) if not isinstance(value, str):
            return _all_targets(FrozenList(values), origin, ids)
        case (False, [*_]) if not isinstance(value, str):
            return Refused("points to one issue, not a list")
        case _:
            found = _target(value, origin, ids)
            return found if isinstance(found, Refused) else FrozenList((found,))


def _named_value(key: IssueKey, origin: ProjectId) -> TomlValue:
    if key.project == origin:
        return str(key.id)
    return {TARGET: str(key.id), PROJECT: str(key.project)}


def relation_value(
    *, many: bool, keys: FrozenList[IssueKey], origin: ProjectId
) -> TomlValue:
    match keys:
        case [one] if not many:
            return _named_value(one, origin)
        case _:
            return [_named_value(key, origin) for key in keys]
