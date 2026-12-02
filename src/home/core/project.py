from collections import Counter
from dataclasses import dataclass, field
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict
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
    profiles: FrozenList[str] = field(default_factory=FrozenList[str])
    profile_paths: FrozenOrderedDict[str, FrozenList[str]] = field(
        default_factory=FrozenOrderedDict[str, FrozenList[str]]
    )
    provides: FrozenList[str] = field(default_factory=FrozenList[str])


@dataclass(frozen=True, slots=True)
class Listing:
    projects: FrozenList[Project] = field(default_factory=FrozenList[Project])
    problems: FrozenList[str] = field(default_factory=FrozenList[str])


class ProjectTable(BaseModel, frozen=True):
    name: str
    title: str
    root: str
    remote: str | None = None
    profiles: Sequence[str] = ()
    profile_paths: Mapping[str, Sequence[str]] = Field(default_factory=dict)
    provides: Sequence[str] = ()


class HomeTables(BaseModel, frozen=True):
    projects: Mapping[str, Mapping[str, TomlValue]] = Field(
        default_factory=dict
    )


def _is_commit(root: str) -> bool:
    return len(root) in COMMIT_LENGTHS and all(
        digit in COMMIT_DIGITS for digit in root
    )


def _misplaced(path: str) -> bool:
    return (
        ":" in path
        or "\\" in path
        or any(part in {"", ".."} for part in path.split("/"))
    )


_DEBUG_ESCAPES = str.maketrans({
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
})


def _quoted(text: str) -> str:
    return f'"{text.translate(_DEBUG_ESCAPES)}"'


def _entry_problem(
    profile: str, paths: Sequence[str], profiles: Sequence[str]
) -> str | None:
    if profile not in profiles:
        return f"profile_paths lists undeclared profile {_quoted(profile)}"
    if not paths:
        return f"profile_paths for {_quoted(profile)} must list a directory"
    return next(
        (
            f"profile_paths for {_quoted(profile)} must be relative to the checkout: {_quoted(path)}"
            for path in paths
            if _misplaced(path)
        ),
        None,
    )


def _profile_path_problem(file: ProjectTable) -> str | None:
    return next(
        (
            problem
            for profile, paths in sorted(file.profile_paths.items())
            if (problem := _entry_problem(profile, paths, file.profiles))
            is not None
        ),
        None,
    )


def _read(key: str, table: Mapping[str, TomlValue]) -> Project | str:
    identity = project_id(key)
    if identity is None:
        return "the table's key is not a project id of 6 base 32 digits"
    file = validate(table, ProjectTable)
    if isinstance(file, Invalid):
        return file.reason
    problem = _profile_path_problem(file)
    if problem is not None:
        return problem
    if not _is_commit(file.root):
        return "root is not a commit id"
    return Project(
        identity,
        file.name,
        file.title,
        file.root,
        file.remote,
        FrozenList(file.profiles),
        FrozenOrderedDict(
            (profile, FrozenList(paths))
            for profile, paths in sorted(file.profile_paths.items())
        ),
        FrozenList(file.provides),
    )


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
