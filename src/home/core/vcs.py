from dataclasses import dataclass
from typing import override

lazy from ordered import FrozenList


@dataclass(frozen=True, slots=True)
class Probe:
    path: str
    roots: FrozenList[str]
    remote: str | None = None


@dataclass(frozen=True, slots=True)
class Distance:
    ahead: int
    behind: int


@dataclass(frozen=True, slots=True)
class Upstream:
    name: str
    distance: Distance | None = None


@dataclass(frozen=True, slots=True)
class Checkout:
    commit: str | None = None
    branch: str | None = None
    upstream: Upstream | None = None
    changed: int = 0


def _apart(distance: Distance | None) -> str:
    match distance:
        case None:
            return " [gone]"
        case Distance(ahead=0, behind=0):
            return ""
        case Distance(ahead=ahead, behind=0):
            return f" [ahead {ahead}]"
        case Distance(ahead=0, behind=behind):
            return f" [behind {behind}]"
        case Distance(ahead=ahead, behind=behind):
            return f" [ahead {ahead}, behind {behind}]"


def described(state: Checkout) -> str:
    branch = state.branch or "HEAD (no branch)"
    if state.upstream is None:
        return branch
    return f"{branch}...{state.upstream.name}{_apart(state.upstream.distance)}"


def is_level(state: Checkout, default: str) -> bool:
    return (
        state.commit is not None
        and state.changed == 0
        and state.branch == default
        and state.upstream is not None
        and state.upstream.name == f"origin/{default}"
        and state.upstream.distance == Distance(0, 0)
    )


@dataclass(frozen=True, order=True, slots=True)
class Repository:
    text: str

    @override
    def __str__(self) -> str:
        return self.text
