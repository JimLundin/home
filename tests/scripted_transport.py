from dataclasses import dataclass, field
from urllib.parse import urlencode
lazy from collections.abc import Mapping, Sequence

from tests.fake_transport import reply
lazy from home.core.github.access import AccessError
lazy from home.shell.github.client import Response

GRAPHQL = "graphql"

LISTED = "graphql:issues"

FAMILY = "graphql:family"

NUMBERED = "graphql:numbered"


MARKERS = (
    ("issues(first: 100", LISTED),
    ("subIssues(first: 100", FAMILY),
    (": issue(number: ", NUMBERED),
)


def _graphql_key(payload: str) -> str:
    return next((key for marker, key in MARKERS if marker in payload), GRAPHQL)


UNSCRIPTED = reply(404, '{"message":"unscripted"}')


@dataclass(frozen=True, slots=True)
class Sent:
    method: str
    route: str
    query: Mapping[str, str]
    body: str | None


def key_of(method: str, route: str, query: Mapping[str, str]) -> str:
    text = f"{method} {route}"
    return f"{text}?{urlencode(query)}" if query else text


@dataclass(slots=True)
class ScriptedTransport:
    script: dict[str, list[Response | AccessError]]
    requests: list[Sent] = field(default_factory=list[Sent])

    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        body: str | None,
    ) -> Response | AccessError:
        self.requests.append(Sent(method, route, query, body))
        return self._next(key_of(method, route, query))

    def graphql(self, payload: str) -> Response | AccessError:
        self.requests.append(Sent("POST", "/graphql", {}, payload))
        return self._next(_graphql_key(payload))

    def _next(self, key: str) -> Response | AccessError:
        waiting = self.script.get(key, [])
        return waiting.pop(0) if waiting else UNSCRIPTED


def scripted(
    script: Mapping[str, Sequence[Response | AccessError]],
) -> ScriptedTransport:
    return ScriptedTransport({
        key: list(replies) for key, replies in script.items()
    })
