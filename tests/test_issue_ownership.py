from ordered import FrozenList

from home.core.issue.ownership import (
    Existing,
    MultipleBranches,
    OtherOwner,
    Owner,
    Record,
    UnrecordedBranch,
    requested,
    reserve,
)
from home.core.issue_ids import IssueId
from home.core.refusal import Refused
from home.core.vcs import Repository


def owner(repository: str, issue: str, branch: str) -> Owner:
    return Owner(Repository(repository), IssueId(issue), branch)


def test_another_issue_cannot_claim_a_recorded_branch_in_the_same_repository() -> (
    None
):
    held = owner("repo", "rest-1", "shared")
    assert reserve(
        held.repository,
        IssueId("rest-2"),
        "shared",
        FrozenList((held,)),
        exists=False,
    ) == OtherOwner(held)


def test_an_existing_owners_choice_survives_a_changed_proposed_branch() -> None:
    held = owner("repo", "rest-1", "kept")
    assert reserve(
        held.repository, held.issue, "changed", FrozenList((held,)), exists=True
    ) == Existing(held)


def test_identical_branch_names_can_be_owned_in_different_repositories() -> (
    None
):
    held = owner("repo-one", "rest-42", "chosen")
    assert reserve(
        Repository("repo-two"),
        held.issue,
        "chosen",
        FrozenList((held,)),
        exists=False,
    ) == Record(owner("repo-two", "rest-42", "chosen"))


def test_a_branch_without_an_owner_record_requires_reconciliation() -> None:
    assert (
        reserve(
            Repository("repo"),
            IssueId("rest-42"),
            "chosen",
            FrozenList(),
            exists=True,
        )
        == UnrecordedBranch()
    )


def test_an_issue_recorded_twice_has_multiple_branches() -> None:
    first = owner("repo", "rest-1", "one")
    second = owner("repo", "rest-1", "two")
    assert (
        reserve(
            first.repository,
            first.issue,
            "one",
            FrozenList((first, second)),
            exists=False,
        )
        == MultipleBranches()
    )


def test_a_new_branch_is_recorded_for_the_issue() -> None:
    assert reserve(
        Repository("repo"),
        IssueId("rest-1"),
        "fresh",
        FrozenList(),
        exists=False,
    ) == Record(owner("repo", "rest-1", "fresh"))


def test_a_reservation_accepts_only_its_own_branch() -> None:
    reservation = Record(owner("repo", "rest-1", "kept"))
    assert requested(reservation, "kept") is None
    assert requested(Existing(reservation.owner), "other") == Refused(
        "this issue owns kept; its branch cannot be renamed by a refreshed issue"
    )
