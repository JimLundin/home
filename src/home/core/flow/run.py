from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasFile,
    canvas_markdown,
    canvas_parse,
    canvas_schema,
)
from home.core.flow.change import (
    CanvasWrite,
    Change,
    Context,
    Edit,
    EditChange,
    names_milestone,
)
from home.core.flow.check import (
    canvas_named,
    canvases,
    check,
    listed,
    unavailable,
)
from home.core.flow.command import (
    ME,
    USAGE,
    Command,
    CommandBodyFrom,
    CommandCanvasPut,
    CommandCanvasSchema,
    CommandCanvasShow,
    CommandCheck,
    CommandEdit,
    CommandIssueAssign,
    CommandIssueList,
    CommandIssueShow,
    CommandIssueStart,
    CommandUsage,
    CommandWrong,
)
from home.core.flow.findings import Report
from home.core.flow.given import (
    Checked,
    Given,
    GivenCanvases,
    GivenCheck,
    GivenMilestones,
    GivenText,
    SourceFile,
)
from home.core.flow.graph import start_branch
from home.core.flow.plan import plan
from home.core.flow.snapshot import Snapshot, named, subject
from home.core.flow.view import Filters, readable, selected, table
from home.core.flow.vocabulary import Role
from home.core.issue import wire
from home.core.issue.model import Body as BodyChange
from home.core.issue.model import Move, Part
from home.core.issue.observation import Observation, Unavailable
from home.core.milestone.root import named as named_milestone
from home.core.milestone.root import own
from home.core.refusal import Refused
lazy from home.core.flow.given import Wanted
lazy from home.core.issue_ids import IssueId, IssueKey

if TYPE_CHECKING:
    from collections.abc import Sequence


def refusal(reason: str) -> str:
    return f"home: {reason}\n"


@dataclass(frozen=True, slots=True)
class Work:
    issue: IssueKey
    branch: str | None
    assignees: FrozenList[str]


@dataclass(frozen=True, slots=True)
class Outcome:
    output: str = ""
    changes: FrozenList[Change] = field(default_factory=FrozenList[Change])
    canvases: FrozenList[CanvasWrite] = field(
        default_factory=FrozenList[CanvasWrite]
    )
    failed: bool = False
    work: Work | None = None
    web: str | None = None

    def named(self, home: Snapshot, ids: Sequence[IssueId]) -> Outcome:
        output = self.output
        for change, identity in zip(self.changes, ids, strict=False):
            project = change.observation.project()
            planned = change.observation.id()
            if planned != identity:
                output = output.replace(
                    subject(home, project, planned),
                    subject(home, project, identity),
                )
        return replace(self, output=output)

    def ended(self, saved: Refused | None) -> tuple[str, int]:
        failed = self.failed or saved is not None
        text = refusal(saved.reason) if saved is not None else self.output
        return (text, int(failed))


def _refused(output: str) -> Outcome:
    return Outcome(output=output, failed=True)


def _text(given: Given | None, source: str) -> str | Refused:
    match given:
        case GivenText(text):
            return text
        case _:
            return Refused(f"{source} wasn't read")


def _url_shown(home: Snapshot, seen: Observation) -> Outcome:
    url = seen.locator.url if seen.locator is not None else None
    if url is None:
        about = subject(home, seen.project(), seen.id())
        return _refused(refusal(f"{about} has no URL"))
    return Outcome(output=f"{url}\n", web=url)


def _issue_shown(
    home: Snapshot, found: Observation | None, command: CommandIssueShow
) -> Outcome:
    if found is None:
        return _refused(refusal("the issue wasn't looked up"))
    fresh = home.with_(found).observation(found.project(), found.id())
    seen = fresh if fresh is not None else found
    if command.web:
        return _url_shown(home, seen)
    return Outcome(
        output=wire.shown(seen) if command.json else readable(home, seen),
        failed=isinstance(seen.state, Unavailable),
    )


def _issues_listed(home: Snapshot, filters: Filters, *, json: bool) -> Outcome:
    chosen = selected(home, filters)
    return Outcome(
        output=wire.listing(chosen)
        if json
        else table(home, chosen, filters.project)
    )


def _issue_started(
    home: Snapshot, key: IssueKey, found: Observation | None, context: Context
) -> Outcome:
    flow = home.flow
    if isinstance(flow, Refused):
        return _refused(refusal(flow.reason))
    active = flow.holding(key.project, Role.ACTIVE)
    if active is None:
        return _refused(refusal("the flow has no active status"))
    move = Move(Part.STATUS, active, "", signed_off=False)
    edit = EditChange(key.project, key.id, FrozenList((move,)))
    moved = _edited(home, edit, None, found, context)
    issue = found.issue() if found is not None else None
    if moved.failed or issue is None:
        return moved
    work = Work(key, start_branch(flow, issue), FrozenList((ME,)))
    return replace(moved, work=work)


def _checked(home: Snapshot, given: Given | None) -> Outcome:
    match given:
        case GivenCheck(checked):
            gathered = checked
        case _:
            gathered = Checked(
                Refused("the store's canvases weren't read"),
                FrozenList(),
                FrozenList(),
            )
    report = check(home)
    report = Report(report.findings + canvases(home, gathered.canvases))
    report = report.extended(unavailable(gathered.unavailable))
    report = report.extended(listed(home, gathered.listings))
    return Outcome(output=report.text(), failed=report.failed())


def _titled(home: Snapshot, change: Change, given: Given | None) -> str | None:
    match given:
        case GivenMilestones(Refused(reason)):
            return f"its milestones can't be read: {reason}"
        case GivenMilestones(FrozenList() as records):
            editable = change.observation.editable()
            if isinstance(editable, Refused):
                return None
            issue, _ = editable
            title = own(issue)
            if title is None:
                return None
            found = named_milestone(named(home, issue.project), records, title)
            return found.reason if isinstance(found, Refused) else None
        case _:
            return None


def _edited(
    home: Snapshot,
    edit: Edit,
    given: Given | None,
    found: Observation | None,
    context: Context,
) -> Outcome:
    planned = plan(home, edit, found, context)
    if isinstance(planned, Refused):
        return _refused(refusal(planned.reason))
    if names_milestone(edit):
        reason = _titled(home, planned.change, given)
        if reason is not None:
            return _refused(refusal(reason))
    warnings = "".join(
        f"warn   {planned.subject}  {warning}\n" for warning in planned.warnings
    )
    return Outcome(
        output=f"wrote {planned.subject}\n{warnings}",
        changes=FrozenList((planned.change,)),
    )


def _body_from(
    home: Snapshot,
    command: CommandBodyFrom,
    given: Given | None,
    found: Observation | None,
    context: Context,
) -> Outcome:
    text = _text(given, command.path)
    if isinstance(text, Refused):
        return _refused(refusal(text.reason))
    edit = EditChange(
        command.issue.project, command.issue.id, FrozenList((BodyChange(text),))
    )
    return _edited(home, edit, given, found, context)


def _put(
    home: Snapshot,
    command: CommandCanvasPut,
    given: Given | None,
    context: Context,
) -> Outcome:
    named = canvas_named(home, command.key)
    place = (
        command.from_.path if isinstance(command.from_, SourceFile) else "stdin"
    )
    text = _text(given, place)
    if isinstance(text, Refused):
        return _refused(refusal(text.reason))
    match canvas_parse(text):
        case Canvas() as parsed:
            file = CanvasFile(context.now, context.by, parsed)
            return Outcome(
                output=f"wrote {named}\n",
                canvases=FrozenList((CanvasWrite(command.key, file),)),
            )
        case error:
            return _refused(refusal(f"{named}: {error}"))


def _shown(home: Snapshot, wanted: Wanted, given: Given | None) -> Outcome:
    about = subject(home, wanted.project, wanted.issue)
    match given:
        case GivenCanvases(held):
            fetched = held
        case _:
            fetched = Refused(f"the canvases of {about} weren't fetched")
    if isinstance(fetched, Refused):
        return _refused(refusal(fetched.reason))
    drawn: list[str] = []
    broken: list[str] = []
    for each in fetched.canvases:
        match each.got:
            case None:
                pass
            case CanvasFile(canvas=canvas):
                drawn.append(canvas_markdown(canvas))
            case Refused(reason):
                broken.append(
                    refusal(f"{canvas_named(home, each.key)}: {reason}")
                )
    broken.extend(
        refusal(f"{stray.place}: {stray.reason}") for stray in fetched.strays
    )
    if drawn or broken:
        return Outcome(
            output="\n".join(drawn) + "".join(broken), failed=bool(broken)
        )
    if wanted.name is None:
        return Outcome(output=f"{about} has no canvases\n")
    return _refused(refusal(f"no canvas is called {wanted.name} on {about}"))


def _acting(
    command: CommandBodyFrom
    | CommandCanvasPut
    | CommandCanvasShow
    | CommandCanvasSchema,
    given: Given | None,
    found: Observation | None,
    home: Snapshot,
    context: Context,
) -> Outcome:
    match command:
        case CommandBodyFrom():
            outcome = _body_from(home, command, given, found, context)
        case CommandCanvasPut():
            outcome = _put(home, command, given, context)
        case CommandCanvasShow(wanted):
            outcome = _shown(home, wanted, given)
        case CommandCanvasSchema():
            outcome = Outcome(output=canvas_schema())
    return outcome


def run(
    command: Command,
    given: Given | None,
    found: Observation | Refused | None,
    home: Snapshot,
    context: Context,
) -> Outcome:
    if isinstance(found, Refused):
        return _refused(refusal(found.reason))
    match command:
        case CommandUsage():
            outcome = _refused(USAGE)
        case CommandWrong(reason):
            outcome = _refused(refusal(reason))
        case CommandIssueShow():
            outcome = _issue_shown(home, found, command)
        case CommandIssueList(filters, json):
            outcome = _issues_listed(home, filters, json=json)
        case CommandIssueStart(key):
            outcome = _issue_started(home, key, found, context)
        case CommandIssueAssign(key, users):
            outcome = Outcome(
                output=f"assigned {subject(home, key.project, key.id)}\n",
                work=Work(key, None, users),
            )
        case CommandCheck():
            outcome = _checked(home, given)
        case CommandEdit(edit):
            outcome = _edited(home, edit, given, found, context)
        case _:
            outcome = _acting(command, given, found, home, context)
    return outcome
