from dataclasses import dataclass
lazy from collections.abc import Mapping

from ordered import FrozenOrderedDict

from home.core.github.access import AccessError
from home.shell.github.client import Response


def reply(status: int, body: str, **headers: str) -> Response:
    return Response(status, FrozenOrderedDict(headers), body)


@dataclass(frozen=True, slots=True)
class FakeTransport:
    replies: Mapping[str, Response | AccessError]

    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        _body: str | None,
    ) -> Response | AccessError:
        page = query.get("page")
        key = f"{method} {route}" + (f"#{page}" if page is not None else "")
        return self.replies.get(key, reply(404, '{"message":"unscripted"}'))

    def graphql(self, _payload: str) -> Response | AccessError:
        return self.replies.get("graphql", AccessError.REQUEST_FAILED)
