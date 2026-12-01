from dataclasses import dataclass
from typing import override

from home.core.ids import ProjectId, Slug, TrackerId, slug_read
from home.core.refusal import Refused

ISSUE_ID_MIN_LENGTH = 1

KEPT_ISSUE_ID_REFUSAL = "a kept issue id is a non-empty string"


@dataclass(frozen=True, order=True, slots=True)
class IssueId:
    text: str

    @override
    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, order=True, slots=True)
class IssueKey:
    project: ProjectId
    id: IssueId

    @override
    def __str__(self) -> str:
        return f"{self.id} in {self.project}"


@dataclass(frozen=True, slots=True)
class IssueName:
    project: ProjectId
    id: str


def issue_id_of(tracker_id: TrackerId) -> IssueId:
    return IssueId(tracker_id.text)


def kept_issue_id(text: str) -> IssueId | Refused:
    if len(text) >= ISSUE_ID_MIN_LENGTH:
        return IssueId(text)
    return Refused(KEPT_ISSUE_ID_REFUSAL)


def tracked_slug(issue: IssueId) -> Slug | None:
    return slug_read(issue.text)


def said_from(key: IssueKey, origin: ProjectId) -> str:
    return str(key.id) if key.project == origin else str(key)
