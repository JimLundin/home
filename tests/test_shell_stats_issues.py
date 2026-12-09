import json
from dataclasses import dataclass
from datetime import UTC, datetime
lazy from collections.abc import Mapping
lazy from pathlib import Path

from ordered import FrozenOrderedDict

from home.core.github.access import AccessError, Repositories, Repository
from home.core.github.mapping.read import Reading
from home.core.refusal import Refused
from home.shell.github.client import Client, Response
from home.shell.github.issues import Tracker
from home.shell.stats import store
from home.shell.stats.issues import boards_of, collect, repository_recorded
from home.shell.stats.sources import Sources
from tests.fake_transport import reply
from tests.github_mapping import HERE, configured, flow_of, ids
from tests.helpers import no_pause

EVENTS = "/repos/owner/work/issues/events"

BOARD = "/users/owner/projectsV2/4"

NOW = datetime(2026, 12, 8, tzinfo=UTC)

ROWS = (
    "select issue, field, value, occurred_at from issue_events"
    " order by occurred_at, issue, field"
)


@dataclass(frozen=True, slots=True)
class RoutedTransport:
    replies: Mapping[str, Response]

    def request(
        self,
        _method: str,
        route: str,
        query: Mapping[str, str],
        _body: str | None,
    ) -> Response | AccessError:
        asked = "&".join(
            f"{name}={value}"
            for name, value in sorted(query.items())
            if name != "per_page"
        )
        key = f"{route}?{asked}" if asked else route
        return self.replies.get(key, reply(404, '{"message":"unscripted"}'))

    def graphql(self, _payload: str) -> Response | AccessError:
        return self.replies.get("graphql", AccessError.REQUEST_FAILED)


def _json(value: object) -> str:
    return json.dumps(value)


def _event(name: str, number: int, at: str, typed: str | None = None) -> object:
    return {
        "event": name,
        "created_at": f"2026-12-01T10:{at}:00Z",
        "issue": {"number": number},
        "issue_type": {"name": typed} if typed is not None else None,
    }


def _item(number: int, at: str, stage: str) -> object:
    return {
        "updated_at": f"2026-12-01T10:{at}:00Z",
        "content": {
            "number": number,
            "title": "x",
            "state": "open",
            "type": {"name": "Spec"} if number == 1 else None,
        },
        "fields": [
            {"name": "Status", "value": {"name": {"raw": "ready"}}},
            {"name": "Stage", "value": {"name": {"raw": stage}}},
        ],
    }


def _next(route: str, parameter: str) -> str:
    return f'<https://api.github.com{route}?{parameter}>; rel="next"'


FIELDS = _json([
    {"id": 11, "name": "Status"},
    {"id": 12, "name": "Stage"},
    {"id": 13, "name": "Title"},
])

FIRST = FrozenOrderedDict({
    "/user": reply(200, _json({"login": "me"})),
    "/users/owner/projectsV2": reply(
        200,
        _json([
            {
                "number": 4,
                "node_id": "PVT_work",
                "owner": {"login": "owner", "type": "User"},
            }
        ]),
    ),
    "/users/me/projectsV2": reply(200, "[]"),
    f"{EVENTS}?page=1": reply(
        200,
        _json([
            _event("project_v2_item_status_changed", 1, "02"),
            _event("issue_type_added", 1, "01", "Spec"),
        ]),
        link=_next(EVENTS, "page=2"),
    ),
    f"{EVENTS}?page=2": reply(200, _json([_event("opened", 2, "00")])),
    f"{BOARD}/fields": reply(200, FIELDS),
    f"{BOARD}/items?fields=11,12&q=is:issue repo:owner/work": reply(
        200,
        _json([_item(1, "03", "spec")]),
        link=_next(f"{BOARD}/items", "after=abc"),
    ),
    f"{BOARD}/items?after=abc&fields=11,12&q=is:issue repo:owner/work": reply(
        200, _json([_item(2, "04", "shape")])
    ),
})

LATER = FrozenOrderedDict({
    f"{EVENTS}?page=1": reply(
        200,
        _json([_event("project_v2_item_status_changed", 1, "02")]),
        link=_next(EVENTS, "page=2"),
    ),
    f"{BOARD}/fields": reply(200, FIELDS),
    f"{BOARD}/items?fields=11,12&q=is:issue repo:owner/work updated:>=2026-12-01": reply(
        200, _json([_item(1, "05", "build"), _item(2, "04", "shape")])
    ),
})


def _tracker(replies: Mapping[str, Response]) -> Tracker:
    flow = flow_of()
    client = Client(Repository("owner", "work"), RoutedTransport(replies))
    reading = Reading(flow, configured(flow), ids(), Repositories(), HERE)
    return Tracker(client, client, "PVT_work", reading, pause=no_pause)


def test_issue_changes_are_read_from_events_and_the_board_then_from_the_cursor(
    tmp_path: Path,
) -> None:
    first = _tracker(FIRST)
    boards = boards_of((first,))
    assert dict(boards) == {"PVT_work": BOARD}
    with store.opened(tmp_path) as target:
        assert repository_recorded(target, first, boards) == 6
        assert repository_recorded(target, _tracker(LATER), boards) == 1
        rows = target.execute(ROWS).fetchall()
    assert [row[:3] for row in rows] == [
        (1, "kind", "spec"),
        (1, "status", "ready"),
        (1, "stage", "spec"),
        (2, "kind", "task"),
        (2, "stage", "shape"),
        (2, "status", "ready"),
        (1, "stage", "build"),
    ]


def test_issue_events_are_skipped_outside_a_home_or_without_a_token(
    tmp_path: Path,
) -> None:
    no_token = Refused("no GitHub token")
    with store.opened(tmp_path) as target:
        assert collect(target, Sources(tmp_path, None, no_token, NOW)) == (
            "issue_events: skipped, not in a home\n"
        )
        assert collect(target, Sources(tmp_path, tmp_path, no_token, NOW)) == (
            "issue_events: skipped, no GitHub token\n"
        )
