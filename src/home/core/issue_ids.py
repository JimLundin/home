from dataclasses import dataclass
from typing import override

lazy from home.core.ids import ProjectId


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


def said_from(key: IssueKey, origin: ProjectId) -> str:
    return str(key.id) if key.project == origin else str(key)
