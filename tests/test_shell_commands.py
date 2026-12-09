import io
import json
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, override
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
from home.core.flow.command import USAGE
from home.core.github.canvas import canvas_comment
from home.core.refusal import Refused
from home.shell import cli, files
from home.shell.commands import Environment
from home.shell.github.client import Client
from tests.fake_transport import reply
from tests.github_mapping import FLOW_PATH, HERE, OTHER
from tests.helpers import ROOT, repository
from tests.scripted_transport import FAMILY, LISTED, NUMBERED, scripted
from tests.shell_tracker import (
    API,
    GRAPHQL,
    ISSUE,
    STANDARDS,
    family,
    issue,
    listed,
    numbered,
    off_board,
    one,
    tracker,
    writes,
)
lazy from home.shell.github.client import Host
lazy from tests.scripted_transport import ScriptedTransport

if TYPE_CHECKING:
    from home.core.flow.snapshot import Snapshot
    from home.core.github.access import AccessError
    from home.core.project import Project
    from home.shell.github.client import Response
    from home.shell.github.issues import Tracker

NOW = UnixMillis(1_800_000_000_000)

TABLE = f'\n[projects.{HERE}]\nname = "work"\ntitle = "Work"\nroot = "{ROOT}"\n[projects.{HERE}.backends.tracker]\nadapter = "github"\nresource = "owner/work"\nboard = "PVT_work"\n'

BARE = f'\n[projects.000072]\nname = "bare"\ntitle = "Bare"\nroot = "{ROOT}"\n'

LISTING = LISTED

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

NO_TOKEN = Refused("no GitHub token")

WROTE = "wrote work 146\n"

LACKS_ACCEPTANCE = 'warn   work 146  lacks the section "Acceptance"\n'

WARNINGS = f'warn   work 146  lacks the section "What"\n{LACKS_ACCEPTANCE}'

STANDARDS_TABLE = f'\n[projects.{OTHER}]\nname = "standards"\ntitle = "Standards"\nroot = "{ROOT}"\n[projects.{OTHER}.backends.tracker]\nadapter = "github"\nresource = "owner/standards"\nboard = "PVT_standards"\n'

UNFOUND = Refused("the tracker of standards: not connected here")

FIND = one({
    "data": {
        "repository": {
            "issue": {
                "id": "I_146",
                "projectItems": {
                    "nodes": [{"id": "PVTI_1", "project": {"id": "PVT_work"}}]
                },
            }
        },
        "node": {
            "field": {
                "id": "F_1",
                "options": [
                    {
                        "id": "O_ready",
                        "name": "ready",
                        "color": "BLUE",
                        "description": "",
                    }
                ],
            }
        },
    }
})

MOVED = one({
    "data": {
        "updateProjectV2ItemFieldValue": {"projectV2Item": {"id": "PVTI_1"}}
    }
})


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


def _stdin(data: bytes) -> io.TextIOWrapper:
    return io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")


def _record() -> dict[str, object]:
    return {
        "state": {
            "Valid": {
                "issue": {
                    "id": "146",
                    "project": HERE.text,
                    "created": 1767268800000,
                    "title": "Native issue",
                    "kind": "task",
                    "status": "open",
                    "stage": None,
                    "fields": {
                        "created": "2026-01-01T12:00:00Z",
                        "labels": [],
                        "priority": "normal",
                    },
                    "links": {},
                    "body": "Visible human text",
                    "sections": [{"heading": "", "text": "Visible human text"}],
                    "notes": [],
                    "branch": "issue/146",
                    "labels": [],
                    "assignees": [],
                },
                "body": "Visible human text\n",
            }
        },
        "locator": {
            "repository": "owner/work",
            "url": "https://github.com/owner/work/issues/146",
            "addresses": {"id": "9146", "node_id": "I_146"},
        },
        "revision": "8230bf83fb01cdc4268bbf3ac1e08bbdd43cb967d458b75864feede9611427e6",
        "findings": [],
        "flow_findings": [
            {
                "severity": "warn",
                "subject": "146",
                "message": 'lacks the section "What"',
            },
            {
                "severity": "warn",
                "subject": "146",
                "message": 'lacks the section "Acceptance"',
            },
        ],
    }


def _comment_body(text: str) -> str:
    return f'{{"body":"{text}"}}'


def _json(value: object) -> str:
    return f"{json.dumps(value, indent=2, ensure_ascii=False)}\n"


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
        LISTING: [listed(issue(146))],
        GRAPHQL: [off_board() for _ in range(8)],
        f"GET {ISSUE}": [one(issue(146)) for _ in range(4)],
        COMMENTS: [one([]) for _ in range(4)],
        FAMILY: [family(issue(146)) for _ in range(4)],
        **extra,
    }


def _run(
    root: Path,
    words: Sequence[str],
    extra: Mapping[str, Sequence[Response | AccessError]],
    capsys: pytest.CaptureFixture[str],
    host: Host | Refused = NO_TOKEN,
) -> Ran:
    built, transport = tracker(_script(extra))

    def connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
        return built

    environment = Environment(None, host, Context(NOW, SIGNER), connect)
    code = cli.dispatch(FrozenList(words), root, environment)
    return Ran(capsys.readouterr().out, code, transport)


TABLE_OF_WORK = "project  number  kind  stage  status  title\nwork     146     task         open    Native issue\n"

READABLE = 'work 146  Native issue\nkind task  status open\nurl: https://github.com/owner/work/issues/146\n  warn  lacks the section "What"\n  warn  lacks the section "Acceptance"\n'


def test_issue_list_prints_a_table_of_every_issue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("issue", "list"), {}, capsys)
    assert ran.code == 0
    assert ran.said == TABLE_OF_WORK
    narrowed = _run(
        _home(tmp_path, TABLE),
        ("issue", "list", "work", "--kind", "bug"),
        {},
        capsys,
    )
    assert narrowed.said == "no issues\n"


def test_issue_list_json_prints_every_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE), ("issue", "list", "work", "--json"), {}, capsys
    )
    assert ran.code == 0
    assert ran.said == _json({"records": [_record()]})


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
    assert ran.said == READABLE
    as_json = _run(
        _home(tmp_path, TABLE),
        ("issue", "show", "work", "146", "--json"),
        {},
        capsys,
    )
    assert as_json.said == _json({"record": _record()})


def test_issue_show_web_opens_the_issue_in_the_browser(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []

    def record(url: str) -> bool:
        opened.append(url)
        return True

    monkeypatch.setattr("webbrowser.open", record)
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "show", "work", "146", "--web"),
        {},
        capsys,
    )
    url = "https://github.com/owner/work/issues/146"
    assert ran.said == f"{url}\n"
    assert opened == [url]


def test_issue_comment_posts_a_plain_comment_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    created = one(_comment(7, "x"), 201)
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "comment", "work", "146", "hello"),
        {f"POST {ISSUE}/comments": [created]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == WROTE + WARNINGS
    (posted,) = writes(ran.transport)
    assert posted.route == f"{ISSUE}/comments"
    assert posted.body is not None
    assert posted.body == _comment_body("hello")


def test_a_write_the_tracker_rejects_is_refused_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "comment", "work", "146", "hello"),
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
            GRAPHQL: [TYPES],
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
    assert ran.said == WROTE + LACKS_ACCEPTANCE
    (patched,) = writes(ran.transport)
    assert patched.method == "PATCH"
    assert patched.route == ISSUE
    assert patched.body == '{"body":"## What\\nA new body\\n"}'


@pytest.mark.parametrize(
    "words",
    [
        ("issue", "body", "work", "146"),
        ("issue", "body", "work", "146", "--file", "-"),
    ],
)
def test_issue_body_reads_its_text_from_stdin(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    words: Sequence[str],
) -> None:
    monkeypatch.setattr("sys.stdin", _stdin(b"## What\nA new body\n"))
    ran = _run(
        _home(tmp_path, TABLE), words, {f"PATCH {ISSUE}": [one({})]}, capsys
    )
    assert ran.code == 0
    assert ran.said == WROTE + LACKS_ACCEPTANCE
    (patched,) = writes(ran.transport)
    assert patched.body == '{"body":"## What\\nA new body\\n"}'


class _Terminal(io.TextIOWrapper):
    @override
    def isatty(self) -> bool:
        return True


def test_issue_body_refuses_to_wait_on_a_terminal(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "sys.stdin", _Terminal(io.BytesIO(b"typed"), encoding="utf-8")
    )
    ran = _run(
        _home(tmp_path, TABLE), ("issue", "body", "work", "146"), {}, capsys
    )
    assert ran.code == 1
    assert ran.said == (
        "home: stdin is a terminal: give the text, --file <path>, or pipe it in\n"
    )
    assert not writes(ran.transport)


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
        "sys.stdin",
        _stdin(canvas_encode(_drawn("The tracker keeps it.")).encode()),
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
    monkeypatch.setattr("sys.stdin", _stdin(b"not json"))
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
        _home(tmp_path, TABLE),
        ("canvas", "show", "work", "999"),
        {"GET /repos/owner/work/issues/999": [one({}, 404)]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == "home: no issue 999 in work\n"


def test_canvas_show_prints_what_the_issue_holds_as_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "show", "work", "146"),
        {COMMENTS: [one([_canvas_comment(100)]) for _ in range(2)]},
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
        {COMMENTS: [one([_canvas_comment(100)]) for _ in range(2)]},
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
        {COMMENTS: [one([_canvas_comment(100)]) for _ in range(2)]},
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
        {COMMENTS: [one([_comment(100, broken)]) for _ in range(2)]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == (
        "home: canvas design of work 146: not a canvas: it holds no canvas data\n"
    )


def test_canvas_schema_prints_the_schema_without_any_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("canvas", "schema"), {}, capsys)
    assert ran.code == 0
    assert ran.said.startswith("{")
    assert '"blocks"' in ran.said
    assert ran.transport.requests == []


def test_a_command_the_home_does_not_know_prints_nothing_on_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("nonsense",), {}, capsys)
    assert ran.code == 2
    assert not ran.said
    assert ran.transport.requests == []


def test_a_command_naming_no_issue_says_what_it_should_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE), ("issue", "show", "work", "abc"), {}, capsys
    )
    assert ran.code == 1
    assert ran.said == 'home: "abc" is no issue ID of work\n'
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


def test_project_access_without_a_token_names_the_lack(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE), ("project", "access", "work"), {}, capsys
    )
    assert ran.said == "home: no GitHub token\n"
    assert ran.code == 1


def test_a_project_command_naming_an_unknown_project_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("project", "access", "nowhere"),
        {},
        capsys,
        Host("fixture"),
    )
    assert ran.said == 'home: unknown project "nowhere"\n'
    assert ran.code == 1


def _refused_run(
    root: Path, words: Sequence[str], capsys: pytest.CaptureFixture[str]
) -> Ran:
    def connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
        return Refused("the tracker of work: unknown field `colour`")

    _, transport = tracker({})
    environment = Environment(None, NO_TOKEN, Context(NOW, SIGNER), connect)
    code = cli.dispatch(FrozenList(words), root, environment)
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
        ("issue", "comment", "work", "146", "hello"),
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


def test_issue_move_sets_the_board_status_and_posts_the_move(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "move", "work", "146", "status", "ready", "triaged"),
        {
            GRAPHQL: [off_board() for _ in range(2)] + [FIND, MOVED],
            f"POST {ISSUE}/comments": [one(_comment(7, "x"), 201)],
        },
        capsys,
    )
    assert ran.code == 0
    assert ran.said == WROTE + WARNINGS
    (posted,) = writes(ran.transport)
    assert posted.route == f"{ISSUE}/comments"
    assert posted.body == _comment_body("status open→ready: triaged")


def test_issue_set_writes_the_labels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "set", "work", "146", "labels=a,b"),
        {f"POST {ISSUE}/labels": [one([]), one([])]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == WROTE + WARNINGS
    assert [(sent.route, sent.body) for sent in writes(ran.transport)] == [
        (f"{ISSUE}/labels", '{"labels":["a"]}'),
        (f"{ISSUE}/labels", '{"labels":["b"]}'),
    ]


def test_issue_body_with_text_replaces_the_body(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "body", "work", "146", "Fresh", "text"),
        {f"PATCH {ISSUE}": [one({})]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == WROTE + WARNINGS
    (patched,) = writes(ran.transport)
    assert patched.body == '{"body":"Fresh text\\n"}'


def test_a_new_issue_with_fields_opens_it_with_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "new", "work", "task", "A fresh task", "labels=a"),
        {
            GRAPHQL: [TYPES],
            f"POST {OPEN}": [one(issue(147), 201)],
            f"POST {OPEN}/147/comments": [one(_comment(9, "x"), 201)],
        },
        capsys,
    )
    assert ran.code == 0
    assert ran.said == "wrote work 147\n"
    opened, *_ = writes(ran.transport)
    assert opened.route == OPEN
    assert opened.body is not None
    assert '"title":"A fresh task"' in opened.body
    assert '"labels":["a"]' in opened.body


def _milestone(number: int, title: str) -> dict[str, object]:
    return {
        "number": number,
        "state": "open",
        "title": title,
        "description": "Ship it",
        "due_on": "2026-12-01T08:00:00Z",
    }


def test_milestone_new_opens_a_milestone_of_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("milestone", "new", "work", "Beta", "due=2026-12-01"),
        {
            MILESTONES: [one([])],
            "POST /repos/owner/work/milestones": [
                one(_milestone(3, "Beta"), 201)
            ],
        },
        capsys,
    )
    assert ran.code == 0
    assert ran.said == 'wrote work milestone "Beta"\n'
    (posted,) = writes(ran.transport)
    assert posted.route == "/repos/owner/work/milestones"
    assert posted.body == (
        '{"title":"Beta","state":"open","description":"",'
        '"due_on":"2026-12-01T00:00:00Z"}'
    )


def test_milestone_show_prints_the_milestone_as_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("milestone", "show", "work", "Beta"),
        {MILESTONES: [one([_milestone(3, "Beta")])]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == _json({
        "title": "Beta",
        "due": "2026-12-01",
        "state": "open",
        "description": "Ship it",
    })


def test_milestone_close_closes_the_milestone_of_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("milestone", "close", "work", "Beta"),
        {
            MILESTONES: [one([_milestone(3, "Beta")])],
            "PATCH /repos/owner/work/milestones/3": [one({})],
        },
        capsys,
    )
    assert ran.code == 0
    assert ran.said == 'closed work milestone "Beta"\n'
    (patched,) = writes(ran.transport)
    assert patched.body is not None
    assert '"state":"closed"' in patched.body


def test_canvas_put_reads_the_canvas_from_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drawing = tmp_path / "design.json"
    _ = drawing.write_text(canvas_encode(_drawn("From a file.")))
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "put", "work", "146", "design", "--file", str(drawing)),
        {f"POST {ISSUE}/comments": [one(_comment(8, "x"), 201)]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == "wrote canvas design of work 146\n"
    (posted,) = writes(ran.transport)
    assert posted.body is not None
    assert "From a file." in posted.body


def test_a_canvas_write_the_tracker_rejects_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "sys.stdin", _stdin(canvas_encode(_drawn("Rejected.")).encode())
    )
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "put", "work", "146", "design"),
        {f"POST {ISSUE}/comments": [reply(403, "{}")]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == (
        "home: GitHub's canvases: the tracker rejected the write: tracker denied permission\n"
    )


def test_a_canvas_from_stdin_that_is_not_utf8_is_refused_without_writing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", _stdin(b"\xff\xfe"))
    ran = _run(
        _home(tmp_path, TABLE),
        ("canvas", "put", "work", "146", "design"),
        {},
        capsys,
    )
    assert ran.code == 1
    assert ran.said == "home: stdin: stream did not contain valid UTF-8\n"
    assert writes(ran.transport) == []


def test_a_file_keeps_its_carriage_returns(tmp_path: Path) -> None:
    path = tmp_path / "lines.txt"
    _ = path.write_bytes(b"one\r\ntwo\rthree\n")
    assert files.text(path) == "one\r\ntwo\rthree\n"


@pytest.mark.parametrize(
    "words",
    [
        ("issue", "list", "work", "--offline"),
        ("issue", "list", "work", "--data-dir", "elsewhere"),
        ("issue", "list", "--offline"),
        ("issue", "list", "work", "extra"),
    ],
)
def test_issue_list_of_the_wrong_shape_points_at_its_help(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], words: Sequence[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), words, {}, capsys)
    assert ran.code == 1
    assert ran.said == (
        'home: wrong arguments to "issue list"; run "home issue list --help"\n'
    )
    assert ran.transport.requests == []


def test_issue_list_of_an_unknown_project_names_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), ("issue", "list", "nowhere"), {}, capsys)
    assert ran.code == 1
    assert ran.said == "home: no project is called nowhere\n"
    assert ran.transport.requests == []


ASSIGN = f"POST {ISSUE}/assignees"

HEAD = one({
    "data": {
        "repository": {
            "id": "R_1",
            "defaultBranchRef": {"target": {"oid": "abc"}},
        }
    }
})

LINKED = one({"data": {"createLinkedBranch": {"linkedBranch": {"id": "B_1"}}}})

ACTIVE_FIND = one({
    "data": {
        "repository": {
            "issue": {
                "id": "I_146",
                "projectItems": {
                    "nodes": [{"id": "PVTI_1", "project": {"id": "PVT_work"}}]
                },
            }
        },
        "node": {
            "field": {
                "id": "F_1",
                "options": [
                    {
                        "id": "O_active",
                        "name": "active",
                        "color": "YELLOW",
                        "description": "",
                    }
                ],
            }
        },
    }
})


def _start() -> dict[str, Sequence[Response | AccessError]]:
    return {
        GRAPHQL: [off_board(), HEAD, LINKED, off_board(), ACTIVE_FIND, MOVED],
        "GET /user": [one({"login": "jim"})],
        ASSIGN: [one({}, 201)],
    }


def test_issue_assign_adds_the_named_users(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "assign", "work", "146", "ann", "bo"),
        {ASSIGN: [one({}, 201)]},
        capsys,
    )
    assert ran.code == 0
    assert ran.said == "assigned work 146\n"
    (posted,) = writes(ran.transport)
    assert posted.body == '{"assignees":["ann","bo"]}'


def test_issue_assign_without_users_assigns_the_credential_s_user(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "assign", "work", "146"),
        {"GET /user": [one({"login": "jim"})], ASSIGN: [one({}, 201)]},
        capsys,
    )
    assert ran.code == 0
    (posted,) = writes(ran.transport)
    assert posted.body == '{"assignees":["jim"]}'


def test_a_refused_assignment_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "assign", "work", "146", "ann"),
        {ASSIGN: [reply(403, "{}")]},
        capsys,
    )
    assert ran.code == 1
    assert ran.said.startswith("home: ")


def test_issue_start_links_a_branch_assigns_and_moves_the_issue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "start", "work", "146"),
        _start(),
        capsys,
    )
    assert ran.code == 0
    assert ran.said == (
        WROTE
        + WARNINGS
        + "branch issue/146-native-issue\n"
        + "git fetch && git switch issue/146-native-issue\n"
    )
    (posted,) = writes(ran.transport)
    assert posted.route == f"{ISSUE}/assignees"
    assert posted.body == '{"assignees":["jim"]}'


def test_issue_start_that_cannot_link_its_branch_fails_before_moving(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "start", "work", "146"),
        {GRAPHQL: [off_board(), off_board(), reply(403, "{}")]},
        capsys,
    )
    assert ran.code == 1
    assert writes(ran.transport) == []


def test_a_started_branch_is_checked_out_in_the_homes_checkout(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, first = repository(tmp_path / "work")
    table = TABLE.replace(ROOT, str(first))
    switched: list[str] = []

    def switch(_at: Path, branch: str) -> str | None:
        switched.append(branch)
        return None

    monkeypatch.setattr("home.shell.checkouts.switch", switch)
    ran = _run(
        _home(tmp_path, table),
        ("issue", "start", "work", "146"),
        _start(),
        capsys,
    )
    assert "branch issue/146-native-issue, checked out\n" in ran.said
    assert switched == ["issue/146-native-issue"]


def test_a_started_branch_that_cannot_be_checked_out_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, first = repository(tmp_path / "work")
    table = TABLE.replace(ROOT, str(first))
    ran = _run(
        _home(tmp_path, table),
        ("issue", "start", "work", "146"),
        _start(),
        capsys,
    )
    assert ran.code == 0
    assert "home: could not switch to it: " in ran.said
    assert "git fetch && git switch issue/146-native-issue\n" in ran.said


def test_home_without_arguments_prints_its_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(_home(tmp_path, TABLE), (), {}, capsys)
    assert ran.code == 1
    assert ran.said == USAGE
    assert ran.transport.requests == []


def test_a_command_on_one_issue_connects_only_its_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built, transport = tracker(
        _script({f"POST {ISSUE}/comments": [one(_comment(7, "x"), 201)]})
    )
    connected: list[str] = []

    def connect(_home: Snapshot, project: Project) -> Tracker | Refused:
        connected.append(project.name)
        assert project.name in {"work", "standards"}
        return built if project.name == "work" else UNFOUND

    environment = Environment(None, NO_TOKEN, Context(NOW, SIGNER), connect)
    code = cli.dispatch(
        FrozenList(("issue", "comment", "work", "146", "hello")),
        _home(tmp_path, TABLE, STANDARDS_TABLE),
        environment,
    )
    assert code == 0
    assert capsys.readouterr().out == WROTE + WARNINGS
    assert connected == ["work"]
    assert len(writes(transport)) == 1


def test_a_link_into_another_project_reads_only_that_issue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parent = f"{API}/repos/owner/standards/issues/9"
    built, transport = tracker(
        _script({
            LISTING: [listed(issue(146, parent_issue_url=parent))],
            f"GET {ISSUE}": [
                one(issue(146, parent_issue_url=parent)) for _ in range(4)
            ],
            FAMILY: [family(issue(146, parent_issue_url=parent))],
            f"POST {ISSUE}/comments": [one(_comment(7, "x"), 201)],
        })
    )
    standards_issue = "/repos/owner/standards/issues/9"
    elsewhere = scripted({
        NUMBERED: [
            numbered(
                issue(9, url=f"{API}{standards_issue}", type={"name": "Spec"})
            )
        ]
    })
    standards = replace(
        built,
        issues=Client(STANDARDS, elsewhere),
        boards=Client(STANDARDS, elsewhere),
        reading=replace(built.reading, project=OTHER),
    )

    def connect(_home: Snapshot, project: Project) -> Tracker | Refused:
        return built if project.name == "work" else standards

    environment = Environment(None, NO_TOKEN, Context(NOW, SIGNER), connect)
    code = cli.dispatch(
        FrozenList(("issue", "comment", "work", "146", "hello")),
        _home(tmp_path, TABLE, STANDARDS_TABLE),
        environment,
    )
    assert code == 0, capsys.readouterr()
    (asked,) = elsewhere.requests
    assert "i9: issue(number: 9)" in (asked.body or "")
    assert not _listed(elsewhere)
    assert len(writes(transport)) == 1


def _listed(transport: ScriptedTransport) -> bool:
    return any(
        "issues(first: 100" in (sent.body or "") for sent in transport.requests
    )


def test_a_move_reads_the_issue_and_its_children_not_the_listing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "move", "work", "146", "status", "ready", "triaged"),
        {
            GRAPHQL: [off_board() for _ in range(2)] + [FIND, MOVED],
            f"POST {ISSUE}/comments": [one(_comment(7, "x"), 201)],
        },
        capsys,
    )
    assert ran.code == 0
    assert not _listed(ran.transport)
    assert any(
        "subIssues(first: 100" in (sent.body or "")
        for sent in ran.transport.requests
    )


def test_setting_a_field_still_lists_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _run(
        _home(tmp_path, TABLE),
        ("issue", "set", "work", "146", "labels=a,b"),
        {f"POST {ISSUE}/labels": [one([]), one([])]},
        capsys,
    )
    assert ran.code == 0
    assert _listed(ran.transport)
