from dataclasses import dataclass

from home.core.github.access import Repository, repository_parse
from home.core.github.native import Elsewhere, Here, Native
from home.core.github.number import issue_number_read, tracked_number
from home.core.issue.tracking import ReadFailure
lazy from home.core.issue_ids import IssueId

MAX_REDIRECTS = 8

U32_MAX = 2**32 - 1


@dataclass(frozen=True, slots=True)
class Named:
    number: int


@dataclass(frozen=True, slots=True)
class RepositoryId:
    repository: int
    issue: int


type Address = Named | RepositoryId


def address_of(issue: IssueId) -> Address | ReadFailure:
    number = tracked_number(issue)
    return (
        Named(number.value)
        if number is not None
        else ReadFailure.INVALID_RESPONSE
    )


def address_number(address: Address) -> int:
    match address:
        case Named(number=number) | RepositoryId(issue=number):
            return number


def address_returned(
    address: Address, number: int, *, pull_request: bool
) -> ReadFailure | None:
    if pull_request:
        return ReadFailure.UNAVAILABLE
    if number == address_number(address):
        return None
    return ReadFailure.IDENTITY_CONFLICT


def issues_route(repository: Repository) -> str:
    return f"/repos/{repository.owner}/{repository.name}/issues"


def address_route(address: Address, repository: Repository) -> str:
    match address:
        case Named(number=number):
            return f"{issues_route(repository)}/{number}"
        case RepositoryId(repository=identity, issue=issue):
            return f"/repositories/{identity}/issues/{issue}"


def _number(text: str) -> int | None:
    read = issue_number_read(text)
    return read.value if read is not None else None


def _scoped_path(endpoint: str, url: str) -> str | None:
    path = url.removeprefix(endpoint)
    return path.removeprefix("/") if path.startswith("/") else None


def _rsplit_once(text: str, separator: str) -> tuple[str, str] | None:
    before, found, after = text.rpartition(separator)
    return (before, after) if found else None


@dataclass(frozen=True, slots=True)
class _NamedCollection:
    pass


@dataclass(frozen=True, slots=True)
class _IdCollection:
    repository: int


type _Collection = _NamedCollection | _IdCollection


def _collection(repository: Repository, path: str) -> _Collection | None:
    if not path.endswith("/issues"):
        return None
    resource = path.removesuffix("/issues")
    if resource.startswith("repositories/"):
        identity = _number(resource.removeprefix("repositories/"))
        return _IdCollection(identity) if identity is not None else None
    if resource.startswith("repos/") and repository.matches(
        resource.removeprefix("repos/")
    ):
        return _NamedCollection()
    return None


def redirect(
    repository: Repository, endpoint: str, location: str
) -> Address | ReadFailure:
    path = _scoped_path(endpoint, location)
    split = _rsplit_once(path, "/") if path is not None else None
    if split is None:
        return ReadFailure.IDENTITY_CONFLICT
    collection_path, number_text = split
    issue = _number(number_text)
    collection = _collection(repository, collection_path)
    match (issue, collection):
        case (int(), _NamedCollection()):
            return Named(issue)
        case (int(), _IdCollection(repository=identity)):
            return RepositoryId(identity, issue)
        case _:
            return ReadFailure.IDENTITY_CONFLICT


def _issue_parts(endpoint: str, url: str) -> tuple[str, str] | None:
    path = _scoped_path(endpoint, url)
    split = (
        _rsplit_once(path.removeprefix("repos/"), "/")
        if path is not None and path.startswith("repos/")
        else None
    )
    if split is None:
        return None
    collection, issue = split
    resource = collection.removesuffix("/issues")
    return (
        (resource, issue)
        if collection.endswith("/issues") and resource.count("/") == 1
        else None
    )


def issue_native(
    repository: Repository, endpoint: str, url: str
) -> Native | ReadFailure:
    parts = _issue_parts(endpoint, url)
    if parts is None:
        return ReadFailure.INVALID_RESPONSE
    resource, number_text = parts
    issue = _number(number_text)
    other = repository_parse(resource)
    if issue is None or not isinstance(other, Repository):
        return ReadFailure.INVALID_RESPONSE
    return (
        Here(issue) if repository.matches(resource) else Elsewhere(other, issue)
    )


def blockers_route(repository: Repository, number: int) -> str:
    return f"{issues_route(repository)}/{number}/dependencies/blocked_by"


def native_route(repository: Repository, at: Native) -> str:
    match at:
        case Here(number=number):
            return f"{issues_route(repository)}/{number}"
        case Elsewhere(repository=other, number=number):
            return f"{issues_route(other)}/{number}"


def sub_issues_route(repository: Repository, parent: Native) -> str:
    return f"{native_route(repository, parent)}/sub_issues"


def sub_issue_route(repository: Repository, parent: Native) -> str:
    return f"{native_route(repository, parent)}/sub_issue"


def issue_route(
    repository: Repository, endpoint: str, url: str
) -> str | ReadFailure:
    native = issue_native(repository, endpoint, url)
    if isinstance(native, ReadFailure):
        return native
    return native_route(repository, native)


def verify_record(
    repository: Repository,
    endpoint: str,
    repo_url: str,
    issue_url: str,
    number: int,
) -> ReadFailure | None:
    resource = (
        repo_url.removeprefix(endpoint) if repo_url.startswith(endpoint) else ""
    )
    if not resource.startswith("/repos/") or not repository.matches(
        resource.removeprefix("/repos/")
    ):
        return ReadFailure.IDENTITY_CONFLICT
    if redirect(repository, endpoint, issue_url) != Named(number):
        return ReadFailure.IDENTITY_CONFLICT
    return None


def continuation(
    repository: Repository,
    endpoint: str,
    page: int,
    next_url: str | None,
    *,
    incomplete: bool | None,
) -> str | ReadFailure | None:
    if incomplete is True:
        return ReadFailure.INVALID_RESPONSE
    if next_url is None:
        return None
    path = _scoped_path(endpoint, next_url)
    collection_path, separator, query = (
        path.partition("?") if path is not None else ("", "", "")
    )
    next_page = page + 1
    if not separator or page >= U32_MAX:
        return ReadFailure.INVALID_RESPONSE
    pages = [
        parameter.removeprefix("page=")
        for parameter in query.split("&")
        if parameter.startswith("page=")
    ]
    if _collection(repository, collection_path) is None:
        return ReadFailure.INVALID_RESPONSE
    match pages:
        case [only] if _number(only) == next_page:
            return str(next_page)
        case _:
            return ReadFailure.INVALID_RESPONSE


@dataclass(frozen=True, slots=True)
class Resolution:
    address: Address
    redirects: int = 0

    def follow(self, address: Address) -> Resolution | ReadFailure:
        if self.redirects >= MAX_REDIRECTS:
            return ReadFailure.INVALID_RESPONSE
        return Resolution(address, self.redirects + 1)

    def original(self) -> bool:
        return self.redirects == 0
