import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
lazy from collections.abc import Mapping

from ordered import FrozenOrderedDict
from pydantic import BaseModel, Field

from home.core.backend.root import CredentialRef, Selection
from home.core.clock import U64_MAX
from home.core.decoding import Invalid, TomlValue, decode_toml, validate
from home.core.github.access import (
    AccessError,
    Repository,
    TokenKind,
    account,
    repository_parse,
    validate_bearer,
)
from home.core.github.number import ADAPTER
from home.core.refusal import Refused
from home.shell.github.client import AUTHORITY, Client, HttpTransport

STORE_FILE = "project-credentials.toml"

MOST_STORE_BYTES = 1_048_576

PRIVATE_MODE_BITS = 0o077

DATA_FOLDER = "conductor"

type Identifier = Annotated[int, Field(gt=0, le=U64_MAX)]


class FineGrained(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["fine_grained"]
    token: str = Field(repr=False)


class Classic(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["classic"]
    token: str = Field(repr=False)


class OAuth(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["oauth"]
    token: str = Field(repr=False)


class Installation(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["installation"]
    app_id: Identifier
    installation_id: Identifier
    private_key: str = Field(repr=False)


type Source = Annotated[
    FineGrained | Classic | OAuth | Installation, Field(discriminator="kind")
]


class Entry(BaseModel, frozen=True, extra="forbid"):
    repository: str | None = None
    account: str | None = None
    expires_unix: Annotated[int, Field(ge=0, le=U64_MAX)] | None = None
    write_issues: bool = False
    source: Source


@dataclass(frozen=True, slots=True)
class HostCredentials:
    data: Path
    now: int
    endpoint: str = AUTHORITY


def board_credential(repository: Repository) -> CredentialRef:
    return CredentialRef(f"fleet/github-boards-{repository.owner.lower()}")


def _private_file(status: os.stat_result) -> bool:
    return (
        stat.S_ISREG(status.st_mode)
        and status.st_mode & PRIVATE_MODE_BITS == 0
        and status.st_uid == os.geteuid()
    )


def _read_store(data: Path) -> str | AccessError:
    try:
        descriptor = os.open(
            data / STORE_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        )
    except FileNotFoundError:
        return AccessError.CREDENTIAL_MISSING
    except OSError:
        return AccessError.CREDENTIAL_STORE_UNAVAILABLE
    try:
        with os.fdopen(descriptor, "rb") as store:
            if not _private_file(os.fstat(store.fileno())):
                return AccessError.CREDENTIAL_STORE_UNAVAILABLE
            raw = store.read(MOST_STORE_BYTES + 1)
        if len(raw) > MOST_STORE_BYTES:
            return AccessError.CREDENTIAL_STORE_UNAVAILABLE
        return raw.decode("utf-8")
    except OSError, UnicodeDecodeError:
        return AccessError.CREDENTIAL_STORE_UNAVAILABLE


def _entries(text: str) -> Mapping[str, TomlValue] | AccessError:
    decoded = decode_toml(text, Mapping[str, TomlValue])
    if isinstance(decoded, Invalid):
        return AccessError.INVALID_CONFIGURATION
    return decoded


def _entry(entries: Mapping[str, TomlValue], key: str) -> Entry | AccessError:
    if key not in entries:
        return AccessError.CREDENTIAL_MISSING
    checked = validate(entries.get(key), Entry)
    if isinstance(checked, Invalid):
        return AccessError.INVALID_CONFIGURATION
    return checked


def stored(data: Path, key: str) -> Entry | AccessError:
    text = _read_store(data)
    entries = _entries(text) if isinstance(text, str) else text
    match entries:
        case AccessError():
            return entries
        case _:
            return _entry(entries, key)


def _bound_to(entry: Entry) -> AccessError | None:
    match entry.repository, entry.account:
        case str() as repository, None:
            parsed = repository_parse(repository)
            return parsed if isinstance(parsed, AccessError) else None
        case None, str() as name:
            checked = account(name)
            return checked if isinstance(checked, AccessError) else None
        case _:
            return AccessError.INVALID_CONFIGURATION


def validate_binding(entry: Entry, now: int) -> AccessError | None:
    if entry.expires_unix is not None and entry.expires_unix <= now:
        return AccessError.EXPIRED
    return _bound_to(entry)


def _client(
    repository: Repository, source: Source, endpoint: str, *, writes: bool
) -> Client | AccessError:
    match source:
        case FineGrained(token=token):
            kind = TokenKind.FINE_GRAINED
        case Classic(token=token):
            kind = TokenKind.CLASSIC
        case OAuth(token=token):
            kind = TokenKind.OAUTH
        case Installation():
            return AccessError.INVALID_CONFIGURATION
    invalid = validate_bearer(token)
    if invalid is not None:
        return invalid
    headers: FrozenOrderedDict[str, str] = FrozenOrderedDict([
        ("Authorization", f"Bearer {token}"),
        ("Accept", "application/vnd.github+json"),
        ("Content-Type", "application/json"),
        ("User-Agent", "home"),
        ("X-GitHub-Api-Version", "2022-11-28"),
    ])
    return Client(repository, HttpTransport(endpoint, headers), kind, writes)


def _current(host: HostCredentials, key: str) -> Entry | AccessError:
    entry = stored(host.data, key)
    match entry:
        case AccessError():
            return entry
        case _:
            invalid = validate_binding(entry, host.now)
            return invalid if invalid is not None else entry


def _resolve(
    host: HostCredentials,
    repository: Repository,
    reference: CredentialRef | None,
) -> Entry | AccessError:
    if reference is None:
        return AccessError.CREDENTIAL_MISSING
    entry = _current(host, reference.value)
    match entry:
        case Entry(repository=str() as bound) if repository.matches(bound):
            return entry
        case Entry():
            return AccessError.PERMISSION_DENIED
        case _:
            return entry


def _connected(
    host: HostCredentials,
    repository: Repository,
    reference: CredentialRef | None,
) -> Client | AccessError:
    entry = _resolve(host, repository, reference)
    match entry:
        case AccessError():
            return entry
        case _:
            return _client(
                repository,
                entry.source,
                host.endpoint,
                writes=entry.write_issues,
            )


def connect(host: HostCredentials, selected: Selection) -> Client | AccessError:
    if selected.adapter != ADAPTER:
        return AccessError.INVALID_CONFIGURATION
    repository = repository_parse(selected.resource)
    match repository:
        case Repository():
            return _connected(host, repository, selected.credential)
        case _:
            return repository


def _board_entry(
    host: HostCredentials, repository: Repository
) -> Entry | AccessError:
    entry = _current(host, board_credential(repository).value)
    match entry:
        case Entry(account=str() as name) if repository.owned_by(name):
            return entry
        case Entry():
            return AccessError.PERMISSION_DENIED
        case _:
            return entry


def connect_board(
    host: HostCredentials, repository: Repository
) -> Client | AccessError:
    entry = _board_entry(host, repository)
    match entry:
        case Entry(source=Classic() | OAuth()):
            return _client(
                repository, entry.source, host.endpoint, writes=False
            )
        case Entry():
            return AccessError.INVALID_CONFIGURATION
        case _:
            return entry


def data_dir(
    host: str | None, environment: Mapping[str, str]
) -> Path | Refused:
    if host is not None:
        return Path(host)
    home = environment.get("HOME")
    if sys.platform == "darwin" and home is not None:
        return Path(home) / "Library" / "Application Support" / DATA_FOLDER
    shared = environment.get("XDG_DATA_HOME")
    if shared is not None and Path(shared).is_absolute():
        return Path(shared) / DATA_FOLDER
    if home is not None and Path(home).is_absolute():
        return Path(home) / ".local" / "share" / DATA_FOLDER
    return Refused("no home directory to put the data dir in")
