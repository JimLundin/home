from dataclasses import dataclass, field
from functools import partial
from typing import Protocol, cast
lazy from collections.abc import Callable, Mapping, Sequence

from githubkit import GitHub
from githubkit.exception import GitHubException, RequestFailed
from httpx import Timeout
from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from home.core.github.access import (
    AccessError,
    Repository,
    access_response,
    read_failure,
    repository_parse,
    send_failure,
    validate_bearer,
)
from home.core.github.number import ADAPTER
from home.core.github.paging import last_page
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.shell import parallel
lazy from home.core.backend.root import Selection
lazy from home.core.issue.comment import SendFailure

AUTHORITY = "https://api.github.com"

CONNECT_TIMEOUT_SECONDS = 10

READ_TIMEOUT_SECONDS = 15

API_VERSION: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("X-GitHub-Api-Version", "2022-11-28")
])

JSON_BODY: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("Content-Type", "application/json")
])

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


class Reply(Protocol):
    @property
    def status_code(self) -> int: ...

    @property
    def headers(self) -> Mapping[str, str]: ...

    @property
    def text(self) -> str: ...


class Requester(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, str],
        content: str | None,
        headers: Mapping[str, str],
    ) -> Reply: ...


@dataclass(frozen=True, slots=True)
class GithubTransport:
    requester: Requester
    headers: FrozenOrderedDict[str, str]

    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        body: str | None,
    ) -> Response | AccessError:
        headers = {
            **API_VERSION,
            **self.headers,
            **(JSON_BODY if body is not None else NO_PARAMETERS),
        }
        try:
            reply = self.requester.request(
                method, route, params=query, content=body, headers=headers
            )
        except RequestFailed as failed:
            reply = cast("Reply", failed.response)
        except GitHubException:
            return AccessError.REQUEST_FAILED
        return Response(
            reply.status_code,
            FrozenOrderedDict(
                (name.lower(), value) for name, value in reply.headers.items()
            ),
            reply.text,
        )

    def graphql(self, payload: str) -> Response | AccessError:
        return self.request("POST", "/graphql", NO_PARAMETERS, payload)


def _github(endpoint: str) -> Requester:
    return GitHub(
        None,
        base_url=endpoint,
        user_agent="home",
        follow_redirects=True,
        timeout=Timeout(READ_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS),
        http_cache=False,
        auto_retry=False,
    )


def token_transport(endpoint: str, token: str) -> GithubTransport:
    return GithubTransport(
        _github(endpoint),
        FrozenOrderedDict([("Authorization", f"Bearer {token}")]),
    )


@dataclass(frozen=True, slots=True)
class Host:
    token: str
    endpoint: str = AUTHORITY
    pause: Callable[[float], None] = field(kw_only=True)


NO_TOKEN = Refused("no GitHub token: set GH_TOKEN or GITHUB_TOKEN")


def host_of(
    variables: Mapping[str, str], pause: Callable[[float], None]
) -> Host | Refused:
    token = variables.get("GH_TOKEN") or variables.get("GITHUB_TOKEN")
    return Host(token, pause=pause) if token else NO_TOKEN


def connect_board(host: Host, repository: Repository) -> Client | AccessError:
    invalid = validate_bearer(host.token)
    if invalid is not None:
        return invalid
    return Client(repository, token_transport(host.endpoint, host.token))


def connect(host: Host, selected: Selection) -> Client | AccessError:
    if selected.adapter != ADAPTER:
        return AccessError.INVALID_CONFIGURATION
    repository = repository_parse(selected.resource)
    if isinstance(repository, AccessError):
        return repository
    return connect_board(host, repository)


class Problem(BaseModel, frozen=True):
    message: str | None = None
    type: str | None = None


class Envelope[T](BaseModel, frozen=True):
    data: T | None = None
    errors: Sequence[Problem] = ()


class Request(BaseModel, frozen=True):
    query: str
    variables: Mapping[str, JsonValue]


class Detail(BaseModel, frozen=True):
    message: str | None = None
    code: str | None = None


class Rejection(BaseModel, frozen=True):
    message: str | None = None
    errors: Sequence[Detail | str] = ()


REJECTION = TypeAdapter(Rejection)


def _detail(detail: Detail | str) -> str | None:
    match detail:
        case str():
            return detail
        case Detail(message=message, code=code):
            return message or code


def said(response: Response) -> str:
    try:
        rejection = REJECTION.validate_json(response.body)
    except ValidationError:
        return response.body.strip()
    parts = (rejection.message, *map(_detail, rejection.errors))
    return ": ".join(part for part in parts if part)


def classify(response: Response) -> AccessError:
    retry_after = "retry-after" in response.headers
    return access_response(
        response.status,
        exhausted=response.headers.get(EXHAUSTED) == "0",
        retry_after=retry_after or SECONDARY_LIMIT in said(response),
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
            return send_failure(reply.status, classify(reply), said(reply))
        case _:
            return reply


def decoded[T](response: Response, schema: TypeAdapter[T]) -> T | AccessError:
    try:
        return schema.validate_json(response.body)
    except ValidationError:
        return AccessError.REQUEST_FAILED


def has_next(response: Response) -> bool:
    links = response.headers.get("link", "").split(",")
    parameters = (";".join(link.split(";")[1:]) for link in links)
    return any(NEXT_PAGE in text.replace(" ", "") for text in parameters)


def _page[T](
    client: Client,
    route: str,
    filters: Mapping[str, str],
    schema: TypeAdapter[Sequence[T]],
    page: int,
) -> tuple[FrozenList[T], Response] | ReadFailure:
    query = {**filters, "per_page": PAGE_SIZE, "page": str(page)}
    reply = fetch(client, "GET", route, query)
    if isinstance(reply, AccessError):
        return read_failure(reply)
    items = decoded(reply, schema)
    if isinstance(items, AccessError):
        return ReadFailure.INVALID_RESPONSE
    return FrozenList(items), reply


def _joined[T](
    read: FrozenList[tuple[FrozenList[T], Response] | ReadFailure],
) -> FrozenList[T] | ReadFailure:
    failure = next(
        (each for each in read if isinstance(each, ReadFailure)), None
    )
    if failure is not None:
        return failure
    return FrozenList(
        item
        for found in read
        if not isinstance(found, ReadFailure)
        for item in _items_of(found)
    )


def _items_of[T](page: tuple[FrozenList[T], Response]) -> FrozenList[T]:
    items, _ = page
    return items


def _followed[T](
    client: Client,
    route: str,
    filters: Mapping[str, str],
    schema: TypeAdapter[Sequence[T]],
    first: tuple[FrozenList[T], Response],
) -> FrozenList[T] | ReadFailure:
    found, reply = first
    page = 1
    while has_next(reply):
        page += 1
        read = _page(client, route, filters, schema, page)
        if isinstance(read, ReadFailure):
            return read
        items, reply = read
        found = FrozenList((*found, *items))
    return found


def pages[T](
    client: Client,
    route: str,
    filters: Mapping[str, str],
    schema: TypeAdapter[Sequence[T]],
) -> FrozenList[T] | ReadFailure:
    first = _page(client, route, filters, schema, 1)
    if isinstance(first, ReadFailure):
        return first
    _, reply = first
    last = last_page(reply.headers.get("link", ""))
    if last is None:
        return _followed(client, route, filters, schema, first)
    later = parallel.each(
        partial(_page, client, route, filters, schema), range(2, last + 1)
    )
    return _joined(FrozenList((first, *later)))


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
