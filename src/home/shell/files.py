from importlib.resources import files as packaged
from typing import cast
lazy from collections.abc import MutableMapping, Sequence
lazy from pathlib import Path

import tomlkit
from ordered import FrozenList
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import InlineTable, Table
from tomlkit.toml_document import TOMLDocument

from home.core.checkout import Root
from home.core.configuration import Configuration
from home.core.layout import HOME_FILE, PROJECTS
from home.core.refusal import Refused


def root_from(at: Path) -> Path | None:
    return next(
        (
            folder
            for folder in (at, *at.parents)
            if (folder / HOME_FILE).is_file()
        ),
        None,
    )


def _folders(path: Path) -> FrozenList[str]:
    try:
        return FrozenList(
            sorted(entry.name for entry in path.iterdir() if entry.is_dir())
        )
    except OSError:
        return FrozenList()


def _within(path: Path, name: str) -> FrozenList[str]:
    if name.startswith("."):
        return FrozenList((name,))
    return FrozenList((
        name,
        *(f"{name}/{inner}" for inner in _folders(path / name)),
    ))


def root(path: Path) -> Root:
    return Root(
        str(path),
        FrozenList(
            sorted(
                entry
                for name in _folders(path)
                for entry in _within(path, name)
            )
        ),
    )


def names(path: Path) -> FrozenList[str]:
    try:
        return FrozenList(sorted(entry.name for entry in path.iterdir()))
    except OSError:
        return FrozenList()


def os_failure(error: OSError) -> str:
    match error.strerror:
        case str() as reason:
            return f"{reason} (os error {error.errno})"
        case _:
            return str(error)


def text(path: Path) -> str | Refused:
    try:
        return path.read_bytes().decode("utf-8")
    except OSError as error:
        return Refused(os_failure(error))
    except UnicodeDecodeError:
        return Refused("stream did not contain valid UTF-8")


def tail(path: Path, start: int) -> bytes | Refused:
    try:
        with path.open("rb") as stream:
            _ = stream.seek(start)
            return stream.read()
    except OSError as error:
        return Refused(os_failure(error))


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(content, encoding="utf-8")


def starter() -> str:
    return packaged("home").joinpath("starter.toml").read_text(encoding="utf-8")


def configured(root: Path) -> Configuration:
    return Configuration(text(root / HOME_FILE))


def _members(table: _Container) -> MutableMapping[str, object]:
    return cast("MutableMapping[str, object]", table)


type _Container = Table | InlineTable | TOMLDocument


def _table_at(
    table: _Container, keys: Sequence[str], *, implicit_leaf: bool
) -> _Container | None:
    if not keys:
        return table
    key, *rest = keys
    if key not in table:
        made = (
            tomlkit.inline_table()
            if isinstance(table, InlineTable)
            else tomlkit.table(is_super_table=bool(rest) or implicit_leaf)
        )
        _members(table).update({key: made})
    match _members(table).get(key):
        case Table() | InlineTable() as inner:
            return _table_at(inner, rest, implicit_leaf=implicit_leaf)
        case _:
            return None


def record(root: Path, table: Sequence[str], entries: str) -> Refused | None:
    path = root / HOME_FILE
    match text(path):
        case Refused(reason):
            return Refused(f"{path}: {reason}")
        case current:
            pass
    try:
        document = tomlkit.parse(current)
        added = tomlkit.parse(entries)
    except TOMLKitError as error:
        return Refused(f"{path}: {error}")
    target = _table_at(document, table, implicit_leaf=not added)
    if target is None:
        return Refused(f"{path}: {'.'.join(table)} is not a table")
    _members(target).update(_members(added))
    try:
        _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")
    except OSError as error:
        return Refused(f"{path}: {os_failure(error)}")
    return None


def record_project(root: Path, key: str, entries: str) -> None:
    done = record(root, (PROJECTS, key), entries)
    if isinstance(done, Refused):
        raise OSError(done.reason)
