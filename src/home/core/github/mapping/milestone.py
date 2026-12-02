from dataclasses import dataclass, replace

from ordered import FrozenOrderedDict

from home.core.backend.root import RUST_WHITESPACE
from home.core.github.configuration import (
    Configuration,
    FieldMapping,
    FieldSource,
)
from home.core.issue.model import Datum, Issue, Text
from home.core.issue.native import IssueWrite, Milestone, NativeIssue
from home.core.milestone.root import followed
lazy from home.core.flow.vocabulary import Flow


@dataclass(frozen=True, slots=True)
class WantedKept:
    pass


@dataclass(frozen=True, slots=True)
class WantedSet:
    title: str


@dataclass(frozen=True, slots=True)
class WantedCleared:
    pass


type Wanted = WantedKept | WantedSet | WantedCleared


def _milestone_mapping(
    flow: Flow, config: Configuration, kind: str
) -> FieldMapping | None:
    return next(
        (
            mapping
            for mapping in config.fields
            if mapping.source is FieldSource.MILESTONE
            and flow.field(kind, mapping.name) is not None
        ),
        None,
    )


def overlay(
    flow: Flow, config: Configuration, native: NativeIssue, issue: Issue
) -> Issue:
    match (native.milestone, _milestone_mapping(flow, config, issue.kind)):
        case (str() as title, FieldMapping() as mapping) if (
            followed(flow, issue) is None
        ):
            held = {**issue.fields, mapping.name: Text(title)}
            return replace(
                issue, fields=FrozenOrderedDict(sorted(held.items()))
            )
        case _:
            return issue


def wanted_of(value: Datum) -> Wanted | None:
    match value:
        case Text(title) if not title.strip(RUST_WHITESPACE):
            return WantedCleared()
        case Text(title):
            return WantedSet(title.strip(RUST_WHITESPACE))
        case _:
            return None


def wanted_write(wanted: Wanted, held: str | None) -> IssueWrite | None:
    match wanted:
        case WantedKept():
            return None
        case WantedSet(title):
            to = title
        case WantedCleared():
            to = None
    return Milestone(held, to) if to != held else None


def following(
    config: Configuration, observed: NativeIssue, title: str | None
) -> IssueWrite | None:
    if not any(
        mapping.source is FieldSource.MILESTONE for mapping in config.fields
    ):
        return None
    wanted = WantedSet(title) if title is not None else WantedCleared()
    return wanted_write(wanted, observed.milestone)
