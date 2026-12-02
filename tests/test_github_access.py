from ordered import FrozenList

from home.core.backend.root import Backend, Backends, Selection
from home.core.github.access import (
    AccessError,
    Observation,
    Read,
    Repositories,
    Repository,
    TokenKind,
    access_response,
    account,
    read_failure,
    reads_for_backend,
    report,
    repositories_of,
    repository_parse,
    send_failure,
    validate_bearer,
)
from home.core.ids import ProjectId
from home.core.issue.comment import SendInvalid, SendRejected, SendUnknown
from home.core.issue.tracking import ReadFailure
from home.core.project import Project
from tests.helpers import ROOT

ONE = ProjectId("000001")

TWO = ProjectId("000002")

THREE = ProjectId("000003")


def tracked(key: ProjectId, adapter: str, resource: str) -> Project:
    return Project(
        key,
        "project",
        "Project",
        ROOT,
        backends=Backends(tracker=Selection(adapter, resource)),
    )


def parsed(resource: str) -> Repository:
    repository = repository_parse(resource)
    assert isinstance(repository, Repository)
    return repository


def test_each_repository_belongs_to_the_project_whose_github_tracker_names_it() -> (
    None
):
    repositories = repositories_of(
        FrozenList((
            tracked(ONE, "github", "owner/work"),
            tracked(TWO, "github", "Owner/Standards"),
            tracked(THREE, "linear", "owner/linear"),
        ))
    )
    assert repositories.project(parsed("owner/standards")) == TWO
    assert repositories.repository(ONE) == parsed("owner/work")
    assert repositories.project(parsed("owner/linear")) is None
    assert repositories.repository(THREE) is None


def test_a_project_without_a_tracker_or_with_a_bad_resource_names_no_repository() -> (
    None
):
    bare = Project(ONE, "project", "Project", ROOT)
    repositories = repositories_of(
        FrozenList((bare, tracked(TWO, "github", "not a repository")))
    )
    assert repositories == Repositories()


def test_a_repository_added_later_replaces_the_earlier_one_and_keeps_project_order() -> (
    None
):
    repositories = (
        Repositories()
        .with_(TWO, parsed("a/b"))
        .with_(ONE, parsed("c/d"))
        .with_(TWO, parsed("e/f"))
    )
    assert list(repositories.known.items()) == [
        (ONE, parsed("c/d")),
        (TWO, parsed("e/f")),
    ]


def test_only_a_single_github_repository_can_receive_its_credential() -> None:
    repository = parsed("Example/Issue.Board")
    assert repository.matches("example/issue.board")
    assert not repository.matches("example/other")
    for resource in (
        "example/..",
        "/example/repo",
        "a/b/c",
        "a/b?x",
        "a/b#x",
        "a/b%2f..",
        "a/b\\c",
        "https://elsewhere/a/b",
        "noslash",
        "a/.",
        "a/",
    ):
        assert repository_parse(resource) is AccessError.INVALID_CONFIGURATION


def test_repository_names_fold_ascii_case_only() -> None:
    repository = parsed("owner/name")
    assert repository.matches("OWNER/NAME")
    assert not repository.matches("owner")
    assert not parsed("kelvin/name").matches(f"{chr(0x212A)}elvin/name")
    assert repository.owned_by("OWNER")
    assert not repository.owned_by("other")
    assert repository.is_same(parsed("Owner/Name"))
    assert not repository.is_same(parsed("owner/other"))
    assert repository.https_remote() == "https://github.com/owner/name.git"
    assert str(repository) == "owner/name"


def test_an_account_is_one_safe_name() -> None:
    assert account("octo-cat") == "octo-cat"
    assert account("a/b") is AccessError.INVALID_CONFIGURATION
    assert account("") is AccessError.INVALID_CONFIGURATION


def test_checks_require_the_selected_credentials_access() -> None:
    assert not TokenKind.FINE_GRAINED.permits_checks(private=True)
    assert not TokenKind.FINE_GRAINED.permits_checks(private=None)
    assert TokenKind.FINE_GRAINED.permits_checks(private=False)
    assert TokenKind.INSTALLATION.permits_checks(private=True)
    assert TokenKind.OAUTH.permits_checks(private=True)
    assert TokenKind.CLASSIC.permits_checks(private=None)


def test_authentication_permission_rate_and_availability_failures_are_distinct() -> (
    None
):
    def response(
        status: int, *, exhausted: bool = False, retry_after: bool = False
    ) -> AccessError:
        return access_response(
            status, exhausted=exhausted, retry_after=retry_after
        )

    assert response(401) is AccessError.AUTHENTICATION_REFUSED
    assert response(403) is AccessError.PERMISSION_DENIED
    assert response(403, exhausted=True) is AccessError.RATE_LIMITED
    assert response(403, retry_after=True) is AccessError.RATE_LIMITED
    assert response(404) is AccessError.REPOSITORY_UNAVAILABLE
    assert response(429) is AccessError.RATE_LIMITED
    assert response(503) is AccessError.REQUEST_FAILED


def test_bearer_tokens_require_an_unbroken_token_with_optional_trailing_padding() -> (
    None
):
    for token in ("gho_mock", "a.-_~+/=="):
        assert validate_bearer(token) is None
    for token in ("", "=", "a=b", "a b", "a\rb", "a\nb", "a:b", "é"):
        assert validate_bearer(token) is AccessError.INVALID_CONFIGURATION


def test_each_backend_reads_its_own_surfaces() -> None:
    assert reads_for_backend(Backend.ISSUE_TRACKER) == FrozenList((
        Read.ISSUES,
    ))
    assert reads_for_backend(Backend.REPOSITORY_HOSTING) == FrozenList((
        Read.STATUSES,
        Read.CHECKS,
        Read.WORKFLOWS,
    ))
    assert reads_for_backend(Backend.VERSION_CONTROL) == FrozenList()


def test_a_report_lists_each_surface_or_says_none_was_selected() -> None:
    assert report(FrozenList()) == (
        "no GitHub tracker or hosting service selected\n"
    )
    assert (
        report(
            FrozenList((
                Observation(Read.ISSUES, None),
                Observation(Read.STATUSES, AccessError.PERMISSION_DENIED),
            ))
        )
        == "issues: accessible\ncommit statuses: permission denied\n"
    )


def test_every_access_error_has_a_read_failure() -> None:
    expected = {
        AccessError.INVALID_CONFIGURATION: ReadFailure.INVALID_CONFIGURATION,
        AccessError.CREDENTIAL_MISSING: ReadFailure.CREDENTIAL_MISSING,
        AccessError.EXPIRED: ReadFailure.CREDENTIAL_EXPIRED,
        AccessError.CREDENTIAL_STORE_UNAVAILABLE: ReadFailure.CREDENTIAL_STORE_UNAVAILABLE,
        AccessError.AUTHENTICATION_REFUSED: ReadFailure.AUTHENTICATION_REFUSED,
        AccessError.PERMISSION_DENIED: ReadFailure.PERMISSION_DENIED,
        AccessError.RATE_LIMITED: ReadFailure.RATE_LIMITED,
        AccessError.REPOSITORY_UNAVAILABLE: ReadFailure.UNAVAILABLE,
        AccessError.REQUEST_FAILED: ReadFailure.UNAVAILABLE,
    }
    for error, failure in expected.items():
        assert read_failure(error) is failure


def test_a_send_failure_is_invalid_rejected_or_unknown_by_status() -> None:
    error = AccessError.PERMISSION_DENIED
    assert send_failure(422, error) == SendInvalid()
    assert send_failure(403, error) == SendRejected(
        ReadFailure.PERMISSION_DENIED
    )
    assert send_failure(500, error) == SendUnknown()
    assert send_failure(None, error) == SendUnknown()
