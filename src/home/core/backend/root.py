from string import ascii_letters, digits
from typing import Annotated
lazy from collections.abc import Mapping, Sequence

from pydantic import AfterValidator, BaseModel

from home.core.decoding import Invalid, TomlValue, validate

MOST_NAME_LENGTH = 128

NAME_CHARACTERS = ascii_letters + digits + "-_./"


def _name(name: str) -> str:
    if not (
        name
        and len(name) <= MOST_NAME_LENGTH
        and all(part not in {"", ".", ".."} for part in name.split("/"))
        and all(character in NAME_CHARACTERS for character in name)
    ):
        msg = f'"{name}" is not a valid name'
        raise ValueError(msg)
    return name


def _resource(resource: str) -> str:
    _, separator, address = resource.partition("://")
    authority, _, _ = address.partition("/")
    if not resource.strip() or (
        separator and ("@" in authority or "?" in address or "#" in address)
    ):
        msg = "resource is empty or embeds credentials"
        raise ValueError(msg)
    return resource


type Name = Annotated[str, AfterValidator(_name)]


class Selection(BaseModel, frozen=True, extra="forbid"):
    adapter: Name
    resource: Annotated[str, AfterValidator(_resource)]
    credential: Name | None = None
    options: str = ""
    board: str | None = None


class Backends(BaseModel, frozen=True, extra="forbid"):
    tracker: Selection | None = None


def backends_read(table: Mapping[str, TomlValue]) -> Backends | Invalid:
    return validate(table, Backends)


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
