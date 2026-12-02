import re
from dataclasses import dataclass, replace
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import RUST_WHITESPACE, debug_quoted
from home.core.clock import secs
from home.core.flow.change import (
    Change,
    Context,
    Edit,
    EditChange,
    EditNew,
    Mutation,
    MutationBody,
    MutationChecklist,
    MutationMove,
    MutationNote,
    MutationRelate,
    MutationSet,
    MutationTitle,
    Planned,
    normalized,
    said,
    stamp,
)
from home.core.flow.eval import Move as Moving
from home.core.flow.findings import of_issue
from home.core.flow.graph import branch_of
from home.core.flow.role import opening
from home.core.flow.snapshot import Snapshot, named, subject
from home.core.flow.vocabulary import FieldRole, Flow, Relation, Severity
from home.core.issue.body import Body, body_new
from home.core.issue.model import (
    ID,
    KIND,
    STAGE,
    STATUS,
    TITLE,
    Add,
    Bool,
    Check,
    Checklist,
    ChecklistChange,
    Datum,
    Entry,
    Issue,
    IssueChange,
    Item,
    LogEvent,
    Move,
    NewIssue,
    NoteChange,
    NoteEvent,
    Part,
    Remove,
    SetField,
    Stage,
    Status,
    Text,
    Texts,
    Title,
    datum_text,
    issue_text,
)
from home.core.issue.model import Body as BodyChange
from home.core.issue.observation import Observation, observation_mapped
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
lazy from home.core.clock import UnixMillis
lazy from home.core.ids import ProjectId

WORDS = re.compile(f"[^{re.escape(RUST_WHITESPACE)}]+")

NO_STAGE = "none"


@dataclass(frozen=True, slots=True)
class _Signer:
    now: UnixMillis
    at: str
    by: str

    def entry(self, event: LogEvent, text: str) -> Entry:
        return Entry(self.at, self.by, event, text)


@dataclass(frozen=True, slots=True)
class _Working:
    current: Issue
    issue: Issue
    body: Body
    mutations: FrozenList[Mutation]
    set_pairs: FrozenList[str]


def _by_name[T](entries: Mapping[str, T]) -> FrozenOrderedDict[str, T]:
    return FrozenOrderedDict(sorted(entries.items(), key=_name_of))


def _name_of[T](entry: tuple[str, T]) -> str:
    name, _ = entry
    return name


def _with_field(issue: Issue, key: str, value: Datum) -> Issue:
    return replace(issue, fields=_by_name({**issue.fields, key: value}))


def _needs(text: str, missing: str) -> str | Refused:
    kept = text.strip(RUST_WHITESPACE)
    return kept or Refused(missing)


def _slashed(home: Snapshot, text: str) -> tuple[str, str] | None:
    project, separator, identity = text.partition("/")
    if separator and home.project(project) is not None and identity:
        return project, identity
    return None


def _issue_id(
    home: Snapshot, project: ProjectId, called: str, text: str
) -> IssueId | Refused:
    read = home.ids.read(project, text)
    if isinstance(read, IssueId):
        return read
    reason = read.said(called, text)
    slashed = _slashed(home, text)
    if slashed is None:
        return Refused(reason)
    other, identity = slashed
    return Refused(
        f'{reason}: name another project\'s issue as <project> <id>, like "{other} {identity}"'
    )


def _related(
    home: Snapshot, origin: ProjectId, name: str
) -> IssueKey | Refused:
    match [word.group() for word in WORDS.finditer(name)]:
        case [identity]:
            read = _issue_id(home, origin, named(home, origin), identity)
            return read if isinstance(read, Refused) else IssueKey(origin, read)
        case [called, identity]:
            known = home.project(called)
            if known is None:
                return Refused(f"no project is called {called}")
            read = _issue_id(home, known.key, called, identity)
            return (
                read if isinstance(read, Refused) else IssueKey(known.key, read)
            )
        case _:
            return Refused(
                f"{debug_quoted(name)} is not <id> or <project> <id>"
            )


def _relation_of(flow: Flow, issue: Issue, key: str) -> Relation | None:
    if flow.field(issue.kind, key) is not None:
        return None
    return next(
        (
            relation
            for relation in flow.relations
            if relation.name == key and relation.starts_from(issue.kind)
        ),
        None,
    )


def _names(kept: Datum, relation: Relation) -> FrozenList[str] | Refused:
    match kept:
        case Text(name):
            return FrozenList((name,))
        case Texts(names) if relation.many:
            return names
        case Texts():
            return Refused("points to one issue, not a list")
        case Bool():
            return Refused("is not an id")


def _linked(
    home: Snapshot, issue: Issue, key: str, relation: Relation, kept: Datum
) -> Issue | Refused:
    names = _names(kept, relation)
    if isinstance(names, Refused):
        return names
    targets: list[IssueKey] = []
    for name in names:
        target = _related(home, issue.project, name)
        if isinstance(target, Refused):
            return target
        targets.append(target)
    links = _by_name({**issue.links, key: FrozenList(targets)})
    return replace(issue, links=links)


def _assigned(
    home: Snapshot, flow: Flow, issue: Issue, key: str, value: Datum
) -> Issue | Refused:
    kept = normalized(value)
    relation = _relation_of(flow, issue, key)
    if relation is None:
        return _with_field(issue, key, kept)
    return _linked(home, issue, key, relation, kept)


def _setting(
    home: Snapshot, flow: Flow, issue: Issue, key: str, value: Datum
) -> Issue | Refused:
    match key:
        case "stage" | "status":
            return Refused(f"a {key} changes by a move, not by setting a field")
        case "id" | "kind":
            return Refused(f"an issue's {key} doesn't change")
        case "title":
            return Refused(
                "the title changes by retitling, not by setting a field"
            )
        case _:
            return _assigned(home, flow, issue, key, value)


def _kept(flow: Flow, issue: Issue, field: str, value: Datum) -> Mutation:
    relation = _relation_of(flow, issue, field)
    targets = issue.links.get(field)
    if relation is not None and targets is not None:
        return MutationRelate(field, relation.many, targets)
    return MutationSet(field, normalized(value))


def _branched(flow: Flow, issue: Issue) -> Issue:
    declared = flow.field_with(issue.kind, FieldRole.BRANCH)
    text = issue_text(issue, declared.name) if declared is not None else None
    return replace(issue, branch=branch_of(issue.id, text))


def _blank(
    identity: IssueId, flow: Flow, new: NewIssue, sign: _Signer
) -> Issue:
    status = opening(flow, new.project)
    return Issue(
        identity,
        new.project,
        sign.now,
        new.title,
        new.kind,
        status if status is not None else "",
        None,
        FrozenOrderedDict(),
        FrozenOrderedDict(),
        "",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        branch_of(identity, None),
        FrozenList(),
    )


def _entered(
    home: Snapshot, flow: Flow, issue: Issue, field: str, value: Datum
) -> Issue | Refused:
    if field != STAGE:
        return _assigned(home, flow, issue, field, value)
    text = datum_text(value)
    stage = text.strip(RUST_WHITESPACE) if text is not None else None
    return replace(issue, stage=stage)


def _given(
    home: Snapshot, flow: Flow, issue: Issue, new: NewIssue, sign: _Signer
) -> tuple[Issue, FrozenList[Mutation]] | Refused:
    created = flow.field_with(new.kind, FieldRole.CREATED)
    taken = [ID, TITLE, KIND, STATUS]
    if created is not None:
        taken.append(created.name)
    mutations: list[Mutation] = []
    for field, value in new.fields:
        if field in taken:
            return Refused(f"{field}: is given more than once")
        taken.append(field)
        entered = _entered(home, flow, issue, field, value)
        if isinstance(entered, Refused):
            return entered
        issue = entered
        mutations.append(_kept(flow, issue, field, value))
    if created is None:
        return issue, FrozenList(mutations)
    stamped = Text(sign.at)
    mutations.append(MutationSet(created.name, stamped))
    return _with_field(issue, created.name, stamped), FrozenList(mutations)


def _opened(
    home: Snapshot, flow: Flow, identity: IssueId, sign: _Signer, new: NewIssue
) -> Change | Refused:
    if all(known.key != new.project for known in home.listing.projects):
        return Refused(f"no project is called {new.project}")
    declared = flow.kind(new.kind)
    if declared is None:
        return Refused(f"no kind is called {new.kind}")
    title = _needs(new.title, "an issue needs a title")
    if isinstance(title, Refused):
        return title
    blank = replace(_blank(identity, flow, new, sign), title=title)
    given = _given(home, flow, blank, new, sign)
    if isinstance(given, Refused):
        return given
    issue, mutations = given
    entry = sign.entry(NoteEvent(), "opened.")
    body = body_new(declared.sections, entry)
    opened = replace(_branched(flow, issue), log=FrozenList((entry,)))
    return Change(
        observation_mapped(opened, body),
        created=True,
        mutations=FrozenList((*mutations, MutationNote(entry))),
    )


def _origin(
    flow: Flow, current: Issue, move: Move
) -> tuple[str | None, bool] | Refused:
    match move.part:
        case Part.STAGE:
            if flow.stage(move.to) is None:
                return Refused(f"no {STAGE} is called {move.to}")
            stage = (
                flow.stage(current.stage) if current.stage is not None else None
            )
            return current.stage, stage is not None and move.to in stage.next
        case Part.STATUS:
            if flow.status(current.project, move.to) is None:
                board = ", ".join(
                    status.name for status in flow.board(current.project)
                )
                return Refused(
                    f"no {STATUS} is called {move.to}; its project's board has {board}"
                )
            return current.status, True


def _needs_sign_off(
    flow: Flow, origin: str | None, move: Move
) -> Refused | None:
    entering = flow.stage(move.to)
    if (
        move.part is Part.STAGE
        and origin != move.to
        and not move.signed_off
        and entering is not None
        and entering.sign_off
    ):
        return Refused(
            f"entering the stage {move.to} needs its sign-off; fix: add `--signed-off` once the owner has signed off"
        )
    return None


def _reason(move: Move) -> str:
    match (move.signed_off, move.reason):
        case (False, reason):
            return reason
        case (True, ""):
            return "signed off"
        case (True, reason):
            return f"signed off: {reason}"


def _shifted(
    flow: Flow, current: Issue, move: Move
) -> tuple[LogEvent, str] | Refused:
    known = _origin(flow, current, move)
    if isinstance(known, Refused):
        return known
    origin, usual = known
    refused = _needs_sign_off(flow, origin, move)
    if refused is not None:
        return refused
    before = origin if origin is not None else NO_STAGE
    event = (
        Stage(before, move.to)
        if move.part is Part.STAGE
        else Status(before, move.to)
    )
    unusual = "" if usual else " (unusual move)"
    return event, f"{_reason(move)}{unusual}"


def _moved(
    flow: Flow, current: Issue, work: _Working, move: Move, sign: _Signer
) -> _Working | Refused:
    shifted = _shifted(flow, current, move)
    if isinstance(shifted, Refused):
        return shifted
    event, text = shifted
    issue = (
        replace(work.issue, stage=move.to)
        if move.part is Part.STAGE
        else replace(work.issue, status=move.to)
    )
    entry = sign.entry(event, text)
    return replace(
        work,
        issue=issue,
        body=work.body.log_entry(entry),
        mutations=FrozenList((
            *work.mutations,
            MutationMove(move.part, move.to),
            MutationNote(entry),
        )),
    )


def _picked(issue: Issue, item: Item) -> int | Refused:
    if item.seen is not None and item.seen != issue.checklist:
        return Refused("the checklist changed; select the item again")
    if item.index < len(issue.checklist):
        return item.index
    return Refused(f"the checklist has no item {item.index + 1}")


def _listed(
    issue: Issue, body: Body, change: ChecklistChange
) -> Body | Refused:
    unread = Refused("its checklist doesn't read")
    match change:
        case Add(text):
            kept = _needs(text, "a checklist item needs text")
            return kept if isinstance(kept, Refused) else body.add_item(kept)
        case Check(item, done):
            index = _picked(issue, item)
            if isinstance(index, Refused):
                return index
            checked = body.check(index, done=done)
            return checked if checked is not None else unread
        case Remove(item):
            index = _picked(issue, item)
            if isinstance(index, Refused):
                return index
            removed = body.remove_item(index)
            return removed if removed is not None else unread


def _with_mutation(work: _Working, mutation: Mutation) -> _Working:
    return replace(work, mutations=FrozenList((*work.mutations, mutation)))


def _noted(work: _Working, sign: _Signer, text: str) -> _Working | Refused:
    kept = _needs(text, "a note needs text")
    if isinstance(kept, Refused):
        return kept
    entry = sign.entry(NoteEvent(), kept)
    return _with_mutation(
        replace(work, body=work.body.log_entry(entry)), MutationNote(entry)
    )


def _set_field(
    home: Snapshot, flow: Flow, work: _Working, change: SetField
) -> _Working | Refused:
    issue = _setting(home, flow, work.issue, change.field, change.value)
    if isinstance(issue, Refused):
        return issue
    pair = f"{change.field}={said(change.value)}"
    return _with_mutation(
        replace(
            work, issue=issue, set_pairs=FrozenList((*work.set_pairs, pair))
        ),
        _kept(flow, issue, change.field, change.value),
    )


def _retitled(work: _Working, text: str) -> _Working | Refused:
    kept = _needs(text, "an issue needs a title")
    if isinstance(kept, Refused):
        return kept
    return _with_mutation(
        replace(
            work,
            issue=replace(work.issue, title=kept),
            set_pairs=FrozenList((*work.set_pairs, f"{TITLE}={kept}")),
        ),
        MutationTitle(kept),
    )


def _described(work: _Working, text: str) -> _Working:
    trimmed = text.strip(RUST_WHITESPACE)
    return _with_mutation(
        replace(work, body=work.body.body(trimmed)), MutationBody(trimmed)
    )


def _listing(
    current: Issue, work: _Working, change: Checklist
) -> _Working | Refused:
    body = _listed(current, work.body, change.change)
    if isinstance(body, Refused):
        return body
    return _with_mutation(
        replace(work, body=body), MutationChecklist(change.change)
    )


def _applied(
    home: Snapshot,
    flow: Flow,
    work: _Working,
    change: IssueChange,
    sign: _Signer,
) -> _Working | Refused:
    match change:
        case Move():
            return _moved(flow, work.current, work, change, sign)
        case SetField():
            return _set_field(home, flow, work, change)
        case Title(text):
            return _retitled(work, text)
        case NoteChange(text):
            return _noted(work, sign, text)
        case BodyChange(text):
            return _described(work, text)
        case Checklist():
            return _listing(work.current, work, change)


def _changed(
    home: Snapshot,
    flow: Flow,
    observation: Observation,
    changes: FrozenList[IssueChange],
    sign: _Signer,
) -> Change | Refused:
    editable = observation.editable()
    if isinstance(editable, Refused):
        return editable
    current, original = editable
    work = _Working(current, current, original, FrozenList(), FrozenList())
    for change in changes:
        applied = _applied(home, flow, work, change, sign)
        if isinstance(applied, Refused):
            return applied
        work = applied
    if work.set_pairs:
        entry = sign.entry(NoteEvent(), f"set {', '.join(work.set_pairs)}.")
        work = _with_mutation(
            replace(work, body=work.body.log_entry(entry)), MutationNote(entry)
        )
    notes = FrozenList(
        mutation.entry
        for mutation in work.mutations
        if isinstance(mutation, MutationNote)
    )
    issue = replace(_branched(flow, work.issue), log=work.issue.log + notes)
    updated = observation_mapped(issue, work.body)
    return Change(
        replace(observation, state=updated.state),
        created=False,
        mutations=work.mutations,
    )


def _finished(
    home: Snapshot, flow: Flow, before: Issue | None, change: Change
) -> Planned | Refused:
    editable = change.observation.editable()
    if isinstance(editable, Refused):
        return editable
    issue, _ = editable
    graph = home.with_(change.observation).graph
    about = subject(home, issue.project, issue.id)
    problems = [
        str(problem)
        for problem in graph.problems
        if problem.project == issue.project and problem.record == str(issue.id)
    ]
    findings = of_issue(flow, graph.issues, issue, Moving(before, issue), about)
    problems.extend(
        finding.message
        for finding in findings
        if finding.severity is Severity.ERROR
    )
    if problems:
        return Refused(f"refused {about}: {'; '.join(problems)}")
    return Planned(
        change, about, FrozenList(finding.message for finding in findings)
    )


def _amended(
    home: Snapshot,
    flow: Flow,
    edit: EditChange,
    observed: Observation | None,
    sign: _Signer,
) -> Change | Refused:
    if observed is None:
        return Refused(f"no issue {edit.id} in {named(home, edit.project)}")
    match observed.editable():
        case Refused(reason):
            return Refused(
                f"{edit.id} doesn't read as the flow declares: {reason}"
            )
        case _:
            return _changed(home, flow, observed, edit.changes, sign)


def _drafted(
    home: Snapshot,
    flow: Flow,
    edit: Edit,
    observed: Observation | None,
    sign: _Signer,
) -> Change | Refused:
    match edit:
        case EditNew(identity, issue):
            return _opened(home, flow, identity, sign, issue)
        case EditChange():
            return _amended(home, flow, edit, observed, sign)


def plan(
    home: Snapshot, edit: Edit, observed: Observation | None, context: Context
) -> Planned | Refused:
    flow = home.flow
    if isinstance(flow, Refused):
        return flow
    sign = _Signer(context.now, stamp(secs(context.now)), context.by)
    change = _drafted(home, flow, edit, observed, sign)
    if isinstance(change, Refused):
        return change
    before = observed.issue() if observed is not None else None
    return _finished(home, flow, before, change)
