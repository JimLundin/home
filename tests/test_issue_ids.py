from home.core.ids import ProjectId, Slug
from home.core.issue_ids import (
    IssueId,
    IssueKey,
    IssueName,
    issue_id,
    issue_id_of,
    said_from,
    tracked_slug,
)

HERE = ProjectId("000001")

THERE = ProjectId("000002")


def test_an_issue_id_keeps_the_text_of_the_tracker_id() -> None:
    assert issue_id_of(Slug("0tm7aaaa")) == IssueId("0tm7aaaa")


def test_a_slug_issue_id_reads_back_as_its_slug() -> None:
    assert tracked_slug(issue_id_of(Slug("0tm7aaaa"))) == Slug("0tm7aaaa")
    assert tracked_slug(IssueId("146")) is None


def test_a_kept_issue_id_is_non_empty() -> None:
    assert issue_id("") is None
    assert issue_id("146") == IssueId("146")


def test_an_issue_key_reads_as_its_id_in_its_project() -> None:
    assert str(IssueKey(HERE, IssueId("7"))) == "7 in 000001"
    assert str(IssueId("7")) == "7"


def test_an_issue_is_said_plainly_only_from_its_own_project() -> None:
    key = IssueKey(HERE, IssueId("7"))
    assert said_from(key, HERE) == "7"
    assert said_from(key, THERE) == "7 in 000001"


def test_an_issue_name_pairs_a_project_with_text() -> None:
    assert IssueName(HERE, "x") == IssueName(HERE, "x")
