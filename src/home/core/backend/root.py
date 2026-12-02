from dataclasses import dataclass
from enum import Enum
from string import ascii_letters, digits
from typing import Annotated
from unicodedata import category
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenOrderedDict
from pydantic import AfterValidator, BaseModel

from home.core.decoding import Invalid, TomlValue, validate
from home.core.refusal import Refused


class Backend(Enum):
    VERSION_CONTROL = "VersionControl"
    ISSUE_TRACKER = "IssueTracker"
    REPOSITORY_HOSTING = "RepositoryHosting"


@dataclass(frozen=True, slots=True)
class CredentialRef:
    value: str


ESCAPES: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("\\", "\\\\"),
    ('"', '\\"'),
    ("\n", "\\n"),
    ("\r", "\\r"),
    ("\t", "\\t"),
    ("\0", "\\0"),
])

UNPRINTABLE = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Zs")


@dataclass(frozen=True, slots=True)
class InvalidConfiguration:
    backend: Backend


def _escape_character(character: str) -> str:
    named = ESCAPES.get(character)
    if named is not None:
        return named
    if character != " " and category(character) in UNPRINTABLE:
        return f"\\u{{{ord(character):x}}}"
    return character


def debug_quoted(text: str) -> str:
    return '"' + "".join(_escape_character(c) for c in text) + '"'


def refusal_label(refusal: InvalidConfiguration) -> str:
    match refusal:
        case InvalidConfiguration():
            return "invalid backend configuration"


MOST_NAME_LENGTH = 128

NAME_CHARACTERS = ascii_letters + digits + "-_./"

CREDENTIAL_REASON = "invalid host credential reference"

RUST_WHITESPACE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"


@dataclass(frozen=True, slots=True)
class Selection:
    adapter: str
    resource: str
    credential: CredentialRef | None = None
    options: str = ""
    board: str | None = None


@dataclass(frozen=True, slots=True)
class Backends:
    version_control: Selection | None = None
    tracker: Selection | None = None
    hosting: Selection | None = None


def _valid_name(name: str) -> bool:
    return (
        bool(name)
        and len(name) <= MOST_NAME_LENGTH
        and all(part not in {"", ".", ".."} for part in name.split("/"))
        and all(character in NAME_CHARACTERS for character in name)
    )


def _credential_name(name: str) -> str:
    if not _valid_name(name):
        raise ValueError(CREDENTIAL_REASON)
    return name


type CredentialName = Annotated[str, AfterValidator(_credential_name)]


class SelectionTable(BaseModel, frozen=True, extra="forbid"):
    adapter: str
    resource: str
    credential: CredentialName | None = None
    options: str = ""
    board: str | None = None


class BackendsTable(BaseModel, frozen=True, extra="forbid"):
    version_control: SelectionTable | None = None
    tracker: SelectionTable | None = None
    hosting: SelectionTable | None = None


def credential_ref(text: str) -> CredentialRef | Refused:
    if _valid_name(text):
        return CredentialRef(text)
    return Refused(CREDENTIAL_REASON)


def _selection(table: SelectionTable | None) -> Selection | None:
    return (
        Selection(
            table.adapter,
            table.resource,
            CredentialRef(table.credential)
            if table.credential is not None
            else None,
            table.options,
            table.board,
        )
        if table is not None
        else None
    )


def backends_read(table: Mapping[str, TomlValue]) -> Backends | Invalid:
    decoded = validate(table, BackendsTable)
    if isinstance(decoded, Invalid):
        return decoded
    return Backends(
        _selection(decoded.version_control),
        _selection(decoded.tracker),
        _selection(decoded.hosting),
    )


def backends_selected(backends: Backends, backend: Backend) -> Selection | None:
    match backend:
        case Backend.VERSION_CONTROL:
            return backends.version_control
        case Backend.ISSUE_TRACKER:
            return backends.tracker
        case Backend.REPOSITORY_HOSTING:
            return backends.hosting


def _embedded_credentials(resource: str) -> bool:
    _, separator, address = resource.partition("://")
    authority, _, _ = address.partition("/")
    return bool(separator) and (
        "@" in authority or "?" in address or "#" in address
    )


def selection_validate(
    selection: Selection, backend: Backend
) -> InvalidConfiguration | None:
    if (
        not _valid_name(selection.adapter)
        or not selection.resource.strip(RUST_WHITESPACE)
        or _embedded_credentials(selection.resource)
    ):
        return InvalidConfiguration(backend)
    return None


def backends_validate(backends: Backends) -> InvalidConfiguration | None:
    refusals = (
        selection_validate(selection, backend)
        for backend in Backend
        if (selection := backends_selected(backends, backend)) is not None
    )
    return next((refusal for refusal in refusals if refusal), None)


def _with_host_data(
    args: Sequence[str], wanted: str
) -> tuple[str, str | None] | None:
    match args:
        case ["project", command, project, *extra] if command == wanted:
            match extra:
                case []:
                    return project, None
                case [directory]:
                    return project, directory
                case _:
                    return None
        case _:
            return None


def access_requested(args: Sequence[str]) -> tuple[str, str | None] | None:
    return _with_host_data(args, "access")


def board_requested(args: Sequence[str]) -> tuple[str, str | None] | None:
    return _with_host_data(args, "board")
