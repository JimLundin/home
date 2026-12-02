from dataclasses import dataclass
lazy from collections.abc import Mapping

from ordered import FrozenList

from home.core.backend.root import debug_quoted
from home.core.github.mapping import footer
from home.core.github.mapping.relations import BLOCKED_BY, PARENT
from home.core.github.native import Elsewhere, Here, Native, Record, native_key
from home.core.github.number import tracked_number
from home.core.issue.relation import RelationChange, Unheld
from home.core.issue_ids import IssueKey, said_from
from home.core.refusal import Refused
lazy from home.core.flow.vocabulary import Relation
lazy from home.core.github.mapping.read import Reading

SUB_ISSUES = 100

LEVELS = 8

DEPENDENCIES = 50

NATIVE_RELATIONS = (PARENT, BLOCKED_BY)


@dataclass(frozen=True, slots=True)
class AdoptChange:
    parent: Native
    replace: bool


@dataclass(frozen=True, slots=True)
class OrphanChange:
    parent: Native


@dataclass(frozen=True, slots=True)
class BlockChange:
    blocker: int


@dataclass(frozen=True, slots=True)
class UnblockChange:
    blocker: int


type Change = AdoptChange | OrphanChange | BlockChange | UnblockChange


@dataclass(frozen=True, slots=True)
class Adopt:
    parent: Native
    child: int
    replace: bool


@dataclass(frozen=True, slots=True)
class Orphan:
    parent: Native
    child: int


@dataclass(frozen=True, slots=True)
class Block:
    blocker: int


@dataclass(frozen=True, slots=True)
class Unblock:
    blocker: int


@dataclass(frozen=True, slots=True)
class Body:
    text: str


type Request = Adopt | Orphan | Block | Unblock | Body


@dataclass(frozen=True, slots=True)
class Step:
    effect: str
    request: Request


@dataclass(frozen=True, slots=True)
class Plan:
    changes: FrozenList[Change]
    footer: Step | None


@dataclass(frozen=True, slots=True)
class Parent:
    at: Native
    sub_issues: int
    ancestors: int


@dataclass(frozen=True, slots=True)
class Nested:
    at: Native
    sub_issues: int | None


def blocker_of(change: Change) -> int | None:
    match change:
        case BlockChange(blocker=blocker) | UnblockChange(blocker=blocker):
            return blocker
        case AdoptChange() | OrphanChange():
            return None


def effect(change: Change) -> str:
    match change:
        case AdoptChange(parent=parent):
            return f"sub-issue of {parent}"
        case OrphanChange(parent=parent):
            return f"not a sub-issue of {parent}"
        case BlockChange(blocker=blocker):
            return f"blocked by {blocker}"
        case UnblockChange(blocker=blocker):
            return f"not blocked by {blocker}"


def _held(target: IssueKey) -> int | None:
    number = tracked_number(target.id)
    return number.value if number is not None else None


def _elsewhere(
    name: str, target: IssueKey, number: int, reading: Reading
) -> Native | None:
    here = reading.repositories.repository(reading.project)
    there = reading.repositories.repository(target.project)
    if (
        name == PARENT
        and here is not None
        and there is not None
        and here.owned_by(there.owner)
    ):
        return Elsewhere(there, number)
    return None


def _located(name: str, target: IssueKey, reading: Reading) -> Native | None:
    number = _held(target)
    if number is None:
        return None
    if target.project == reading.project:
        return Here(number)
    return _elsewhere(name, target, number, reading)


def _here_number(native: Native) -> int | None:
    match native:
        case Here(number=number):
            return number
        case Elsewhere():
            return None


def _parent_changes(
    current: tuple[Native, IssueKey | None] | None,
    wanted: tuple[IssueKey, Native] | None,
) -> FrozenList[Change]:
    match (current, wanted):
        case ((_, IssueKey() as had), (key, _)) if had == key:
            return FrozenList()
        case (None, (_, parent)):
            return FrozenList((AdoptChange(parent, replace=False),))
        case (_, (_, parent)):
            return FrozenList((AdoptChange(parent, replace=True),))
        case ((had, IssueKey()), None):
            return FrozenList((OrphanChange(had),))
        case _:
            return FrozenList()


def _blocker_changes(
    read: FrozenList[Native] | None, wanted: FrozenList[int]
) -> FrozenList[Change] | Unheld:
    if read is None:
        return (
            FrozenList()
            if not wanted
            else Unheld("GitHub reported no dependencies for this issue")
        )
    here = [
        number for edge in read if (number := _here_number(edge)) is not None
    ]
    elsewhere = len(read) - len(here)
    if len(wanted) + elsewhere > DEPENDENCIES:
        return Unheld(
            f"an issue can be blocked by at most {DEPENDENCIES} issues"
        )
    return FrozenList([
        *(BlockChange(number) for number in wanted if number not in here),
        *(UnblockChange(number) for number in here if number not in wanted),
    ])


def _blockers_planned(
    record: Record, wanted: FrozenList[tuple[IssueKey, Native]]
) -> FrozenList[Change] | Unheld:
    numbers = FrozenList(
        number for _, at in wanted if (number := _here_number(at)) is not None
    )
    return _blocker_changes(record.blocked_by, numbers)


def _changes(
    name: str,
    record: Record,
    wanted: FrozenList[tuple[IssueKey, Native]],
    reading: Reading,
) -> FrozenList[Change] | Unheld:
    if name == PARENT:
        had = record.parent
        current = (
            (had, native_key(had, reading.project, reading.repositories))
            if had is not None
            else None
        )
        return _parent_changes(current, next(iter(wanted), None))
    return (
        _blockers_planned(record, wanted)
        if name == BLOCKED_BY
        else FrozenList()
    )


def _footer_step(
    record: Record,
    relation: Relation,
    kept: FrozenList[IssueKey],
    reading: Reading,
) -> Step | Unheld | None:
    body = footer.relate(
        record.native.body, relation, reading.project, reading.ids, kept
    )
    match body:
        case None:
            return None
        case Refused(reason=reason):
            return Unheld(f"the project-data footer: {reason}")
        case text:
            said = ", ".join(
                said_from(target, reading.project) for target in kept
            )
            return Step(f"footer {relation.name} = [{said}]", Body(text))


def _checked(reading: Reading, change: RelationChange) -> Relation | Unheld:
    match reading.flow.relation(change.relation):
        case (relation, False):
            if not relation.many and len(change.targets) > 1:
                return Unheld(
                    f"relation {debug_quoted(change.relation)} points to one issue, not a list"
                )
            return relation
        case _:
            return Unheld(
                f"no relation is called {debug_quoted(change.relation)}"
            )


def plan(
    reading: Reading, record: Record, change: RelationChange
) -> Plan | Unheld:
    relation = _checked(reading, change)
    if isinstance(relation, Unheld):
        return relation
    name = change.relation
    located = [
        (
            target,
            _located(name, target, reading)
            if name in NATIVE_RELATIONS
            else None,
        )
        for target in change.targets
    ]
    wanted = FrozenList(
        (target, at) for target, at in located if at is not None
    )
    kept = FrozenList(target for target, at in located if at is None)
    changes = _changes(name, record, wanted, reading)
    if isinstance(changes, Unheld):
        return changes
    step = _footer_step(record, relation, kept, reading)
    if isinstance(step, Unheld):
        return step
    return Plan(changes, step)


def _request(
    change: Change, child: int, blockers: Mapping[int, int]
) -> Request | None:
    match change:
        case AdoptChange(parent=parent, replace=replace):
            return Adopt(parent, child, replace)
        case OrphanChange(parent=parent):
            return Orphan(parent, child)
        case BlockChange(blocker=number):
            blocker = blockers.get(number)
            return Block(blocker) if blocker is not None else None
        case UnblockChange(blocker=number):
            blocker = blockers.get(number)
            return Unblock(blocker) if blocker is not None else None


def steps(
    plan: Plan, child: int, blockers: Mapping[int, int]
) -> FrozenList[Step] | None:
    built: list[Step] = []
    for change in plan.changes:
        request = _request(change, child, blockers)
        if request is None:
            return None
        built.append(Step(effect(change), request))
    if plan.footer is not None:
        built.append(plan.footer)
    return FrozenList(built)


def adoptable(parent: Parent, height: int) -> Unheld | None:
    if parent.sub_issues >= SUB_ISSUES:
        return Unheld(f"issue {parent.at} already has {SUB_ISSUES} sub-issues")
    if parent.ancestors + 1 + height > LEVELS:
        return Unheld(f"sub-issues nest at most {LEVELS} levels deep")
    return None


def deeper(height: int, level: FrozenList[Nested]) -> FrozenList[Native] | None:
    if not level or height > LEVELS:
        return None
    return FrozenList(child.at for child in level if child.sub_issues != 0)


def blockable(blocker: int, blocking: int) -> Unheld | None:
    if blocking >= DEPENDENCIES:
        return Unheld(f"issue {blocker} already blocks {DEPENDENCIES} issues")
    return None
