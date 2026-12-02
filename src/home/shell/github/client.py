from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from typing import Protocol
from urllib.parse import SplitResult, urlencode, urlsplit
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from home.core.github.access import (
    AccessError,
    Repository,
    TokenKind,
    access_response,
    read_failure,
    send_failure,
)
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue.tracking import ReadFailure

AUTHORITY = "https://api.github.com"

TIMEOUT_SECONDS = 15

PAGE_SIZE = "100"

FIRST_SUCCESS = 200

LAST_SUCCESS = 299

EXHAUSTED = "x-ratelimit-remaining"

SECONDARY_LIMIT = "secondary rate limit"

NEXT_PAGE = 'rel="next"'

NO_PARAMETERS: FrozenOrderedDict[str, str] = FrozenOrderedDict()


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    headers: FrozenOrderedDict[str, str]
    body: str


class Transport(Protocol):
    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        body: str | None,
        /,
    ) -> Response | AccessError: ...

    def graphql(self, payload: str, /) -> Response | AccessError: ...


@dataclass(frozen=True, slots=True)
class Client:
    repository: Repository
    transport: Transport
    kind: TokenKind
    writes: bool = False


def _connection(parts: SplitResult) -> HTTPConnection:
    if parts.scheme == "https":
        return HTTPSConnection(parts.netloc, timeout=TIMEOUT_SECONDS)
    return HTTPConnection(parts.netloc, timeout=TIMEOUT_SECONDS)


@dataclass(frozen=True, slots=True)
class HttpTransport:
    endpoint: str
    headers: FrozenOrderedDict[str, str]

    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        body: str | None,
    ) -> Response | AccessError:
        parts = urlsplit(self.endpoint)
        target = parts.path.rstrip("/") + route
        if query:
            target = f"{target}?{urlencode(query)}"
        connection = _connection(parts)
        try:
            connection.request(
                method,
                target,
                body=body.encode() if body is not None else None,
                headers=dict(self.headers),
            )
            reply = connection.getresponse()
            return Response(
                reply.status,
                FrozenOrderedDict(
                    (name.lower(), value) for name, value in reply.getheaders()
                ),
                reply.read().decode("utf-8"),
            )
        except OSError, HTTPException, UnicodeDecodeError:
            return AccessError.REQUEST_FAILED
        finally:
            connection.close()

    def graphql(self, payload: str) -> Response | AccessError:
        return self.request("POST", "/graphql", NO_PARAMETERS, payload)


class Problem(BaseModel, frozen=True):
    message: str = ""
    type: str | None = None


class Envelope[T](BaseModel, frozen=True):
    data: T | None = None
    errors: Sequence[Problem] = ()


class Request(BaseModel, frozen=True):
    query: str
    variables: Mapping[str, JsonValue]


PROBLEM = TypeAdapter(Problem)


def _message(response: Response) -> str:
    try:
        return PROBLEM.validate_json(response.body).message
    except ValidationError:
        return ""


def classify(response: Response) -> AccessError:
    retry_after = "retry-after" in response.headers
    return access_response(
        response.status,
        exhausted=response.headers.get(EXHAUSTED) == "0",
        retry_after=retry_after or SECONDARY_LIMIT in _message(response),
    )


def _succeeded(response: Response) -> bool:
    return FIRST_SUCCESS <= response.status <= LAST_SUCCESS


def fetch(
    client: Client,
    method: str,
    route: str,
    query: Mapping[str, str] = NO_PARAMETERS,
    body: str | None = None,
) -> Response | AccessError:
    reply = client.transport.request(method, route, query, body)
    if isinstance(reply, Response) and not _succeeded(reply):
        return classify(reply)
    return reply


def sent(
    client: Client, method: str, route: str, body: str | None
) -> Response | SendFailure:
    reply = client.transport.request(method, route, NO_PARAMETERS, body)
    match reply:
        case AccessError():
            return send_failure(None, reply)
        case Response() if not _succeeded(reply):
            return send_failure(reply.status, classify(reply))
        case _:
            return reply


def decoded[T](response: Response, schema: TypeAdapter[T]) -> T | AccessError:
    try:
        return schema.validate_json(response.body)
    except ValidationError:
        return AccessError.REQUEST_FAILED


def _has_next(response: Response) -> bool:
    links = response.headers.get("link", "").split(",")
    parameters = (";".join(link.split(";")[1:]) for link in links)
    return any(NEXT_PAGE in text.replace(" ", "") for text in parameters)


def pages[T](
    client: Client,
    route: str,
    filters: Mapping[str, str],
    schema: TypeAdapter[Sequence[T]],
) -> FrozenList[T] | ReadFailure:
    found: FrozenList[T] = FrozenList()
    page = 1
    while True:
        query = {**filters, "per_page": PAGE_SIZE, "page": str(page)}
        reply = fetch(client, "GET", route, query)
        if isinstance(reply, AccessError):
            return read_failure(reply)
        items = decoded(reply, schema)
        if isinstance(items, AccessError):
            return read_failure(items)
        found = FrozenList((*found, *items))
        if not _has_next(reply):
            return found
        page += 1


def graphql_failure(kind: str | None) -> AccessError:
    match kind:
        case "FORBIDDEN" | "INSUFFICIENT_SCOPES":
            return AccessError.PERMISSION_DENIED
        case "NOT_FOUND":
            return AccessError.REPOSITORY_UNAVAILABLE
        case "RATE_LIMITED":
            return AccessError.RATE_LIMITED
        case _:
            return AccessError.REQUEST_FAILED


def _graphql_reply(client: Client, payload: str) -> Response | AccessError:
    reply = client.transport.graphql(payload)
    if isinstance(reply, Response) and not _succeeded(reply):
        return classify(reply)
    return reply


def graphql[T](
    client: Client,
    query: str,
    variables: Mapping[str, JsonValue],
    schema: type[Envelope[T]],
) -> T | AccessError:
    payload = Request(query=query, variables=variables).model_dump_json()
    reply = _graphql_reply(client, payload)
    if isinstance(reply, AccessError):
        return reply
    envelope = decoded(reply, TypeAdapter(schema))
    if isinstance(envelope, AccessError):
        return envelope
    problem = next(iter(envelope.errors), None)
    if problem is not None:
        return graphql_failure(problem.type)
    if envelope.data is None:
        return AccessError.REQUEST_FAILED
    return envelope.data
