from pathlib import Path

from ordered import FrozenList

from home.core.lane import Queue, answered, base_requested
from home.core.refusal import Refused
from home.shell.github.merge_queue import QUEUED

FIXTURES = Path(__file__).parent / "fixtures"


def _recorded(name: str) -> Queue:
    read = QUEUED.model_validate_json((FIXTURES / name).read_text()).data
    assert read is not None
    return read.queue()


def test_a_lane_starts_from_the_newest_entry_with_its_queue_branch() -> None:
    assert answered(_recorded("merge-queue.json")) == (
        "gh-readonly-queue/main/pr-486-df2e1ececb057e334ef1efc2e0329dd721a5c606\n",
        0,
    )


def test_a_lane_starts_from_the_newest_entry_once_its_branch_exists() -> None:
    queue = _recorded("merge-queue.json")
    refs = FrozenList((*queue.refs, "main/pr-503-0a1b"))
    assert answered(Queue(queue.default, queue.entries, refs)) == (
        "gh-readonly-queue/main/pr-503-0a1b\n",
        0,
    )


def test_a_project_without_a_queue_starts_from_the_default_branch() -> None:
    assert answered(_recorded("merge-queue-empty.json")) == ("main\n", 0)


def test_a_queue_without_branches_leaves_the_default_branch() -> None:
    queue = _recorded("merge-queue.json")
    assert answered(Queue(queue.default, queue.entries, FrozenList())) == (
        "main\n",
        0,
    )


def test_an_unread_queue_is_refused() -> None:
    assert answered(Refused("merge queue: denied")) == (
        "home: merge queue: denied\n",
        1,
    )


def test_lane_base_takes_only_a_project() -> None:
    assert base_requested(["lane", "base", "standards"]) == "standards"
    assert base_requested(["lane", "base", "standards", "a"]) is None
