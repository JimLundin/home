import itertools

from ordered import FrozenList, FrozenOrderedSet

from home.core.canvas.root import CanvasKey, CanvasName
from home.core.canvas.stray import Held
from home.core.flow.change import EditChange, EditNew
from home.core.flow.command import (
    USAGE,
    AskedFlow,
    AskedLocal,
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
    Local,
    asked,
    command,
    homeless,
    issue,
    issues,
    needs,
)
from home.core.flow.given import (
    Checked,
    Fetched,
    GivenCheck,
    GivenText,
    NeedCanvases,
    NeedCheck,
    NeedMilestones,
    NeedRead,
    SourceFile,
    SourceStdin,
    Wanted,
)
from home.core.flow.root import load
from home.core.flow.snapshot import Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow
from home.core.issue.model import (
    Add,
    Bool,
    Check,
    Checklist,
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
from home.core.refusal import Refused
from tests.test_flow_snapshot import FLOW_TEXT, FOLDER, TASK, home, inputs

SPEC = "0tm7zt01"

FRESH = IssueId("0tt82007")

ISSUE = IssueId(TASK)

COMMANDS = (
    "home project access <project> [host-data-dir]",
    "home project board <project> [host-data-dir]",
    "home check",
    "home issue list <project>",
    "home issue show <project> <id>",
    "home issue new <project> <kind> <title> [<field>=<value>...]",
    "home issue move <project> <id> stage|status <to> [--signed-off] [<reason>...]",
    "home issue set <project> <id> <field>=<value>...",
    "home issue note <project> <id> <text>...",
    "home issue body <project> <id> <text>...",
    "home issue body <project> <id> --file <path>",
    "home issue checklist <project> <id> add <text>...",
    "home issue checklist <project> <id> check|uncheck|remove <n>",
    "home milestone list <project>",
    "home milestone new <project> <title> [due=<YYYY-MM-DD>] [--file <path>]",
    "home milestone show <project> <title>",
    "home milestone close <project> <title> <reason>...",
    "home canvas put <project> <id> <name> [--file <path>]",
    "home canvas show <project> <id> [<name>]",
    "home canvas schema",
    "home repos",
    "home repos --verify",
    "home repos sync",
    "home repos scan",
    "home skills",
)


def words(line: str) -> FrozenList[str]:
    return FrozenList(line.split(" "))


def parsed(line: str, snapshot: Snapshot | None = None) -> Command:
    return command(
        words(line), snapshot if snapshot is not None else home(), FRESH
    )


def changing(change: Move | NoteChange | BodyChange | Checklist) -> Command:
    return CommandEdit(EditChange(FOLDER, ISSUE, FrozenList((change,))))


def setting(*changes: SetField | Title) -> Command:
    return CommandEdit(EditChange(FOLDER, ISSUE, FrozenList(changes)))


def wrong(line: str) -> str:
    result = parsed(line)
    assert isinstance(result, CommandWrong), result
    return result.reason


def test_a_new_issue_takes_the_fresh_id() -> None:
    assert parsed(f"issue new home task Do-it parent={SPEC}") == CommandEdit(
        EditNew(
            FRESH,
            NewIssue(
                FOLDER, "task", "Do-it", FrozenList((("parent", Text(SPEC)),))
            ),
        )
    )


def test_a_new_issue_without_a_free_id_says_so() -> None:
    result = command(words("issue new home task T"), home(), None)
    assert isinstance(result, CommandWrong)
    assert result.reason.startswith("no issue id is free")


def test_the_words_name_a_command() -> None:
    assert parsed("check") == CommandCheck()
    assert parsed(
        f"issue move home {TASK} stage slice --signed-off by the owner"
    ) == changing(Move(Part.STAGE, "slice", "by the owner", signed_off=True))
    assert parsed(f"issue move home {TASK} status ready to go") == changing(
        Move(Part.STATUS, "ready", "to go", signed_off=False)
    )
    assert parsed(f"issue move home {TASK} status ready") == changing(
        Move(Part.STATUS, "ready", "", signed_off=False)
    )
    assert parsed(f"issue note home {TASK} it works") == changing(
        NoteChange("it works")
    )
    assert wrong("issue note elsewhere x it works") == (
        "no project is called elsewhere"
    )
    assert parsed(f"issue body home {TASK} Why it matters.") == changing(
        BodyChange("Why it matters.")
    )
    assert parsed(f"issue checklist home {TASK} add the docs") == changing(
        Checklist(Add("the docs"))
    )
    first = Item(0, None)
    assert parsed(f"issue checklist home {TASK} check 1") == changing(
        Checklist(Check(first, done=True))
    )
    assert parsed(f"issue checklist home {TASK} uncheck 1") == changing(
        Checklist(Check(first, done=False))
    )
    assert parsed(f"issue checklist home {TASK} remove 1") == changing(
        Checklist(Remove(first))
    )
    assert wrong(f"issue checklist home {TASK} check 0") == (
        "0 is not an item's number, counted from 1"
    )
    assert parsed(f"issue set home {TASK}") == CommandUsage()
    assert parsed(f"issue move home {TASK} phase build") == CommandUsage()


def test_an_item_number_is_a_plain_count_from_one() -> None:
    assert parsed(f"issue checklist home {TASK} check +2") == changing(
        Checklist(Check(Item(1, None), done=True))
    )
    for bad in ("x", "-1", "1_0", "", "18446744073709551616"):
        assert wrong(f"issue checklist home {TASK} check {bad}") == (
            f"{bad} is not an item's number, counted from 1"
        )


def test_issue_set_names_a_change_for_each_pair() -> None:
    assert parsed(f"issue set home {TASK} a=1 b=2") == setting(
        SetField("a", Text("1")), SetField("b", Text("2"))
    )
    assert wrong(f"issue set home {TASK} a") == '"a" is not <field>=<value>'


def test_a_project_is_named_by_its_name_or_its_id() -> None:
    assert parsed(f"issue new {FOLDER} task Do-it") == parsed(
        "issue new home task Do-it"
    )
    assert wrong("issue new elsewhere task Do-it") == (
        "no project is called elsewhere"
    )


def test_a_body_from_a_file_asks_the_shell_for_the_file() -> None:
    from_file = parsed(f"issue body home {TASK} --file why.md")
    assert needs(from_file) == NeedRead(SourceFile("why.md"))
    assert from_file == CommandBodyFrom(IssueKey(FOLDER, ISSUE), "why.md")
    assert needs(parsed("check")) == NeedCheck()


def test_a_value_is_read_as_its_field_takes_it() -> None:
    assert parsed(f"issue set home {TASK} labels=app,,ui") == setting(
        SetField("labels", Texts(FrozenList(("app", "ui"))))
    )
    assert parsed(f"issue set home {TASK} blocked_by={SPEC},{TASK}") == setting(
        SetField("blocked_by", Texts(FrozenList((SPEC, TASK))))
    )
    assert parsed(f"issue set home {TASK} title=Read,-then-write") == setting(
        Title("Read,-then-write")
    )
    assert parsed(f"issue set home {TASK} parent={SPEC}") == setting(
        SetField("parent", Text(SPEC))
    )


def test_a_flag_field_is_true_or_false() -> None:
    flagged = load(
        FLOW_TEXT.replace(
            'fields = [{ name = "milestone", type = "text" }]',
            'fields = [{ name = "milestone", type = "text" }, { name = "urgent", type = "bool" }]',
        )
    )
    assert isinstance(flagged, Flow)
    snapshot = snapshot_of(inputs(flagged))
    assert parsed("issue new home task T urgent=true", snapshot) == (
        CommandEdit(
            EditNew(
                FRESH,
                NewIssue(
                    FOLDER,
                    "task",
                    "T",
                    FrozenList((("urgent", Bool(flag=True)),)),
                ),
            )
        )
    )
    maybe = parsed("issue new home task T urgent=maybe", snapshot)
    assert maybe == CommandWrong("urgent is true or false")


def test_a_flow_that_did_not_load_refuses_every_value() -> None:
    broken = snapshot_of(inputs(Refused("home.toml: not found")))
    assert parsed(f"issue set home {TASK} a=1", broken) == CommandWrong(
        "home.toml: not found"
    )


def test_issues_are_listed_and_shown_by_project_and_id() -> None:
    assert parsed("issue list home") == CommandIssueList(FOLDER)
    assert wrong("issue list elsewhere") == "no project is called elsewhere"
    assert parsed("issue list home --offline") == CommandUsage()
    assert parsed(f"issue show home {TASK}") == CommandIssueShow(
        IssueKey(FOLDER, ISSUE)
    )
    assert parsed(f"issue show home {TASK} --offline") == CommandUsage()
    assert needs(parsed("issue list home")) is None


def test_an_id_the_tracker_cannot_read_says_why() -> None:
    assert wrong("issue show home Not-An-Id!") == (
        '"Not-An-Id!" is no issue ID of home'
    )


def test_an_issue_named_with_a_slash_is_told_to_name_it_with_a_space() -> None:
    assert wrong("issue show home/x y") == (
        '"home/x" names no issue: name an issue as <project> <id>, like "home x"'
    )
    assert wrong(f"issue show home home/{TASK}") == (
        '"home/0tm7zx0d" is no issue ID of home: name another project\'s issue as <project> <id>, like "home 0tm7zx0d"'
    )
    assert wrong("canvas show home/x y") == (
        '"home/x" names no issue: name an issue as <project> <id>, like "home x"'
    )
    assert wrong("issue show home X/y") == '"X/y" is no issue ID of home'


def test_a_slash_naming_no_project_is_read_as_an_id() -> None:
    assert wrong("issue show home nowhere/x") == (
        '"nowhere/x" is no issue ID of home'
    )
    assert wrong("issue show home home/") == '"home/" is no issue ID of home'


def test_canvases_are_put_and_shown_by_name() -> None:
    name = CanvasName("tree")
    key = CanvasKey(FOLDER, ISSUE, name)
    assert parsed(f"canvas put home {TASK} tree") == CommandCanvasPut(
        key, SourceStdin()
    )
    assert parsed(
        f"canvas put home {TASK} tree --file c.json"
    ) == CommandCanvasPut(key, SourceFile("c.json"))
    assert parsed(f"canvas show home {TASK}") == CommandCanvasShow(
        Wanted(FOLDER, ISSUE, None)
    )
    assert parsed(f"canvas show home {TASK} tree") == CommandCanvasShow(
        Wanted(FOLDER, ISSUE, name)
    )
    assert parsed("canvas schema") == CommandCanvasSchema()
    assert parsed("canvas") == CommandUsage()
    assert wrong(f"canvas put home {TASK} Tree") == (
        "`Tree` isn't a canvas name: name it with lowercase words joined by `-`, such as `design-tree`"
    )
    assert wrong(f"canvas show home {TASK} no_good").startswith("`no_good`")
    assert wrong("canvas put elsewhere x tree") == (
        "no project is called elsewhere"
    )


def test_what_a_command_needs_and_which_issue_it_names() -> None:
    wanted = Wanted(FOLDER, ISSUE, None)
    assert needs(parsed(f"canvas show home {TASK}")) == NeedCanvases(wanted)
    assert needs(parsed(f"canvas put home {TASK} tree")) == NeedRead(
        SourceStdin()
    )
    assert needs(parsed(f"issue set home {TASK} a=1")) is None
    assert needs(parsed(f"issue set home {TASK} milestone=Beta")) == (
        NeedMilestones(FOLDER)
    )
    assert needs(parsed("issue list home")) is None
    key = IssueKey(FOLDER, ISSUE)
    assert issue(parsed(f"issue set home {TASK} a=1")) == key
    assert issue(parsed(f"issue show home {TASK}")) == key
    assert issue(parsed(f"issue body home {TASK} --file x")) == key
    assert issue(parsed(f"canvas put home {TASK} tree")) == key
    assert issue(parsed(f"canvas show home {TASK}")) == key
    assert issue(parsed("issue new home task T")) is None
    assert issue(parsed("check")) is None


def test_the_issues_a_command_reaches_come_from_its_own_and_what_was_given() -> (
    None
):
    key = IssueKey(FOLDER, ISSUE)
    other = IssueKey(FOLDER, IssueId(SPEC))
    fetched = Fetched(CanvasKey(FOLDER, IssueId(SPEC), CanvasName("x")), None)
    checked = GivenCheck(
        Checked(
            Held(FrozenList((fetched,)), FrozenList()),
            FrozenList(),
            FrozenList(),
            FrozenList(),
        )
    )
    refused = GivenCheck(
        Checked(Refused("no"), FrozenList(), FrozenList(), FrozenList())
    )
    targets = FrozenList((other,))
    assert issues(parsed("check"), checked, targets) == FrozenOrderedSet((
        other,
    ))
    assert issues(parsed("check"), refused, targets) == FrozenOrderedSet()
    assert issues(parsed("check"), None, targets) == FrozenOrderedSet()
    assert issues(
        parsed(f"issue set home {TASK} a=1"), None, targets
    ) == FrozenOrderedSet(sorted((key, other)))
    assert issues(
        parsed("issue new home task T"), None, targets
    ) == FrozenOrderedSet((other,))
    assert issues(
        parsed(f"issue show home {TASK}"), GivenText("x"), targets
    ) == FrozenOrderedSet((key,))


def test_repos_and_skills_are_done_in_the_home_s_folder_and_the_rest_on_its_issues() -> (
    None
):
    snapshot = home()

    def local(line: str) -> object:
        return asked(words(line), snapshot, None)

    assert local("repos") == AskedLocal(Local.STATUS)
    assert local("repos --verify") == AskedLocal(Local.VERIFY)
    assert local("repos sync") == AskedLocal(Local.SYNC)
    assert local("repos scan") == AskedLocal(Local.SCAN)
    assert local("skills") == AskedLocal(Local.SKILLS)
    assert local("repos wipe") == AskedFlow(CommandUsage())
    assert local("repos sync --verify") == AskedFlow(CommandUsage())
    assert local("check") == AskedFlow(CommandCheck())
    assert local("") == AskedFlow(CommandUsage())


def test_a_folder_outside_any_home_is_refused() -> None:
    assert homeless() == (
        "home: no home here: no folder above holds home.toml\n",
        2,
    )


def test_home_alone_says_every_command_with_its_meaning() -> None:
    lines = USAGE.splitlines()
    commands = tuple(
        line.strip() for line in lines if line.startswith("  home ")
    )
    assert commands == COMMANDS
    for line, following in itertools.pairwise(lines):
        if line.startswith("  home ") and not following.startswith("  home "):
            assert following.startswith("      ")
            assert following.strip()
