from dataclasses import dataclass
from enum import Enum, auto
from itertools import starmap
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedSet

from home.core.backend.root import RUST_WHITESPACE, debug_quoted
from home.core.canvas.root import CanvasKey, CanvasName, canvas_name, issue_key
from home.core.clock import U64_MAX
from home.core.flow.change import (
    Edit,
    EditChange,
    EditNew,
    edit_key,
    names_milestone,
    said,
)
from home.core.flow.given import (
    Given,
    GivenCheck,
    Need,
    NeedCanvases,
    NeedCheck,
    NeedMilestones,
    NeedRead,
    Source,
    SourceFile,
    SourceStdin,
    Wanted,
)
from home.core.flow.vocabulary import Field, FieldTypeBool, FieldTypeTexts, Flow
from home.core.issue.model import (
    TITLE,
    Add,
    Bool,
    Check,
    Checklist,
    ChecklistChange,
    Datum,
    IssueChange,
    Item,
    Move,
    NewIssue,
    NoteChange,
    Part,
    Remove,
    SetField,
    Text,
    Texts,
    Title,
)
from home.core.issue.model import Body as BodyChange
from home.core.issue_ids import IssueId, IssueKey
from home.core.layout import HOME_FILE
from home.core.refusal import Refused
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.ids import ProjectId

USAGE = """usage: home <command>, from anywhere in the home

  home project access <project> [host-data-dir]
      Checks the configured credentials' access to the project repository
      and its board, and names each board workflow to turn on.
  home project board <project> [host-data-dir]
      Creates the GitHub project's board when its tracker names none and
      writes the board's id to home.toml, brings the board's Status
      options in line with the project's statuses, and adds the
      repository's open issues to the board.
  home check
      Checks every project and issue against the flow; fails only on errors.
  home issue list <project>
      Lists the project's issues as JSON, from its tracker or the home.
  home issue show <project> <id>
      Reads one issue of the project as JSON, by its tracker's ID.
  home issue new <project> <kind> <title> [<field>=<value>...]
      Opens an issue of the kind in the project, named by its name or id,
      with the kind's sections and a fresh id, which it prints. Give the
      title as one argument.
  home issue move <project> <id> stage|status <to> [--signed-off] [<reason>...]
      Moves the stage or status, the only way to change either, and logs
      the move and its reason, marking a move off the stage's usual next
      ones as unusual. Entering a stage with a sign-off takes --signed-off.
  home issue set <project> <id> <field>=<value>...
      Sets any other field or relation, title, parent and blocked_by among
      them. A list's value is comma-separated: blocked_by=<id>,<id>.
      Name another project's issue as <project> <id>, the project by its
      name or id, and quote the pair: parent="standards 146".
      A spec or a standalone task or bug names a milestone of its project
      by its title, milestone="Beta"; a spec's children follow the spec.
  home issue note <project> <id> <text>...
      Appends a note to the log.
  home issue body <project> <id> <text>...
  home issue body <project> <id> --file <path>
      Replaces the body, everything above its checklist and notes, with the
      text or the file's; give a body of several lines or sections by file.
  home issue checklist <project> <id> add <text>...
      Adds an item to the checklist.
  home issue checklist <project> <id> check|uncheck|remove <n>
      Checks, unchecks or removes the checklist's nth item, from 1.
  home milestone list <project>
      Lists the project's milestones as JSON, by due date and then by
      title, each with its title, due date, state, description and the
      counts of its open and closed issues, a spec's children among them.
  home milestone new <project> <title> [due=<YYYY-MM-DD>] [--file <path>]
      Opens a milestone of the project, with the file's text as its
      description. Give the title as one argument.
  home milestone show <project> <title>
      Prints the project's milestone of that title as JSON.
  home milestone close <project> <title> <reason>...
      Closes the milestone, recording the reason in the home's history.
  home canvas put <project> <id> <name> [--file <path>]
      Writes the issue's canvas of that name, in place of any written
      before, from the file's JSON or else stdin's, dated and signed.
  home canvas show <project> <id> [<name>]
      Prints the issue's canvas of that name, or every canvas it has, as
      markdown.
  home canvas schema
      Prints the JSON Schema of the canvas that canvas put reads.
  home repos
      Shows each project's checkouts on this machine and their state.
  home repos --verify
      Shows the same, then each project whose default branch head lacks a
      recorded pass of its profiles, with the command that runs them.
      Exits 1 when it shows any, and 0 when every project has its passes.
  home repos sync
      Clones each project with a remote and no checkout here.
  home repos scan
      Registers each repository here that matches no project, under a fresh
      id, and rewrites the project list in AGENTS.md.
  home skills
      Installs the home's skills for every harness, at user level, keeping
      any skill installed some other way.

A command names an issue by its project, by name or id, and the ID its
tracker gave it.

Each write signs and dates the log and is read back against the flow: a
structural problem or a broken error rule refuses it, and anything softer
is written with a warning. A write the home keeps is committed to the home,
signed by HOME_BY.
"""

NO_FRESH_ID = (
    "no issue id is free: the clock is before 2026, or every draw is taken"
)

HOMELESS_EXIT = 2


class Local(Enum):
    STATUS = auto()
    VERIFY = auto()
    SYNC = auto()
    SCAN = auto()
    SKILLS = auto()


@dataclass(frozen=True, slots=True)
class CommandCheck:
    pass


@dataclass(frozen=True, slots=True)
class CommandEdit:
    edit: Edit


@dataclass(frozen=True, slots=True)
class CommandBodyFrom:
    issue: IssueKey
    path: str


@dataclass(frozen=True, slots=True)
class CommandCanvasPut:
    key: CanvasKey
    from_: Source


@dataclass(frozen=True, slots=True)
class CommandCanvasShow:
    wanted: Wanted


@dataclass(frozen=True, slots=True)
class CommandCanvasSchema:
    pass


@dataclass(frozen=True, slots=True)
class CommandIssueList:
    project: ProjectId


@dataclass(frozen=True, slots=True)
class CommandIssueShow:
    issue: IssueKey


@dataclass(frozen=True, slots=True)
class CommandWrong:
    reason: str


@dataclass(frozen=True, slots=True)
class CommandUsage:
    pass


type Command = (
    CommandCheck
    | CommandEdit
    | CommandBodyFrom
    | CommandCanvasPut
    | CommandCanvasShow
    | CommandCanvasSchema
    | CommandIssueList
    | CommandIssueShow
    | CommandWrong
    | CommandUsage
)


@dataclass(frozen=True, slots=True)
class AskedFlow:
    command: Command


@dataclass(frozen=True, slots=True)
class AskedLocal:
    local: Local


type Asked = AskedFlow | AskedLocal


def needs(command: Command) -> Need | None:
    match command:
        case CommandBodyFrom(path=path):
            return NeedRead(SourceFile(path))
        case CommandCanvasPut(from_=source):
            return NeedRead(source)
        case CommandCanvasShow(wanted):
            return NeedCanvases(wanted)
        case CommandCheck():
            return NeedCheck()
        case CommandEdit(edit) if names_milestone(edit):
            return NeedMilestones(edit_key(edit).project)
        case _:
            return None


def issue(command: Command) -> IssueKey | None:
    match command:
        case CommandEdit(EditChange() as edit):
            return edit_key(edit)
        case CommandBodyFrom(issue=key) | CommandIssueShow(key):
            return key
        case CommandCanvasPut(key=key):
            return issue_key(key)
        case CommandCanvasShow(wanted):
            return IssueKey(wanted.project, wanted.issue)
        case _:
            return None


def _own(command: Command) -> FrozenList[IssueKey]:
    own = issue(command)
    return FrozenList((own,) if own is not None else ())


def issues(
    command: Command, given: Given | None, targets: FrozenList[IssueKey]
) -> FrozenOrderedSet[IssueKey]:
    match command, given:
        case CommandCheck(), GivenCheck(checked):
            held = checked.canvases
            keys = (
                FrozenList()
                if isinstance(held, Refused)
                else FrozenList(
                    issue_key(fetched.key) for fetched in held.canvases
                )
            )
            return FrozenOrderedSet(sorted(keys))
        case CommandEdit(), _:
            return FrozenOrderedSet(sorted((*targets, *_own(command))))
        case _:
            return FrozenOrderedSet(_own(command))


def homeless() -> tuple[str, int]:
    return (
        f"home: no home here: no folder above holds {HOME_FILE}\n",
        HOMELESS_EXIT,
    )


def _slashed(home: Snapshot, text: str) -> tuple[str, str] | None:
    project, separator, identity = text.partition("/")
    if separator and identity and home.project(project) is not None:
        return (project, identity)
    return None


def _slashed_naming(home: Snapshot, words: Sequence[str]) -> Command | None:
    match words:
        case ["issue" | "canvas", _, named, *_]:
            slashed = _slashed(home, named)
            if slashed is None:
                return None
            project, identity = slashed
            return CommandWrong(
                f'{debug_quoted(named)} names no issue: name an issue as <project> <id>, like "{project} {identity}"'
            )
        case _:
            return None


def _issue_id(
    home: Snapshot, project: ProjectId, called: str, text: str
) -> IssueId | Refused:
    read = home.ids.read(project, text)
    if isinstance(read, IssueId):
        return read
    said_so = read.said(called, text)
    slashed = _slashed(home, text)
    if slashed is None:
        return Refused(said_so)
    other, identity = slashed
    return Refused(
        f'{said_so}: name another project\'s issue as <project> <id>, like "{other} {identity}"'
    )


def _project(home: Snapshot, name: str) -> ProjectId | Refused:
    known = home.project(name)
    if known is None:
        return Refused(f"no project is called {name}")
    return known.key


def _key(home: Snapshot, naming: tuple[str, str]) -> IssueKey | Refused:
    name, word = naming
    project = _project(home, name)
    if isinstance(project, Refused):
        return project
    identity = _issue_id(home, project, name, word)
    if isinstance(identity, Refused):
        return identity
    return IssueKey(project, identity)


def _canvas_name(word: str) -> CanvasName | Refused:
    named = canvas_name(word)
    if isinstance(named, CanvasName):
        return named
    return Refused(str(named))


def _wrong(refused: Refused) -> Command:
    return CommandWrong(refused.reason)


def _boolean(field: str, raw: str) -> Datum | Refused:
    match raw:
        case "true":
            return Bool(flag=True)
        case "false":
            return Bool(flag=False)
        case _:
            return Refused(f"{field} is true or false")


def _takes_many(flow: Flow, kind: str, field: str) -> bool:
    match flow.field(kind, field):
        case Field(value=FieldTypeTexts()):
            return True
        case Field():
            return False
        case None:
            return any(
                relation.name == field and relation.many
                for relation in flow.relations
            )


def _typed(flow: Flow, kind: str, field: str, given: str) -> Datum | Refused:
    raw = given.strip(RUST_WHITESPACE)
    match flow.field(kind, field):
        case Field(value=FieldTypeBool()):
            return _boolean(field, raw)
        case _:
            pass
    if not _takes_many(flow, kind, field):
        return Text(raw)
    parts = (item.strip(RUST_WHITESPACE) for item in raw.split(","))
    return Texts(FrozenList(item for item in parts if item))


def _setting(flow: Flow, kind: str, pair: str) -> tuple[str, Datum] | Refused:
    field, separator, raw = pair.partition("=")
    if not separator:
        return Refused(f"{debug_quoted(pair)} is not <field>=<value>")
    typed = _typed(flow, kind, field, raw)
    if isinstance(typed, Refused):
        return typed
    return (field, typed)


def _settings(
    home: Snapshot, kind: str, pairs: Sequence[str]
) -> FrozenList[tuple[str, Datum]] | Refused:
    flow = home.flow
    if isinstance(flow, Refused):
        return flow
    settled: list[tuple[str, Datum]] = []
    for pair in pairs:
        setting = _setting(flow, kind, pair)
        if isinstance(setting, Refused):
            return setting
        settled.append(setting)
    return FrozenList(settled)


def _listing(home: Snapshot, name: str) -> Command:
    project = _project(home, name)
    if isinstance(project, Refused):
        return _wrong(project)
    return CommandIssueList(project)


def _showing_issue(home: Snapshot, naming: tuple[str, str]) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    return CommandIssueShow(key)


def _body_from(home: Snapshot, naming: tuple[str, str], path: str) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    return CommandBodyFrom(key, path)


def _putting(
    home: Snapshot, naming: tuple[str, str], canvas: str, source: Source
) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    named = _canvas_name(canvas)
    if isinstance(named, Refused):
        return _wrong(named)
    return CommandCanvasPut(CanvasKey(key.project, key.id, named), source)


def _showing(
    home: Snapshot, naming: tuple[str, str], canvas: str | None
) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    if canvas is None:
        return CommandCanvasShow(Wanted(key.project, key.id, None))
    named = _canvas_name(canvas)
    if isinstance(named, Refused):
        return _wrong(named)
    return CommandCanvasShow(Wanted(key.project, key.id, named))


def _changing(
    home: Snapshot, naming: tuple[str, str], change: IssueChange
) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    return CommandEdit(EditChange(key.project, key.id, FrozenList((change,))))


def _opening(
    home: Snapshot,
    fresh: IssueId | None,
    naming: tuple[str, str, str],
    pairs: Sequence[str],
) -> Command:
    name, kind, title = naming
    project = _project(home, name)
    if isinstance(project, Refused):
        return _wrong(project)
    if fresh is None:
        return CommandWrong(NO_FRESH_ID)
    fields = _settings(home, kind, pairs)
    if isinstance(fields, Refused):
        return _wrong(fields)
    return CommandEdit(EditNew(fresh, NewIssue(project, kind, title, fields)))


def _change_of(field: str, value: Datum) -> IssueChange:
    if field == TITLE:
        return Title(said(value))
    return SetField(field, value)


def _set_command(
    home: Snapshot, naming: tuple[str, str], pairs: Sequence[str]
) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    known = home.issue(key.project, key.id)
    settings = _settings(home, known.kind if known is not None else "", pairs)
    if isinstance(settings, Refused):
        return _wrong(settings)
    return CommandEdit(
        EditChange(
            key.project, key.id, FrozenList(starmap(_change_of, settings))
        )
    )


def _place(number: str) -> int | None:
    digits = number.removeprefix("+")
    if not (digits.isascii() and digits.isdigit()):
        return None
    from_one = int(digits)
    return from_one - 1 if 1 <= from_one <= U64_MAX else None


def _checklist_change(action: str, index: int) -> ChecklistChange:
    item = Item(index, None)
    if action == "remove":
        return Remove(item)
    return Check(item, action == "check")


def _move_of(part: str, to: str, rest: Sequence[str]) -> Move:
    match rest:
        case ["--signed-off", *reason]:
            return Move(_part_of(part), to, " ".join(reason), signed_off=True)
        case _:
            return Move(_part_of(part), to, " ".join(rest), signed_off=False)


def _part_of(part: str) -> Part:
    return Part.STAGE if part == "stage" else Part.STATUS


def _change_command(home: Snapshot, words: Sequence[str]) -> Command:
    match words:
        case ["note", name, word, first, *more]:
            naming, change = (name, word), NoteChange(" ".join((first, *more)))
        case ["body", name, word, first, *more]:
            naming, change = (name, word), BodyChange(" ".join((first, *more)))
        case ["checklist", name, word, "add", first, *more]:
            naming = (name, word)
            change = Checklist(Add(" ".join((first, *more))))
        case [
            "checklist",
            name,
            word,
            "check" | "uncheck" | "remove" as action,
            number,
        ]:
            index = _place(number)
            if index is None:
                return CommandWrong(
                    f"{number} is not an item's number, counted from 1"
                )
            naming = (name, word)
            change = Checklist(_checklist_change(action, index))
        case ["move", name, word, "stage" | "status" as part, to, *rest]:
            naming, change = (name, word), _move_of(part, to, rest)
        case _:
            return CommandUsage()
    return _changing(home, naming, change)


def _issue_command(
    home: Snapshot, fresh: IssueId | None, words: Sequence[str]
) -> Command:
    match words:
        case ["new", name, kind, title, *pairs]:
            return _opening(home, fresh, (name, kind, title), pairs)
        case ["list", name]:
            return _listing(home, name)
        case ["show", name, word]:
            return _showing_issue(home, (name, word))
        case ["body", name, word, "--file", path]:
            return _body_from(home, (name, word), path)
        case ["set", name, word, *pairs] if pairs:
            return _set_command(home, (name, word), pairs)
        case _:
            return _change_command(home, words)


def _canvas_command(home: Snapshot, words: Sequence[str]) -> Command:
    match words:
        case ["put", name, word, canvas]:
            return _putting(home, (name, word), canvas, SourceStdin())
        case ["put", name, word, canvas, "--file", path]:
            return _putting(home, (name, word), canvas, SourceFile(path))
        case ["schema"]:
            return CommandCanvasSchema()
        case ["show", name, word]:
            return _showing(home, (name, word), None)
        case ["show", name, word, canvas]:
            return _showing(home, (name, word), canvas)
        case _:
            return CommandUsage()


def command(
    arguments: FrozenList[str], home: Snapshot, fresh: IssueId | None
) -> Command:
    refused = _slashed_naming(home, arguments)
    if refused is not None:
        return refused
    match arguments:
        case ["check"]:
            return CommandCheck()
        case ["issue", *words]:
            return _issue_command(home, fresh, words)
        case ["canvas", *words]:
            return _canvas_command(home, words)
        case _:
            return CommandUsage()


def asked(
    arguments: FrozenList[str], home: Snapshot, fresh: IssueId | None
) -> Asked:
    match arguments:
        case ["repos"]:
            return AskedLocal(Local.STATUS)
        case ["repos", "--verify"]:
            return AskedLocal(Local.VERIFY)
        case ["repos", "sync"]:
            return AskedLocal(Local.SYNC)
        case ["repos", "scan"]:
            return AskedLocal(Local.SCAN)
        case ["skills"]:
            return AskedLocal(Local.SKILLS)
        case _:
            return AskedFlow(command(arguments, home, fresh))
