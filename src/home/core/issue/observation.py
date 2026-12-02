from dataclasses import dataclass, field, replace

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.findings import Finding
from home.core.flow.graph import Problem
from home.core.refusal import Refused
lazy from home.core.clock import UnixMillis
lazy from home.core.ids import ProjectId
lazy from home.core.issue.body import Body
lazy from home.core.issue.model import Issue
lazy from home.core.issue_ids import IssueId


@dataclass(frozen=True, slots=True)
class Locator:
    repository: str
    url: str | None
    addresses: FrozenOrderedDict[str, str] = field(
        default_factory=FrozenOrderedDict[str, str]
    )


@dataclass(frozen=True, slots=True)
class Unreadable:
    id: IssueId
    project: ProjectId
    title: str | None
    body: str | None
    created: UnixMillis | None
    reason: str


@dataclass(frozen=True, slots=True)
class Valid:
    issue: Issue
    body: Body


@dataclass(frozen=True, slots=True)
class Invalid:
    record: Unreadable


@dataclass(frozen=True, slots=True)
class Unavailable:
    record: Unreadable


@dataclass(frozen=True, slots=True)
class Deleted:
    record: Unreadable


type IssueState = Valid | Invalid | Unavailable | Deleted


@dataclass(frozen=True, slots=True)
class Observation:
    state: IssueState
    locator: Locator | None = None
    revision: str | None = None
    findings: FrozenList[Finding] = field(default_factory=FrozenList[Finding])
    flow_findings: FrozenList[Finding] = field(
        default_factory=FrozenList[Finding]
    )

    def id(self) -> IssueId:
        match self.state:
            case Valid(issue, _):
                return issue.id
            case Invalid(record) | Unavailable(record) | Deleted(record):
                return record.id

    def project(self) -> ProjectId:
        match self.state:
            case Valid(issue, _):
                return issue.project
            case Invalid(record) | Unavailable(record) | Deleted(record):
                return record.project

    def issue(self) -> Issue | None:
        match self.state:
            case Valid(issue, _):
                return issue
            case _:
                return None

    def body(self) -> Body | None:
        match self.state:
            case Valid(_, body):
                return body
            case _:
                return None

    def editable(self) -> tuple[Issue, Body] | Refused:
        match self.state:
            case Valid(issue, body):
                return issue, body
            case Invalid(record) | Unavailable(record) | Deleted(record):
                return Refused(record.reason)

    def created(self) -> UnixMillis | None:
        match self.state:
            case Valid(issue, _):
                return issue.created
            case Invalid(record) | Unavailable(record) | Deleted(record):
                return record.created

    def problem(self) -> Problem | None:
        match self.editable():
            case Refused(message):
                return Problem(self.project(), str(self.id()), None, message)
            case _:
                return None


def observation_mapped(issue: Issue, body: Body) -> Observation:
    mapped = replace(
        issue,
        body=body.body_text(),
        sections=body.sections(),
        checklist=body.checklist(),
    )
    return Observation(Valid(mapped, body))


def observation_invalid(record: Unreadable) -> Observation:
    return Observation(Invalid(record))


def observation(issue: Issue, body: Body) -> Observation:
    return observation_mapped(replace(issue, log=body.log()), body)
