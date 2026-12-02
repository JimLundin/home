from ordered import FrozenList

from home.core.github.number import (
    ADAPTER,
    ISSUER,
    ISSUERS,
    IssueNumber,
    issue_number,
    issue_number_read,
    tracked_number,
)
from home.core.issue_ids import IssueId


def test_the_github_tracker_round_trips_its_own_issue_numbers() -> None:
    read = ISSUER.read("146")
    assert read == IssueId("146")
    assert read is not None
    assert tracked_number(read) == issue_number(146)
    assert str(issue_number(146)) == "146"


def test_the_github_tracker_refuses_a_non_numeric_id() -> None:
    for text in ("team42/7", "0tm7aaaa", "", "0", "007", "+7", "7 ", "٣", "²"):
        assert ISSUER.read(text) is None, text
        assert issue_number_read(text) is None, text


def test_an_issue_number_is_a_positive_number_of_at_most_64_bits() -> None:
    assert issue_number(0) is None
    assert issue_number(-1) is None
    assert issue_number(2**64) is None
    assert issue_number(2**64 - 1) == IssueNumber(2**64 - 1)
    assert issue_number_read(str(2**64)) is None


def test_the_github_issuer_is_the_only_one_configured() -> None:
    assert ISSUER.adapter == ADAPTER == "github"
    assert ISSUERS.configured == FrozenList((ISSUER,))
