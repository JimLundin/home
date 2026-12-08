from dataclasses import dataclass
from pathlib import PurePosixPath
lazy from collections.abc import Mapping, Sequence
lazy from datetime import datetime

from ordered import FrozenList, FrozenOrderedDict, FrozenOrderedSet

from home.core.refusal import Refused
lazy from home.core.backend.root import Selection
lazy from home.core.flow.snapshot import Snapshot

FAILED = 1

UNRELATED = "these pull requests change the paths and none is stacked on the others, so one lane can't start from all of them:\n"


@dataclass(frozen=True, slots=True)
class AskedBase:
    project: str
    paths: FrozenList[str]


@dataclass(frozen=True, slots=True)
class Pull:
    number: int
    head: str
    base: str
    created: datetime
    files: FrozenList[str]


@dataclass(frozen=True, slots=True)
class Opened:
    default: str
    pulls: FrozenList[Pull]


@dataclass(frozen=True, slots=True)
class Base:
    branch: str
    overlapping: FrozenList[Pull]


def base_requested(args: Sequence[str]) -> AskedBase | None:
    match args:
        case ["lane", "base", project, *paths] if paths:
            return AskedBase(project, FrozenList(paths))
        case _:
            return None


def _matches(file: str, pattern: str) -> bool:
    path = PurePosixPath(file)
    folder = pattern.rstrip("/")
    return path.full_match(pattern) or path.full_match(f"{folder}/**")


def _overlaps(pull: Pull, patterns: FrozenList[str]) -> bool:
    return any(
        _matches(file, pattern) for file in pull.files for pattern in patterns
    )


def _below(pull: Pull, heads: Mapping[str, Pull]) -> FrozenOrderedSet[int]:
    seen: list[int] = []
    under = heads.get(pull.base)
    while under is not None and under.number not in seen:
        seen.append(under.number)
        under = heads.get(under.base)
    return FrozenOrderedSet(seen)


def base(opened: Opened, patterns: FrozenList[str]) -> Base | Refused:
    overlapping = FrozenList(
        sorted(
            (pull for pull in opened.pulls if _overlaps(pull, patterns)),
            key=lambda pull: pull.created,
        )
    )
    heads = FrozenOrderedDict((pull.head, pull) for pull in opened.pulls)
    numbers = FrozenOrderedSet(pull.number for pull in overlapping)
    tips = FrozenList(
        pull
        for pull in overlapping
        if numbers - FrozenOrderedSet((pull.number,)) <= _below(pull, heads)
    )
    newest = next(reversed(tips), None)
    if newest is not None:
        return Base(newest.head, overlapping)
    if overlapping:
        return Refused(_unrelated(overlapping))
    return Base(opened.default, overlapping)


def _listed(pulls: FrozenList[Pull]) -> str:
    return "".join(
        f"#{pull.number} {pull.head} onto {pull.base}\n" for pull in pulls
    )


def _unrelated(overlapping: FrozenList[Pull]) -> str:
    return UNRELATED + _listed(overlapping).removesuffix("\n")


def _said(based: Base) -> str:
    return _listed(based.overlapping) + f"{based.branch}\n"


def answered(
    opened: Opened | Refused, patterns: FrozenList[str]
) -> tuple[str, int]:
    based = base(opened, patterns) if isinstance(opened, Opened) else opened
    if isinstance(based, Refused):
        return f"home: {based.reason}\n", FAILED
    return _said(based), 0


def lane_selection(home: Snapshot, name: str) -> Selection | Refused:
    project = home.project(name)
    if project is None:
        return Refused(f'unknown project "{name}"')
    selection = project.backends.tracker
    return (
        selection
        if selection is not None
        else Refused(f"{project.name} has no GitHub tracker")
    )
