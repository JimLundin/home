lazy from collections.abc import Mapping
lazy from pathlib import Path

from ordered import FrozenList

from home.core.backend.root import Backend, Backends, CredentialRef, Selection
from home.core.github.access import (
    AccessError,
    Observation,
    Read,
    Repository,
    TokenKind,
)
from home.shell.credentials import HostCredentials
from home.shell.github import inspect
from home.shell.github.client import Client, Response
from tests.fake_transport import FakeTransport, reply

META = '{"id":7,"name":"work","full_name":"owner/work","private":true,"default_branch":"main"}'

WORK = Repository("owner", "work")

HOSTING_READS = (Read.STATUSES, Read.CHECKS, Read.WORKFLOWS)


def _client(
    kind: TokenKind, changed: Mapping[str, Response] | None = None
) -> Client:
    scripted = {
        "GET /repos/owner/work": reply(200, META),
        "GET /repos/owner/work/commits/main/statuses": reply(200, "[]"),
        "GET /repos/owner/work/actions/runs": reply(
            403, '{"message":"not permitted"}'
        ),
        "GET /repos/owner/work/issues": reply(200, "[]"),
        **(changed if changed is not None else {}),
    }
    return Client(WORK, FakeTransport(scripted), kind)


def test_private_fine_grained_access_probes_statuses_and_workflows_without_submitting_a_check_request() -> (
    None
):
    observed = inspect.inspect(
        _client(TokenKind.FINE_GRAINED), Backend.REPOSITORY_HOSTING
    )
    assert observed == FrozenList((
        Observation(Read.STATUSES, None),
        Observation(Read.CHECKS, AccessError.PERMISSION_DENIED),
        Observation(Read.WORKFLOWS, AccessError.PERMISSION_DENIED),
    ))


def test_oauth_uses_the_user_token_for_issue_reads() -> None:
    observed = inspect.inspect(_client(TokenKind.OAUTH), Backend.ISSUE_TRACKER)
    assert observed == FrozenList((Observation(Read.ISSUES, None),))


def test_a_classic_token_probes_the_checks_of_a_private_repository() -> None:
    observed = inspect.inspect(
        _client(TokenKind.CLASSIC), Backend.REPOSITORY_HOSTING
    )
    assert Observation(Read.STATUSES, None) in observed
    assert (
        Observation(Read.CHECKS, AccessError.REPOSITORY_UNAVAILABLE) in observed
    )


def test_a_repository_answering_with_another_name_is_unavailable() -> None:
    client = _client(
        TokenKind.OAUTH,
        {"GET /repos/owner/work": reply(200, '{"full_name":"owner/other"}')},
    )
    assert inspect.inspect(client, Backend.ISSUE_TRACKER) == FrozenList((
        Observation(Read.ISSUES, AccessError.REPOSITORY_UNAVAILABLE),
    ))


def test_a_repository_without_a_default_branch_cannot_be_probed_for_statuses() -> (
    None
):
    client = _client(
        TokenKind.CLASSIC,
        {
            "GET /repos/owner/work": reply(
                200, '{"full_name":"owner/work","private":false}'
            )
        },
    )
    observed = inspect.inspect(client, Backend.REPOSITORY_HOSTING)
    assert (
        Observation(Read.STATUSES, AccessError.REPOSITORY_UNAVAILABLE)
        in observed
    )


def test_a_branch_name_is_encoded_as_one_path_segment() -> None:
    found = inspect.RepositoryMetadata(default_branch="feat/a b?")
    client = _client(
        TokenKind.CLASSIC,
        {
            "GET /repos/owner/work/commits/feat%2Fa%20b%3F/statuses": reply(
                200, "[]"
            )
        },
    )
    assert inspect.probe(client, found, Read.STATUSES) is None


def test_a_metadata_failure_is_reported_for_every_read() -> None:
    client = _client(
        TokenKind.CLASSIC,
        {"GET /repos/owner/work": reply(401, '{"message":"bad"}')},
    )
    observed = inspect.inspect(client, Backend.REPOSITORY_HOSTING)
    assert observed == FrozenList(
        Observation(read, AccessError.AUTHENTICATION_REFUSED)
        for read in HOSTING_READS
    )


def test_a_version_control_backend_has_nothing_to_inspect() -> None:
    assert not inspect.inspect(
        _client(TokenKind.CLASSIC), Backend.VERSION_CONTROL
    )


def test_a_selection_whose_credential_cannot_be_used_fails_every_read(
    tmp_path: Path,
) -> None:
    credentials = HostCredentials(tmp_path, 0)
    selection = Selection("github", "owner/work", CredentialRef("host/work"))
    observed = inspect.inspect_selection(
        credentials, Backend.REPOSITORY_HOSTING, selection
    )
    assert observed == FrozenList(
        Observation(read, AccessError.CREDENTIAL_MISSING)
        for read in HOSTING_READS
    )


def test_observations_cover_only_selected_github_backends(
    tmp_path: Path,
) -> None:
    credentials = HostCredentials(tmp_path, 0)
    selected = Selection("github", "owner/work", CredentialRef("host/work"))
    other = Selection("elsewhere", "owner/work")
    assert not inspect.observations(credentials, Backends())
    assert not inspect.observations(
        credentials, Backends(tracker=other, hosting=other)
    )
    assert inspect.observations(credentials, Backends(tracker=selected)) == (
        FrozenList((Observation(Read.ISSUES, AccessError.CREDENTIAL_MISSING),))
    )
