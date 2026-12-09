import json
from dataclasses import dataclass
lazy from collections.abc import Mapping, Sequence

from home.core.github.access import AccessError, Repositories, Repository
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


def _linked(url: str) -> dict[str, object]:
    resource, _, number = url.removeprefix(f"{API}/repos/").rpartition(
        "/issues/"
    )
    return {"number": int(number), "repository": {"nameWithOwner": resource}}


def _counted(nodes: Sequence[object], total: int) -> object:
    return {"totalCount": total, "nodes": list(nodes)}


def _texts(rest: Mapping[str, object], key: str) -> Sequence[object]:
    found = rest.get(key, ())
    assert isinstance(found, Sequence)
    return found


def node_of(rest: Mapping[str, object]) -> dict[str, object]:
    blockers = [str(url) for url in _texts(rest, "blockers")]
    total = rest.get("blocked_total", len(blockers))
    labels = _texts(rest, "labels")
    assignees = _texts(rest, "assignees")
    parent = rest.get("parent_issue_url")
    reason = rest.get("state_reason")
    assert isinstance(total, int)
    return {
        "databaseId": rest.get("id"),
        "id": rest.get("node_id"),
        "number": rest.get("number"),
        "state": str(rest.get("state")).upper(),
        "stateReason": str(reason).upper() if reason is not None else None,
        "title": rest.get("title"),
        "body": rest.get("body"),
        "createdAt": rest.get("created_at"),
        "issueType": rest.get("type"),
        "milestone": rest.get("milestone"),
        "labels": _counted(labels, len(labels)),
        "assignees": _counted(assignees, len(assignees)),
        "parent": _linked(parent) if isinstance(parent, str) else None,
        "blockedBy": _counted([_linked(url) for url in blockers], total),
    }


def listed(*issues: Mapping[str, object], more: bool = False) -> Response:
    page = {
        "pageInfo": {
            "hasNextPage": more,
            "endCursor": "next" if more else None,
        },
        "nodes": [node_of(each) for each in issues],
    }
    return one({"data": {"repository": {"issues": page}}})


def family(
    rest: Mapping[str, object], *children: Mapping[str, object]
) -> Response:
    sub_issues = [node_of(child) for child in children]
    issue = {
        **node_of(rest),
        "subIssues": {"totalCount": len(sub_issues), "nodes": sub_issues},
    }
    return one({"data": {"repository": {"issue": issue}}})


def numbered(*issues: Mapping[str, object]) -> Response:
    found = {f"i{each.get('number')}": node_of(each) for each in issues}
    return one({"data": {"repository": found}})


def one(body: object, status: int = 200, **headers: str) -> Response:
    return reply(status, json.dumps(body), **headers)


def board_page(
    held: Mapping[str, Mapping[str, str]], after: str | None = None
) -> Response:
    items = [
        {
            "content": {"id": node},
            "fieldValues": {
                "nodes": [
                    {"name": name, "field": {"name": field}}
                    for field, name in values.items()
                ]
            },
        }
        for node, values in held.items()
    ]
    info = {"hasNextPage": after is not None, "endCursor": after}
    return one({
        "data": {"node": {"items": {"pageInfo": info, "nodes": items}}}
    })


def tracker(
    script: Mapping[str, Sequence[Response | AccessError]],
    *,
    tracked: bool = True,
    paused: list[float] | None = None,
) -> tuple[Tracker, ScriptedTransport]:
    waited = paused if paused is not None else []
    transport = scripted(script)
    flow = flow_of()
    repositories = Repositories().with_(HERE, WORK)
    if tracked:
        repositories = repositories.with_(OTHER, STANDARDS)
    reading = Reading(flow, configured(flow), ids(), repositories, HERE)
    return (
        Tracker(
            Client(WORK, transport),
            Client(WORK, transport),
            BOARD,
            reading,
            pause=waited.append,
        ),
        transport,
    )


def writes(transport: ScriptedTransport) -> list[Write]:
    return [
        Write(sent.method, sent.route, sent.body)
        for sent in transport.requests
        if sent.method != "GET" and sent.route != "/graphql"
    ]
