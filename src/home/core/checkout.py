from dataclasses import dataclass

from ordered import FrozenList

from home.core.remote import normal
lazy from home.core.project import Project
lazy from home.core.vcs import Probe

SET_ASIDE = ("_old", "Archives")


@dataclass(frozen=True, slots=True)
class Root:
    path: str
    entries: FrozenList[str]


def _searched(entry: str) -> bool:
    top, *deeper = entry.split("/")
    hidden = any(name.startswith(".") for name in (top, *deeper))
    return not hidden and top not in SET_ASIDE


def _join(directory: str, name: str) -> str:
    return f"{directory.rstrip('/')}/{name}"


def candidates(
    roots: FrozenList[Root], known: FrozenList[str]
) -> FrozenList[str]:
    searched = (
        _join(root.path, entry)
        for root in roots
        for entry in root.entries
        if _searched(entry)
    )
    return FrozenList(dict.fromkeys((*known, *searched)))


def _normal(remote: str | None) -> str | None:
    return normal(remote) if remote is not None else None


def is_checkout(project: Project, probe: Probe) -> bool:
    return project.root in probe.roots and _normal(project.remote) == _normal(
        probe.remote
    )
