from ordered import FrozenList

from home.core.github.access import AccessError
from home.core.issue.comment import SendInvalid, SendRejected, SendUnknown
from home.core.issue.native import IssueCreate
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.shell.github import opening
from home.shell.github.issues import ISSUE as RETURNED
from tests.fake_transport import reply
from tests.shell_tracker import API, GRAPHQL, Write, issue, one, tracker, writes

OPEN = "/repos/owner/work/issues"

TYPES = one({
    "data": {
        "repository": {
            "issueTypes": {"nodes": [{"name": "Task"}, {"name": "Spec"}]}
        }
    }
})


def _create(kind: str | None) -> IssueCreate:
    return IssueCreate("Opened by home", "## What\n", FrozenList(["bug"]), kind)


def test_opening_an_issue_sends_one_create_and_names_the_issue_made() -> None:
    subject, transport = tracker({
        GRAPHQL: [TYPES],
        f"POST {OPEN}": [one(issue(147), 201)],
    })
    assert opening.open_issue(subject, _create("task")) == IssueId("147")
    body = '{"title":"Opened by home","body":"## What\\n","labels":["bug"],"type":"Task"}'
    assert writes(transport) == [Write("POST", OPEN, body)]


def test_an_issue_without_a_type_sends_a_null_type() -> None:
    subject, transport = tracker({f"POST {OPEN}": [one(issue(147), 201)]})
    assert opening.open_issue(subject, _create(None)) == IssueId("147")
    body = '{"title":"Opened by home","body":"## What\\n","labels":["bug"],"type":null}'
    assert writes(transport) == [Write("POST", OPEN, body)]


def test_a_type_the_repository_lacks_sends_nothing() -> None:
    subject, transport = tracker({GRAPHQL: [TYPES]})
    assert opening.open_issue(subject, _create("bug")) == SendInvalid()
    assert writes(transport) == []


def test_types_that_cannot_be_read_reject_the_create() -> None:
    subject, _ = tracker({GRAPHQL: [AccessError.PERMISSION_DENIED]})
    assert opening.open_issue(subject, _create("task")) == SendRejected(
        ReadFailure.PERMISSION_DENIED
    )


def test_a_create_github_refuses_is_invalid_or_rejected_or_unknown() -> None:
    subject, _ = tracker({
        f"POST {OPEN}": [
            reply(422, '{"message":"Validation Failed"}'),
            reply(403, "{}"),
            reply(502, "{}"),
        ]
    })
    assert opening.open_issue(subject, _create(None)) == SendInvalid()
    assert opening.open_issue(subject, _create(None)) == SendRejected(
        ReadFailure.PERMISSION_DENIED
    )
    assert opening.open_issue(subject, _create(None)) == SendUnknown()


def test_a_reply_that_cannot_be_read_back_leaves_the_outcome_unknown() -> None:
    elsewhere = issue(147, repository_url=f"{API}/repos/owner/other")
    subject, _ = tracker({
        f"POST {OPEN}": [reply(201, "not json"), one(elsewhere, 201)]
    })
    assert opening.open_issue(subject, _create(None)) == SendUnknown()
    assert opening.open_issue(subject, _create(None)) == SendUnknown()


def test_an_issue_is_identified_by_its_number_in_this_repository() -> None:
    subject, _ = tracker({})
    made = RETURNED.validate_python(issue(147))
    assert opening.identified(subject, made) == IssueId("147")
    other = RETURNED.validate_python(
        issue(147, url=f"{API}/repos/owner/work/issues/148")
    )
    assert opening.identified(subject, other) is ReadFailure.IDENTITY_CONFLICT
