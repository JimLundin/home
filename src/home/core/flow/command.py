import re
from dataclasses import dataclass
from difflib import get_close_matches
from enum import Enum, auto
from itertools import starmap, takewhile
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.canvas.root import CanvasKey, CanvasName, canvas_name, issue_key
from home.core.flow.change import (
    Edit,
    EditChange,
    EditNew,
    edit_key,
    names_milestone,
    said,
)
from home.core.flow.given import (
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
from home.core.flow.snapshot import issue_id_named, slashed, untracked
from home.core.flow.view import Filters
from home.core.flow.vocabulary import Field, FieldTypeBool, FieldTypeTexts, Flow
from home.core.issue.model import (
    TITLE,
    Bool,
    CommentChange,
    Datum,
    IssueChange,
    Move,
    NewIssue,
    Part,
    SetField,
    Text,
    Texts,
    Title,
)
from home.core.issue.model import Body as BodyChange
from home.core.issue_ids import IssueKey
from home.core.layout import HOME_FILE
from home.core.refusal import Refused
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.ids import ProjectId

USAGE = """usage: home <command>, from anywhere in the home

  home init
      Run in the folder that becomes the home, which must not be in one
      already. Writes home.toml with a starter flow and a project for each
      repository below the folder. Each GitHub repository gets its tracker;
      with GH_TOKEN or GITHUB_TOKEN set it also gets its board, set up to
      match the flow, and its open issues added to the board.
  home project access <project>
      Checks the token's access to the project repository and its board,
      and names each board workflow to turn on.
  home check
      Checks every project and issue against the flow; fails only on errors.
  home issue list [<project>] [--status S] [--stage S] [--kind K]
      [--milestone M] [--label L] [--assignee U] [--json]
      Lists the issues of every project, or of the one, as a table of
      project, number, kind, stage, status and title, narrowed by the
      filters. --json prints the full records instead.
  home issue show <project> <id> [--json] [--web]
      Reads one issue by its tracker's ID: title, kind, stage, status,
      milestone, labels, assignees, parent, blocked_by, URL and findings.
      --json prints the full record; --web opens the issue in the browser.
  home issue new <project> <kind> <title> [<field>=<value>...]
      Opens an issue of the kind in the project, named by its name or id,
      with the kind's sections, printing the id its tracker gives it. Give
      the title as one argument.
  home issue start <project> <id>
      Creates the issue's GitHub branch, issue/<number>-<title>, assigns you
      and moves the issue to its flow's active status, refusing when the flow
      does not allow the move. Checks the branch out when the project's
      checkout is in the home.
  home issue move <project> <id> stage|status <to> [--signed-off] [<reason>...]
      Moves the stage or status, the only way to change either. A move with
      a reason, or off the stage's usual next ones, also posts a comment,
      marking the latter as unusual. Entering a stage with a sign-off takes
      --signed-off.
  home issue set <project> <id> <field>=<value>...
      Sets any other field or relation, title, parent and blocked_by among
      them. A list's value is comma-separated: blocked_by=<id>,<id>.
      Name another project's issue as <project> <id>, the project by its
      name or id, and quote the pair: parent="standards 146". Parent and
      blocked_by are GitHub's own sub-issues and dependencies, also across
      repositories of one owner; other cases stay in the issue's footer.
      An issue names a milestone of its project by its title,
      milestone="Beta".
  home issue assign <project> <id> [@me|<user>...]
      Assigns the issue to you, or to the users named.
  home issue comment <project> <id> <text>...
      Posts a note on the issue as a plain comment.
  home issue body <project> <id> <text>...
  home issue body <project> <id> [--file <path>|-]
      Replaces the body with the text or the file's; with --file -, or
      with neither, it reads stdin instead. Give a body of several lines
      or sections by file or stdin.
  home milestone list <project>
      Lists the project's milestones as JSON, by due date and then by
      title, each with its title, due date, state, description and the
      counts of its open and closed issues, a spec's children among them.
  home milestone new <project> <title> [due=<YYYY-MM-DD>] [--file <path>]
      Opens a milestone of the project, with the file's text as its
      description. Give the title as one argument.
  home milestone show <project> <title>
      Prints the project's milestone of that title as JSON.
  home milestone close <project> <title>
      Closes the milestone.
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
      Not available yet: it waits on the Standards verification API.
  home repos sync
      Clones each project with a remote and no checkout here.
  home repos scan
      Registers each repository here that matches no project, under a fresh
      id, with a tracker for each GitHub one, and a board when a token is
      set, and rewrites the project list in AGENTS.md.
  home stats collect
      Reads each source from where the last run stopped, agent sessions
      on this machine and every project's runs, jobs, pull requests, merge
      queue and issue changes, into ~/.local/share/home/stats.duckdb.
  home stats query "<sql>"
      Runs the SQL against the stats store and prints the result as a
      table.
  home lane base <project>
      Prints the branch a new lane starts from: the merge queue branch of
      the newest entry in the project's merge queue, or the default branch
      when the queue is empty.
  home skills
      Installs the home's skills for every harness, at user level, keeping
      any skill installed some other way.

A command names an issue by its project, by name or id, and the ID its
tracker gave it.

Each write is read back against the flow: a structural problem or a
broken error rule refuses it, and anything softer is written with a
warning.
"""

SYNOPSIS = "  home "

DESCRIBED = "      "

COMMAND_WORD = re.compile(r"[a-z]+")

HELP = ("--help", "-h")


@dataclass(frozen=True, slots=True)
class Entry:
    words: FrozenList[str]
    text: str


def _words(synopsis: str) -> FrozenList[str]:
    return FrozenList(takewhile(COMMAND_WORD.fullmatch, synopsis.split()[1:]))


def _entries(usage: str) -> FrozenList[Entry]:
    entries: list[Entry] = []
    for line in usage.splitlines(keepends=True):
        if line.startswith(SYNOPSIS):
            entries.append(Entry(_words(line), line))
        elif line.startswith(DESCRIBED) and entries:
            last = entries.pop()
            entries.append(Entry(last.words, last.text + line))
    return FrozenList(entries)


ENTRIES = _entries(USAGE)


def _under(words: Sequence[str]) -> FrozenList[Entry]:
    prefix = FrozenList(words)
    return FrozenList(
        entry for entry in ENTRIES if entry.words[: len(prefix)] == prefix
    )


def _known(words: Sequence[str]) -> int:
    return max(
        length for length in range(len(words) + 1) if _under(words[:length])
    )


def _asks_help(arguments: Sequence[str], at: int, word: str) -> bool:
    return word in HELP and (
        _known(arguments[:at]) == at or at == len(arguments) - 1
    )


def helped(arguments: Sequence[str]) -> str | None:
    at = next(
        (
            at
            for at, word in enumerate(arguments)
            if _asks_help(arguments, at, word)
        ),
        None,
    )
    if at is None:
        return None
    words = arguments[:at]
    known = _known(words)
    if not words:
        return USAGE
    if not known:
        return None
    return "".join(entry.text for entry in _under(words[:known]))


def _following(group: Sequence[str]) -> FrozenList[str]:
    depth = len(group)
    return FrozenList(
        dict.fromkeys(
            word
            for entry in _under(group)
            for word in entry.words[depth : depth + 1]
        )
    )


def _describes(group: Sequence[str], next_word: str, word: str) -> bool:
    return any(
        word in COMMAND_WORD.findall(entry.text.lower())
        for entry in _under((*group, next_word))
    )


def _nearest(group: Sequence[str], word: str) -> str | None:
    following = _following(group)
    close = get_close_matches(word, following, n=1)
    described = (each for each in following if _describes(group, each, word))
    return next(iter((*close, *described)), None)


def _no_command(arguments: Sequence[str], known: int) -> str:
    group = arguments[:known]
    attempt = arguments[: known + 1]
    near = next(
        (_nearest(group, word) for word in arguments[known : known + 1]), None
    )
    named = f'no command "{" ".join(attempt)}"'
    guessed = (
        f'; did you mean "{" ".join((*group, near))}"?'
        if near is not None
        else "."
    )
    return f'{named}{guessed} Run "{" ".join(("home", *group, "--help"))}".'


def unknown(arguments: Sequence[str]) -> str | None:
    if not arguments:
        return None
    known = _known(arguments)
    group = arguments[:known]
    under = _under(group)
    whole = any(len(entry.words) == known for entry in under)
    deeper = any(len(entry.words) > known for entry in under)
    rest = arguments[known:]
    if whole and (
        not rest or any(word.startswith("-") for word in rest[:1]) or not deeper
    ):
        return None
    return _no_command(arguments, known)


def misuse(arguments: Sequence[str]) -> str:
    named = " ".join(arguments[: _known(arguments)])
    return unknown(arguments) or (
        f'wrong arguments to "{named}"; run "home {named} --help"'
    )


HOMELESS_EXIT = 2

FILTERS = FrozenOrderedDict([
    ("--status", "status"),
    ("--stage", "stage"),
    ("--kind", "kind"),
    ("--milestone", "milestone"),
    ("--label", "label"),
    ("--assignee", "assignee"),
])

ME = "@me"

JSON = "--json"

WEB = "--web"

SWITCHES = (JSON, WEB)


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
    from_: Source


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
    filters: Filters
    json: bool


@dataclass(frozen=True, slots=True)
class CommandIssueShow:
    issue: IssueKey
    json: bool
    web: bool


@dataclass(frozen=True, slots=True)
class CommandIssueStart:
    issue: IssueKey


@dataclass(frozen=True, slots=True)
class CommandIssueAssign:
    issue: IssueKey
    users: FrozenList[str]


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
    | CommandIssueStart
    | CommandIssueAssign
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
        case CommandBodyFrom(from_=source) | CommandCanvasPut(from_=source):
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
        case (
            CommandBodyFrom(issue=key)
            | CommandIssueShow(key)
            | CommandIssueStart(key)
            | CommandIssueAssign(key)
        ):
            return key
        case CommandCanvasPut(key=key):
            return issue_key(key)
        case CommandCanvasShow(wanted):
            return IssueKey(wanted.project, wanted.issue)
        case _:
            return None


def _sets_a_field(command: Command) -> bool:
    match command:
        case CommandEdit(EditChange(changes=changes)):
            return any(isinstance(change, SetField) for change in changes)
        case _:
            return False


def neighbourhood_of(command: Command) -> IssueKey | None:
    return None if _sets_a_field(command) else issue(command)


def project_of(command: Command) -> ProjectId | None:
    match command:
        case CommandEdit(EditNew(issue=new)):
            return new.project
        case CommandEdit(EditChange(project=project)):
            return project
        case CommandIssueList(filters):
            return filters.project
        case _:
            key = issue(command)
            return key.project if key is not None else None


VERIFY_UNPORTED = "home: `home repos --verify` is not available yet; it waits on the Standards verification API\n"


def homeless() -> tuple[str, int]:
    return (
        f"home: no home here: no folder above holds {HOME_FILE}\n",
        HOMELESS_EXIT,
    )


def _slashed_naming(home: Snapshot, words: Sequence[str]) -> Command | None:
    match words:
        case ["issue" | "canvas", _, named, *_]:
            pair = slashed(home, named)
            if pair is None:
                return None
            project, identity = pair
            return CommandWrong(
                f'"{named}" names no issue: name an issue as <project> <id>, like "{project} {identity}"'
            )
        case _:
            return None


def _project(home: Snapshot, name: str) -> ProjectId | Refused:
    known = home.project(name)
    if known is None:
        return Refused(f"no project is called {name}")
    return untracked(home, known.key) or known.key


def _key(home: Snapshot, naming: tuple[str, str]) -> IssueKey | Refused:
    name, word = naming
    project = _project(home, name)
    if isinstance(project, Refused):
        return project
    identity = issue_id_named(home, project, name, word)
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
    raw = given.strip()
    match flow.field(kind, field):
        case Field(value=FieldTypeBool()):
            return _boolean(field, raw)
        case _:
            pass
    if not _takes_many(flow, kind, field):
        return Text(raw)
    parts = (item.strip() for item in raw.split(","))
    return Texts(FrozenList(item for item in parts if item))


def _setting(flow: Flow, kind: str, pair: str) -> tuple[str, Datum] | Refused:
    field, separator, raw = pair.partition("=")
    if not separator:
        return Refused(f'"{pair}" is not <field>=<value>')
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


def _options(
    words: Sequence[str], allowed: Sequence[str], taken: Mapping[str, str]
) -> Mapping[str, str] | None:
    match words:
        case []:
            return taken
        case [flag, *more] if flag in allowed and flag in SWITCHES:
            return _options(more, allowed, {**taken, flag: ""})
        case [flag, value, *more] if flag in allowed and flag in FILTERS:
            return _options(more, allowed, {**taken, flag: value})
        case _:
            return None


def _filtered(project: ProjectId | None, options: Mapping[str, str]) -> Command:
    held = {name: options.get(flag) for flag, name in FILTERS.items()}
    return CommandIssueList(Filters(project, **held), JSON in options)


def _listing(home: Snapshot, words: Sequence[str]) -> Command:
    match words:
        case [name, *more] if not name.startswith("--"):
            project = _project(home, name)
            options = _options(more, (*FILTERS, JSON), {})
        case _:
            project = None
            options = _options(words, (*FILTERS, JSON), {})
    if isinstance(project, Refused):
        return _wrong(project)
    if options is None:
        return CommandUsage()
    return _filtered(project, options)


def _showing_issue(
    home: Snapshot, naming: tuple[str, str], flags: Sequence[str]
) -> Command:
    key = _key(home, naming)
    options = _options(flags, (JSON, WEB), {})
    if isinstance(key, Refused):
        return _wrong(key)
    if options is None:
        return CommandUsage()
    return CommandIssueShow(key, JSON in options, WEB in options)


def _starting(home: Snapshot, naming: tuple[str, str]) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    return CommandIssueStart(key)


def _assigning(
    home: Snapshot, naming: tuple[str, str], users: Sequence[str]
) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    return CommandIssueAssign(key, FrozenList(users or (ME,)))


def _body_from(
    home: Snapshot, naming: tuple[str, str], source: Source
) -> Command:
    key = _key(home, naming)
    if isinstance(key, Refused):
        return _wrong(key)
    return CommandBodyFrom(key, source)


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
    home: Snapshot, naming: tuple[str, str, str], pairs: Sequence[str]
) -> Command:
    name, kind, title = naming
    project = _project(home, name)
    if isinstance(project, Refused):
        return _wrong(project)
    fields = _settings(home, kind, pairs)
    if isinstance(fields, Refused):
        return _wrong(fields)
    return CommandEdit(EditNew(NewIssue(project, kind, title, fields)))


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
        case ["comment", name, word, first, *more]:
            naming, change = (
                (name, word),
                CommentChange(" ".join((first, *more))),
            )
        case ["body", name, word, first, *more]:
            naming, change = (name, word), BodyChange(" ".join((first, *more)))
        case ["move", name, word, "stage" | "status" as part, to, *rest]:
            naming, change = (name, word), _move_of(part, to, rest)
        case _:
            return CommandUsage()
    return _changing(home, naming, change)


def _reading_command(home: Snapshot, words: Sequence[str]) -> Command:
    match words:
        case ["list", *more]:
            return _listing(home, more)
        case ["show", name, word, *flags]:
            return _showing_issue(home, (name, word), flags)
        case ["start", name, word]:
            return _starting(home, (name, word))
        case ["assign", name, word, *users]:
            return _assigning(home, (name, word), users)
        case _:
            return _change_command(home, words)


def _issue_command(home: Snapshot, words: Sequence[str]) -> Command:
    match words:
        case ["new", name, kind, title, *pairs]:
            return _opening(home, (name, kind, title), pairs)
        case ["body", name, word] | ["body", name, word, "--file", "-"]:
            return _body_from(home, (name, word), SourceStdin())
        case ["body", name, word, "--file", path]:
            return _body_from(home, (name, word), SourceFile(path))
        case ["set", name, word, *pairs] if pairs:
            return _set_command(home, (name, word), pairs)
        case _:
            return _reading_command(home, words)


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


def command(arguments: FrozenList[str], home: Snapshot) -> Command:
    parsed = _command(arguments, home)
    if isinstance(parsed, CommandUsage) and arguments:
        return CommandWrong(misuse(arguments))
    return parsed


def _command(arguments: FrozenList[str], home: Snapshot) -> Command:
    refused = _slashed_naming(home, arguments)
    if refused is not None:
        return refused
    match arguments:
        case ["check"]:
            return CommandCheck()
        case ["issue", *words]:
            return _issue_command(home, words)
        case ["canvas", *words]:
            return _canvas_command(home, words)
        case _:
            return CommandUsage()


def asked(arguments: FrozenList[str], home: Snapshot) -> Asked:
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
            return AskedFlow(command(arguments, home))
