lazy from collections.abc import Sequence

from ordered import FrozenOrderedDict

from home.core.flow.vocabulary import Role
from home.core.milestone.root import Tally, own
lazy from home.core.flow.vocabulary import Flow
lazy from home.core.ids import ProjectId
lazy from home.core.issue.model import Issue


def closes(flow: Flow, issue: Issue) -> bool:
    return flow.role(issue) in {Role.TERMINAL, Role.DROPPED}


def tallied(
    flow: Flow, issues: Sequence[Issue], project: ProjectId
) -> FrozenOrderedDict[str, Tally]:
    counted = [
        (title, closes(flow, issue))
        for issue in issues
        if issue.project == project
        for title in [own(issue)]
        if title is not None
    ]
    titles = sorted(dict.fromkeys(title for title, _ in counted))
    return FrozenOrderedDict(
        (
            title,
            Tally(
                open=sum(
                    1 for at, closed in counted if at == title and not closed
                ),
                closed=sum(
                    1 for at, closed in counted if at == title and closed
                ),
            ),
        )
        for title in titles
    )
