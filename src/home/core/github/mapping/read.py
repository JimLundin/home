from dataclasses import dataclass, field

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import debug_quoted
from home.core.clock import UnixMillis, secs, subsec_millis
from home.core.flow.change import stamp
from home.core.flow.findings import Finding
from home.core.flow.vocabulary import Field, Flow, Role, Severity
from home.core.github import board
from home.core.github.configuration import Configuration, FieldSource
from home.core.issue.model import Datum, Text, Texts
lazy from home.core.github.access import Repositories
lazy from home.core.github.native import Record
lazy from home.core.ids import ProjectId
lazy from home.core.issue.native import NativeIssue
lazy from home.core.tracker import Ids

CREATION_TIME_PRECISION = 3

GITHUB_CLOSED_COMPLETED = "completed"

GITHUB_CLOSED_NOT_PLANNED = "not_planned"

GITHUB_REOPENED = "reopened"


@dataclass(frozen=True, slots=True)
class Reading:
    flow: Flow
    config: Configuration
    ids: Ids
    repositories: Repositories
    project: ProjectId
    subject: str = ""


@dataclass(frozen=True, slots=True)
class StatusRead:
    name: str
    findings: FrozenList[Finding] = field(default_factory=FrozenList[Finding])


def problem(subject: str, message: str) -> Finding:
    return Finding(Severity.ERROR, subject, message)


def warning(subject: str, message: str) -> Finding:
    return Finding(Severity.WARN, subject, message)


def kind(flow: Flow, native: NativeIssue) -> str:
    named = (
        board.kind_of(flow, native.issue_type)
        if native.issue_type is not None
        else None
    )
    return named if named is not None else flow.default_kind


def stage(native: NativeIssue) -> str | None:
    return native.board.get(board.STAGE)


def creation_time(created: UnixMillis) -> str:
    to_second = stamp(secs(created))
    fraction = subsec_millis(created)
    if fraction == 0:
        return to_second
    return (
        f"{to_second.removesuffix('Z')}.{fraction:0{CREATION_TIME_PRECISION}}Z"
    )


def _mapped(
    record: Record, source: FieldSource, declared: Field
) -> Datum | None:
    match source:
        case FieldSource.CREATION_TIME:
            return Text(creation_time(record.created))
        case FieldSource.ORDINARY_LABELS:
            return Texts(record.native.labels)
        case FieldSource.BOARD:
            held = board.field_of(declared.name)
            value = record.native.board.get(held) if held is not None else None
            return Text(value) if value is not None else declared.default
        case FieldSource.METADATA | FieldSource.MILESTONE:
            return None


def fields(
    record: Record,
    reading: Reading,
    kind_name: str,
    metadata: FrozenOrderedDict[str, Datum],
) -> FrozenOrderedDict[str, Datum]:
    mapped = (
        (declared.name, _mapped(record, mapping.source, declared))
        for mapping in reading.config.fields
        if (declared := reading.flow.field(kind_name, mapping.name)) is not None
    )
    merged = {
        **metadata,
        **{name: value for name, value in mapped if value is not None},
    }
    return FrozenOrderedDict(sorted(merged.items()))


def _closed_role(record: NativeIssue) -> Role | None:
    match (record.open, record.reason):
        case (False, "completed"):
            return Role.TERMINAL
        case (False, "not_planned"):
            return Role.DROPPED
        case _:
            return None


def _expected_reason(role: Role) -> str | None:
    match role:
        case Role.TERMINAL:
            return GITHUB_CLOSED_COMPLETED
        case Role.DROPPED:
            return GITHUB_CLOSED_NOT_PLANNED
        case _:
            return None


def _with(finding: Finding, name: str) -> StatusRead:
    return StatusRead(name, FrozenList((finding,)))


def _advisory(
    record: NativeIssue, expected: str | None, name: str, subject: str
) -> StatusRead:
    wanted = expected if expected is not None else GITHUB_REOPENED
    if record.reason is not None and record.reason != wanted:
        return _with(
            warning(
                subject,
                f"native state reason {debug_quoted(record.reason)} differs from board Status {debug_quoted(name)}",
            ),
            name,
        )
    return StatusRead(name)


def _on_board(
    record: NativeIssue, reading: Reading, name: str, declared: Role
) -> StatusRead:
    within = _closed_role(record)
    first = (
        reading.flow.holding(reading.config.project, within)
        if within is not None and within is not declared
        else None
    )
    if first is not None:
        return StatusRead(first)
    expected = _expected_reason(declared)
    if (expected is None) != record.open:
        state = "open" if record.open else "closed"
        return _with(
            problem(
                reading.subject,
                f"board Status {debug_quoted(name)} conflicts with native {state} state",
            ),
            name,
        )
    return _advisory(record, expected, name, reading.subject)


def _by_default(record: NativeIssue, reading: Reading) -> StatusRead:
    defaults = reading.config.defaults
    match (record.open, record.reason):
        case (True, None | "reopened"):
            return StatusRead(defaults.open)
        case (False, None):
            return StatusRead(defaults.closed)
        case (False, "completed"):
            return StatusRead(defaults.completed)
        case (False, "not_planned"):
            return StatusRead(defaults.not_planned)
        case (_, str() as other):
            return _with(
                problem(
                    reading.subject,
                    f"unsupported native state reason {debug_quoted(other)} without a board Status",
                ),
                "",
            )


def status(record: NativeIssue, reading: Reading) -> StatusRead:
    match record.board.get(board.STATUS):
        case None:
            return _by_default(record, reading)
        case str() as held:
            return _declared(record, reading, held)


def _declared(record: NativeIssue, reading: Reading, held: str) -> StatusRead:
    declared = reading.flow.status(reading.config.project, held)
    if declared is None:
        return _with(
            problem(
                reading.subject,
                f"board Status {debug_quoted(held)} is not on the project's board",
            ),
            held,
        )
    return _on_board(record, reading, held, declared.role)
