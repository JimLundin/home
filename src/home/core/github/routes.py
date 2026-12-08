from home.core.github.access import Repository, repository_parse
from home.core.github.native import Elsewhere, Here, Native
from home.core.github.number import issue_number_read, tracked_number
from home.core.issue.tracking import ReadFailure
lazy from home.core.issue_ids import IssueId


def address_of(issue: IssueId) -> int | ReadFailure:
    number = tracked_number(issue)
    return number.value if number is not None else ReadFailure.INVALID_RESPONSE


def address_returned(
    expected: int, number: int, *, pull_request: bool
) -> ReadFailure | None:
    if pull_request:
        return ReadFailure.UNAVAILABLE
    if number == expected:
        return None
    return ReadFailure.IDENTITY_CONFLICT


def issues_route(repository: Repository) -> str:
    return f"/repos/{repository.owner}/{repository.name}/issues"


def address_route(number: int, repository: Repository) -> str:
    return f"{issues_route(repository)}/{number}"


def _number(text: str) -> int | None:
    read = issue_number_read(text)
    return read.value if read is not None else None


def _scoped_path(endpoint: str, url: str) -> str | None:
    path = url.removeprefix(endpoint)
    return path.removeprefix("/") if path.startswith("/") else None


def _rsplit_once(text: str, separator: str) -> tuple[str, str] | None:
    before, found, after = text.rpartition(separator)
    return (before, after) if found else None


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


def children_route(repository: Repository, number: int) -> str:
    return f"{issues_route(repository)}/{number}/sub_issues"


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
