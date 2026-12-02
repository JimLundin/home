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
    relates_hierarchy,
)
from home.core.flow.check import (
    canvas_named,
    canvases,
    check,
    listed,
    unavailable,
)
from home.core.flow.command import (
    USAGE,
    Command,
    CommandBodyFrom,
    CommandCanvasPut,
    CommandCanvasSchema,
    CommandCanvasShow,
    CommandCheck,
    CommandEdit,
    CommandIssueList,
    CommandIssueShow,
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
from home.core.flow.plan import plan
from home.core.flow.snapshot import Snapshot, subject
from home.core.issue import wire
from home.core.issue.model import Body as BodyChange
from home.core.issue.observation import Observation, Unavailable
from home.core.milestone import membership
from home.core.refusal import Refused
lazy from home.core.flow.given import Wanted
lazy from home.core.issue_ids import IssueId
lazy from home.core.milestone.root import Record

if TYPE_CHECKING:
    from collections.abc import Sequence


def refusal(reason: str) -> str:
    return f"home: {reason}\n"


@dataclass(frozen=True, slots=True)
class Outcome:
    output: str = ""
    changes: FrozenList[Change] = field(default_factory=FrozenList[Change])
    canvases: FrozenList[CanvasWrite] = field(
        default_factory=FrozenList[CanvasWrite]
    )
    failed: bool = False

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


def _issue_shown(home: Snapshot, found: Observation | None) -> Outcome:
    if found is None:
        return _refused(refusal("the issue wasn't looked up"))
    fresh = home.with_(found).observation(found.project(), found.id())
    seen = fresh if fresh is not None else found
    return Outcome(
        output=wire.shown(seen), failed=isinstance(seen.state, Unavailable)
    )


def _checked(home: Snapshot, given: Given | None) -> Outcome:
    match given:
        case GivenCheck(checked):
            gathered = checked
        case _:
            gathered = Checked(
                Refused("the store's canvases weren't read"),
                FrozenList(),
                FrozenList(),
                FrozenList(),
            )
    report = check(home)
    report = Report(report.findings + canvases(home, gathered.canvases))
    report = report.extended(unavailable(gathered.unavailable))
    report = report.extended(listed(home, gathered.listings))
    report = report.extended(membership.findings(home, gathered.milestones))
    return Outcome(output=report.text(), failed=report.failed())


def _held(given: Given | None) -> FrozenList[Record] | Refused | None:
    match given:
        case GivenMilestones(milestones):
            return milestones
        case _:
            return None


def _belongs(
    home: Snapshot, edit: Edit, given: Given | None, change: Change
) -> Refused | None:
    flow = home.flow
    if isinstance(flow, Refused):
        return flow
    if not (names_milestone(edit) or relates_hierarchy(edit, flow)):
        return None
    editable = change.observation.editable()
    if isinstance(editable, Refused):
        return editable
    issue, _ = editable
    reason = membership.refusal(
        home.with_(change.observation), issue, _held(given)
    )
    return Refused(reason) if reason is not None else None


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
    refused = _belongs(home, edit, given, planned.change)
    if refused is not None:
        return _refused(refusal(refused.reason))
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
            outcome = _issue_shown(home, found)
        case CommandIssueList(project):
            outcome = Outcome(output=wire.listing(home.listed(project)))
        case CommandCheck():
            outcome = _checked(home, given)
        case CommandEdit(edit):
            outcome = _edited(home, edit, given, found, context)
        case _:
            outcome = _acting(command, given, found, home, context)
    return outcome
