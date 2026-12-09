import itertools

from ordered import FrozenList

from home.core.canvas.root import CanvasKey, CanvasName
from home.core.flow.change import EditChange, EditNew
from home.core.flow.command import (
    USAGE,
    VERIFY_UNPORTED,
    AskedFlow,
    AskedLocal,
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
    Local,
    asked,
    command,
    helped,
    homeless,
    issue,
    needs,
    project_of,
    unknown,
)
from home.core.flow.given import (
    NeedCanvases,
    NeedCheck,
    NeedRead,
    SourceFile,
    SourceStdin,
    Wanted,
)
from home.core.flow.root import load
from home.core.flow.snapshot import Snapshot, snapshot_of
from home.core.flow.view import Filters
from home.core.flow.vocabulary import Flow
from home.core.issue.model import Body as BodyChange
from home.core.issue.model import (
    Bool,
    CommentChange,
    Move,
    NewIssue,
    Part,
    SetField,
    Text,
    Texts,
    Title,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from tests.test_flow_snapshot import FLOW_TEXT, FOLDER, TASK, home, inputs

SPEC = "11"

ISSUE = IssueId(TASK)

COMMANDS = (
    "home init",
    "home project access <project>",
    "home check",
    "home issue list [<project>] [--status S] [--stage S] [--kind K]",
    "home issue show <project> <id> [--json] [--web]",
    "home issue new <project> <kind> <title> [<field>=<value>...]",
    "home issue start <project> <id>",
    "home issue move <project> <id> stage|status <to> [--signed-off] [<reason>...]",
    "home issue set <project> <id> <field>=<value>...",
    "home issue assign <project> <id> [@me|<user>...]",
    "home issue comment <project> <id> <text>...",
    "home issue body <project> <id> <text>...",
    "home issue body <project> <id> [--file <path>|-]",
    "home milestone list <project>",
    "home milestone new <project> <title> [due=<YYYY-MM-DD>] [--file <path>]",
    "home milestone show <project> <title>",
    "home milestone close <project> <title>",
    "home canvas put <project> <id> <name> [--file <path>]",
    "home canvas show <project> <id> [<name>]",
    "home canvas schema",
    "home repos",
    "home repos --verify",
    "home repos sync",
    "home repos scan",
    "home stats collect",
    'home stats query "<sql>"',
    "home lane base <project>",
    "home skills",
)


def words(line: str) -> FrozenList[str]:
    return FrozenList(line.split(" "))


def parsed(line: str, snapshot: Snapshot | None = None) -> Command:
    return command(words(line), snapshot if snapshot is not None else home())


def changing(change: Move | CommentChange | BodyChange) -> Command:
    return CommandEdit(EditChange(FOLDER, ISSUE, FrozenList((change,))))


def setting(*changes: SetField | Title) -> Command:
    return CommandEdit(EditChange(FOLDER, ISSUE, FrozenList(changes)))


def wrong(line: str) -> str:
    result = parsed(line)
    assert isinstance(result, CommandWrong), result
    return result.reason


def misused(name: str) -> str:
    return f'wrong arguments to "{name}"; run "home {name} --help"'


def test_a_new_issue_names_no_id_of_its_own() -> None:
    assert parsed(f"issue new home task Do-it parent={SPEC}") == CommandEdit(
        EditNew(
            NewIssue(
                FOLDER, "task", "Do-it", FrozenList((("parent", Text(SPEC)),))
            )
        )
    )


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
    assert parsed(f"issue comment home {TASK} it works") == changing(
        CommentChange("it works")
    )
    assert wrong("issue comment elsewhere x it works") == (
        "no project is called elsewhere"
    )
    assert parsed(f"issue body home {TASK} Why it matters.") == changing(
        BodyChange("Why it matters.")
    )
    assert wrong(f"issue set home {TASK}") == misused("issue set")
    assert wrong(f"issue move home {TASK} phase build") == misused("issue move")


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
    assert from_file == CommandBodyFrom(
        IssueKey(FOLDER, ISSUE), SourceFile("why.md")
    )
    assert needs(parsed("check")) == NeedCheck()


def test_a_body_without_text_or_with_the_file_dash_comes_from_stdin() -> None:
    from_stdin = CommandBodyFrom(IssueKey(FOLDER, ISSUE), SourceStdin())
    assert parsed(f"issue body home {TASK} --file -") == from_stdin
    assert parsed(f"issue body home {TASK}") == from_stdin
    assert needs(from_stdin) == NeedRead(SourceStdin())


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
                NewIssue(
                    FOLDER,
                    "task",
                    "T",
                    FrozenList((("urgent", Bool(flag=True)),)),
                )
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


def test_issues_are_listed_by_project_and_filters() -> None:
    assert parsed("issue list") == CommandIssueList(Filters(), json=False)
    assert parsed("issue list home --json") == CommandIssueList(
        Filters(FOLDER), json=True
    )
    assert parsed(
        "issue list --status open --stage spec --kind task --milestone Beta --label bug --assignee jim"
    ) == CommandIssueList(
        Filters(None, "open", "spec", "task", "Beta", "bug", "jim"), json=False
    )
    assert wrong("issue list elsewhere") == "no project is called elsewhere"
    assert wrong("issue list home --offline") == misused("issue list")
    assert wrong("issue list --status") == misused("issue list")
    assert wrong("issue list home extra") == misused("issue list")
    assert needs(parsed("issue list home")) is None


def test_an_issue_is_shown_with_its_flags() -> None:
    key = IssueKey(FOLDER, ISSUE)
    assert parsed(f"issue show home {TASK}") == CommandIssueShow(
        key, json=False, web=False
    )
    assert parsed(f"issue show home {TASK} --web --json") == CommandIssueShow(
        key, json=True, web=True
    )
    assert wrong(f"issue show home {TASK} --offline") == misused("issue show")
    assert wrong(f"issue show home {TASK} --status") == misused("issue show")


def test_an_issue_is_started_and_assigned_by_project_and_id() -> None:
    key = IssueKey(FOLDER, ISSUE)
    assert parsed(f"issue start home {TASK}") == CommandIssueStart(key)
    assert wrong(f"issue start home {TASK} now") == misused("issue start")
    assert parsed(f"issue assign home {TASK}") == CommandIssueAssign(
        key, FrozenList(("@me",))
    )
    assert parsed(f"issue assign home {TASK} jim ann") == CommandIssueAssign(
        key, FrozenList(("jim", "ann"))
    )
    assert wrong(f"issue assign elsewhere {TASK}") == (
        "no project is called elsewhere"
    )


def test_a_project_without_a_github_tracker_is_refused_by_name() -> None:
    for line in (
        "issue list bare",
        f"issue show bare {TASK}",
        f"issue set bare {TASK} a=1",
        "issue new bare task T",
        f"canvas show bare {TASK}",
        f"canvas put bare {TASK} tree",
    ):
        assert wrong(line) == "bare has no GitHub tracker", line


def test_an_id_the_tracker_cannot_read_says_why() -> None:
    assert wrong("issue show home Not-An-Id!") == (
        '"Not-An-Id!" is no issue ID of home'
    )


def test_an_issue_named_with_a_slash_is_told_to_name_it_with_a_space() -> None:
    assert wrong("issue show home/x y") == (
        '"home/x" names no issue: name an issue as <project> <id>, like "home x"'
    )
    assert wrong(f"issue show home home/{TASK}") == (
        '"home/24" is no issue ID of home: name another project\'s issue as <project> <id>, like "home 24"'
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
    assert wrong("canvas") == 'no command "canvas". Run "home canvas --help".'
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
    assert needs(parsed("issue list home")) is None
    key = IssueKey(FOLDER, ISSUE)
    assert issue(parsed(f"issue set home {TASK} a=1")) == key
    assert issue(parsed(f"issue show home {TASK}")) == key
    assert issue(parsed(f"issue body home {TASK} --file x")) == key
    assert issue(parsed(f"canvas put home {TASK} tree")) == key
    assert issue(parsed(f"canvas show home {TASK}")) == key
    assert issue(parsed("issue new home task T")) is None
    assert issue(parsed("check")) is None


def test_repos_and_skills_are_done_in_the_home_s_folder_and_the_rest_on_its_issues() -> (
    None
):
    snapshot = home()

    def local(line: str) -> object:
        return asked(words(line), snapshot)

    assert local("repos") == AskedLocal(Local.STATUS)
    assert local("repos --verify") == AskedLocal(Local.VERIFY)
    assert local("repos sync") == AskedLocal(Local.SYNC)
    assert local("repos scan") == AskedLocal(Local.SCAN)
    assert local("skills") == AskedLocal(Local.SKILLS)
    assert local("repos wipe") == AskedFlow(
        CommandWrong('no command "repos wipe". Run "home repos --help".')
    )
    assert local("repos sync --verify") == AskedFlow(
        CommandWrong(misused("repos sync"))
    )
    assert local("check") == AskedFlow(CommandCheck())
    assert asked(FrozenList(), snapshot) == AskedFlow(CommandUsage())


def test_the_project_a_command_is_aimed_at() -> None:
    assert project_of(parsed("issue list home")) == FOLDER
    assert project_of(parsed(f"issue show home {TASK}")) == FOLDER
    assert project_of(parsed(f"issue set home {TASK} a=1")) == FOLDER
    assert project_of(parsed("issue new home task T")) == FOLDER
    assert project_of(parsed(f"canvas put home {TASK} tree")) == FOLDER
    assert project_of(parsed("canvas schema")) is None
    assert project_of(parsed("check")) is None
    assert project_of(parsed("issue")) is None


def test_repos_verify_names_the_build_that_has_it() -> None:
    assert VERIFY_UNPORTED == (
        "home: `home repos --verify` is not available yet; it waits on the Standards verification API\n"
    )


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


def test_help_alone_is_the_whole_usage() -> None:
    assert helped(words("--help")) == USAGE
    assert helped(words("-h")) == USAGE


NEW_ENTRY = (
    "  home issue new <project> <kind> <title> [<field>=<value>...]\n"
    "      Opens an issue of the kind in the project, named by its name or id,\n"
    "      with the kind's sections, printing the id its tracker gives it. Give\n"
    "      the title as one argument.\n"
)


def test_help_after_a_command_is_that_command_s_entry() -> None:
    assert helped(words("issue new --help")) == NEW_ENTRY
    assert helped(words("issue new home task -h")) == NEW_ENTRY
    assert helped(words("issue comment home 5 it works --help")) == (
        helped(words("issue comment --help"))
    )


def test_help_after_a_group_is_every_entry_of_the_group() -> None:
    said = helped(words("issue --help"))
    assert said is not None
    synopses = tuple(
        line.strip() for line in said.splitlines() if line.startswith("  home ")
    )
    assert synopses == tuple(
        line for line in COMMANDS if line.startswith("home issue ")
    )


def test_a_help_flag_inside_the_arguments_is_no_help() -> None:
    assert helped(words("nonsense --help")) is None
    assert helped(words("issue comment home 5 see -h here")) is None
    assert helped(words("issue list")) is None


def test_an_unknown_command_names_the_nearest_one() -> None:
    assert unknown(words("issue note standards 477 text")) == (
        'no command "issue note"; did you mean "issue comment"? Run "home issue --help".'
    )
    assert unknown(words("issue lsit home")) == (
        'no command "issue lsit"; did you mean "issue list"? Run "home issue --help".'
    )
    assert (
        unknown(words("nonsense"))
        == 'no command "nonsense". Run "home --help".'
    )
    assert unknown(words("issue")) == (
        'no command "issue". Run "home issue --help".'
    )


def test_a_known_command_is_not_unknown_whatever_its_arguments() -> None:
    assert unknown(words("issue list home extra")) is None
    assert unknown(words("repos --verify")) is None
    assert unknown(words("check")) is None
    assert unknown(FrozenList()) is None
