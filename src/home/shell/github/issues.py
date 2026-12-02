from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict
from pydantic import AwareDatetime, BaseModel, JsonValue, TypeAdapter

from home.core.github.access import AccessError, read_failure
from home.core.github.mapping.read import Reading, warning
from home.core.github.mapping.root import logged, observe
from home.core.github.native import Native, Record
from home.core.github.number import issue_number
from home.core.github.routes import (
    Address,
    RepositoryId,
    Resolution,
    address_of,
    address_returned,
    address_route,
    blockers_route,
    continuation,
    issue_native,
    issues_route,
    redirect,
    verify_record,
)
from home.core.issue.native import NativeIssue
from home.core.issue.observation import (
    Deleted,
    Locator,
    Observation,
    Unreadable,
)
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.shell.github import comments
from home.shell.github.board import Items, held_on_board
from home.shell.github.client import (
    AUTHORITY,
    FIRST_SUCCESS,
    LAST_SUCCESS,
    NO_PARAMETERS,
    Client,
    Response,
    classify,
    decoded,
    fetch,
)
lazy from home.core.github.board import Held
lazy from home.core.issue.model import Entry

REDIRECTS = (301, 302, 307, 308)

DELETED = 410


@dataclass(frozen=True, slots=True)
class Tracker:
    issues: Client
    boards: Client
    board: str
    reading: Reading
    endpoint: str = AUTHORITY

    def items(self) -> Items:
        return Items(self.boards, self.board)


class Label(BaseModel, frozen=True):
    name: str


class Milestoned(BaseModel, frozen=True):
    title: str


class Dependencies(BaseModel, frozen=True):
    total_blocked_by: int


class Returned(BaseModel, frozen=True):
    id: int
    node_id: str
    url: str
    repository_url: str
    number: int
    state: Literal["open", "closed"]
    title: str
    created_at: AwareDatetime
    state_reason: str | None = None
    body: str | None = None
    labels: Sequence[Label] = ()
    milestone: Milestoned | None = None
    type: Label | None = None
    pull_request: Mapping[str, JsonValue] | None = None
    parent_issue_url: str | None = None
    issue_dependencies_summary: Dependencies | None = None


class Blocker(BaseModel, frozen=True):
    url: str


class Identity(BaseModel, frozen=True):
    id: int | None = None
    full_name: str | None = None


ISSUES = TypeAdapter(Sequence[Returned])

ISSUE = TypeAdapter(Returned)

BLOCKERS = TypeAdapter(Sequence[Blocker])

IDENTITY = TypeAdapter(Identity)

PAGE_QUERY: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("state", "all"),
    ("sort", "created"),
    ("direction", "asc"),
    ("per_page", "100"),
])

ONE_HUNDRED: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("per_page", "100")
])


@dataclass(frozen=True, slots=True)
class _Redirect:
    location: str


@dataclass(frozen=True, slots=True)
class _Missing:
    pass


@dataclass(frozen=True, slots=True)
class _Found:
    record: Record
    held: Held


@dataclass(frozen=True, slots=True)
class _Gone:
    observation: Observation


def _next_url(reply: Response) -> str | None:
    for link in reply.headers.get("link", "").split(","):
        target, _, parameters = link.partition(";")
        if 'rel="next"' in parameters.replace(" ", ""):
            return target.strip().removeprefix("<").removesuffix(">")
    return None


def _page_of(
    tracker: Tracker, page: int
) -> tuple[Sequence[Returned], bool] | ReadFailure:
    client = tracker.issues
    route = issues_route(client.repository)
    reply = fetch(client, "GET", route, {**PAGE_QUERY, "page": str(page)})
    if isinstance(reply, AccessError):
        return read_failure(reply)
    items = decoded(reply, ISSUES)
    if isinstance(items, AccessError):
        return ReadFailure.INVALID_RESPONSE
    following = continuation(
        client.repository,
        tracker.endpoint,
        page,
        _next_url(reply),
        incomplete=None,
    )
    if isinstance(following, ReadFailure):
        return following
    kept = FrozenList(item for item in items if item.pull_request is None)
    return kept, following is not None


def _blockers(
    tracker: Tracker, number: int
) -> FrozenList[Native] | ReadFailure:
    client = tracker.issues
    reply = fetch(
        client, "GET", blockers_route(client.repository, number), ONE_HUNDRED
    )
    if isinstance(reply, AccessError):
        return read_failure(reply)
    found = decoded(reply, BLOCKERS)
    if isinstance(found, AccessError) or _next_url(reply) is not None:
        return ReadFailure.INVALID_RESPONSE
    return comments.collected(
        issue_native(client.repository, tracker.endpoint, blocker.url)
        for blocker in found
    )


def _blocked_by(
    tracker: Tracker, returned: Returned
) -> FrozenList[Native] | ReadFailure | None:
    match returned.issue_dependencies_summary:
        case None:
            return None
        case Dependencies(total_blocked_by=0):
            return FrozenList()
        case _:
            return _blockers(tracker, returned.number)


def _parent(tracker: Tracker, url: str | None) -> Native | ReadFailure | None:
    return (
        issue_native(tracker.issues.repository, tracker.endpoint, url)
        if url is not None
        else None
    )


def _native(
    returned: Returned, board: FrozenOrderedDict[str, str]
) -> NativeIssue:
    return NativeIssue(
        returned.title,
        returned.type.name if returned.type is not None else None,
        returned.body if returned.body is not None else "",
        FrozenList(label.name for label in returned.labels),
        open=returned.state == "open",
        reason=returned.state_reason,
        board=board,
        milestone=(
            returned.milestone.title if returned.milestone is not None else None
        ),
    )


def _locator(tracker: Tracker, returned: Returned) -> Locator:
    owned = str(tracker.issues.repository)
    return Locator(
        owned,
        f"https://github.com/{owned}/issues/{returned.number}",
        FrozenOrderedDict([
            ("id", str(returned.id)),
            ("node_id", returned.node_id),
        ]),
    )


def _record(
    tracker: Tracker,
    returned: Returned,
    blocked_by: FrozenList[Native] | None,
    board: FrozenOrderedDict[str, str],
) -> Record | ReadFailure:
    client = tracker.issues
    mismatch = verify_record(
        client.repository,
        tracker.endpoint,
        returned.repository_url,
        returned.url,
        returned.number,
    )
    parent = _parent(tracker, returned.parent_issue_url)
    number = issue_number(returned.number)
    created = comments.millis_of(returned.created_at)
    if mismatch is not None:
        return mismatch
    if isinstance(parent, ReadFailure):
        return parent
    if number is None:
        return ReadFailure.INVALID_RESPONSE
    if isinstance(created, ReadFailure):
        return created
    return Record(
        IssueId(str(number)),
        _locator(tracker, returned),
        created,
        _native(returned, board),
        parent,
        blocked_by,
    )


def _page_observations(
    tracker: Tracker, items: Sequence[Returned]
) -> FrozenList[Observation] | ReadFailure:
    blockers = comments.collected(_blocked_by(tracker, item) for item in items)
    if isinstance(blockers, ReadFailure):
        return blockers
    held = held_on_board(
        tracker.items(),
        [item.node_id for item in items],
        tracker.reading.flow,
        tracker.reading.project,
    )
    if isinstance(held, ReadFailure):
        return held
    records = comments.collected(
        _record(tracker, item, blocked_by, on_board.values)
        for item, blocked_by, on_board in zip(
            items, blockers, held, strict=True
        )
    )
    if isinstance(records, ReadFailure):
        return records
    return FrozenList(observe(tracker.reading, record) for record in records)


def listing(tracker: Tracker) -> FrozenList[Observation] | ReadFailure:
    found: FrozenList[Observation] = FrozenList()
    page = 1
    while True:
        fetched = _page_of(tracker, page)
        if isinstance(fetched, ReadFailure):
            return fetched
        items, more = fetched
        observed = _page_observations(tracker, items)
        if isinstance(observed, ReadFailure):
            return observed
        found = FrozenList((*found, *observed))
        if not more:
            return found
        page += 1


def _fetched(
    tracker: Tracker, address: Address
) -> Returned | _Redirect | _Missing | ReadFailure:
    client = tracker.issues
    reply = client.transport.request(
        "GET", address_route(address, client.repository), NO_PARAMETERS, None
    )
    match reply:
        case AccessError():
            return read_failure(reply)
        case Response(status=status) if status in REDIRECTS:
            match reply.headers.get("location"):
                case str() as location:
                    return _Redirect(location)
                case _:
                    return ReadFailure.INVALID_RESPONSE
        case Response(status=410):
            return _Missing()
        case Response(status=status) if not (
            FIRST_SUCCESS <= status <= LAST_SUCCESS
        ):
            return read_failure(classify(reply))
        case Response():
            returned = decoded(reply, ISSUE)
            return (
                ReadFailure.INVALID_RESPONSE
                if isinstance(returned, AccessError)
                else returned
            )


def _repository_id(client: Client) -> int | ReadFailure:
    repository = client.repository
    reply = fetch(client, "GET", f"/repos/{repository.owner}/{repository.name}")
    if isinstance(reply, AccessError):
        return read_failure(reply)
    match decoded(reply, IDENTITY):
        case Identity(id=int() as identity, full_name=str() as name) if (
            repository.matches(name)
        ):
            return identity
        case Identity():
            return ReadFailure.UNAVAILABLE
        case _:
            return ReadFailure.INVALID_RESPONSE


def _unconfirmed(client: Client, repository: int) -> ReadFailure | None:
    identity = _repository_id(client)
    if isinstance(identity, ReadFailure):
        return identity
    return ReadFailure.IDENTITY_CONFLICT if identity != repository else None


def _redirected(
    tracker: Tracker, resolution: Resolution, location: str
) -> Resolution | ReadFailure:
    address = redirect(tracker.issues.repository, tracker.endpoint, location)
    if isinstance(address, ReadFailure):
        return address
    unconfirmed = (
        _unconfirmed(tracker.issues, address.repository)
        if isinstance(address, RepositoryId)
        else None
    )
    return (
        unconfirmed if unconfirmed is not None else resolution.follow(address)
    )


def _gone(
    tracker: Tracker, issue: IssueId, resolution: Resolution
) -> _Gone | ReadFailure:
    if not resolution.original():
        return ReadFailure.IDENTITY_CONFLICT
    record = Unreadable(
        issue,
        tracker.reading.project,
        None,
        None,
        None,
        str(ReadFailure.DELETED),
    )
    return _Gone(Observation(Deleted(record)))


def _held_by(tracker: Tracker, node: str) -> Held | ReadFailure:
    held = held_on_board(
        tracker.items(), [node], tracker.reading.flow, tracker.reading.project
    )
    if isinstance(held, ReadFailure):
        return held
    return next(iter(held))


def _found(
    tracker: Tracker, resolution: Resolution, returned: Returned
) -> _Found | ReadFailure:
    mismatch = address_returned(
        resolution.address,
        returned.number,
        pull_request=returned.pull_request is not None,
    )
    if mismatch is not None:
        return mismatch
    blocked_by = _blocked_by(tracker, returned)
    if isinstance(blocked_by, ReadFailure):
        return blocked_by
    held = _held_by(tracker, returned.node_id)
    if isinstance(held, ReadFailure):
        return held
    record = _record(tracker, returned, blocked_by, held.values)
    if isinstance(record, ReadFailure):
        return record
    return _Found(record, held)


def _located(tracker: Tracker, issue: IssueId) -> _Found | _Gone | ReadFailure:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return address
    resolution = Resolution(address)
    while True:
        fetched = _fetched(tracker, resolution.address)
        match fetched:
            case _Redirect(location=location):
                followed = _redirected(tracker, resolution, location)
                if isinstance(followed, ReadFailure):
                    return followed
                resolution = followed
            case _Missing():
                return _gone(tracker, issue, resolution)
            case ReadFailure():
                return fetched
            case Returned():
                return _found(tracker, resolution, fetched)


def _verified(
    tracker: Tracker, issue: IssueId, record: Record
) -> Observation | ReadFailure:
    observed = observe(tracker.reading, record)
    if observed.project() != tracker.reading.project or observed.id() != issue:
        return ReadFailure.IDENTITY_CONFLICT
    return observed


def _with_log(
    tracker: Tracker,
    observed: Observation,
    issue: IssueId,
    status_set: str | None,
) -> tuple[Observation, Entry | None]:
    posted = comments.posted(tracker.issues, issue)
    if isinstance(posted, ReadFailure):
        unread = warning(
            f"{tracker.reading.project}/{issue}",
            f"comments could not be read: {posted}",
        )
        return replace(
            observed, findings=FrozenList((*observed.findings, unread))
        ), None
    return logged(observed, posted, tracker.reading.flow, status_set)


def _observed(
    tracker: Tracker, issue: IssueId
) -> tuple[Observation, Entry | None] | ReadFailure:
    located = _located(tracker, issue)
    match located:
        case ReadFailure():
            return located
        case _Gone(observation=observation):
            return observation, None
        case _Found(record=record, held=held):
            observed = _verified(tracker, issue, record)
            if isinstance(observed, ReadFailure):
                return observed
            return _with_log(tracker, observed, issue, held.status_set)


def read(tracker: Tracker, issue: IssueId) -> Observation | ReadFailure:
    observed = _observed(tracker, issue)
    if isinstance(observed, ReadFailure):
        return observed
    observation, _ = observed
    return observation


def unlogged(tracker: Tracker, issue: IssueId) -> Entry | ReadFailure | None:
    observed = _observed(tracker, issue)
    if isinstance(observed, ReadFailure):
        return observed
    _, moved = observed
    return moved


def current(
    tracker: Tracker, issue: IssueId
) -> tuple[Record, Observation] | ReadFailure:
    located = _located(tracker, issue)
    match located:
        case ReadFailure():
            return located
        case _Gone():
            return ReadFailure.DELETED
        case _Found(record=record):
            observed = _verified(tracker, issue, record)
            if isinstance(observed, ReadFailure):
                return observed
            return record, observed
