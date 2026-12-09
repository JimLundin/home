import json
from dataclasses import dataclass
lazy from collections.abc import Mapping

from ordered import FrozenList

from home.core.github.access import AccessError, Repository
from home.core.issue.comment import SendInvalid, SendRejected, SendUnknown
from home.core.issue.tracking import ReadFailure
from home.core.milestone.root import (
    Milestone,
    Record,
    State,
    closed,
    due_parse,
    named,
    opened,
)
from home.core.refusal import Refused
from home.shell.github import milestones
from home.shell.github.client import Client, Response
from tests.fake_transport import reply

WORK = Repository("owner", "work")

LISTING = "GET /repos/owner/work/milestones"

ISSUE = "/repos/owner/work/issues/146"

UNKNOWN_STATE = (
    'GitHub\'s milestones: milestone "1. Tables" has the unknown state "paused"'
)


@dataclass(frozen=True, slots=True)
class Bodied:
    replies: Mapping[str, Response | AccessError]

    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        body: str | None,
    ) -> Response | AccessError:
        page = query.get("page")
        key = " ".join(
            part
            for part in (
                f"{method} {route}",
                f"#{page}" if page is not None else None,
                body,
            )
            if part is not None
        )
        return self.replies.get(key, reply(404, '{"message":"unscripted"}'))

    def graphql(self, _payload: str) -> Response | AccessError:
        return self.replies.get("graphql", AccessError.REQUEST_FAILED)


def _client(replies: Mapping[str, Response | AccessError]) -> Client:
    return Client(WORK, Bodied(replies))


def _native(
    number: int, title: str, **changes: str | None
) -> dict[str, object]:
    return {
        "number": number,
        "state": "open",
        "title": title,
        "description": None,
        "due_on": None,
        **changes,
    }


def _held() -> str:
    return json.dumps([
        _native(2, "2. Loading", state="closed"),
        _native(3, "3. Owned playable slice", due_on="2026-12-01T08:00:00Z"),
        _native(1, "1. Tables", description="Read the game's tables\n"),
    ])


def _listing(page: str, body: str, **headers: str) -> Mapping[str, Response]:
    return {f"{LISTING} #{page}": reply(200, body, **headers)}


def _held_records() -> FrozenList[Record]:
    found = milestones.listed(_client(_listing("1", _held())))
    assert not isinstance(found, Refused)
    return found


def test_milestone_list_reads_each_native_milestone_with_its_title_due_date_state_and_description() -> (
    None
):
    assert _held_records() == FrozenList((
        Record("2", Milestone("2. Loading", None, State.CLOSED, "")),
        Record(
            "3",
            Milestone(
                "3. Owned playable slice",
                due_parse("2026-12-01"),
                State.OPEN,
                "",
            ),
        ),
        Record(
            "1",
            Milestone("1. Tables", None, State.OPEN, "Read the game's tables"),
        ),
    ))


def test_milestone_list_follows_every_page() -> None:
    second = json.dumps([_native(4, "4. Beta")])
    replies = {
        **_listing(
            "1", _held(), link='<https://api.github.com/next>; rel="next"'
        ),
        **_listing("2", second),
    }
    found = milestones.listed(_client(replies))
    assert isinstance(found, FrozenList)
    assert len(found) == 4


def test_milestone_list_names_the_failure_of_the_read() -> None:
    found = milestones.listed(
        _client({f"{LISTING} #1": reply(403, '{"message":"no"}')})
    )
    assert found == Refused(
        f"GitHub's milestones: {ReadFailure.PERMISSION_DENIED}"
    )


def test_milestone_list_refuses_an_unknown_state() -> None:
    body = json.dumps([_native(1, "1. Tables", state="paused")])
    found = milestones.listed(_client(_listing("1", body)))
    assert found == Refused(UNKNOWN_STATE)


def test_setting_a_spec_s_milestone_sets_the_spec_s_native_milestone() -> None:
    replies = {
        **_listing("1", _held()),
        f'PATCH {ISSUE} {{"milestone":1}}': reply(200, "{}"),
    }
    assert milestones.set_milestone(_client(replies), 146, "1. Tables") is None


def test_moving_a_spec_to_another_milestone_moves_its_native_milestone() -> (
    None
):
    replies = {
        **_listing("1", _held()),
        f'PATCH {ISSUE} {{"milestone":3}}': reply(200, "{}"),
    }
    assert (
        milestones.set_milestone(
            _client(replies), 146, "3. Owned playable slice"
        )
        is None
    )


def test_clearing_a_spec_s_milestone_clears_the_spec_s_native_milestone() -> (
    None
):
    replies = {f'PATCH {ISSUE} {{"milestone":null}}': reply(200, "{}")}
    assert milestones.set_milestone(_client(replies), 146, None) is None


def test_a_milestone_that_does_not_exist_is_invalid() -> None:
    failure = milestones.set_milestone(
        _client(_listing("1", _held())), 146, "9. Missing"
    )
    assert failure == SendInvalid()


def test_a_failed_milestone_list_rejects_the_assignment() -> None:
    replies = {f"{LISTING} #1": reply(403, '{"message":"no"}')}
    failure = milestones.set_milestone(_client(replies), 146, "1. Tables")
    assert failure == SendRejected(ReadFailure.PERMISSION_DENIED)


def test_a_rejected_assignment_is_reported() -> None:
    replies = {
        **_listing("1", _held()),
        f'PATCH {ISSUE} {{"milestone":1}}': reply(403, '{"message":"no"}'),
    }
    failure = milestones.set_milestone(_client(replies), 146, "1. Tables")
    assert failure == SendRejected(ReadFailure.PERMISSION_DENIED)


def test_an_assignment_that_never_answers_is_unknown() -> None:
    replies = {
        **_listing("1", _held()),
        f'PATCH {ISSUE} {{"milestone":1}}': AccessError.REQUEST_FAILED,
    }
    failure = milestones.set_milestone(_client(replies), 146, "1. Tables")
    assert failure == SendUnknown()


def test_milestone_close_closes_the_native_milestone() -> None:
    found = named("work", _held_records(), "3. Owned playable slice")
    assert not isinstance(found, Refused)
    closing = closed(found)
    assert not isinstance(closing, Refused)
    assert closing.milestone.state is State.CLOSED
    body = '{"title":"3. Owned playable slice","state":"closed","description":"","due_on":"2026-12-01T00:00:00Z"}'
    replies = {f"PATCH /repos/owner/work/milestones/3 {body}": reply(200, "{}")}
    assert milestones.save(_client(replies), closing) is None


def test_a_saved_milestone_names_the_failure() -> None:
    record = Record("3", Milestone("x", None, State.OPEN, ""))
    failed = milestones.save(_client({}), record)
    assert failed == Refused(
        f"GitHub's milestones: the tracker rejected the write: {ReadFailure.UNAVAILABLE}"
    )


def test_a_milestone_without_a_due_date_is_saved_without_one() -> None:
    record = Record("3", Milestone("x", None, State.CLOSED, ""))
    body = '{"title":"x","state":"closed","description":""}'
    replies = {f"PATCH /repos/owner/work/milestones/3 {body}": reply(200, "{}")}
    assert milestones.save(_client(replies), record) is None


def test_milestone_new_opens_a_native_milestone() -> None:
    milestone = opened(
        "work", FrozenList(), "4. Beta", due_parse("2027-01-15"), "Ship it\n"
    )
    assert not isinstance(milestone, Refused)
    body = '{"title":"4. Beta","state":"open","description":"Ship it","due_on":"2027-01-15T00:00:00Z"}'
    answer = json.dumps(
        _native(
            4, "4. Beta", description="Ship it", due_on="2027-01-15T00:00:00Z"
        )
    )
    replies = {f"POST /repos/owner/work/milestones {body}": reply(201, answer)}
    assert milestones.open_milestone(_client(replies), milestone) == Record(
        "4", milestone
    )


def test_opening_a_milestone_with_an_unreadable_answer_is_refused() -> None:
    milestone = Milestone("4. Beta", None, State.OPEN, "")
    body = '{"title":"4. Beta","state":"open","description":""}'
    replies = {f"POST /repos/owner/work/milestones {body}": reply(201, "[]")}
    assert milestones.open_milestone(_client(replies), milestone) == Refused(
        f"GitHub's milestones: {ReadFailure.INVALID_RESPONSE}"
    )


def test_opening_a_milestone_names_a_rejected_request() -> None:
    milestone = Milestone("4. Beta", None, State.OPEN, "")
    assert milestones.open_milestone(_client({}), milestone) == Refused(
        f"GitHub's milestones: the tracker rejected the write: {ReadFailure.UNAVAILABLE}"
    )


def test_opening_a_milestone_github_finds_invalid_says_what_github_said() -> (
    None
):
    milestone = Milestone("4. Beta", None, State.OPEN, "")
    body = '{"title":"4. Beta","state":"open","description":""}'
    invalid = json.dumps({
        "message": "Validation Failed",
        "errors": [
            {
                "resource": "Milestone",
                "code": "custom",
                "field": "due_on",
                "message": "For 'properties/due_on', nil is not a string.",
            }
        ],
    })
    replies = {f"POST /repos/owner/work/milestones {body}": reply(422, invalid)}
    said = "Validation Failed: For 'properties/due_on', nil is not a string."
    assert milestones.open_milestone(_client(replies), milestone) == Refused(
        f"GitHub's milestones: the tracker found the write invalid: {said}"
    )


def test_opening_a_milestone_refuses_a_native_answer_it_cannot_record() -> None:
    milestone = Milestone("1. Tables", None, State.OPEN, "")
    body = '{"title":"1. Tables","state":"open","description":""}'
    answer = json.dumps(_native(1, "1. Tables", state="paused"))
    replies = {f"POST /repos/owner/work/milestones {body}": reply(201, answer)}
    assert milestones.open_milestone(_client(replies), milestone) == Refused(
        UNKNOWN_STATE
    )
