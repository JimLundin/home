from datetime import UTC, datetime
from pathlib import Path, PurePath

from home.core.stats.sessions import (
    Position,
    Tally,
    Transcript,
    complete,
    description,
    moved,
    position_read,
    position_text,
    repository,
    tallied,
    transcript,
)

SESSION = "00000000-0000-4000-8000-000000000001"

FIXTURES = Path(__file__).parent / "fixtures" / "claude" / "-home-tester"

MAIN = (FIXTURES / f"{SESSION}.jsonl").read_bytes()

HOME = PurePath("/home/tester")

SUB = FIXTURES / SESSION / "subagents" / "agent-a0000000000000001"


def test_a_main_transcript_is_its_session_and_a_sub_agent_names_its_parent() -> (
    None
):
    assert transcript(("-home-tester", f"{SESSION}.jsonl")) == Transcript(
        SESSION, None
    )
    assert transcript((
        "-home-tester",
        SESSION,
        "subagents",
        "agent-a0000000000000001.jsonl",
    )) == Transcript("a0000000000000001", SESSION)
    assert (
        transcript(("-home-tester", SESSION, "tool-results", "x.jsonl")) is None
    )


def test_only_complete_lines_are_read() -> None:
    assert complete(b'{"a":1}\n{"b":') == b'{"a":1}\n'
    assert not complete(b'{"b":')


def test_a_session_counts_each_message_s_usage_once_and_every_tool_call() -> (
    None
):
    assert tallied(MAIN, None, HOME) == Tally(
        "/home/tester/projects/demo",
        datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 10, 1, tzinfo=UTC),
        1,
        15,
        27,
        100,
        "msg_2",
    )


def test_a_message_counted_by_the_last_read_adds_no_usage_again() -> None:
    assert tallied(MAIN, "msg_1", HOME) == Tally(
        "/home/tester/projects/demo",
        datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 10, 1, tzinfo=UTC),
        1,
        5,
        7,
        0,
        "msg_2",
    )


def test_a_position_keeps_the_offset_and_the_message_counted_last() -> None:
    assert position_read(None) == Position(0, None)
    assert position_read(position_text(Position(42, "msg_1"))) == Position(
        42, "msg_1"
    )
    assert position_read(position_text(Position(7, None))) == Position(7, None)


def test_a_session_s_project_is_the_repository_holding_its_folder() -> None:
    assert repository("/home/tester/projects/demo/src/deep", HOME) == (
        "/home/tester/projects/demo"
    )
    assert repository(
        "/home/tester/projects/demo/.claude/worktrees/agent-a1/src", HOME
    ) == ("/home/tester/projects/demo")
    assert repository("/srv/app/.claude/worktrees/one", HOME) == "/srv/app"
    assert repository("/home/tester/projects", HOME) == "/home/tester/projects"
    assert repository("/home/tester", HOME) == "/home/tester"


def test_only_projects_that_map_elsewhere_move() -> None:
    assert moved(
        ("/home/tester/projects/demo", "/home/tester/projects/demo/src"), HOME
    ) == (("/home/tester/projects/demo", "/home/tester/projects/demo/src"),)


def test_a_sub_agent_is_described_by_its_task() -> None:
    assert description(SUB.with_suffix(".meta.json").read_bytes()) == (
        "Find the config"
    )
    assert description(b"{}") is None
    assert description(None) is None


def test_an_empty_read_counts_nothing() -> None:
    assert tallied(b"", "msg_1", HOME) == Tally(
        None, None, None, 0, 0, 0, 0, "msg_1"
    )
