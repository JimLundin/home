import json
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedSet

from home.core.canvas.root import (
    Canvas,
    CanvasFile,
    CanvasKey,
    CanvasName,
    ProseBlock,
    ProseText,
    canvas_new,
)
from home.core.canvas.stray import Held, Stray, StrayReason
from home.core.clock import UnixMillis
from home.core.github.access import AccessError, Repository, TokenKind
from home.core.github.canvas import LIMIT, Found, canvas_comment
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId
from home.core.refusal import Refused
from home.shell.github import canvases
from home.shell.github.client import Client, Response
from tests.fake_transport import reply
from tests.scripted_transport import ScriptedTransport, scripted

API = "https://api.github.com"

WORK = Repository("owner", "work")

LISTED = "GET /repos/owner/work/issues/1/comments?per_page=100&page=1"

EVERY = "GET /repos/owner/work/issues/comments?per_page=100&page=1"

CREATED = "POST /repos/owner/work/issues/1/comments"

EDITED = "PATCH /repos/owner/work/issues/comments/100"

ISSUE = IssueId("1")

DESIGN = CanvasName("design")

KEY = CanvasKey(ProjectId("a1fa00"), ISSUE, DESIGN)

SIGNER = "devbox-claude"


def _drawn(text: str) -> Canvas:
    drawn = canvas_new(
        "Kept on GitHub", [ProseBlock(prose=ProseText(text=text))]
    )
    assert isinstance(drawn, Canvas)
    return drawn


def _file(text: str) -> CanvasFile:
    return CanvasFile(UnixMillis(1), SIGNER, _drawn(text))


def _body(name: CanvasName, text: str) -> str:
    body = canvas_comment(name, SIGNER, _drawn(text))
    assert isinstance(body, str)
    return body


def _comment(identifier: int, body: str, issue: int = 1) -> dict[str, object]:
    return {
        "id": identifier,
        "html_url": f"https://github.com/owner/work/issues/{issue}#issuecomment-{identifier}",
        "issue_url": f"{API}/repos/owner/work/issues/{issue}",
        "body": body,
        "user": {"login": "reader"},
        "created_at": "2026-11-01T10:00:00Z",
        "updated_at": "2026-11-02T10:00:00Z",
    }


def _listed(*items: object) -> Response:
    return reply(200, json.dumps(list(items)))


def _client(
    script: Mapping[str, Sequence[Response | AccessError]],
) -> tuple[Client, ScriptedTransport]:
    transport = scripted(script)
    return Client(WORK, transport, TokenKind.FINE_GRAINED), transport


def _held(found: Held[Found] | Refused) -> Held[Found]:
    assert isinstance(found, Held)
    return found


def _writes(transport: ScriptedTransport) -> list[tuple[str, str]]:
    return [
        (sent.method, sent.route)
        for sent in transport.requests
        if sent.method != "GET"
    ]


def test_found_reads_the_canvases_of_one_issue() -> None:
    client, _ = _client({
        LISTED: [
            _listed(
                _comment(100, _body(DESIGN, "Fine.")),
                _comment(101, "A person's note"),
            )
        ]
    })
    held = _held(canvases.found(client, ISSUE))
    assert len(held.canvases) == 1
    assert held.strays == FrozenList()


def test_found_reports_a_comment_whose_name_does_not_parse_as_a_stray() -> None:
    unnamed = _body(DESIGN, "Fine.").replace(
        "name: design", "name: Design Tree"
    )
    client, _ = _client({LISTED: [_listed(_comment(100, unnamed))]})
    held = _held(canvases.found(client, ISSUE))
    assert held.canvases == FrozenList()
    assert held.strays == FrozenList((
        Stray(
            "https://github.com/owner/work/issues/1#issuecomment-100",
            StrayReason.UNNAMED,
        ),
    ))


def test_a_second_comment_holding_the_same_canvas_is_a_stray() -> None:
    body = _body(DESIGN, "Fine.")
    client, _ = _client({
        LISTED: [_listed(_comment(100, body), _comment(101, body))]
    })
    held = _held(canvases.found(client, ISSUE))
    assert len(held.canvases) == 1
    assert [each.reason for each in held.strays] == [StrayReason.REPEATED]


def test_found_refuses_when_the_comments_cannot_be_read() -> None:
    client, _ = _client({LISTED: [AccessError.RATE_LIMITED]})
    assert canvases.found(client, ISSUE) == Refused(
        "GitHub's canvases: tracker rate limited the request"
    )


def test_every_keeps_the_canvases_of_listed_issues_only() -> None:
    body = _body(DESIGN, "Fine.")
    client, _ = _client({
        EVERY: [
            _listed(
                _comment(100, body, 1),
                _comment(101, body, 2),
                _comment(102, "A person's note", 1),
            )
        ]
    })
    held = _held(canvases.every(client, FrozenOrderedSet((ISSUE,))))
    assert len(held.canvases) == 1


def test_every_refuses_when_the_listing_fails() -> None:
    client, _ = _client({EVERY: [AccessError.RATE_LIMITED]})
    assert isinstance(
        canvases.every(client, FrozenOrderedSet((ISSUE,))), Refused
    )


def test_a_put_creates_a_comment_and_the_next_put_edits_it() -> None:
    made = _comment(100, _body(DESIGN, "The first draft."))
    client, transport = _client({
        LISTED: [_listed(), _listed(made)],
        CREATED: [reply(201, json.dumps(made))],
        EDITED: [reply(200, json.dumps(made))],
    })
    assert canvases.put(client, KEY, _file("The first draft.")) is None
    assert canvases.put(client, KEY, _file("The second draft.")) is None
    assert _writes(transport) == [
        ("POST", "/repos/owner/work/issues/1/comments"),
        ("PATCH", "/repos/owner/work/issues/comments/100"),
    ]
    first, second = (
        sent.body for sent in transport.requests if sent.method != "GET"
    )
    assert first is not None
    assert "# Kept on GitHub\\n\\nThe first draft." in first
    assert second is not None
    assert "The second draft." in second


def test_a_put_of_a_broken_canvas_edits_its_comment_and_creates_none() -> None:
    head, _, _ = _body(DESIGN, "Fine.").partition("<details>")
    made = _comment(100, head)
    client, transport = _client({
        LISTED: [_listed(made)],
        EDITED: [reply(200, json.dumps(made))],
    })
    assert canvases.put(client, KEY, _file("Mended.")) is None
    assert _writes(transport) == [
        ("PATCH", "/repos/owner/work/issues/comments/100")
    ]


def test_a_canvas_over_github_s_comment_limit_is_refused_and_sends_nothing() -> (
    None
):
    client, transport = _client({})
    refused = canvases.put(client, KEY, _file("word " * (LIMIT // 4)))
    assert isinstance(refused, Refused)
    assert refused.reason.startswith(
        "canvas design of a1fa00/1: its comment would be "
    )
    assert refused.reason.endswith(
        "over GitHub's limit of 65536: split the canvas"
    )
    assert transport.requests == []


def test_a_put_refuses_when_the_comments_cannot_be_read() -> None:
    client, _ = _client({LISTED: [AccessError.RATE_LIMITED]})
    assert canvases.put(client, KEY, _file("Fine.")) == Refused(
        "GitHub's canvases: tracker rate limited the request"
    )


def test_a_put_names_how_the_tracker_failed() -> None:
    client, _ = _client({
        LISTED: [_listed(), _listed(), _listed()],
        CREATED: [reply(403, "{}"), reply(422, "{}"), reply(500, "{}")],
    })
    assert [canvases.put(client, KEY, _file("Fine.")) for _ in range(3)] == [
        Refused(
            "GitHub's canvases: the tracker rejected the write: tracker denied permission"
        ),
        Refused("GitHub's canvases: the tracker found the write invalid"),
        Refused(f"GitHub's canvases: {canvases.UNKNOWN_OUTCOME}"),
    ]
