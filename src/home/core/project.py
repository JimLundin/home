from collections import Counter
from dataclasses import dataclass, field
lazy from collections.abc import Mapping

from ordered import FrozenList
from pydantic import BaseModel, Field

from home.core import layout
from home.core.decoding import Invalid, TomlValue, decode_toml, validate
from home.core.ids import ProjectId, project_id

COMMIT_LENGTHS = (40, 64)

COMMIT_DIGITS = "0123456789abcdef"


@dataclass(frozen=True, slots=True)
class Project:
    key: ProjectId
    name: str
    title: str
    root: str
    remote: str | None = None


@dataclass(frozen=True, slots=True)
class Listing:
    projects: FrozenList[Project] = field(default_factory=FrozenList[Project])
    problems: FrozenList[str] = field(default_factory=FrozenList[str])


class ProjectTable(BaseModel, frozen=True):
    name: str
    title: str
    root: str
    remote: str | None = None


class HomeTables(BaseModel, frozen=True):
    projects: Mapping[str, Mapping[str, TomlValue]] = Field(
        default_factory=dict
    )


def _is_commit(root: str) -> bool:
    return len(root) in COMMIT_LENGTHS and all(
        digit in COMMIT_DIGITS for digit in root
    )


def _read(key: str, table: Mapping[str, TomlValue]) -> Project | str:
    identity = project_id(key)
    if identity is None:
        return "the table's key is not a project id of 6 base 32 digits"
    file = validate(table, ProjectTable)
    if isinstance(file, Invalid):
        return file.reason
    if not _is_commit(file.root):
        return "root is not a commit id"
    return Project(identity, file.name, file.title, file.root, file.remote)


def _unique(read: FrozenList[Project], problems: FrozenList[str]) -> Listing:
    projects = sorted(read, key=lambda project: project.key)
    named = Counter(project.name for project in projects)
    shared = FrozenList(
        f'{layout.project(str(project.key))}: another project is also called "{project.name}"'
        for project in projects
        if named.get(project.name) != 1
    )
    return Listing(
        FrozenList(
            project for project in projects if named.get(project.name) == 1
        ),
        problems + shared,
    )


def listed(home_file: str) -> Listing:
    tables = decode_toml(home_file, HomeTables)
    if isinstance(tables, Invalid):
        return Listing(
            problems=FrozenList((f"{layout.HOME_FILE}: {tables.reason}",))
        )
    read = FrozenList(
        (key, _read(key, table)) for key, table in tables.projects.items()
    )
    return _unique(
        FrozenList(
            project for _, project in read if isinstance(project, Project)
        ),
        FrozenList(
            f"{layout.project(key)}: {problem}"
            for key, problem in read
            if isinstance(problem, str)
        ),
    )
