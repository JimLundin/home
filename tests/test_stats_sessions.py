from datetime import UTC, datetime
from pathlib import Path

from home.core.stats.sessions import (
    Tally,
    Transcript,
    complete,
    description,
    tallied,
    transcript,
)

SESSION = "00000000-0000-4000-8000-000000000001"

FIXTURES = Path(__file__).parent / "fixtures" / "claude" / "-home-tester"

MAIN = (FIXTURES / f"{SESSION}.jsonl").read_bytes()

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
    assert tallied(MAIN) == Tally(
        "/home/tester/projects/demo",
        datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 10, 1, tzinfo=UTC),
        1,
        15,
        27,
        100,
    )


def test_a_sub_agent_is_described_by_its_task() -> None:
    assert description(SUB.with_suffix(".meta.json").read_bytes()) == (
        "Find the config"
    )
    assert description(b"{}") is None
    assert description(None) is None


def test_an_empty_read_counts_nothing() -> None:
    assert tallied(b"") == Tally(None, None, None, 0, 0, 0, 0)
