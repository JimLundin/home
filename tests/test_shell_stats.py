from pathlib import Path

from ordered import FrozenList
lazy import pytest

from home.shell import cli
from home.shell.stats import store
from tests.test_cli import environment

FIXTURES = Path(__file__).parent / "fixtures" / "claude"

SESSION = "00000000-0000-4000-8000-000000000001"

SESSIONS = (
    "select session_id, parent_session, project, description, started_at,"
    " ended_at, tool_calls, input_tokens, output_tokens, cache_read_tokens"
    " from agent_sessions order by started_at"
)

MAIN_SESSION = (
    "select project, ended_at, tool_calls, input_tokens from agent_sessions"
    " where parent_session is null"
)

LATER = (
    '{"type":"assistant","cwd":"/elsewhere","sessionId":"x",'
    '"timestamp":"2026-12-01T11:00:00.000Z","message":{"id":"msg_9",'
    '"content":[{"type":"tool_use"}],'
    '"usage":{"input_tokens":1,"output_tokens":1}}}\n'
)


COLLECTED = (
    "agent_sessions: {} transcripts read\n"
    "runs, jobs, pulls, queue_events: skipped, not in a home\n"
    "issue_events: skipped, not in a home\n"
)


def _home(tmp_path: Path) -> Path:
    projects = tmp_path / ".claude" / "projects"
    for fixture in FIXTURES.rglob("*.json*"):
        copy = projects / fixture.relative_to(FIXTURES)
        copy.parent.mkdir(parents=True, exist_ok=True)
        _ = copy.write_bytes(fixture.read_bytes())
    return tmp_path


def _stats(home: Path, *arguments: str) -> int:
    return cli.dispatch(
        FrozenList(("stats", *arguments)), home, environment(str(home))
    )


def test_collect_adds_each_session_and_sub_agent_and_query_prints_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = _home(tmp_path)
    assert _stats(home, "collect") == 0
    assert capsys.readouterr().out == COLLECTED.format(2)
    assert _stats(home, "query", SESSIONS) == 0
    assert capsys.readouterr().out == (
        "session_id                            parent_session                        project                     description      started_at                 ended_at                   tool_calls  input_tokens  output_tokens  cache_read_tokens\n"
        f"{SESSION}                                        /home/tester/projects/demo                   2026-12-01 10:00:00+00:00  2026-12-01 10:01:00+00:00  1           15            27             100\n"
        f"a0000000000000001                     {SESSION}  /home/tester/projects/demo  Find the config  2026-12-01 10:00:10+00:00  2026-12-01 10:00:13+00:00  2           2             4              50\n"
    )


def test_collect_reads_on_from_its_cursor_and_leaves_a_partial_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = _home(tmp_path)
    transcript = (
        home / ".claude" / "projects" / "-home-tester" / f"{SESSION}.jsonl"
    )
    assert _stats(home, "collect") == 0
    with transcript.open("a") as stream:
        _ = stream.write(LATER + LATER[:20])
    assert _stats(home, "collect") == 0
    assert _stats(home, "collect") == 0
    _ = capsys.readouterr()
    assert _stats(home, "query", MAIN_SESSION) == 0
    assert capsys.readouterr().out == (
        "project                     ended_at                   tool_calls  input_tokens\n"
        "/home/tester/projects/demo  2026-12-01 11:00:00+00:00  2           16\n"
    )


def test_a_message_read_in_part_counts_its_usage_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = _home(tmp_path)
    transcript = (
        home / ".claude" / "projects" / "-home-tester" / f"{SESSION}.jsonl"
    )
    lines = transcript.read_bytes().splitlines(keepends=True)
    _ = transcript.write_bytes(b"".join(lines[:3]))
    assert _stats(home, "collect") == 0
    with transcript.open("ab") as stream:
        _ = stream.write(b"".join(lines[3:]))
    assert _stats(home, "collect") == 0
    _ = capsys.readouterr()
    assert _stats(home, "query", MAIN_SESSION) == 0
    assert capsys.readouterr().out == (
        "project                     ended_at                   tool_calls  input_tokens\n"
        "/home/tester/projects/demo  2026-12-01 10:01:00+00:00  1           15\n"
    )


def test_collect_moves_a_worktree_session_to_its_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = _home(tmp_path)
    worktree = home / "projects" / "demo" / ".claude" / "worktrees" / "one"
    with store.opened(home) as held:
        _ = held.execute(
            "insert into agent_sessions (session_id, project) values (?, ?)",
            ("old", str(worktree / "src")),
        )
    assert _stats(home, "collect") == 0
    _ = capsys.readouterr()
    assert (
        _stats(
            home,
            "query",
            "select project from agent_sessions where session_id = 'old'",
        )
        == 0
    )
    assert capsys.readouterr().out == (
        f"project\n{home / 'projects' / 'demo'}\n"
    )


def test_a_failing_query_or_unknown_command_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _stats(tmp_path, "query", "select nothing from nowhere") == 1
    assert capsys.readouterr().out.startswith("home: Catalog Error")
    assert _stats(tmp_path, "collected") == 2
    assert capsys.readouterr().err == (
        'home: no command "stats collected"; did you mean "stats collect"?'
        ' Run "home stats --help".\n'
    )
    assert (
        cli.dispatch(FrozenList(("stats", "collect")), tmp_path, environment())
        == 2
    )
    assert capsys.readouterr().out == "home: no home folder: set HOME\n"
