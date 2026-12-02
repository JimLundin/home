from home.core.ids import ProjectId
from home.core.issue_ids import IssueId, IssueKey, said_from

HERE = ProjectId("000001")

THERE = ProjectId("000002")


def test_an_issue_key_reads_as_its_id_in_its_project() -> None:
    assert str(IssueKey(HERE, IssueId("7"))) == "7 in 000001"
    assert str(IssueId("7")) == "7"


def test_an_issue_is_said_plainly_only_from_its_own_project() -> None:
    key = IssueKey(HERE, IssueId("7"))
    assert said_from(key, HERE) == "7"
    assert said_from(key, THERE) == "7 in 000001"
