import pytest
from ordered import FrozenList

from home.core.github.access import AccessError
from home.core.issue.comment import SendInvalid, SendRejected, SendUnknown
from home.core.issue.native import (
    AddLabel,
    Board,
    Close,
    IssueType,
    IssueWrite,
    Milestone,
    NativeIssue,
    RemoveLabel,
    Reopen,
)
from home.core.issue.native import Body as BodyWrite
from home.core.issue.native import Title as TitleWrite
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.shell.github import edits
from tests.fake_transport import reply
from tests.shell_tracker import (
    API,
    GRAPHQL,
    ISSUE,
    Write,
    issue,
    off_board,
    one,
    tracker,
    writes,
)

LABELS = f"{ISSUE}/labels"

TYPES = one({
    "data": {
        "repository": {
            "issueTypes": {"nodes": [{"name": "Task"}, {"name": "Spec"}]}
        }
    }
})

SEEN = IssueId("146")


def test_a_label_write_posts_the_label() -> None:
    subject, transport = tracker({f"POST {LABELS}": [one([])]})
    assert edits.apply(subject, SEEN, AddLabel("triage")) is None
    assert writes(transport) == [Write("POST", LABELS, '{"labels":["triage"]}')]


def test_a_label_removal_percent_encodes_everything_but_letters_and_digits() -> (
    None
):
    route = f"{LABELS}/needs%20triage%2Fnow%C3%A9"
    subject, transport = tracker({f"DELETE {route}": [one([])]})
    assert edits.apply(subject, SEEN, RemoveLabel("needs triage/nowé")) is None
    assert writes(transport) == [Write("DELETE", route, None)]


@pytest.mark.parametrize(
    ("write", "body"),
    [
        (TitleWrite("old", "New title"), '{"title":"New title"}'),
        (BodyWrite("old", "New words"), '{"body":"New words"}'),
        (
            Close("completed", None),
            '{"state":"closed","state_reason":"completed"}',
        ),
        (Reopen(None), '{"state":"open"}'),
    ],
)
def test_a_native_edit_patches_the_issue(write: IssueWrite, body: str) -> None:
    subject, transport = tracker({f"PATCH {ISSUE}": [one({})]})
    assert edits.apply(subject, SEEN, write) is None
    assert writes(transport) == [Write("PATCH", ISSUE, body)]


def test_an_issue_type_is_resolved_against_the_repository_s_types() -> None:
    subject, transport = tracker({
        GRAPHQL: [TYPES],
        f"PATCH {ISSUE}": [one({})],
    })
    assert edits.apply(subject, SEEN, IssueType(None, "spec")) is None
    assert writes(transport) == [Write("PATCH", ISSUE, '{"type":"Spec"}')]


def test_an_issue_type_the_repository_lacks_is_invalid() -> None:
    subject, transport = tracker({GRAPHQL: [TYPES]})
    assert edits.apply(subject, SEEN, IssueType(None, "bug")) == SendInvalid()
    assert writes(transport) == []


def test_issue_types_that_cannot_be_read_reject_the_write() -> None:
    subject, _ = tracker({GRAPHQL: [AccessError.PERMISSION_DENIED]})
    assert edits.issue_type(subject, "task") == SendRejected(
        ReadFailure.PERMISSION_DENIED
    )


def test_a_milestone_write_clears_the_native_milestone() -> None:
    subject, transport = tracker({f"PATCH {ISSUE}": [one({})]})
    assert edits.apply(subject, SEEN, Milestone("1. Tables", None)) is None
    assert writes(transport) == [Write("PATCH", ISSUE, '{"milestone":null}')]


def test_a_board_write_that_cannot_reach_the_board_is_unknown() -> None:
    subject, _ = tracker({GRAPHQL: [AccessError.REQUEST_FAILED]})
    assert edits.apply(subject, SEEN, Board("Stage", None, "spec")) == (
        SendUnknown()
    )


def test_an_id_that_names_no_number_is_rejected() -> None:
    subject, transport = tracker({})
    assert edits.apply(
        subject, IssueId("draft"), AddLabel("x")
    ) == SendRejected(ReadFailure.INVALID_RESPONSE)
    assert transport.requests == []


def test_a_write_github_finds_invalid_or_cannot_confirm_says_so() -> None:
    invalid = reply(422, '{"message":"Validation Failed"}')
    subject, _ = tracker({
        f"PATCH {ISSUE}": [invalid, reply(500, "{}"), reply(403, "{}")]
    })
    write = TitleWrite("old", "new")
    assert edits.apply(subject, SEEN, write) == SendInvalid()
    assert edits.apply(subject, SEEN, write) == SendUnknown()
    assert edits.apply(subject, SEEN, write) == SendRejected(
        ReadFailure.PERMISSION_DENIED
    )


def test_a_native_issue_carries_its_text_labels_state_and_board() -> None:
    held = one({
        "data": {
            "nodes": [
                {
                    "projectItems": {
                        "nodes": [
                            {
                                "project": {"id": "PVT_work"},
                                "fieldValues": {
                                    "nodes": [
                                        {
                                            "name": "Spec",
                                            "updatedAt": "2026-11-01T10:00:00Z",
                                            "field": {"name": "Stage"},
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                }
            ]
        }
    })
    found = issue(
        146,
        labels=[{"name": "bug"}],
        state="closed",
        state_reason="completed",
        type={"name": "Task"},
        milestone={"title": "1. Tables"},
    )
    subject, _ = tracker({f"GET {ISSUE}": [one(found)], GRAPHQL: [held]})
    native = edits.native_issue(subject, SEEN)
    assert isinstance(native, NativeIssue)
    assert native.title == "Native issue"
    assert native.issue_type == "Task"
    assert native.labels == FrozenList(["bug"])
    assert not native.open
    assert native.reason == "completed"
    assert native.milestone == "1. Tables"


def test_a_native_issue_is_never_followed_through_a_redirect() -> None:
    moved = reply(301, "{}", location=f"{API}/repositories/88/issues/146")
    subject, _ = tracker({f"GET {ISSUE}": [moved]})
    assert edits.native_issue(subject, SEEN) is ReadFailure.IDENTITY_CONFLICT


def test_a_deleted_issue_has_no_native_form() -> None:
    subject, _ = tracker({f"GET {ISSUE}": [reply(410, "{}")]})
    assert edits.native_issue(subject, SEEN) is ReadFailure.DELETED


def test_a_pull_request_or_another_number_is_not_the_issue() -> None:
    pull = issue(146, pull_request={"url": f"{API}/pulls/146"})
    subject, _ = tracker({
        f"GET {ISSUE}": [one(pull), one(issue(147))],
        GRAPHQL: [off_board()],
    })
    assert edits.native_issue(subject, SEEN) is ReadFailure.UNAVAILABLE
    assert edits.native_issue(subject, SEEN) is ReadFailure.IDENTITY_CONFLICT


def test_an_issue_of_another_repository_is_a_conflict() -> None:
    elsewhere = issue(146, repository_url=f"{API}/repos/owner/other")
    subject, _ = tracker({f"GET {ISSUE}": [one(elsewhere)]})
    assert edits.native_issue(subject, SEEN) is ReadFailure.IDENTITY_CONFLICT


def test_a_native_issue_names_failures_of_the_read_and_the_board() -> None:
    subject, _ = tracker({
        f"GET {ISSUE}": [one(issue(146)), reply(404, "{}")],
        GRAPHQL: [AccessError.RATE_LIMITED],
    })
    assert edits.native_issue(subject, SEEN) is ReadFailure.RATE_LIMITED
    assert edits.native_issue(subject, SEEN) is ReadFailure.UNAVAILABLE
    assert (
        edits.native_issue(subject, IssueId("draft"))
        is ReadFailure.INVALID_RESPONSE
    )
