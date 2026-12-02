from dataclasses import dataclass
from enum import Enum
from itertools import starmap

from ordered import FrozenList
from pydantic import BaseModel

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


class ConfigurationFile(BaseModel, frozen=True, extra="forbid"):
    pass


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


def load(text: str, flow: Flow, project: ProjectId) -> Configuration | Refused:
    file = decode_toml(text, ConfigurationFile)
    if isinstance(file, Invalid):
        return Refused(file.reason)
    defaults = _derived(flow, project)
    if isinstance(defaults, Refused):
        return defaults
    return Configuration(project, defaults, _fields(flow))
