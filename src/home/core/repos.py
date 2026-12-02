from dataclasses import dataclass, field, replace
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict

from home.core.checkout import is_checkout
from home.core.vcs import Checkout, Probe, described
lazy from home.core.project import Project

HOME = "."

SEPARATORS = "/\\"


@dataclass(frozen=True, slots=True)
class Placed:
    name: str
    remote: str | None
    checkouts: FrozenList[str]
    profiles: FrozenList[str] = field(default_factory=FrozenList[str])
    profile_paths: FrozenOrderedDict[str, FrozenList[str]] = field(
        default_factory=FrozenOrderedDict[str, FrozenList[str]]
    )
    provides: FrozenList[str] = field(default_factory=FrozenList[str])


@dataclass(frozen=True, slots=True)
class Clone:
    remote: str
    into: str


@dataclass(frozen=True, slots=True)
class Fetch:
    said: str
    clone: Clone | None = None


def _from_home(home: str, path: str) -> str:
    trimmed = home.rstrip(SEPARATORS)
    if not path.startswith(trimmed):
        return path
    rest = path.removeprefix(trimmed)
    if not rest:
        return HOME
    return rest[1:] if rest.startswith(("/", "\\")) else path


def local(home: str, probes: FrozenList[Probe]) -> FrozenList[Probe]:
    return FrozenList(
        replace(probe, path=_from_home(home, probe.path)) for probe in probes
    )


def placed(
    projects: FrozenList[Project], probes: FrozenList[Probe]
) -> FrozenList[Placed]:
    return FrozenList(
        Placed(
            project.name,
            project.remote,
            FrozenList(
                probe.path for probe in probes if is_checkout(project, probe)
            ),
            project.profiles,
            project.profile_paths,
            project.provides,
        )
        for project in sorted(projects, key=lambda project: project.name)
    )


def checkouts(projects: FrozenList[Placed]) -> FrozenList[str]:
    return FrozenList(
        path for project in projects for path in project.checkouts
    )


def _state(state: Checkout | None) -> str:
    if state is None:
        return "git status failed"
    if state.changed == 0:
        return described(state)
    return f"{described(state)}  [{state.changed} changed]"


def _lines(
    project: Placed, states: Mapping[str, Checkout | None]
) -> FrozenList[str]:
    if not project.checkouts:
        return FrozenList((f"{project.name:<22} not checked out here\n",))
    return FrozenList(
        f"{project.name:<22} {path}: {_state(states.get(path))}\n"
        for path in project.checkouts
    )


def report(
    projects: FrozenList[Placed], states: Mapping[str, Checkout | None]
) -> str:
    return "".join(
        line for project in projects for line in _lines(project, states)
    )


def warnings(problems: FrozenList[str]) -> str:
    return "".join(f"home: {problem}\n" for problem in problems)


def _fetch(project: Placed) -> Fetch:
    if project.remote is None:
        return Fetch(f"skip {project.name}: local only, no remote\n")
    return Fetch(
        f"clone {project.remote} into {project.name}\n",
        Clone(project.remote, project.name),
    )


def sync(projects: FrozenList[Placed]) -> FrozenList[Fetch]:
    return FrozenList(
        _fetch(project) for project in projects if not project.checkouts
    )
