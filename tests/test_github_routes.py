from home.core.github.access import Repository, repository_parse
from home.core.github.native import Elsewhere, Here
from home.core.github.routes import (
    Named,
    RepositoryId,
    Resolution,
    address_number,
    address_of,
    address_returned,
    address_route,
    blockers_route,
    continuation,
    issue_native,
    issue_route,
    issues_route,
    native_route,
    redirect,
    sub_issue_route,
    sub_issues_route,
    verify_record,
)
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId

API = "https://api.github.com"

REPO = Repository("owner", "work")


def test_an_issue_id_addresses_the_issue_by_number() -> None:
    assert address_of(IssueId("12")) == Named(12)
    assert address_of(IssueId("0tm7aaaa")) is ReadFailure.INVALID_RESPONSE
    assert address_number(Named(3)) == 3
    assert address_number(RepositoryId(9, 4)) == 4


def test_a_returned_record_must_be_the_issue_asked_for_and_no_pull_request() -> (
    None
):
    address = Named(7)
    assert address_returned(address, 7, pull_request=False) is None
    assert (
        address_returned(address, 7, pull_request=True)
        is ReadFailure.UNAVAILABLE
    )
    assert (
        address_returned(address, 8, pull_request=False)
        is ReadFailure.IDENTITY_CONFLICT
    )


def test_routes_name_the_repository_or_its_identity() -> None:
    assert issues_route(REPO) == "/repos/owner/work/issues"
    assert address_route(Named(5), REPO) == "/repos/owner/work/issues/5"
    assert (
        address_route(RepositoryId(77, 5), REPO) == "/repositories/77/issues/5"
    )
    assert (
        blockers_route(REPO, 5)
        == "/repos/owner/work/issues/5/dependencies/blocked_by"
    )


def test_a_native_reference_has_its_own_issue_and_sub_issue_routes() -> None:
    other = Elsewhere(Repository("o", "r"), 2)
    assert native_route(REPO, Here(3)) == "/repos/owner/work/issues/3"
    assert native_route(REPO, other) == "/repos/o/r/issues/2"
    assert sub_issues_route(REPO, other) == "/repos/o/r/issues/2/sub_issues"
    assert (
        sub_issue_route(REPO, Here(3)) == "/repos/owner/work/issues/3/sub_issue"
    )


def test_a_redirect_names_this_repository_or_its_identity() -> None:
    assert redirect(REPO, API, f"{API}/repos/Owner/Work/issues/9") == Named(9)
    assert redirect(REPO, API, "/repos/owner/work/issues/9") == Named(9)
    assert redirect(REPO, API, f"{API}/repositories/55/issues/9") == (
        RepositoryId(55, 9)
    )


def test_a_redirect_elsewhere_or_malformed_is_an_identity_conflict() -> None:
    for location in (
        f"{API}/repos/owner/other/issues/9",
        f"{API}/repos/owner/work/issues/x",
        f"{API}/repos/owner/work/issues/09",
        f"{API}/repositories/x/issues/9",
        f"{API}/repos/owner/work/pulls/9",
        f"{API}/nowhere",
        "elsewhere",
        f"{API}x/repos/owner/work/issues/9",
    ):
        assert redirect(REPO, API, location) is ReadFailure.IDENTITY_CONFLICT, (
            location
        )


def test_an_issue_url_reads_as_a_native_reference() -> None:
    assert issue_native(REPO, API, f"{API}/repos/owner/work/issues/4") == Here(
        4
    )
    assert issue_native(REPO, API, f"{API}/repos/o/r/issues/4") == Elsewhere(
        Repository("o", "r"), 4
    )
    assert issue_route(REPO, API, f"{API}/repos/o/r/issues/4") == (
        "/repos/o/r/issues/4"
    )


def test_an_issue_url_that_is_no_issue_is_an_invalid_response() -> None:
    for url in (
        f"{API}/repos/o/r/issues/x",
        f"{API}/repos/o/r/pulls/4",
        f"{API}/repos/o/r/s/issues/4",
        f"{API}/repos/o/issues/4",
        f"{API}/repos/../r/issues/4",
        f"{API}/other/o/r/issues/4",
        "elsewhere",
    ):
        assert issue_native(REPO, API, url) is ReadFailure.INVALID_RESPONSE, url
        assert issue_route(REPO, API, url) is ReadFailure.INVALID_RESPONSE


def test_a_record_must_come_from_this_repository_and_issue() -> None:
    repo_url = f"{API}/repos/Owner/Work"
    issue_url = f"{API}/repos/owner/work/issues/3"
    assert verify_record(REPO, API, repo_url, issue_url, 3) is None
    for bad in (
        verify_record(REPO, API, f"{API}/repos/o/r", issue_url, 3),
        verify_record(REPO, API, "elsewhere", issue_url, 3),
        verify_record(REPO, API, f"{API}/orgs/owner/work", issue_url, 3),
        verify_record(REPO, API, repo_url, issue_url, 4),
        verify_record(REPO, API, repo_url, f"{API}/repos/o/r/issues/3", 3),
    ):
        assert bad is ReadFailure.IDENTITY_CONFLICT


def test_a_continuation_is_the_next_page_of_the_same_collection() -> None:
    next_url = f"{API}/repos/owner/work/issues?per_page=100&page=3"
    assert continuation(REPO, API, 2, next_url, incomplete=None) == "3"
    assert continuation(REPO, API, 2, None, incomplete=False) is None
    id_url = f"{API}/repositories/5/issues?page=3"
    assert continuation(REPO, API, 2, id_url, incomplete=None) == "3"


def test_a_continuation_that_skips_repeats_or_strays_is_an_invalid_response() -> (
    None
):
    for next_url in (
        f"{API}/repos/owner/work/issues?page=4",
        f"{API}/repos/owner/work/issues?page=3&page=3",
        f"{API}/repos/owner/work/issues?per_page=100",
        f"{API}/repos/owner/work/issues",
        f"{API}/repos/owner/other/issues?page=3",
        f"{API}/repos/owner/work/pulls?page=3",
        "elsewhere?page=3",
    ):
        assert (
            continuation(REPO, API, 2, next_url, incomplete=None)
            is ReadFailure.INVALID_RESPONSE
        ), next_url
    assert (
        continuation(REPO, API, 2, None, incomplete=True)
        is ReadFailure.INVALID_RESPONSE
    )
    last = f"{API}/repos/owner/work/issues?page=4294967296"
    assert (
        continuation(REPO, API, 2**32 - 1, last, incomplete=None)
        is ReadFailure.INVALID_RESPONSE
    )


def test_a_resolution_follows_at_most_eight_redirects() -> None:
    resolution: Resolution | ReadFailure = Resolution(Named(1))
    assert isinstance(resolution, Resolution)
    assert resolution.original()
    for _ in range(8):
        assert isinstance(resolution, Resolution)
        resolution = resolution.follow(Named(2))
    assert isinstance(resolution, Resolution)
    assert not resolution.original()
    assert resolution.follow(Named(3)) is ReadFailure.INVALID_RESPONSE


def test_a_repository_parses_for_the_routes() -> None:
    assert repository_parse("owner/work") == REPO
