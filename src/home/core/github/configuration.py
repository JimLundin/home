from dataclasses import dataclass
from enum import Enum
from itertools import starmap

from ordered import FrozenList
from pydantic import BaseModel

from home.core.backend.root import debug_quoted
from home.core.decoding import Invalid, decode_toml
from home.core.flow.vocabulary import (
    Field,
    FieldRole,
    FieldTypeEnum,
    Flow,
    Role,
)
from home.core.github.board import field_of
from home.core.milestone.root import FIELD as MILESTONE_FIELD
from home.core.refusal import Refused
lazy from home.core.ids import ProjectId


@dataclass(frozen=True, slots=True)
class Defaults:
    open: str
    completed: str
    not_planned: str
    closed: str


class FieldSource(Enum):
    BOARD = "board"
    CREATION_TIME = "creation_time"
    ORDINARY_LABELS = "ordinary_labels"
    METADATA = "metadata"
    MILESTONE = "milestone"


@dataclass(frozen=True, slots=True)
class FieldMapping:
    name: str
    source: FieldSource


@dataclass(frozen=True, slots=True)
class Configuration:
    project: ProjectId
    defaults: Defaults
    fields: FrozenList[FieldMapping]


class DefaultsTable(BaseModel, frozen=True, extra="forbid"):
    open: str
    completed: str
    not_planned: str
    closed: str


class ConfigurationFile(BaseModel, frozen=True, extra="forbid"):
    defaults: DefaultsTable | None = None


def _status(flow: Flow, project: ProjectId, role: Role) -> str | Refused:
    held = flow.holding(project, role)
    if held is None:
        return Refused(f"the flow has no {role.word()} status")
    return held


def _derived(flow: Flow, project: ProjectId) -> Defaults | Refused:
    open_status = _status(flow, project, Role.IDLE)
    completed = _status(flow, project, Role.TERMINAL)
    not_planned = _status(flow, project, Role.DROPPED)
    for found in (completed, open_status, not_planned):
        if isinstance(found, Refused):
            return found
    return Defaults(
        open=str(open_status),
        completed=str(completed),
        not_planned=str(not_planned),
        closed=str(completed),
    )


def _allowed(name: str, role: Role) -> bool:
    match name:
        case "open":
            return role not in {Role.TERMINAL, Role.DROPPED}
        case "completed":
            return role is Role.TERMINAL
        case "not_planned":
            return role is Role.DROPPED
        case _:
            return role in {Role.TERMINAL, Role.DROPPED}


def _default_problem(
    flow: Flow, project: ProjectId, name: str, value: str
) -> Refused | None:
    status = flow.status(project, value)
    if status is None:
        return Refused(
            f"default {name}: no status is called {debug_quoted(value)}"
        )
    if not _allowed(name, status.role):
        return Refused(
            f"default {name}: status {debug_quoted(value)} has an incompatible role"
        )
    return None


def _check_defaults(
    defaults: Defaults, flow: Flow, project: ProjectId
) -> Refused | None:
    declared = (
        ("open", defaults.open),
        ("completed", defaults.completed),
        ("not_planned", defaults.not_planned),
        ("closed", defaults.closed),
    )
    problems = (
        _default_problem(flow, project, name, value) for name, value in declared
    )
    return next((problem for problem in problems if problem is not None), None)


def _source(declared: Field) -> FieldSource:
    if declared.role is FieldRole.CREATED:
        return FieldSource.CREATION_TIME
    if declared.role is FieldRole.LABELS:
        return FieldSource.ORDINARY_LABELS
    if declared.name == MILESTONE_FIELD:
        return FieldSource.MILESTONE
    if field_of(declared.name) is not None and isinstance(
        declared.value, FieldTypeEnum
    ):
        return FieldSource.BOARD
    return FieldSource.METADATA


def _fields(flow: Flow) -> FrozenList[FieldMapping]:
    declared = [
        *flow.fields,
        *(field for kind in flow.kinds for field in kind.fields),
    ]
    sources = {field.name: _source(field) for field in reversed(declared)}
    return FrozenList(starmap(FieldMapping, sorted(sources.items())))


def _defaults(
    file: ConfigurationFile, flow: Flow, project: ProjectId
) -> Defaults | Refused:
    if file.defaults is None:
        return _derived(flow, project)
    return Defaults(
        file.defaults.open,
        file.defaults.completed,
        file.defaults.not_planned,
        file.defaults.closed,
    )


def load(text: str, flow: Flow, project: ProjectId) -> Configuration | Refused:
    file = decode_toml(text, ConfigurationFile)
    if isinstance(file, Invalid):
        return Refused(file.reason)
    defaults = _defaults(file, flow, project)
    if isinstance(defaults, Refused):
        return defaults
    problem = _check_defaults(defaults, flow, project)
    if problem is not None:
        return problem
    return Configuration(project, defaults, _fields(flow))
