from dataclasses import dataclass
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedSet

from home.core.github.mapping import footer
from home.core.github.mapping.relations import BLOCKED_BY, PARENT
from home.core.github.native import Elsewhere, Here, Native, Record, native_key
from home.core.github.number import tracked_number
from home.core.issue.relation import RelationChange, Unheld
from home.core.issue_ids import IssueKey, said_from
from home.core.refusal import Refused
lazy from home.core.flow.vocabulary import Relation
lazy from home.core.github.mapping.read import Reading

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
    blocker: Native


@dataclass(frozen=True, slots=True)
class UnblockChange:
    blocker: Native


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
    target: IssueKey, number: int, reading: Reading
) -> Native | None:
    here = reading.repositories.repository(reading.project)
    there = reading.repositories.repository(target.project)
    if here is not None and there is not None and here.owned_by(there.owner):
        return Elsewhere(there, number)
    return None


def _located(target: IssueKey, reading: Reading) -> Native | None:
    number = _held(target)
    if number is None:
        return None
    if target.project == reading.project:
        return Here(number)
    return _elsewhere(target, number, reading)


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
    read: FrozenList[Native] | None,
    wanted: FrozenList[tuple[IssueKey, Native]],
    reading: Reading,
) -> FrozenList[Change] | Unheld:
    if read is None:
        return (
            FrozenList()
            if not wanted
            else Unheld("GitHub reported no dependencies for this issue")
        )
    held = [
        (native_key(edge, reading.project, reading.repositories), edge)
        for edge in read
    ]
    had = FrozenOrderedSet(key for key, _ in held)
    want = FrozenOrderedSet(key for key, _ in wanted)
    return FrozenList([
        *(BlockChange(edge) for key, edge in wanted if key not in had),
        *(
            UnblockChange(edge)
            for key, edge in held
            if key is not None and key not in want
        ),
    ])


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
        _blocker_changes(record.blocked_by, wanted, reading)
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
                    f'relation "{change.relation}" points to one issue, not a list'
                )
            return relation
        case _:
            return Unheld(f'no relation is called "{change.relation}"')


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
            _located(target, reading) if name in NATIVE_RELATIONS else None,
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
    change: Change, child: int, blockers: Mapping[Native, int]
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
    plan: Plan, child: int, blockers: Mapping[Native, int]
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
