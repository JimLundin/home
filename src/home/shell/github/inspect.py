from urllib.parse import quote

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, TypeAdapter

from home.core.backend.root import (
    Backend,
    Backends,
    Selection,
    backends_selected,
)
from home.core.github.access import (
    AccessError,
    Observation,
    Read,
    reads_for_backend,
)
from home.core.github.number import ADAPTER
from home.shell.credentials import HostCredentials, connect
from home.shell.github.client import Client, decoded, fetch

SEGMENT_SAFE = "".join(
    character
    for character in map(chr, range(0x21, 0x7F))
    if character not in "/%?#\\"
)

FIRST_ITEM: FrozenOrderedDict[str, str] = FrozenOrderedDict([("per_page", "1")])


class RepositoryMetadata(BaseModel, frozen=True):
    full_name: str | None = None
    private: bool | None = None
    default_branch: str | None = None


METADATA = TypeAdapter(RepositoryMetadata)


def _repository_route(client: Client) -> str:
    repository = client.repository
    return f"/repos/{repository.owner}/{repository.name}"


def metadata(client: Client) -> RepositoryMetadata | AccessError:
    reply = fetch(client, "GET", _repository_route(client))
    if isinstance(reply, AccessError):
        return reply
    found = decoded(reply, METADATA)
    if isinstance(found, AccessError):
        return found
    if found.full_name is None or not client.repository.matches(
        found.full_name
    ):
        return AccessError.REPOSITORY_UNAVAILABLE
    return found


def _default_branch(found: RepositoryMetadata) -> str | AccessError:
    if found.default_branch is None:
        return AccessError.REPOSITORY_UNAVAILABLE
    return quote(found.default_branch, safe=SEGMENT_SAFE)


def _first(client: Client, route: str) -> AccessError | None:
    reply = fetch(client, "GET", route, FIRST_ITEM)
    return reply if isinstance(reply, AccessError) else None


def _branch_probe(
    client: Client, found: RepositoryMetadata, route: str
) -> AccessError | None:
    branch = _default_branch(found)
    if isinstance(branch, AccessError):
        return branch
    return _first(
        client, f"{_repository_route(client)}/commits/{branch}/{route}"
    )


def _checks(client: Client, found: RepositoryMetadata) -> AccessError | None:
    if not client.kind.permits_checks(private=found.private):
        return AccessError.PERMISSION_DENIED
    return _branch_probe(client, found, "check-runs")


def probe(
    client: Client, found: RepositoryMetadata, read: Read
) -> AccessError | None:
    match read:
        case Read.ISSUES:
            return _first(client, f"{_repository_route(client)}/issues")
        case Read.WORKFLOWS:
            return _first(client, f"{_repository_route(client)}/actions/runs")
        case Read.STATUSES:
            return _branch_probe(client, found, "statuses")
        case Read.CHECKS:
            return _checks(client, found)


def inspect(client: Client, backend: Backend) -> FrozenList[Observation]:
    found = metadata(client)
    return FrozenList(
        Observation(
            read,
            found
            if isinstance(found, AccessError)
            else probe(client, found, read),
        )
        for read in reads_for_backend(backend)
    )


def inspect_selection(
    host: HostCredentials, backend: Backend, selection: Selection
) -> FrozenList[Observation]:
    client = connect(host, selection)
    if isinstance(client, AccessError):
        return FrozenList(
            Observation(read, client) for read in reads_for_backend(backend)
        )
    return inspect(client, backend)


def observations(
    host: HostCredentials, backends: Backends
) -> FrozenList[Observation]:
    selected = (
        (backend, selection)
        for backend in (Backend.ISSUE_TRACKER, Backend.REPOSITORY_HOSTING)
        if (selection := backends_selected(backends, backend)) is not None
        and selection.adapter == ADAPTER
    )
    return FrozenList(
        observation
        for backend, selection in selected
        for observation in inspect_selection(host, backend, selection)
    )
