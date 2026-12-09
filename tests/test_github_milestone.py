from datetime import date

import pytest
from pydantic import ValidationError

from home.core.github.access import Repository
from home.core.github.milestone import (
    Assign,
    Native,
    Write,
    numbered,
    record,
    route,
    write,
    written,
)
from home.core.milestone.root import Milestone, Record, State
from home.core.refusal import Refused


def _native(
    state: str = "open",
    description: str | None = None,
    due_on: str | None = None,
) -> Native:
    return Native(
        number=7,
        title="Beta",
        state=state,
        description=description,
        due_on=due_on,
    )


def test_the_milestones_route_names_the_repository() -> None:
    assert route(Repository("owner", "work")) == (
        "/repos/owner/work/milestones"
    )


def test_a_native_milestone_reads_as_a_record_keyed_by_its_number() -> None:
    assert record(
        _native("closed", "  Words \n", "2030-01-02T00:00:00Z")
    ) == Record("7", Milestone("Beta", date(2030, 1, 2), State.CLOSED, "Words"))


def test_a_native_milestone_without_a_description_or_due_date_reads_empty() -> (
    None
):
    assert record(_native()) == Record(
        "7", Milestone("Beta", None, State.OPEN, "")
    )


def test_an_unknown_state_is_refused_naming_it() -> None:
    assert record(_native("draft")) == Refused(
        'milestone "Beta" has the unknown state "draft"'
    )


def test_a_due_date_that_isnt_a_date_is_refused_naming_it() -> None:
    assert record(_native(due_on="soon")) == Refused(
        'milestone "Beta" is due on "soon", which isn\'t a date'
    )
    assert record(_native(due_on="2030-02-31T00:00:00Z")) == Refused(
        'milestone "Beta" is due on "2030-02-31T00:00:00Z", which isn\'t a date'
    )


def test_a_milestone_is_written_with_its_state_and_midnight_due_date() -> None:
    assert write(
        Milestone("Beta", date(2030, 1, 2), State.CLOSED, "Words")
    ) == Write(
        title="Beta",
        state="closed",
        description="Words",
        due_on="2030-01-02T00:00:00Z",
    )
    assert write(Milestone("Beta", None, State.OPEN, "")) == Write(
        title="Beta", state="open", description="", due_on=None
    )


def test_a_milestone_is_written_without_a_due_date_when_it_has_none() -> None:
    assert written(Milestone("Beta", None, State.OPEN, "")) == (
        '{"title":"Beta","state":"open","description":""}'
    )
    assert written(Milestone("Beta", date(2030, 1, 2), State.OPEN, "")) == (
        '{"title":"Beta","state":"open","description":"",'
        '"due_on":"2030-01-02T00:00:00Z"}'
    )


def test_an_assignment_serialises_a_cleared_milestone_as_null() -> None:
    assert Assign(milestone=None).model_dump_json() == '{"milestone":null}'
    assert Assign(milestone=3).model_dump_json() == '{"milestone":3}'


def test_a_native_milestone_decodes_ignoring_the_fields_it_doesnt_use() -> None:
    decoded = Native.model_validate_json(
        '{"number":3,"title":"Beta","state":"open","id":9}'
    )
    assert decoded == Native(number=3, title="Beta", state="open")


def test_a_milestone_is_numbered_by_its_title() -> None:
    held = [_native(), Native(number=8, title="Gamma", state="open")]
    assert numbered(held, "Gamma") == 8
    assert numbered(held, "Delta") is None


def test_a_milestone_number_must_be_an_unsigned_integer() -> None:
    for bad in ('"3"', "-3", "3.0", "18446744073709551616"):
        with pytest.raises(ValidationError):
            _ = Native.model_validate_json(
                f'{{"number":{bad},"title":"t","state":"open"}}'
            )
