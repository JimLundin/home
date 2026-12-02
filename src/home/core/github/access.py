from dataclasses import dataclass, field
from enum import Enum
from string import ascii_letters, ascii_lowercase, ascii_uppercase, digits
from typing import override
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import Backend
from home.core.github.number import ADAPTER
from home.core.ids import ProjectId
from home.core.issue.comment import (
    SendFailure,
    SendInvalid,
    SendRejected,
    SendUnknown,
)
from home.core.issue.tracking import ReadFailure
lazy from home.core.project import Project

BEARER_CHARACTERS = ascii_letters + digits + "-._~+/"

PART_CHARACTERS = ascii_letters + digits + ".-_"

ASCII_FOLD = str.maketrans(ascii_uppercase, ascii_lowercase)

NO_SERVICE_SELECTED = "no GitHub tracker or hosting service selected\n"

FIRST_CLIENT_ERROR = 400

LAST_CLIENT_ERROR = 499


class AccessError(Enum):
    INVALID_CONFIGURATION = "invalid credential or repository configuration"
    CREDENTIAL_MISSING = "host credential is missing"
    EXPIRED = "host credential has expired"
    CREDENTIAL_STORE_UNAVAILABLE = "host credential store is unavailable"
    AUTHENTICATION_REFUSED = "authentication refused"
    PERMISSION_DENIED = "permission denied"
    REPOSITORY_UNAVAILABLE = "repository is unavailable or inaccessible"
    RATE_LIMITED = "request was rate limited"
    REQUEST_FAILED = "request failed"

    @override
    def __str__(self) -> str:
        return self.value


def access_response(
    status: int, *, exhausted: bool, retry_after: bool
) -> AccessError:
    match status:
        case 401:
            return AccessError.AUTHENTICATION_REFUSED
        case 403 if exhausted or retry_after:
            return AccessError.RATE_LIMITED
        case 403:
            return AccessError.PERMISSION_DENIED
        case 404:
            return AccessError.REPOSITORY_UNAVAILABLE
        case 429:
            return AccessError.RATE_LIMITED
        case _:
            return AccessError.REQUEST_FAILED


class TokenKind(Enum):
    FINE_GRAINED = "fine_grained"
    CLASSIC = "classic"
    OAUTH = "oauth"
    INSTALLATION = "installation"

    def permits_checks(self, *, private: bool | None) -> bool:
        return self is not TokenKind.FINE_GRAINED or private is False


def validate_bearer(token: str) -> AccessError | None:
    value = token.rstrip("=")
    if value and all(character in BEARER_CHARACTERS for character in value):
        return None
    return AccessError.INVALID_CONFIGURATION


def _is_part(part: str) -> bool:
    return (
        bool(part)
        and part not in {".", ".."}
        and all(character in PART_CHARACTERS for character in part)
    )


def _fold(text: str) -> str:
    return text.translate(ASCII_FOLD)


@dataclass(frozen=True, slots=True)
class Repository:
    owner: str
    name: str

    def matches(self, full_name: str) -> bool:
        owner, separator, name = full_name.partition("/")
        return (
            bool(separator)
            and _fold(self.owner) == _fold(owner)
            and _fold(self.name) == _fold(name)
        )

    def owned_by(self, account_name: str) -> bool:
        return _fold(self.owner) == _fold(account_name)

    def is_same(self, other: Repository) -> bool:
        return self.matches(str(other))

    def https_remote(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}.git"

    @override
    def __str__(self) -> str:
        return f"{self.owner}/{self.name}"


def repository_parse(resource: str) -> Repository | AccessError:
    owner, separator, name = resource.partition("/")
    if separator and _is_part(owner) and _is_part(name):
        return Repository(owner, name)
    return AccessError.INVALID_CONFIGURATION


def account(name: str) -> str | AccessError:
    return name if _is_part(name) else AccessError.INVALID_CONFIGURATION


@dataclass(frozen=True, slots=True)
class Repositories:
    known: FrozenOrderedDict[ProjectId, Repository] = field(
        default_factory=FrozenOrderedDict[ProjectId, Repository]
    )

    def with_(self, project: ProjectId, repository: Repository) -> Repositories:
        entries = {**self.known, project: repository}
        return Repositories(FrozenOrderedDict(sorted(entries.items())))

    def repository(self, project: ProjectId) -> Repository | None:
        return self.known.get(project)

    def project(self, repository: Repository) -> ProjectId | None:
        return next(
            (
                project
                for project, known in self.known.items()
                if known.is_same(repository)
            ),
            None,
        )


def _tracked(project: Project) -> tuple[ProjectId, Repository] | None:
    selection = project.backends.tracker
    if selection is None or selection.adapter != ADAPTER:
        return None
    repository = repository_parse(selection.resource)
    return (
        (project.key, repository)
        if isinstance(repository, Repository)
        else None
    )


def repositories_of(projects: Sequence[Project]) -> Repositories:
    known = Repositories()
    for project in projects:
        tracked = _tracked(project)
        if tracked is not None:
            known = known.with_(*tracked)
    return known


class Read(Enum):
    ISSUES = "issues"
    STATUSES = "commit statuses"
    CHECKS = "checks"
    WORKFLOWS = "workflow runs"

    @override
    def __str__(self) -> str:
        return self.value


def reads_for_backend(backend: Backend) -> FrozenList[Read]:
    match backend:
        case Backend.ISSUE_TRACKER:
            return FrozenList((Read.ISSUES,))
        case Backend.REPOSITORY_HOSTING:
            return FrozenList((Read.STATUSES, Read.CHECKS, Read.WORKFLOWS))
        case Backend.VERSION_CONTROL:
            return FrozenList()


@dataclass(frozen=True, slots=True)
class Observation:
    read: Read
    result: AccessError | None


def _result_line(observation: Observation) -> str:
    result = (
        observation.result if observation.result is not None else "accessible"
    )
    return f"{observation.read}: {result}\n"


def report(observations: Sequence[Observation]) -> str:
    if not observations:
        return NO_SERVICE_SELECTED
    return "".join(_result_line(observation) for observation in observations)


READ_FAILURES: FrozenOrderedDict[AccessError, ReadFailure] = FrozenOrderedDict([
    (AccessError.INVALID_CONFIGURATION, ReadFailure.INVALID_CONFIGURATION),
    (AccessError.CREDENTIAL_MISSING, ReadFailure.CREDENTIAL_MISSING),
    (AccessError.EXPIRED, ReadFailure.CREDENTIAL_EXPIRED),
    (
        AccessError.CREDENTIAL_STORE_UNAVAILABLE,
        ReadFailure.CREDENTIAL_STORE_UNAVAILABLE,
    ),
    (AccessError.AUTHENTICATION_REFUSED, ReadFailure.AUTHENTICATION_REFUSED),
    (AccessError.PERMISSION_DENIED, ReadFailure.PERMISSION_DENIED),
    (AccessError.RATE_LIMITED, ReadFailure.RATE_LIMITED),
])


def read_failure(error: AccessError) -> ReadFailure:
    return READ_FAILURES.get(error, ReadFailure.UNAVAILABLE)


def send_failure(status: int | None, error: AccessError) -> SendFailure:
    match status:
        case 422:
            return SendInvalid()
        case int() if FIRST_CLIENT_ERROR <= status <= LAST_CLIENT_ERROR:
            return SendRejected(read_failure(error))
        case _:
            return SendUnknown()
