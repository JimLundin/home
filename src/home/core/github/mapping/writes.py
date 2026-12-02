from collections.abc import Mapping
from dataclasses import dataclass, replace

import tomlkit
from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import debug_quoted
from home.core.decoding import Invalid, TomlValue, decode_toml
from home.core.flow.change import (
    Change,
    Mutation,
    MutationBody,
    MutationChecklist,
    MutationMove,
    MutationNote,
    MutationRelate,
    MutationSet,
    MutationTitle,
)
from home.core.flow.vocabulary import Flow, Role
from home.core.github import board
from home.core.github.configuration import Configuration, FieldSource
from home.core.github.mapping.footer import FOOTER, SCHEMA, FooterTable
from home.core.github.mapping.milestone import (
    Wanted,
    WantedKept,
    wanted_of,
    wanted_write,
)
from home.core.issue.body import Body, body_of, footer
from home.core.issue.model import (
    STAGE,
    Add,
    Bool,
    Check,
    ChecklistChange,
    Datum,
    Part,
    Remove,
    Text,
    Texts,
)
from home.core.issue.native import (
    AddLabel,
    IssueCreate,
    IssueType,
    IssueWrite,
    NativeIssue,
    RemoveLabel,
    Reopen,
    labelled,
)
from home.core.issue.native import Board as BoardWrite
from home.core.issue.native import Body as BodyWrite
from home.core.issue.native import Close as CloseWrite
from home.core.issue.native import Title as TitleWrite
from home.core.refusal import Refused

FIELDS = "fields"

COMPLETED = "completed"

NOT_PLANNED = "not_planned"

KEPT = WantedKept()

type Footer = FrozenOrderedDict[str, TomlValue]


@dataclass(frozen=True, slots=True)
class _Plan:
    flow: Flow
    config: Configuration
    observed: NativeIssue
    labels: FrozenList[str]
    board: FrozenOrderedDict[str, str]
    open: bool
    reason: str
    title: str | None = None
    human: Body | None = None
    footer: Footer | None = None
    issue_type: str | None = None
    milestone: Wanted = KEPT


def _sorted_board(
    held: FrozenOrderedDict[str, str], name: str, value: str
) -> FrozenOrderedDict[str, str]:
    return FrozenOrderedDict(sorted({**held, name: value}.items()))


def _parts(plan: _Plan) -> tuple[str, str | None] | Refused:
    text = plan.observed.body
    match footer(text, FOOTER):
        case None:
            return text, None
        case Refused() as refused:
            return refused
        case (human, data):
            return human, data


def _footer_read(plan: _Plan) -> Footer | Refused:
    if plan.footer is not None:
        return plan.footer
    parts = _parts(plan)
    if isinstance(parts, Refused):
        return parts
    _, data = parts
    if data is None:
        return FrozenOrderedDict({SCHEMA: 1})
    table = decode_toml(data, FooterTable)
    if isinstance(table, Invalid):
        return Refused(f"invalid project-data: {table.reason}")
    return FrozenOrderedDict(table.root)


def _body(plan: _Plan) -> Body | Refused:
    if plan.human is not None:
        return plan.human
    parts = _parts(plan)
    if isinstance(parts, Refused):
        return parts
    human, _ = parts
    return body_of(human)


def _datum(value: Datum) -> TomlValue | None:
    match value:
        case Text(text) if not text:
            return None
        case Texts(texts) if not texts:
            return None
        case Text(text):
            return text
        case Texts(texts):
            return list(texts)
        case Bool(flag):
            return flag


def _footer_entry(
    plan: _Plan, table: str, name: str, value: TomlValue | None
) -> _Plan | Refused:
    held = _footer_read(plan)
    if isinstance(held, Refused):
        return held
    match held.get(table, {}):
        case Mapping() as entries:
            others = {key: kept for key, kept in entries.items() if key != name}
            wanted = {**others, name: value} if value is not None else others
            changed = {**held, table: FrozenOrderedDict(sorted(wanted.items()))}
            return replace(
                plan, footer=FrozenOrderedDict(sorted(changed.items()))
            )
        case _:
            return Refused(f"project-data {table} isn't a table")


def _created(plan: _Plan, name: str) -> bool:
    return any(
        mapping.name == name and mapping.source is FieldSource.CREATION_TIME
        for mapping in plan.config.fields
    )


def _on_board(plan: _Plan, field: str, value: str) -> _Plan | Refused:
    name = board.field_of(field)
    if name is None:
        return Refused(f"{field} has no board field")
    if value not in board.values(plan.flow, name):
        return Refused(
            f"the board's {name} has no option {debug_quoted(value)}"
        )
    return replace(plan, board=_sorted_board(plan.board, name, value))


def _status(plan: _Plan, to: str) -> _Plan | Refused:
    declared = plan.flow.status(plan.config.project, to)
    if declared is None:
        return Refused(f"no status is called {debug_quoted(to)}")
    ends = declared.role in {Role.TERMINAL, Role.DROPPED}
    return replace(
        plan,
        board=_sorted_board(plan.board, board.STATUS, to),
        open=not ends,
        reason=NOT_PLANNED if declared.role is Role.DROPPED else COMPLETED,
    )


def _kind(plan: _Plan, value: str) -> _Plan | Refused:
    if not any(kind.name == value for kind in plan.flow.kinds):
        return Refused(f"no kind is called {debug_quoted(value)}")
    return replace(plan, issue_type=value)


def _ordinary(plan: _Plan, wanted: FrozenList[str]) -> _Plan:
    lowered = [label.lower() for label in wanted]
    kept = [label for label in plan.labels if label.lower() in lowered]
    held = [label.lower() for label in kept]
    added: list[str] = []
    for label in wanted:
        if label.lower() not in held:
            held.append(label.lower())
            added.append(label)
    return replace(plan, labels=FrozenList((*kept, *added)))


def _milestoned(plan: _Plan, field: str, value: Datum) -> _Plan | Refused:
    wanted = wanted_of(value)
    if wanted is None:
        return Refused(f"{field} names a milestone by its title")
    return replace(plan, milestone=wanted)


def _mapped(
    plan: _Plan, source: FieldSource, field: str, value: Datum
) -> _Plan | Refused:
    match (source, value):
        case (FieldSource.BOARD, Text(text)):
            return _on_board(plan, field, text)
        case (FieldSource.ORDINARY_LABELS, Texts(wanted)):
            return _ordinary(plan, wanted)
        case (FieldSource.METADATA, _):
            return _footer_entry(plan, FIELDS, field, _datum(value))
        case (FieldSource.MILESTONE, _):
            return _milestoned(plan, field, value)
        case (FieldSource.CREATION_TIME, _):
            return Refused(
                f"{field} is the issue's creation time on GitHub, which doesn't change"
            )
        case _:
            return Refused(f"{field} doesn't take that value on GitHub")


def _set(plan: _Plan, field: str, value: Datum) -> _Plan | Refused:
    mapping = next(
        (mapping for mapping in plan.config.fields if mapping.name == field),
        None,
    )
    if mapping is None:
        return Refused(f"{field} has no GitHub mapping")
    return _mapped(plan, mapping.source, field, value)


def _moved(plan: _Plan, part: Part, to: str) -> _Plan | Refused:
    match part:
        case Part.STAGE:
            return _on_board(plan, STAGE, to)
        case Part.STATUS:
            return _status(plan, to)


def _text(plan: _Plan, text: str) -> _Plan | Refused:
    held = _body(plan)
    if isinstance(held, Refused):
        return held
    return replace(plan, human=held.body(text))


def _checked(body: Body, change: ChecklistChange) -> Body | None:
    match change:
        case Add(text):
            return body.add_item(text)
        case Check(item, done):
            return body.check(item.index, done=done)
        case Remove(item):
            return body.remove_item(item.index)


def _checklist(plan: _Plan, change: ChecklistChange) -> _Plan | Refused:
    held = _body(plan)
    if isinstance(held, Refused):
        return held
    changed = _checked(held, change)
    if changed is None:
        return Refused("its checklist doesn't read")
    return replace(plan, human=changed)


def _apply(plan: _Plan, mutation: Mutation) -> _Plan | Refused:
    match mutation:
        case MutationMove(part, to):
            return _moved(plan, part, to)
        case MutationSet(field, value):
            return _set(plan, field, value)
        case MutationTitle(text):
            return replace(plan, title=text)
        case MutationBody(text):
            return _text(plan, text)
        case MutationChecklist(change):
            return _checklist(plan, change)
        case MutationRelate() | MutationNote():
            return plan


def _applied(plan: _Plan, mutations: FrozenList[Mutation]) -> _Plan | Refused:
    current = plan
    for mutation in mutations:
        stepped = _apply(current, mutation)
        if isinstance(stepped, Refused):
            return stepped
        current = stepped
    return current


def _separator(human: str, footer_text: str) -> str:
    if not footer_text or not human or human.endswith("\n\n"):
        return ""
    return "\n" if human.endswith("\n") else "\n\n"


def _plain(value: TomlValue) -> object:
    match value:
        case str():
            return value
        case Mapping():
            return {key: _plain(held) for key, held in sorted(value.items())}
        case [*items]:
            return [_plain(item) for item in items]
        case _:
            return value


def _footer_text(table: Footer) -> str:
    data = tomlkit.dumps(
        {key: _plain(value) for key, value in table.items()}, sort_keys=True
    )
    return f"```{FOOTER}\n{data}```\n"


def _written_body(plan: _Plan) -> str | Refused | None:
    if plan.human is None and plan.footer is None:
        return None
    parts = _parts(plan)
    if isinstance(parts, Refused):
        return parts
    read, _ = parts
    human = plan.human.text().lstrip("\n") if plan.human is not None else read
    footer_text = (
        _footer_text(plan.footer)
        if plan.footer is not None
        else plan.observed.body[len(read) :]
    )
    return f"{human}{_separator(human, footer_text)}{footer_text}"


def _label_writes(plan: _Plan) -> FrozenList[IssueWrite]:
    kept = [label.lower() for label in plan.labels]
    added = (
        AddLabel(label)
        for label in plan.labels
        if not labelled(plan.observed, label)
    )
    removed = (
        RemoveLabel(label)
        for label in plan.observed.labels
        if label.lower() not in kept
    )
    return FrozenList((*added, *removed))


def _retyped(plan: _Plan) -> FrozenList[IssueWrite]:
    to = plan.issue_type
    before = plan.observed.issue_type
    held = (
        before is not None
        and to is not None
        and before.translate(board.ASCII_FOLD) == to.translate(board.ASCII_FOLD)
    )
    if to is None or held:
        return FrozenList()
    return FrozenList((IssueType(before, to),))


def _state_writes(plan: _Plan) -> FrozenList[IssueWrite]:
    observed = plan.observed
    match (observed.open, plan.open):
        case (True, False):
            return FrozenList((CloseWrite(plan.reason, observed.reason),))
        case (False, True):
            return FrozenList((Reopen(observed.reason),))
        case _:
            return FrozenList()


def _board_writes(plan: _Plan) -> FrozenList[IssueWrite]:
    observed = plan.observed.board
    return FrozenList(
        BoardWrite(name, observed.get(name), value)
        for name, value in plan.board.items()
        if observed.get(name) != value
    )


def _milestone_writes(plan: _Plan) -> FrozenList[IssueWrite]:
    written = wanted_write(plan.milestone, plan.observed.milestone)
    return FrozenList((written,)) if written is not None else FrozenList()


def _text_writes(plan: _Plan) -> FrozenList[IssueWrite] | Refused:
    observed = plan.observed
    titled = (
        FrozenList((TitleWrite(observed.title, plan.title),))
        if plan.title is not None and plan.title != observed.title
        else FrozenList[IssueWrite]()
    )
    body = _written_body(plan)
    if isinstance(body, Refused):
        return body
    changed = (
        FrozenList((BodyWrite(observed.body, body),))
        if body is not None and body != observed.body
        else FrozenList[IssueWrite]()
    )
    return titled + changed


def _planned_writes(plan: _Plan) -> FrozenList[IssueWrite] | Refused:
    texts = _text_writes(plan)
    if isinstance(texts, Refused):
        return texts
    return (
        _label_writes(plan)
        + _retyped(plan)
        + _state_writes(plan)
        + _board_writes(plan)
        + _milestone_writes(plan)
        + texts
    )


def writes(
    flow: Flow,
    config: Configuration,
    observed: NativeIssue,
    mutations: FrozenList[Mutation],
) -> FrozenList[IssueWrite] | Refused:
    plan = _Plan(
        flow,
        config,
        observed,
        observed.labels,
        observed.board,
        observed.open,
        reason=COMPLETED,
    )
    applied = _applied(plan, mutations)
    if isinstance(applied, Refused):
        return applied
    return _planned_writes(applied)


def _blank(flow: Flow, config: Configuration, human: Body) -> _Plan:
    blank = NativeIssue("", None, "", FrozenList(), open=True, reason=None)
    return _Plan(
        flow,
        config,
        blank,
        FrozenList(),
        FrozenOrderedDict[str, str](),
        open=True,
        reason=COMPLETED,
        human=human,
    )


def _opening_mutation(plan: _Plan, mutation: Mutation) -> _Plan | Refused:
    match mutation:
        case MutationSet(field, _) if field == STAGE or _created(plan, field):
            return plan
        case _:
            return _apply(plan, mutation)


def _with_priority(plan: _Plan, fields: Mapping[str, Datum]) -> _Plan | Refused:
    match fields.get(board.PRIORITY_FIELD):
        case Text(priority) if board.PRIORITY not in plan.board:
            return _on_board(plan, board.PRIORITY_FIELD, priority)
        case _:
            return plan


def _opened_plan(
    plan: _Plan, change: Change, stage: str | None, kind: str
) -> _Plan | Refused:
    current = _kind(plan, kind)
    if isinstance(current, Refused):
        return current
    if stage is not None:
        current = _on_board(current, STAGE, stage)
        if isinstance(current, Refused):
            return current
    for mutation in change.mutations:
        stepped = _opening_mutation(current, mutation)
        if isinstance(stepped, Refused):
            return stepped
        current = stepped
    return current


def _opened(
    flow: Flow, config: Configuration, change: Change
) -> tuple[IssueCreate, FrozenList[IssueWrite]] | Refused:
    editable = change.observation.editable()
    if isinstance(editable, Refused):
        return editable
    issue, body = editable
    planned = _opened_plan(
        _blank(flow, config, body_of(body.body_text())),
        change,
        issue.stage,
        issue.kind,
    )
    if isinstance(planned, Refused):
        return planned
    prioritised = _with_priority(planned, issue.fields)
    if isinstance(prioritised, Refused):
        return prioritised
    written = _written_body(prioritised)
    if isinstance(written, Refused):
        return written
    create = IssueCreate(
        issue.title,
        written if written is not None else "",
        prioritised.labels,
        prioritised.issue_type,
    )
    settled = FrozenList((
        *_board_writes(prioritised),
        *_milestone_writes(prioritised),
    ))
    return create, settled


def opening(
    flow: Flow, config: Configuration, change: Change
) -> IssueCreate | Refused:
    match _opened(flow, config, change):
        case Refused() as refused:
            return refused
        case (create, _):
            return create


def settling(
    flow: Flow, config: Configuration, change: Change
) -> FrozenList[IssueWrite] | Refused:
    match _opened(flow, config, change):
        case Refused() as refused:
            return refused
        case (_, settled):
            return settled
