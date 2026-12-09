from collections.abc import Sequence

from ordered import FrozenList
from pydantic import BaseModel, TypeAdapter

from home.core.github.access import AccessError, Repository
from home.core.issue.comment import SendInvalid, SendRejected, SendUnknown
from home.core.issue.tracking import ReadFailure
from home.shell.github import client as github_client
from home.shell.github.client import Client, Envelope, Response, token_transport
from tests.fake_transport import FakeTransport, reply
from tests.local_github import listening, received
from tests.scripted_server import Exchange, serving

WORK = Repository("owner", "work")

NUMBERS = TypeAdapter(Sequence[int])


class _Count(BaseModel, frozen=True):
    count: int


class _Counted(Envelope[_Count], frozen=True):
    pass


SEEN = _Counted


def _client(**replies: Response | AccessError) -> Client:
    return Client(WORK, FakeTransport(replies))


def test_the_transport_reports_an_unreachable_service() -> None:
    transport = token_transport("http://127.0.0.1:9", "t")
    assert (
        transport.request("GET", "/x", {}, None) is AccessError.REQUEST_FAILED
    )
    assert transport.graphql("{}") is AccessError.REQUEST_FAILED


def test_the_transport_sends_the_token_and_returns_status_headers_and_body() -> (
    None
):
    with listening(200, '{"a":1}') as server:
        transport = token_transport(server.endpoint, "abc")
        got = transport.request("GET", "/x", {"page": "2"}, None)
        posted = transport.request("POST", "/y", {}, '{"k":1}')
        graphql = transport.graphql('{"query":"q"}')
    assert isinstance(got, Response)
    assert got.status == 200
    assert got.body == '{"a":1}'
    assert got.headers.get("content-type") == "application/json"
    assert isinstance(posted, Response)
    assert isinstance(graphql, Response)
    get, post, query = received(server)
    assert get.method == "GET"
    assert get.path == "/x?page=2"
    assert get.headers.get("authorization") == "Bearer abc"
    assert get.headers.get("user-agent") == "home"
    assert get.headers.get("accept") == "application/vnd.github+json"
    assert get.headers.get("x-github-api-version") == "2022-11-28"
    assert post.body == '{"k":1}'
    assert post.headers.get("content-type") == "application/json"
    assert query.path == "/graphql"
    assert query.body == '{"query":"q"}'


def test_the_transport_returns_error_statuses_as_responses() -> None:
    with listening(403, '{"message":"no"}') as server:
        got = token_transport(server.endpoint, "abc").request(
            "GET", "/x", {}, None
        )
    assert isinstance(got, Response)
    assert got.status == 403
    assert got.body == '{"message":"no"}'


def test_the_transport_follows_a_moved_repository_with_its_token() -> None:
    old = "/repos/before/work/issues/1"
    new = "/repos/after/work/issues/1"
    with serving([
        Exchange("GET", old, "", "Bearer abc", status=301, location=new),
        Exchange("GET", new, '{"a":1}', "Bearer abc"),
        Exchange("POST", old, "", "Bearer abc", status=307, location=new),
        Exchange("POST", new, '{"b":2}', "Bearer abc", needle='"k"'),
    ]) as server:
        transport = token_transport(server.endpoint, "abc")
        got = transport.request("GET", old, {}, None)
        posted = transport.request("POST", old, {}, '{"k":1}')
    assert isinstance(got, Response)
    assert (got.status, got.body) == (200, '{"a":1}')
    assert isinstance(posted, Response)
    assert (posted.status, posted.body) == (200, '{"b":2}')
    assert [seen.path for seen in received(server)] == [old, new, old, new]


def test_responses_are_classified_by_status_and_rate_limit_hints() -> None:
    assert (
        github_client.classify(reply(401, "{}"))
        is AccessError.AUTHENTICATION_REFUSED
    )
    assert (
        github_client.classify(reply(404, ""))
        is AccessError.REPOSITORY_UNAVAILABLE
    )
    assert (
        github_client.classify(reply(403, "{}"))
        is AccessError.PERMISSION_DENIED
    )
    assert (
        github_client.classify(
            reply(403, "{}", **{"x-ratelimit-remaining": "0"})
        )
        is AccessError.RATE_LIMITED
    )
    assert (
        github_client.classify(reply(403, "{}", **{"retry-after": "9"}))
        is AccessError.RATE_LIMITED
    )
    assert (
        github_client.classify(
            reply(403, '{"message":"You hit a secondary rate limit"}')
        )
        is AccessError.RATE_LIMITED
    )
    assert (
        github_client.classify(reply(403, "You hit a secondary rate limit.\n"))
        is AccessError.RATE_LIMITED
    )
    assert (
        github_client.classify(reply(403, '{"errors":"secondary rate limit"}'))
        is AccessError.RATE_LIMITED
    )
    assert (
        github_client.classify(reply(403, "plain refusal"))
        is AccessError.PERMISSION_DENIED
    )
    assert (
        github_client.classify(reply(500, "{}")) is AccessError.REQUEST_FAILED
    )


def test_a_failed_fetch_is_the_classified_error_and_a_success_is_the_response() -> (
    None
):
    client = _client(**{"GET /a": reply(200, "[]"), "GET /b": reply(404, "")})
    assert github_client.fetch(client, "GET", "/a") == reply(200, "[]")
    assert (
        github_client.fetch(client, "GET", "/b")
        is AccessError.REPOSITORY_UNAVAILABLE
    )
    assert github_client.fetch(
        _client(**{"GET /c": AccessError.REQUEST_FAILED}), "GET", "/c"
    ) is (AccessError.REQUEST_FAILED)


def test_a_failed_send_is_invalid_rejected_or_unknown() -> None:
    client = _client(**{
        "POST /ok": reply(201, "{}"),
        "POST /invalid": reply(422, "{}"),
        "POST /rejected": reply(403, "{}"),
        "POST /broken": reply(502, "{}"),
        "POST /lost": AccessError.REQUEST_FAILED,
    })
    assert github_client.sent(client, "POST", "/ok", "{}") == reply(201, "{}")
    assert github_client.sent(client, "POST", "/invalid", "{}") == SendInvalid()
    assert github_client.sent(
        client, "POST", "/rejected", "{}"
    ) == SendRejected(ReadFailure.PERMISSION_DENIED)
    assert github_client.sent(client, "POST", "/broken", "{}") == SendUnknown()
    assert github_client.sent(client, "POST", "/lost", "{}") == SendUnknown()


def test_a_body_that_does_not_fit_the_schema_is_a_failed_request() -> None:
    assert github_client.decoded(reply(200, "[1]"), NUMBERS) == [1]
    assert (
        github_client.decoded(reply(200, '["x"]'), NUMBERS)
        is AccessError.REQUEST_FAILED
    )


def test_pages_read_every_page_up_to_the_last_in_order() -> None:
    more = reply(
        200,
        "[1,2]",
        link='<https://x/?page=2>; rel="next", <https://x/?page=3>; rel="last"',
    )
    client = _client(**{
        "GET /items#1": more,
        "GET /items#2": reply(200, "[3]"),
        "GET /items#3": reply(200, "[4]"),
    })
    assert github_client.pages(client, "/items", {}, NUMBERS) == FrozenList((
        1,
        2,
        3,
        4,
    ))


def test_pages_without_a_last_link_follow_the_next_link_until_it_is_gone() -> (
    None
):
    client = _client(**{
        "GET /items#1": reply(
            200, "[1]", link='<https://x/?page=2>; rel="next"'
        ),
        "GET /items#2": reply(200, "[2]"),
    })
    assert github_client.pages(client, "/items", {}, NUMBERS) == FrozenList((
        1,
        2,
    ))


def test_a_page_failure_is_the_read_failure_of_its_error() -> None:
    client = _client(**{
        "GET /items#1": reply(
            200, "[1]", link='<https://x/?page=2>; rel="next"'
        ),
        "GET /items#2": reply(403, "{}"),
        "GET /bad#1": reply(200, "{}"),
        "GET /gone#1": AccessError.REQUEST_FAILED,
    })
    assert (
        github_client.pages(client, "/items", {}, NUMBERS)
        is ReadFailure.PERMISSION_DENIED
    )
    assert (
        github_client.pages(client, "/bad", {}, NUMBERS)
        is ReadFailure.INVALID_RESPONSE
    )
    assert (
        github_client.pages(client, "/gone", {}, NUMBERS)
        is ReadFailure.UNAVAILABLE
    )


def _graphql(reply_to: Response | AccessError) -> _Count | AccessError:
    client = _client(graphql=reply_to)
    return github_client.graphql(client, "query { x }", {"id": "1"}, SEEN)


def test_a_graphql_reply_yields_its_data_or_the_classified_first_error() -> (
    None
):
    assert _graphql(reply(200, '{"data": {"count": 7}}')) == _Count(count=7)
    assert _graphql(reply(200, '{"errors":[{"type":"NOT_FOUND"}]}')) is (
        AccessError.REPOSITORY_UNAVAILABLE
    )
    assert _graphql(
        reply(200, '{"errors":[{"type":"RATE_LIMITED"},{"type":"FORBIDDEN"}]}')
    ) is (AccessError.RATE_LIMITED)
    assert _graphql(
        reply(200, '{"errors":[{"type":"INSUFFICIENT_SCOPES"}]}')
    ) is (AccessError.PERMISSION_DENIED)
    assert (
        _graphql(reply(200, '{"errors":[{"type":"OTHER"}]}'))
        is AccessError.REQUEST_FAILED
    )
    assert _graphql(reply(200, '{"errors":[{}]}')) is AccessError.REQUEST_FAILED
    assert _graphql(reply(200, "{}")) is AccessError.REQUEST_FAILED
    assert _graphql(reply(200, "nonsense")) is AccessError.REQUEST_FAILED
    assert _graphql(reply(401, "{}")) is AccessError.AUTHENTICATION_REFUSED
    assert _graphql(AccessError.REQUEST_FAILED) is AccessError.REQUEST_FAILED
