from ordered import FrozenList, FrozenOrderedDict

from home.core.clock import UnixMillis
from home.core.flow.graph import Problem
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import Issue
from home.core.issue.observation import (
    Deleted,
    Invalid,
    Locator,
    Observation,
    Unavailable,
    Unreadable,
    Valid,
    observation,
    observation_invalid,
    observation_mapped,
)
from home.core.issue_ids import IssueId
from home.core.refusal import Refused

PROJECT = ProjectId("7r5n23")

TEXT = (
    "\nPlain words.\n\n## Why\n\nBecause.\n\n## Checklist\n\n"
    "- [x] done thing\n- [ ] open thing\n\n## Notes\n\n"
    "- 2024-01-01T00:00:00Z someone note: hello\n"
)


def blank() -> Issue:
    return Issue(
        IssueId("a"),
        PROJECT,
        UnixMillis(5),
        "Title",
        "task",
        "open",
        None,
        FrozenOrderedDict(),
        FrozenOrderedDict(),
        "stale",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
        FrozenList(),
    )


def unreadable(reason: str) -> Unreadable:
    return Unreadable(IssueId("b"), PROJECT, None, None, UnixMillis(9), reason)


def test_a_mapped_observation_takes_its_text_from_the_body() -> None:
    body = body_of(TEXT)
    seen = observation_mapped(blank(), body)
    issue = seen.issue()
    assert issue is not None
    assert issue.body == body.body_text()
    assert issue.sections == body.sections()
    assert issue.checklist == body.checklist()
    assert issue.log == FrozenList()
    assert seen.body() == body
    assert seen.locator is None
    assert seen.revision is None
    assert seen.findings == FrozenList()
    assert seen.flow_findings == FrozenList()


def test_an_observation_of_a_file_also_reads_the_log_from_the_body() -> None:
    body = body_of(TEXT)
    issue = observation(blank(), body).issue()
    assert issue is not None
    assert issue.log == body.log()
    assert len(issue.log) == 1
    assert len(body.checklist()) == 2


def test_a_valid_observation_is_editable_and_names_its_issue() -> None:
    seen = observation_mapped(blank(), body_of(TEXT))
    assert seen.id() == IssueId("a")
    assert seen.project() == PROJECT
    assert seen.created() == UnixMillis(5)
    assert seen.problem() is None
    assert seen.editable() == (seen.issue(), seen.body())


def test_an_invalid_observation_refuses_edits_with_its_reason() -> None:
    seen = observation_invalid(unreadable("no title"))
    assert isinstance(seen.state, Invalid)
    assert seen.id() == IssueId("b")
    assert seen.project() == PROJECT
    assert seen.created() == UnixMillis(9)
    assert seen.issue() is None
    assert seen.body() is None
    assert seen.editable() == Refused("no title")
    assert seen.problem() == Problem(PROJECT, "b", None, "no title")


def test_unavailable_and_deleted_observations_refuse_edits_too() -> None:
    record = unreadable("gone")
    for state in (Unavailable(record), Deleted(record)):
        seen = Observation(state)
        assert seen.id() == IssueId("b")
        assert seen.project() == PROJECT
        assert seen.created() == UnixMillis(9)
        assert seen.editable() == Refused("gone")
        assert seen.problem() == Problem(PROJECT, "b", None, "gone")


def test_a_valid_state_holds_the_issue_and_its_body() -> None:
    body = body_of(TEXT)
    assert Observation(Valid(blank(), body)).body() == body


def test_a_locator_defaults_to_no_addresses() -> None:
    assert Locator("owner/repo", None).addresses == FrozenOrderedDict()
