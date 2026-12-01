from home.core.ids import ProjectId, Slug, TrackerId, slug_tracker_id
from home.core.issue_ids import (
    IssueId,
    IssueKey,
    IssueName,
    issue_id_of,
    kept_issue_id,
    said_from,
    tracked_slug,
)
from home.core.refusal import Refused

HERE = ProjectId("000001")

THERE = ProjectId("000002")


def test_an_issue_id_keeps_the_text_of_the_tracker_id() -> None:
    assert issue_id_of(slug_tracker_id(Slug("0tm7aaaa"))) == IssueId("0tm7aaaa")


def test_a_slug_issue_id_reads_back_as_its_slug() -> None:
    assert tracked_slug(issue_id_of(slug_tracker_id(Slug("0tm7aaaa")))) == Slug(
        "0tm7aaaa"
    )
    assert tracked_slug(IssueId("146")) is None


def test_a_kept_issue_id_is_non_empty() -> None:
    assert kept_issue_id("") == Refused("a kept issue id is a non-empty string")
    assert kept_issue_id("146") == IssueId("146")


def test_any_tracker_kind_makes_an_issue_id_from_its_text() -> None:
    assert issue_id_of(TrackerId("github", "146")) == IssueId("146")
    assert str(TrackerId("github", "146")) == "146"
    assert slug_tracker_id(Slug("0tm7aaaa")) == TrackerId(
        "markdown", "0tm7aaaa"
    )


def test_an_issue_key_reads_as_its_id_in_its_project() -> None:
    assert str(IssueKey(HERE, IssueId("7"))) == "7 in 000001"
    assert str(IssueId("7")) == "7"


def test_an_issue_is_said_plainly_only_from_its_own_project() -> None:
    key = IssueKey(HERE, IssueId("7"))
    assert said_from(key, HERE) == "7"
    assert said_from(key, THERE) == "7 in 000001"


def test_an_issue_name_pairs_a_project_with_text() -> None:
    assert IssueName(HERE, "x") == IssueName(HERE, "x")
