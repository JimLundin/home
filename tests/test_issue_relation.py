from ordered import FrozenList

from home.core.ids import ProjectId
from home.core.issue.relation import RelationChange, RelationStep, Unheld
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId, IssueKey


def test_a_relation_change_names_its_targets() -> None:
    key = IssueKey(ProjectId("000001"), IssueId("7"))
    change = RelationChange("blocked_by", FrozenList((key,)))
    assert change.targets == FrozenList((key,))
    assert RelationStep("link", "POST").effect == "link"


def test_an_unrelatable_says_the_read_failure_or_what_the_tracker_cannot_hold() -> (
    None
):
    assert str(Unheld("no such relation")) == (
        "the tracker cannot hold the relation: no such relation"
    )
    assert str(ReadFailure.UNAVAILABLE) == (
        "issue or tracker unavailable or inaccessible"
    )
