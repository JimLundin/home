from datetime import UTC, datetime

from ordered import FrozenList

from home.core.github.access import Repositories
from home.core.github.mapping.read import Reading
from home.core.stats.issues import (
    Change,
    Event,
    EventIssue,
    IssueType,
    Item,
    ItemField,
    ItemIssue,
    Option,
    OptionName,
    changes,
    cursor,
    items_filter,
    observed,
)
from tests.github_mapping import HERE, configured, flow_of, ids


def _at(minute: int) -> datetime:
    return datetime(2026, 12, 1, 10, minute, tzinfo=UTC)


def _reading() -> Reading:
    flow = flow_of()
    return Reading(flow, configured(flow), ids(), Repositories(), HERE)


def _event(
    name: str, number: int, minute: int, typed: str | None = None
) -> Event:
    return Event(
        name,
        _at(minute),
        EventIssue(number),
        IssueType(typed) if typed is not None else None,
    )


def _field(name: str, value: str) -> ItemField:
    return ItemField(name, Option(OptionName(value)))


EVENTS = (
    _event("issue_type_added", 1, 1, "Spec"),
    _event("project_v2_item_status_changed", 1, 2),
    _event("closed", 2, 3),
    _event("issue_type_removed", 2, 4),
    _event("labeled", 1, 5),
    Event("closed", _at(6), EventIssue(3, pull_request={"url": "pr"})),
)

ITEMS = (
    Item(
        _at(7),
        ItemIssue(1, "One", "open", None, IssueType("Spec")),
        (_field("Status", "review"), _field("Stage", "spec")),
    ),
    Item(_at(8), ItemIssue(2, "Two", "closed", "completed")),
)


def test_each_change_of_kind_status_and_stage_is_kept_once_in_time_order() -> (
    None
):
    seen = observed(_reading(), EVENTS, ITEMS)
    assert changes({(2, "kind"): "bug", (1, "stage"): "shape"}, seen) == (
        Change(1, "kind", "spec", _at(1)),
        Change(1, "status", "review", _at(2)),
        Change(2, "status", "done", _at(3)),
        Change(2, "kind", "task", _at(4)),
        Change(1, "stage", "spec", _at(7)),
    )


def test_a_value_already_held_is_no_change() -> None:
    seen = observed(_reading(), (), ITEMS[:1])
    held = {(1, "kind"): "spec", (1, "status"): "review", (1, "stage"): "spec"}
    assert changes(held, seen) == FrozenList[Change]()


def test_the_cursor_moves_to_the_latest_time_seen() -> None:
    assert cursor(None, EVENTS, ITEMS) == _at(8)
    assert cursor(_at(9), (), ()) == _at(9)
    assert cursor(None, (), ()) is None


def test_board_items_are_asked_for_by_repository_and_day_updated() -> None:
    assert items_filter("owner/work", None) == "is:issue repo:owner/work"
    assert items_filter("owner/work", _at(3)) == (
        "is:issue repo:owner/work updated:>=2026-12-01"
    )
