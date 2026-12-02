from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from ordered import FrozenList
from pydantic import BaseModel, Field

from home.core import layout
from home.core.backend.root import (
    Backends,
    backends_read,
    backends_validate,
    debug_quoted,
)
from home.core.decoding import Invalid, TomlValue, decode_toml, validate
from home.core.flow.root import project_board
from home.core.flow.vocabulary import Board
from home.core.ids import ProjectId, project_id
from home.core.refusal import Refused

COMMIT_LENGTHS = (40, 64)

COMMIT_DIGITS = "0123456789abcdef"


@dataclass(frozen=True, slots=True)
class Project:
    key: ProjectId
    name: str
    title: str
    root: str
    remote: str | None = None
    backends: Backends = field(default_factory=Backends)


@dataclass(frozen=True, slots=True)
class Listing:
    projects: FrozenList[Project] = field(default_factory=FrozenList[Project])
    problems: FrozenList[str] = field(default_factory=FrozenList[str])
    boards: FrozenList[Board] = field(default_factory=FrozenList[Board])


@dataclass(frozen=True, slots=True)
class _Table:
    project: Project
    board: Board | None


class ProjectTable(BaseModel, frozen=True):
    name: str
    title: str
    root: str
    remote: str | None = None
    backends: Mapping[str, TomlValue] = Field(default_factory=dict)


class HomeTables(BaseModel, frozen=True):
    projects: Mapping[str, TomlValue] = Field(default_factory=dict)


def _is_commit(root: str) -> bool:
    return len(root) in COMMIT_LENGTHS and all(
        digit in COMMIT_DIGITS for digit in root
    )


def _invalid_backends(backends: Backends) -> str | None:
    refusal = backends_validate(backends)
    return (
        f"InvalidConfiguration {{ backend: {refusal.backend.value} }}"
        if refusal is not None
        else None
    )


def _project(
    identity: ProjectId, file: ProjectTable, backends: Backends
) -> Project | str:
    problem = _invalid_backends(backends)
    if problem is not None:
        return problem
    if not _is_commit(file.root):
        return "root is not a commit id"
    return Project(
        identity, file.name, file.title, file.root, file.remote, backends
    )


def _read(identity: ProjectId, table: Mapping[str, TomlValue]) -> Project | str:
    file = validate(table, ProjectTable)
    if isinstance(file, Invalid):
        return file.reason
    backends = backends_read(file.backends)
    if isinstance(backends, Invalid):
        return backends.reason
    return _project(identity, file, backends)


def _board(
    identity: ProjectId, table: Mapping[str, TomlValue]
) -> Board | str | None:
    match table.get("status"):
        case None:
            return None
        case list() as entries:
            match project_board(entries):
                case Refused(reason=reason):
                    return reason
                case statuses:
                    return Board(identity, statuses)
        case _:
            return "status is not a list of statuses"


def _tabled(
    identity: ProjectId, table: Mapping[str, TomlValue]
) -> _Table | str:
    board = _board(identity, table)
    if isinstance(board, str):
        return board
    project = _read(identity, table)
    if isinstance(project, str):
        return project
    return _Table(project, board)


def _table(key: str, table: TomlValue) -> _Table | str:
    identity = project_id(key)
    if identity is None:
        return "the table's key is not a project id of 6 base 32 digits"
    match table:
        case Mapping():
            return _tabled(identity, table)
        case _:
            return "the project is not a table"


def _unique(read: FrozenList[Project], problems: FrozenList[str]) -> Listing:
    projects = sorted(read, key=lambda project: project.key)
    named = Counter(project.name for project in projects)
    shared = FrozenList(
        f"{layout.project(str(project.key))}: another project is also called {debug_quoted(project.name)}"
        for project in projects
        if named.get(project.name) != 1
    )
    return Listing(
        FrozenList(
            project for project in projects if named.get(project.name) == 1
        ),
        problems + shared,
    )


def tabled(tables: Mapping[str, TomlValue]) -> Listing:
    read = FrozenList(
        (key, _table(key, table)) for key, table in tables.items()
    )
    found = FrozenList(each for _, each in read if isinstance(each, _Table))
    listing = _unique(
        FrozenList(each.project for each in found),
        FrozenList(
            f"{layout.project(key)}: {problem}"
            for key, problem in read
            if isinstance(problem, str)
        ),
    )
    kept = FrozenList(project.key for project in listing.projects)
    return Listing(
        listing.projects,
        listing.problems,
        FrozenList(
            each.board
            for each in found
            if each.board is not None and each.board.project in kept
        ),
    )


def listed(home_file: str) -> Listing:
    tables = decode_toml(home_file, HomeTables)
    if isinstance(tables, Invalid):
        return Listing(
            problems=FrozenList((f"{layout.HOME_FILE}: {tables.reason}",))
        )
    return tabled(tables.projects)
