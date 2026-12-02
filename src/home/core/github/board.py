import re
from dataclasses import dataclass, field
from string import ascii_letters, ascii_lowercase, ascii_uppercase, digits
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core import layout
from home.core.backend.root import debug_quoted
from home.core.flow.vocabulary import Colour, FieldTypeEnum, Flow, Status
from home.core.github.access import AccessError
from home.core.issue.model import STAGE as STAGE_NAME
from home.core.refusal import Refused
lazy from home.core.github.access import Repository

STATUS = "Status"

ACTOR = "github"

AUTO_ADD = "Auto-add to project"

ITEM_REOPENED = "Item reopened"

STAGE = "Stage"

PRIORITY = "Priority"

PRIORITY_FIELD = "priority"

BOARD_FIELDS = FrozenOrderedDict({STAGE_NAME: STAGE, PRIORITY_FIELD: PRIORITY})

TURNED_ON_IN_THE_UI = FrozenList((AUTO_ADD, ITEM_REOPENED))

ASCII_FOLD = str.maketrans(ascii_uppercase, ascii_lowercase)

OPTION_SEPARATORS = re.compile(r"[ _-]+")

BOARD_ID_CHARACTERS = ascii_letters + digits + "_-"

ISSUE_TYPES_MISSING = "issue types: no type is named after the kinds {kinds}; add them in the account's settings under Issue types\n"


@dataclass(frozen=True, slots=True)
class StatusOption:
    id: str | None
    name: str
    color: str
    description: str = ""


@dataclass(frozen=True, slots=True)
class Sync:
    options: FrozenList[StatusOption]
    removed: FrozenList[str]

    def changes(self, existing: Sequence[StatusOption]) -> bool:
        return self.options != FrozenList(existing)


@dataclass(frozen=True, slots=True)
class Wanted:
    name: str
    colour: str | None
    description: str | None


@dataclass(frozen=True, slots=True)
class AddedItem:
    id: str


@dataclass(frozen=True, slots=True)
class Added:
    item: AddedItem


@dataclass(frozen=True, slots=True)
class FieldName:
    name: str


@dataclass(frozen=True, slots=True)
class FieldValue:
    name: str | None
    updated: str | None
    field: FieldName | None


@dataclass(frozen=True, slots=True)
class Held:
    values: FrozenOrderedDict[str, str] = field(
        default_factory=FrozenOrderedDict[str, str]
    )
    status_set: str | None = None


@dataclass(frozen=True, slots=True)
class StatusField:
    id: str
    options: FrozenList[StatusOption]


@dataclass(frozen=True, slots=True)
class Workflow:
    name: str
    enabled: bool


@dataclass(frozen=True, slots=True)
class View:
    url: str
    status: StatusField | None
    stage: StatusField | None
    priority: StatusField | None
    workflows: FrozenList[Workflow]


@dataclass(frozen=True, slots=True)
class FieldCreate:
    pass


@dataclass(frozen=True, slots=True)
class FieldUpdate:
    id: str


@dataclass(frozen=True, slots=True)
class FieldKeep:
    pass


type FieldWrite = FieldCreate | FieldUpdate | FieldKeep


@dataclass(frozen=True, slots=True)
class FieldPlan:
    name: str
    sync: Sync
    write: FieldWrite


@dataclass(frozen=True, slots=True)
class SetUp:
    created: str | None
    view: View
    sync: Sync
    fields: FrozenList[FieldPlan]
    added: int


def _ascii_lower(text: str) -> str:
    return text.translate(ASCII_FOLD)


def field_of(name: str) -> str | None:
    return BOARD_FIELDS.get(name)


def _priority_values(flow: Flow) -> FrozenList[str]:
    declared = next(
        (
            declared
            for declared in flow.fields
            if declared.name == PRIORITY_FIELD
        ),
        None,
    )
    match declared.value if declared is not None else None:
        case FieldTypeEnum(options):
            return options
        case _:
            return FrozenList()


def values(flow: Flow, field_name: str) -> FrozenList[str]:
    if field_name == STAGE:
        return FrozenList(stage.name for stage in flow.stages)
    return _priority_values(flow) if field_name == PRIORITY else FrozenList()


def issue_type(kind: str, types: Sequence[str]) -> str | None:
    return next(
        (name for name in types if _ascii_lower(name) == _ascii_lower(kind)),
        None,
    )


def kind_of(flow: Flow, issue_type_name: str) -> str | None:
    return next(
        (
            kind.name
            for kind in flow.kinds
            if _ascii_lower(kind.name) == _ascii_lower(issue_type_name)
        ),
        None,
    )


def types_report(flow: Flow, types: Sequence[str]) -> str:
    missing = [
        kind.name for kind in flow.kinds if issue_type(kind.name, types) is None
    ]
    if not missing:
        return "issue types: one per kind\n"
    return ISSUE_TYPES_MISSING.format(kinds=", ".join(missing))


def credential(repository: Repository) -> str:
    return f"fleet/github-boards-{_ascii_lower(repository.owner)}"


def _words(name: str) -> FrozenList[str]:
    return FrozenList(
        _ascii_lower(word) for word in OPTION_SEPARATORS.split(name) if word
    )


def _same(option: str, status: str) -> bool:
    return _words(option) == _words(status)


def colour(of: Colour | None) -> str:
    return of.name if of is not None else Colour.GRAY.name


def wanted_statuses(statuses: Sequence[Status]) -> FrozenList[Wanted]:
    return FrozenList(
        Wanted(status.name, colour(status.colour), status.role.word())
        for status in statuses
    )


def wanted_values(names: Sequence[str]) -> FrozenList[Wanted]:
    return FrozenList(Wanted(name, None, None) for name in names)


def _claimed(
    unclaimed: Sequence[StatusOption], name: str
) -> tuple[StatusOption | None, FrozenList[StatusOption]]:
    at, found = next(
        (
            (at, option)
            for at, option in enumerate(unclaimed)
            if _same(option.name, name)
        ),
        (0, None),
    )
    if found is None:
        return None, FrozenList(unclaimed)
    return found, FrozenList([*unclaimed[:at], *unclaimed[at + 1 :]])


def _option(wanted: Wanted, found: StatusOption | None) -> StatusOption:
    if found is None:
        return StatusOption(
            None,
            wanted.name,
            wanted.colour if wanted.colour is not None else colour(None),
            wanted.description if wanted.description is not None else "",
        )
    return StatusOption(
        found.id,
        wanted.name,
        wanted.colour if wanted.colour is not None else found.color,
        found.description,
    )


def synced(wants: Sequence[Wanted], existing: Sequence[StatusOption]) -> Sync:
    unclaimed = FrozenList(existing)
    options: FrozenList[StatusOption] = FrozenList()
    for wanted in wants:
        found, unclaimed = _claimed(unclaimed, wanted.name)
        options = FrozenList([*options, _option(wanted, found)])
    return Sync(options, FrozenList(option.name for option in unclaimed))


def add_request(
    board: str, content: Sequence[str]
) -> tuple[str, FrozenOrderedDict[str, str]]:
    declared = "".join(f", $c{at}: ID!" for at in range(len(content)))
    added = "".join(
        f" i{at}: addProjectV2ItemById(input: {{projectId: $board, contentId: $c{at}}}) {{ item {{ id }} }}"
        for at in range(len(content))
    )
    variables = {
        "board": board,
        **{f"c{at}": identifier for at, identifier in enumerate(content)},
    }
    return f"mutation($board: ID!{declared}) {{{added} }}", FrozenOrderedDict(
        sorted(variables.items())
    )


def added_items(
    reply: Mapping[str, Added], count: int
) -> FrozenList[str] | None:
    found = [reply.get(f"i{at}") for at in range(count)]
    items = [added.item.id for added in found if added is not None]
    return FrozenList(items) if len(items) == count else None


def status_named(statuses: Sequence[Status], option: str) -> Status | None:
    return next(
        (status for status in statuses if _same(option, status.name)), None
    )


def option_for(
    options: Sequence[StatusOption], status: str
) -> StatusOption | None:
    return next(
        (option for option in options if _same(option.name, status)), None
    )


def _read(statuses: Sequence[Status], name: str, option: str) -> str:
    if name != STATUS:
        return option
    status = status_named(statuses, option)
    return status.name if status is not None else option


def held(statuses: Sequence[Status], read: Sequence[FieldValue]) -> Held:
    named = [
        (value.field.name, value.name, value.updated)
        for value in read
        if value.field is not None and value.name is not None
    ]
    values_read = {
        field_name: _read(statuses, field_name, option)
        for field_name, option, _ in named
    }
    status_set = next(
        (
            updated
            for field_name, _, updated in reversed(named)
            if field_name == STATUS
        ),
        None,
    )
    return Held(FrozenOrderedDict(sorted(values_read.items())), status_set)


def graphql_failure(kind: str | None) -> AccessError:
    match kind:
        case "FORBIDDEN" | "INSUFFICIENT_SCOPES":
            return AccessError.PERMISSION_DENIED
        case "NOT_FOUND":
            return AccessError.REPOSITORY_UNAVAILABLE
        case "RATE_LIMITED":
            return AccessError.RATE_LIMITED
        case _:
            return AccessError.REQUEST_FAILED


def _write_for(existing: StatusField | None, sync: Sync) -> FieldWrite:
    if existing is None:
        return FieldCreate()
    if sync.changes(existing.options):
        return FieldUpdate(existing.id)
    return FieldKeep()


def _plan(
    flow: Flow, name: str, existing: StatusField | None
) -> FieldPlan | None:
    wanted = values(flow, name)
    if not wanted:
        return None
    held_options = existing.options if existing is not None else FrozenList()
    sync = synced(wanted_values(wanted), held_options)
    return FieldPlan(name, sync, _write_for(existing, sync))


def field_plans(flow: Flow, view: View) -> FrozenList[FieldPlan]:
    planned = (
        _plan(flow, STAGE, view.stage),
        _plan(flow, PRIORITY, view.priority),
    )
    return FrozenList(plan for plan in planned if plan is not None)


def workflows_off(workflows: Sequence[Workflow]) -> FrozenList[str]:
    return FrozenList(
        wanted
        for wanted in TURNED_ON_IN_THE_UI
        if not any(
            workflow.name == wanted and workflow.enabled
            for workflow in workflows
        )
    )


def workflow_report(url: str, workflows: Sequence[Workflow]) -> str:
    return "".join(
        f"board workflow {name} is off; turn it on at {url}/workflows\n"
        for name in workflows_off(workflows)
    )


def _options_lines(label: str, sync: Sync) -> str:
    names = ", ".join(option.name for option in sync.options)
    said = f"{label} options: {names}\n"
    if sync.removed:
        said += f"removed {label} options: {', '.join(sync.removed)}\n"
    return said


def set_up_report(set_up: SetUp) -> str:
    said = ""
    if set_up.created is not None:
        said += f"created board {set_up.created} and wrote its id to {layout.HOME_FILE}\n"
    said += f"board: {set_up.view.url}\n"
    said += _options_lines("status", set_up.sync)
    said += "".join(
        _options_lines(plan.name, plan.sync) for plan in set_up.fields
    )
    said += f"added {set_up.added} open issues\n"
    return said + workflow_report(set_up.view.url, set_up.view.workflows)


def access_report(
    project: str, viewed: View | AccessError | None
) -> tuple[str, bool]:
    match viewed:
        case View(url=url, workflows=workflows):
            return (
                f"board: accessible at {url}\n{workflow_report(url, workflows)}",
                False,
            )
        case None:
            return (
                f"board: none yet; `home project board {project}` creates it\n",
                False,
            )
        case AccessError():
            return f"board: {viewed}\n", True


def board_entry(board: str) -> str | Refused:
    if board and all(character in BOARD_ID_CHARACTERS for character in board):
        return f'board = "{board}"\n'
    return Refused(f"{debug_quoted(board)} is not a board id")
