from typing import cast
lazy from collections.abc import MutableMapping
lazy from pathlib import Path

import tomlkit
from ordered import FrozenList

from home.core.checkout import Root
from home.core.layout import HOME_FILE, PROJECTS, RETIRED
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


def home_file(root: Path) -> str:
    return (root / HOME_FILE).read_text(encoding="utf-8")


def retired(root: Path) -> FrozenList[str]:
    return FrozenList(path for path in RETIRED if (root / path).exists())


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


def text(path: Path) -> str | Refused:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return Refused(str(error))


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(content, encoding="utf-8")


def _tables(table: object) -> MutableMapping[str, object]:
    return cast("MutableMapping[str, object]", table)


def record_project(root: Path, key: str, entries: str) -> None:
    document = tomlkit.parse(home_file(root))
    tables = _tables(document)
    if PROJECTS not in tables:
        tables.update({PROJECTS: tomlkit.table(is_super_table=True)})
    added = tomlkit.table()
    _tables(added).update(_tables(tomlkit.parse(entries)))
    _tables(tables.get(PROJECTS)).update({key: added})
    write(root / HOME_FILE, tomlkit.dumps(document))
