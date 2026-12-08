from dataclasses import dataclass
lazy from collections.abc import Sequence

lazy from ordered import FrozenList

from home.core.refusal import Refused
lazy from home.core.backend.root import Selection
lazy from home.core.flow.snapshot import Snapshot

FAILED = 1

QUEUE_REFS = "refs/heads/gh-readonly-queue/"


@dataclass(frozen=True, slots=True)
class Entry:
    position: int
    pull: int


@dataclass(frozen=True, slots=True)
class Queue:
    default: str
    entries: FrozenList[Entry]
    refs: FrozenList[str]


def base_requested(args: Sequence[str]) -> str | None:
    match args:
        case ["lane", "base", project]:
            return project
        case _:
            return None


def _ref(queue: Queue, entry: Entry) -> str | None:
    prefix = f"{queue.default}/pr-{entry.pull}-"
    found = next((ref for ref in queue.refs if ref.startswith(prefix)), None)
    return QUEUE_REFS.removeprefix("refs/heads/") + found if found else None


def base(queue: Queue) -> str:
    newest_first = sorted(
        queue.entries, key=lambda entry: entry.position, reverse=True
    )
    refs = (_ref(queue, entry) for entry in newest_first)
    return next((ref for ref in refs if ref is not None), queue.default)


def answered(queue: Queue | Refused) -> tuple[str, int]:
    if isinstance(queue, Refused):
        return f"home: {queue.reason}\n", FAILED
    return f"{base(queue)}\n", 0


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
