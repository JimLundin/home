import json
from dataclasses import dataclass
lazy from collections.abc import Mapping, Sequence

from home.core.github.access import (
    AccessError,
    Repositories,
    Repository,
    TokenKind,
)
from home.core.github.mapping.read import Reading
from home.shell.github.client import Client, Response
from home.shell.github.issues import Tracker
from tests.fake_transport import reply
from tests.github_mapping import HERE, OTHER, configured, flow_of, ids
from tests.scripted_transport import ScriptedTransport, scripted

API = "https://api.github.com"

WORK = Repository("owner", "work")

STANDARDS = Repository("owner", "standards")

BOARD = "PVT_work"

GRAPHQL = "graphql"

ISSUE = "/repos/owner/work/issues/146"

PROSE = "Visible human text"


@dataclass(frozen=True, slots=True)
class Write:
    method: str
    route: str
    body: str | None


def issue(number: int, **extra: object) -> dict[str, object]:
    return {
        "id": 9000 + number,
        "node_id": f"I_{number}",
        "url": f"{API}/repos/owner/work/issues/{number}",
        "repository_url": f"{API}/repos/owner/work",
        "number": number,
        "state": "open",
        "title": "Native issue",
        "body": PROSE,
        "labels": [],
        "created_at": "2026-01-01T12:00:00Z",
        "parent_issue_url": None,
        "issue_dependencies_summary": {
            "total_blocked_by": 0,
            "total_blocking": 0,
        },
        **extra,
    }


def one(body: object, status: int = 200, **headers: str) -> Response:
    return reply(status, json.dumps(body), **headers)


def off_board() -> Response:
    nodes = ({"projectItems": {"nodes": ()}},)
    return one({"data": {"nodes": nodes}})


def tracker(
    script: Mapping[str, Sequence[Response | AccessError]],
    *,
    tracked: bool = True,
) -> tuple[Tracker, ScriptedTransport]:
    transport = scripted(script)
    flow = flow_of()
    repositories = Repositories().with_(HERE, WORK)
    if tracked:
        repositories = repositories.with_(OTHER, STANDARDS)
    reading = Reading(flow, configured(flow), ids(), repositories, HERE)
    return (
        Tracker(
            Client(WORK, transport, TokenKind.FINE_GRAINED, writes=True),
            Client(WORK, transport, TokenKind.CLASSIC, writes=True),
            BOARD,
            reading,
        ),
        transport,
    )


def writes(transport: ScriptedTransport) -> list[Write]:
    return [
        Write(sent.method, sent.route, sent.body)
        for sent in transport.requests
        if sent.method != "GET" and sent.route != "/graphql"
    ]
