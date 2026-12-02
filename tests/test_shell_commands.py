import io
from dataclasses import dataclass
from typing import TYPE_CHECKING
lazy from collections.abc import Mapping, Sequence
lazy from pathlib import Path

import pytest
from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasName,
    ProseBlock,
    ProseText,
    canvas_encode,
    canvas_new,
)
from home.core.clock import UnixMillis
from home.core.flow.change import Context
from home.core.github.canvas import canvas_comment
from home.core.refusal import Refused
from home.shell import cli
from home.shell.commands import Environment
from tests.fake_transport import reply
from tests.github_mapping import FLOW_PATH, HERE
from tests.helpers import ROOT
from tests.shell_tracker import (
    GRAPHQL,
    ISSUE,
    issue,
    off_board,
    one,
    tracker,
    writes,
)
lazy from tests.scripted_transport import ScriptedTransport

if TYPE_CHECKING:
    from home.core.flow.snapshot import Snapshot
    from home.core.github.access import AccessError
    from home.core.project import Project
    from home.shell.github.client import Response
    from home.shell.github.issues import Tracker

NOW = UnixMillis(1_800_000_000_000)

TABLE = f'\n[projects.{HERE}]\nname = "work"\ntitle = "Work"\nroot = "{ROOT}"\n[projects.{HERE}.backends.tracker]\nadapter = "github"\nresource = "owner/work"\nboard = "PVT_work"\ncredential = "host/work"\n'

BARE = f'\n[projects.000072]\nname = "bare"\ntitle = "Bare"\nroot = "{ROOT}"\n'

LISTING = "GET /repos/owner/work/issues?state=all&sort=created&direction=asc&per_page=100&page=1"

COMMENTS = f"GET {ISSUE}/comments?per_page=100&page=1"

EVERY_COMMENT = "GET /repos/owner/work/issues/comments?per_page=100&page=1"

MILESTONES = "GET /repos/owner/work/milestones?state=all&per_page=100&page=1"

OPEN = "/repos/owner/work/issues"

TYPES = one({
    "data": {
        "repository": {
            "issueTypes": {"nodes": [{"name": "Task"}, {"name": "Spec"}]}
        }
    }
})

DESIGN = CanvasName("design")

SIGNER = "tester·cli"

NO_DATA = Refused("no data dir")


@dataclass(frozen=True, slots=True)
class Ran:
    said: str
    code: int
    transport: ScriptedTransport


def _home(tmp_path: Path, *tables: str) -> Path:
    _ = (tmp_path / "home.toml").write_text(
        FLOW_PATH.read_text() + "".join(tables)
    )
    return tmp_path


def _comment(identifier: int, body: str) -> dict[str, object]:
    return {
        "id": identifier,
        "html_url": f"https://github.com/owner/work/issues/146#issuecomment-{identifier}",
        "issue_url": "https://api.github.com/repos/owner/work/issues/146",
        "body": body,
        "user": {"login": "reader"},
        "created_at": "2026-11-01T10:00:00Z",
        "updated_at": "2026-11-02T10:00:00Z",
    }


def _drawn(text: str) -> Canvas:
    drawn = canvas_new(
        "Kept by its tracker", [ProseBlock(prose=ProseText(text=text))]
    )
    assert isinstance(drawn, Canvas)
    return drawn


def _canvas_comment(identifier: int) -> dict[str, object]:
    body = canvas_comment(DESIGN, SIGNER, _drawn("The tracker keeps it."))
    assert isinstance(body, str)
    return _comment(identifier, body)


def _script(
    extra: Mapping[str, Sequence[Response | AccessError]],
) -> dict[str, Sequence[Response | AccessError]]:
    return {
        LISTING: [one([issue(146)])],
        GRAPHQL: [off_board() for _ in range(8)],
        f"GET {ISSUE}": [one(issue(146)) for _ in range(4)],
        COMMENTS: [one([]) for _ in range(4)],
        **extra,
    }


def _run(
    root: Path,
    words: Sequence[str],
    extra: Mapping[str, Sequence[Response | AccessError]],
    capsys: pytest.CaptureFixture[str],
    data: Path | Refused = NO_DATA,
) -> Ran:
    built, transport = tracker(_script(extra))

    def connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
        return built

    environment = Environment(None, data, Context(NOW, SIGNER), connect)
    code = cli.main(FrozenList(words), root, environment)
    return Ran(capsys.readouterr().out, code, transport)


def test_issue_list_prints_every_issue_of_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("issue", "list", "work"), {}, capsys)
    assert ran.code == 0
    assert ran.said.startswith('{\n  "records": [\n')
    assert "Native issue" in ran.said
    assert ran.said.endswith("}\n")


def test_a_command_aimed_at_a_project_whose_listing_fails_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "list", "work"),
        {LISTING: [reply(403, "{}")]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == "home: the tracker of work: tracker denied permission\n"


def test_a_project_without_a_github_tracker_is_refused_by_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE, BARE), ("issue", "list", "bare"), {}, capsys
    )
    assert ran.said == "home: bare has no GitHub tracker\n"
    assert ran.code == 1


def test_issue_show_reads_the_issue_afresh(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE), ("issue", "show", "work", "146"), {}, capsys
    )
    assert ran.code == 0
    assert ran.said.startswith('{\n  "record": {')
    assert "Native issue" in ran.said


def test_issue_note_posts_a_log_comment_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    created = one(_comment(7, "x"), 201)
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "note", "work", "146", "hello"),
        {f"POST {ISSUE}/comments": [created]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said.startswith("wrote work 146\n")
    (posted,) = writes(ran.transport)
    assert posted.route == f"{ISSUE}/comments"
    assert posted.body is not None
    assert f"{SIGNER} note: hello" in posted.body


def test_a_write_the_tracker_rejects_is_refused_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "note", "work", "146", "hello"),
        {f"POST {ISSUE}/comments": [reply(403, "{}")]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == (
        "home: the tracker rejected the write: tracker denied permission\n"
    )


def test_a_new_issue_is_named_by_the_number_its_tracker_gives_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "new", "work", "task", "A fresh task"),
        {
            GRAPHQL: [off_board(), TYPES],
            f"POST {OPEN}": [one(issue(147), 201)],
            f"POST {OPEN}/147/comments": [one(_comment(9, "x"), 201)],
        },
        capsys,
    )
    assert ran.code == 0
    assert ran.said.startswith("wrote work 147\n")


def test_issue_body_reads_its_text_from_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = tmp_path / "body.md"
    _ = text.write_text("## What\nA new body\n")
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "body", "work", "146", "--file", str(text)),
        {f"PATCH {ISSUE}": [one({})]},
        capsys,
    )
    assert ran.code == 0
    (patched,) = writes(ran.transport)
    assert patched.body is not None
    assert "A new body" in patched.body


def test_a_file_that_cannot_be_read_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.md"
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "body", "work", "146", "--file", str(missing)),
        {},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == (
        f"home: {missing}: No such file or directory (os error 2)\n"
    )


def test_a_canvas_comes_from_stdin_and_is_put_on_its_issue(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(canvas_encode(_drawn("The tracker keeps it.")))
    )
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "put", "work", "146", "design"),
        {f"POST {ISSUE}/comments": [one(_comment(8, "x"), 201)]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == "wrote canvas design of work 146\n"
    (posted,) = writes(ran.transport)
    assert posted.body is not None
    assert "The tracker keeps it." in posted.body


def test_a_canvas_that_is_not_json_is_refused_without_writing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "put", "work", "146", "design"),
        {},
        capsys,
    )
    assert ran.code == 1
    assert ran.said.startswith("home: canvas design of work 146: ")
    assert writes(ran.transport) == []


def test_a_canvas_on_an_issue_the_listing_lacks_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE), ("canvas", "show", "work", "999"), {}, capsys
    )
    assert ran.code == 1
    assert ran.said == "home: no issue 999 in work\n"


def test_canvas_show_prints_what_the_issue_holds_as_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "show", "work", "146"),
        {COMMENTS: [one([_canvas_comment(100)])]},
        capsys,
    )
    assert ran.code == 0
    assert "The tracker keeps it." in ran.said


def test_canvas_show_of_a_named_canvas_the_issue_lacks_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "show", "work", "146", "plan"),
        {COMMENTS: [one([_canvas_comment(100)])]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == "home: no canvas is called plan on work 146\n"


def test_canvas_show_of_one_name_skips_the_others(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "show", "work", "146", "design"),
        {COMMENTS: [one([_canvas_comment(100)])]},
        capsys,
    )
    assert ran.code == 0
    assert "The tracker keeps it." in ran.said


def test_canvas_show_of_a_canvas_comment_that_does_not_read_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = '<!-- conductor-canvas\nname: design\nby: "x"\n\n-->\nno data'
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "show", "work", "146"),
        {COMMENTS: [one([_comment(100, broken)])]},
        capsys,
    )
    assert ran.code == 1


def test_canvas_schema_prints_the_schema_without_any_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("canvas", "schema"), {}, capsys)
    assert ran.code == 0
    assert ran.said.startswith("{")
    assert '"blocks"' in ran.said
    assert ran.transport.requests == []


def test_a_command_the_home_does_not_know_prints_its_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("nonsense",), {}, capsys)
    assert ran.code == 1
    assert ran.said.startswith("usage: home <command>")
    assert ran.transport.requests == []


def test_a_command_naming_no_issue_says_what_it_should_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE), ("issue", "show", "work", "abc"), {}, capsys
    )
    assert ran.code == 1
    assert ran.said.startswith("home: ")
    assert ran.transport.requests == []


def test_check_reads_every_tracked_project_and_reports_its_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE, BARE),
        ("check",),
        {EVERY_COMMENT: [one([_canvas_comment(100)])], MILESTONES: [one([])]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == (
        'warn   work 146  lacks the section "What"\n'
        'warn   work 146  lacks the section "Acceptance"\n'
        "0 errors, 2 warnings\n"
    )


def test_check_reports_a_canvas_comment_that_names_no_canvas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = canvas_comment(DESIGN, SIGNER, _drawn("Fine."))
    assert isinstance(body, str)
    unnamed = body.replace("name: design", "name: Design Tree")
    ran = _run(
        _home(tmp_path, TABLE),
        ("check",),
        {EVERY_COMMENT: [one([_comment(100, unnamed)])], MILESTONES: [one([])]},
        capsys,
    )
    assert ran.code == 1
    assert (
        "error  https://github.com/owner/work/issues/146#issuecomment-100  isn't a canvas"
        in ran.said
    )


def test_check_names_a_project_whose_listing_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("check",),
        {LISTING: [reply(403, "{}")], MILESTONES: [one([])]},
        capsys,
    )
    assert ran.code == 1
    assert (
        "error  work  the tracker of work: tracker denied permission\n"
        in ran.said
    )


def test_milestone_list_counts_the_issues_of_each_milestone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("milestone", "list", "work"),
        {MILESTONES: [one([])]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == '{\n  "milestones": []\n}\n'


def test_a_malformed_milestone_command_prints_its_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("milestone", "new"), {}, capsys)
    assert ran.code == 2
    assert ran.said.startswith("usage: home milestone ")


def test_project_board_names_the_credential_it_misses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    ran = _run(
        _home(tmp_path, TABLE),
        ("project", "board", "work", str(data)),
        {},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == "home: issues: host credential is missing\n"


def test_project_access_reports_the_credentials_it_misses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    ran = _run(
        _home(tmp_path, TABLE),
        ("project", "access", "work", str(data)),
        {},
        capsys,
    )
    assert ran.said == (
        "issues: host credential is missing\n"
        "board: host credential is missing\n"
        "issue types: host credential is missing\n"
    )
    assert ran.code == 1


def test_a_project_command_without_a_data_dir_names_the_lack(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("project", "board", "work"), {}, capsys)
    assert ran.said == "home: no data dir\n"
    assert ran.code == 1


def test_a_project_command_naming_an_unknown_project_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("project", "access", "nowhere"),
        {},
        capsys,
        tmp_path,
    )
    assert ran.said == 'home: unknown project "nowhere"\n'
    assert ran.code == 1


def _refused_run(
    root: Path, words: Sequence[str], capsys: pytest.CaptureFixture[str]
) -> Ran:
    def connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
        return Refused("the tracker of work: unknown field `colour`")

    _, transport = tracker({})
    environment = Environment(None, NO_DATA, Context(NOW, SIGNER), connect)
    code = cli.main(FrozenList(words), root, environment)
    return Ran(capsys.readouterr().out, code, transport)


def test_check_fails_naming_a_project_whose_tracker_cannot_be_built(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _refused_run(_home(tmp_path, TABLE), ("check",), capsys)
    assert ran.code == 1
    assert (
        "error  work  the tracker of work: unknown field `colour`\n" in ran.said
    )


@pytest.mark.parametrize(
    "words",
    [
        ("canvas", "put", "work", "146", "design", "--file", "design.json"),
        ("canvas", "show", "work", "146", "design"),
        ("issue", "show", "work", "146"),
        ("issue", "note", "work", "146", "hello"),
    ],
)
def test_a_tracker_that_cannot_be_built_fails_every_command_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], words: Sequence[str]
) -> None:
    ran = _refused_run(_home(tmp_path, TABLE), words, capsys)
    assert ran.code == 1
    assert ran.said == "home: the tracker of work: unknown field `colour`\n"
    assert not (tmp_path / "issues").exists()


def test_a_home_whose_flow_does_not_load_says_so_for_every_flow_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = (tmp_path / "home.toml").write_text(TABLE)
    ran = _run(tmp_path, ("check",), {}, capsys)
    assert ran.code == 1
    assert ran.said.startswith("error  home.toml: ")
