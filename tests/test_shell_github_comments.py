import json
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasName,
    ProseBlock,
    ProseText,
    canvas_name,
    canvas_new,
)
from home.core.clock import UnixMillis
from home.core.github.access import AccessError, Repository, TokenKind
from home.core.github.canvas import canvas_comment
from home.core.github.log import Posted
from home.core.issue.comment import (
    Comment,
    CommentCreate,
    CommentEdit,
    SendRejected,
    SendUnknown,
)
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.shell.github import comments
from home.shell.github.client import Client, Response
from tests.fake_transport import reply
from tests.scripted_transport import ScriptedTransport, scripted

API = "https://api.github.com"

WORK = Repository("owner", "work")

LISTED = "GET /repos/owner/work/issues/146/comments?per_page=100&page=1"

EVERY = "GET /repos/owner/work/issues/comments?per_page=100&page=1"

CREATED = "POST /repos/owner/work/issues/146/comments"

EDITED = "PATCH /repos/owner/work/issues/comments/2"

ISSUE = IssueId("146")


def _comment(
    identifier: int, body: str, updated: str, issue: int = 146
) -> dict[str, object]:
    return {
        "id": identifier,
        "html_url": f"https://github.com/owner/work/issues/{issue}#issuecomment-{identifier}",
        "issue_url": f"{API}/repos/owner/work/issues/{issue}",
        "body": body,
        "user": {"login": "reader"},
        "created_at": "2026-11-01T10:00:00Z",
        "updated_at": updated,
    }


def _human() -> dict[str, object]:
    return _comment(1, "A person's note", "2026-11-01T10:00:00Z")


def _listed(*items: object, **headers: str) -> Response:
    return reply(200, json.dumps(list(items)), **headers)


def _client(
    script: Mapping[str, Sequence[Response | AccessError]],
) -> tuple[Client, ScriptedTransport]:
    transport = scripted(script)
    return Client(WORK, transport, TokenKind.FINE_GRAINED), transport


def _bodies(transport: ScriptedTransport) -> list[str | None]:
    return [sent.body for sent in transport.requests]


def test_issue_comments_read_every_page() -> None:
    link = f'<{API}/repos/owner/work/issues/146/comments?page=2>; rel="next"'
    client, _ = _client({
        LISTED: [_listed(_human(), link=link)],
        "GET /repos/owner/work/issues/146/comments?per_page=100&page=2": [
            _listed(_comment(2, "Second", "2026-11-02T10:00:00Z"))
        ],
    })
    found = comments.issue_comments(client, ISSUE)
    assert found == FrozenList((
        Comment(
            "1",
            "https://github.com/owner/work/issues/146#issuecomment-1",
            "A person's note",
            UnixMillis(1_793_527_200_000),
            UnixMillis(1_793_527_200_000),
        ),
        Comment(
            "2",
            "https://github.com/owner/work/issues/146#issuecomment-2",
            "Second",
            UnixMillis(1_793_527_200_000),
            UnixMillis(1_793_613_600_000),
        ),
    ))


def test_a_comment_without_a_body_or_update_reads_as_empty_and_unchanged() -> (
    None
):
    bare = {**_human(), "body": None, "updated_at": None}
    client, _ = _client({LISTED: [_listed(bare)]})
    found = comments.issue_comments(client, ISSUE)
    assert found == FrozenList((
        Comment(
            "1",
            "https://github.com/owner/work/issues/146#issuecomment-1",
            "",
            UnixMillis(1_793_527_200_000),
            UnixMillis(1_793_527_200_000),
        ),
    ))


def test_posted_comments_carry_their_author() -> None:
    client, _ = _client({LISTED: [_listed(_human())]})
    assert comments.posted(client, ISSUE) == FrozenList((
        Posted("1", "reader", UnixMillis(1_793_527_200_000), "A person's note"),
    ))


def test_comments_of_an_unaddressable_issue_are_an_invalid_response() -> None:
    client, transport = _client({})
    assert (
        comments.issue_comments(client, IssueId("#146"))
        is ReadFailure.INVALID_RESPONSE
    )
    assert transport.requests == []


def test_comments_that_do_not_decode_or_cannot_be_read_fail() -> None:
    client, _ = _client({LISTED: [reply(200, '[{"id":1}]'), reply(403, "{}")]})
    assert (
        comments.issue_comments(client, ISSUE) is ReadFailure.INVALID_RESPONSE
    )
    assert comments.posted(client, ISSUE) is ReadFailure.PERMISSION_DENIED


def test_a_comment_before_the_epoch_is_an_invalid_response() -> None:
    early = {**_human(), "created_at": "1969-12-31T23:59:59Z"}
    client, _ = _client({LISTED: [_listed(early), _listed(early)]})
    assert (
        comments.issue_comments(client, ISSUE) is ReadFailure.INVALID_RESPONSE
    )
    assert comments.posted(client, ISSUE) is ReadFailure.INVALID_RESPONSE


def test_marked_comments_keep_only_canvases_with_their_issue() -> None:
    client, _ = _client({
        EVERY: [
            _listed(
                _human(),
                _comment(3, "<!-- not a canvas -->", "2026-11-01T10:00:00Z", 7),
            )
        ]
    })
    assert comments.marked_comments(client) == FrozenList()


def test_a_comment_whose_issue_cannot_be_named_fails_the_marked_listing() -> (
    None
):
    stray = {**_human(), "issue_url": f"{API}/repos/owner/work/issues/"}
    client, _ = _client({EVERY: [_listed(stray)]})
    assert comments.marked_comments(client) is ReadFailure.INVALID_RESPONSE


def test_a_failed_marked_listing_is_a_read_failure() -> None:
    client, _ = _client({EVERY: [AccessError.RATE_LIMITED]})
    assert comments.marked_comments(client) is ReadFailure.RATE_LIMITED


def test_a_create_sends_one_request_whose_body_holds_the_text() -> None:
    made = _comment(2, "The canvas", "2026-11-02T10:00:00Z")
    client, transport = _client({CREATED: [reply(201, json.dumps(made))]})
    written = comments.send(client, ISSUE, CommentCreate("The canvas"))
    assert isinstance(written, Comment)
    assert written.id == "2"
    assert [sent.method for sent in transport.requests] == ["POST"]
    assert _bodies(transport) == ['{"body":"The canvas"}']


def test_an_edit_changes_only_the_named_comment() -> None:
    edited = _comment(2, "The new canvas", "2026-11-02T10:00:00Z")
    client, transport = _client({EDITED: [_listed_one(edited)]})
    written = comments.send(client, ISSUE, CommentEdit("2", "The new canvas"))
    assert isinstance(written, Comment)
    assert (written.id, written.body) == ("2", "The new canvas")
    assert [(sent.method, sent.route) for sent in transport.requests] == [
        ("PATCH", "/repos/owner/work/issues/comments/2")
    ]
    assert _bodies(transport) == ['{"body":"The new canvas"}']


def test_an_edit_of_a_zero_padded_comment_id_patches_the_integer() -> None:
    edited = _comment(7, "x", "2026-11-02T10:00:00Z")
    client, transport = _client({
        "PATCH /repos/owner/work/issues/comments/7": [_listed_one(edited)]
    })
    written = comments.send(client, ISSUE, CommentEdit("007", "x"))
    assert isinstance(written, Comment)
    assert [sent.route for sent in transport.requests] == [
        "/repos/owner/work/issues/comments/7"
    ]


def _listed_one(body: object) -> Response:
    return reply(200, json.dumps(body))


def test_an_edit_of_a_comment_that_is_not_a_number_sends_nothing() -> None:
    client, transport = _client({})
    written = comments.send(client, ISSUE, CommentEdit("two", "x"))
    assert written == SendRejected(ReadFailure.INVALID_CONFIGURATION)
    assert transport.requests == []


def test_a_write_to_an_unaddressable_issue_is_rejected() -> None:
    client, transport = _client({})
    written = comments.send(client, IssueId("0"), CommentCreate("x"))
    assert written == SendRejected(ReadFailure.INVALID_RESPONSE)
    assert transport.requests == []


def test_a_create_whose_reply_is_lost_is_unknown() -> None:
    client, _ = _client({CREATED: [AccessError.REQUEST_FAILED]})
    assert comments.send(client, ISSUE, CommentCreate("x")) == SendUnknown()


def test_a_refused_write_is_rejected_and_an_unreadable_reply_is_unknown() -> (
    None
):
    client, _ = _client({
        CREATED: [reply(403, "{}"), reply(201, "{}"), reply(201, "not json")]
    })
    assert comments.send(client, ISSUE, CommentCreate("x")) == SendRejected(
        ReadFailure.PERMISSION_DENIED
    )
    assert comments.send(client, ISSUE, CommentCreate("x")) == SendUnknown()
    assert comments.send(client, ISSUE, CommentCreate("x")) == SendUnknown()


def test_a_comment_written_before_the_epoch_is_unknown() -> None:
    early = {**_human(), "created_at": "1969-12-31T23:59:59Z"}
    client, _ = _client({CREATED: [reply(201, json.dumps(early))]})
    assert comments.send(client, ISSUE, CommentCreate("x")) == SendUnknown()


def test_a_canvas_comment_is_found_among_the_repository_s_comments() -> None:
    built = canvas_new("Why a store", (ProseBlock(prose=ProseText(text="x")),))
    named = canvas_name("design")
    assert isinstance(built, Canvas)
    assert isinstance(named, CanvasName)
    body = canvas_comment(named, "devbox", built)
    assert isinstance(body, str)
    canvas = _comment(3, body, "2026-11-01T10:00:00Z", 7)
    client, _ = _client({EVERY: [_listed(_human(), canvas)]})
    found = comments.marked_comments(client)
    assert isinstance(found, FrozenList)
    assert [(str(item.issue), item.comment.id) for item in found] == [
        ("7", "3")
    ]
