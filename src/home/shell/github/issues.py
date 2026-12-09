import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
lazy from collections.abc import Callable, Iterable, Mapping

from ordered import FrozenList, FrozenOrderedDict
from pydantic import AwareDatetime, BaseModel, Field, JsonValue, TypeAdapter

from home.core.github.access import AccessError, Repository, read_failure
from home.core.github.mapping.root import noted, observe
from home.core.github.native import Native, Record
from home.core.github.number import issue_number
from home.core.github.routes import (
    address_of,
    address_returned,
    address_route,
    blockers_route,
    issue_native,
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
from home.shell.github.board import (
    ItemNode,
    Items,
    Nodes,
    OnBoards,
    held_in,
    held_on_board,
)
from home.shell.github.client import (
    AUTHORITY,
    FIRST_SUCCESS,
    LAST_SUCCESS,
    NO_PARAMETERS,
    Client,
    Envelope,
    Response,
    classify,
    decoded,
    fetch,
    graphql,
    has_next,
)
lazy from home.core.github.board import Held
lazy from home.core.github.mapping.read import Reading

DELETED = 410


@dataclass(frozen=True, slots=True)
class Tracker:
    issues: Client
    boards: Client
    board: str
    reading: Reading
    endpoint: str = AUTHORITY
    pause: Callable[[float], None] = time.sleep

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
    number: int
    state: Literal["open", "closed"]
    title: str
    created_at: AwareDatetime
    state_reason: str | None = None
    body: str | None = None
    labels: Sequence[Label] = ()
    milestone: Milestoned | None = None
    assignees: Sequence[comments.Author] = ()
    type: Label | None = None
    pull_request: Mapping[str, JsonValue] | None = None
    parent_issue_url: str | None = None
    issue_dependencies_summary: Dependencies | None = None


NODE_FIELDS = "databaseId id number state stateReason title body createdAt issueType { name } milestone { title } labels(first: 20) { totalCount nodes { name } } assignees(first: 10) { totalCount nodes { login } } parent { number repository { nameWithOwner } } blockedBy(first: 50) { totalCount nodes { number repository { nameWithOwner } } } projectItems(first: 10) { nodes { project { id } fieldValues(first: 20) { nodes { ... on ProjectV2ItemFieldSingleSelectValue { name field { ... on ProjectV2SingleSelectField { name } } } } } } }"

LISTING_QUERY = (
    "query($owner: String!, $name: String!, $after: String) { repository(owner: $owner, name: $name) { issues(first: 100, after: $after, orderBy: {field: CREATED_AT, direction: ASC}) { pageInfo { hasNextPage endCursor } nodes { "
    + NODE_FIELDS
    + " } } } }"
)

FAMILY_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { issue(number: $number) { "
    + NODE_FIELDS
    + " subIssues(first: 100) { totalCount nodes { "
    + NODE_FIELDS
    + " } } } } }"
)


class Named(BaseModel, frozen=True):
    name: str = Field(alias="nameWithOwner")


class Linked(BaseModel, frozen=True):
    number: int
    repository: Named

    def url(self, endpoint: str) -> str:
        return f"{endpoint}/repos/{self.repository.name}/issues/{self.number}"


class Counted[T](BaseModel, frozen=True):
    total: int = Field(alias="totalCount")
    nodes: Sequence[T]

    def whole(self) -> bool:
        return self.total == len(self.nodes)


def _lowered(text: str | None) -> str | None:
    return text.lower() if text is not None else None


def _url_of(linked: Linked | None, endpoint: str) -> str | None:
    return linked.url(endpoint) if linked is not None else None


class IssueNode(BaseModel, frozen=True):
    database_id: int = Field(alias="databaseId")
    id: str
    number: int
    state: Literal["OPEN", "CLOSED"]
    state_reason: str | None = Field(default=None, alias="stateReason")
    title: str
    body: str | None = None
    created_at: AwareDatetime = Field(alias="createdAt")
    issue_type: Label | None = Field(default=None, alias="issueType")
    milestone: Milestoned | None = None
    labels: Counted[Label]
    assignees: Counted[comments.Author]
    parent: Linked | None = None
    blocked_by: Counted[Linked] = Field(alias="blockedBy")
    items: Nodes[ItemNode] | None = Field(default=None, alias="projectItems")

    def whole(self) -> bool:
        return all(
            part.whole()
            for part in (self.labels, self.assignees, self.blocked_by)
        )

    def returned(self, endpoint: str, repository: Repository) -> Returned:
        return Returned(
            id=self.database_id,
            node_id=self.id,
            url=f"{endpoint}/repos/{repository}/issues/{self.number}",
            number=self.number,
            state="open" if self.state == "OPEN" else "closed",
            title=self.title,
            created_at=self.created_at,
            state_reason=_lowered(self.state_reason),
            body=self.body,
            labels=self.labels.nodes,
            milestone=self.milestone,
            assignees=self.assignees.nodes,
            type=self.issue_type,
            parent_issue_url=_url_of(self.parent, endpoint),
            issue_dependencies_summary=Dependencies(
                total_blocked_by=self.blocked_by.total
            ),
        )

    def on_boards(self) -> OnBoards:
        return OnBoards.model_validate({"projectItems": self.items})


class PageInfo(BaseModel, frozen=True):
    more: bool = Field(alias="hasNextPage")
    end: str | None = Field(default=None, alias="endCursor")


class IssuePage(BaseModel, frozen=True):
    info: PageInfo = Field(alias="pageInfo")
    nodes: Sequence[IssueNode]


class RepositoryIssues(BaseModel, frozen=True):
    issues: IssuePage


class ListedIssues(BaseModel, frozen=True):
    repository: RepositoryIssues | None = None


LISTED = Envelope[ListedIssues]


class Family(IssueNode, frozen=True):
    sub_issues: Counted[IssueNode] = Field(alias="subIssues")


class FamilyRepository(BaseModel, frozen=True):
    issue: Family | None = None


class FamilyData(BaseModel, frozen=True):
    repository: FamilyRepository | None = None


FAMILY = Envelope[FamilyData]


class NumberedData(BaseModel, frozen=True):
    repository: Mapping[str, IssueNode | None] | None = None


NUMBERED = Envelope[NumberedData]


def numbered_query(numbers: Sequence[int]) -> str:
    aliased = " ".join(
        f"i{number}: issue(number: {number}) {{ {NODE_FIELDS} }}"
        for number in numbers
    )
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {aliased} }} }}"


class Blocker(BaseModel, frozen=True):
    url: str


ISSUE = TypeAdapter(Returned)

BLOCKERS = TypeAdapter(Sequence[Blocker])

ONE_HUNDRED: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("per_page", "100")
])


@dataclass(frozen=True, slots=True)
class Missing:
    pass


@dataclass(frozen=True, slots=True)
class _Found:
    record: Record
    held: Held


@dataclass(frozen=True, slots=True)
class _Gone:
    observation: Observation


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
    if isinstance(found, AccessError) or has_next(reply):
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


def native(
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
        assignees=FrozenList(user.login for user in returned.assignees),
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
    parent = _parent(tracker, returned.parent_issue_url)
    number = issue_number(returned.number)
    created = comments.millis_of(returned.created_at)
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
        native(returned, board),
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


def _graph_page(tracker: Tracker, after: str | None) -> IssuePage | ReadFailure:
    client = tracker.issues
    repository = client.repository
    reply = graphql(
        client,
        LISTING_QUERY,
        {"owner": repository.owner, "name": repository.name, "after": after},
        LISTED,
    )
    if isinstance(reply, AccessError):
        return read_failure(reply)
    if reply.repository is None:
        return ReadFailure.UNAVAILABLE
    return reply.repository.issues


def _node_blockers(
    tracker: Tracker, node: IssueNode
) -> FrozenList[Native] | ReadFailure:
    return comments.collected(
        issue_native(
            tracker.issues.repository,
            tracker.endpoint,
            linked.url(tracker.endpoint),
        )
        for linked in node.blocked_by.nodes
    )


def _node_record(tracker: Tracker, node: IssueNode) -> Record | ReadFailure:
    blockers = _node_blockers(tracker, node)
    if isinstance(blockers, ReadFailure):
        return blockers
    returned = node.returned(tracker.endpoint, tracker.issues.repository)
    board = held_in(
        node.on_boards(),
        tracker.items(),
        tracker.reading.flow,
        tracker.reading.project,
    )
    return _record(tracker, returned, blockers, board.values)


def _overflowed(
    tracker: Tracker, node: IssueNode
) -> FrozenList[Observation] | ReadFailure:
    fetched = fetch_issue(tracker, node.number)
    match fetched:
        case Returned():
            return _page_observations(tracker, [fetched])
        case Missing():
            return FrozenList()
        case _:
            return fetched


def _node_observations(
    tracker: Tracker, node: IssueNode
) -> FrozenList[Observation] | ReadFailure:
    if not node.whole():
        return _overflowed(tracker, node)
    record = _node_record(tracker, node)
    if isinstance(record, ReadFailure):
        return record
    return FrozenList((observe(tracker.reading, record),))


def _nodes_observations(
    tracker: Tracker, nodes: Sequence[IssueNode]
) -> FrozenList[Observation] | ReadFailure:
    each = comments.collected(
        _node_observations(tracker, node) for node in nodes
    )
    if isinstance(each, ReadFailure):
        return each
    return FrozenList(observed for part in each for observed in part)


def _graph_observations(
    tracker: Tracker, page: IssuePage
) -> FrozenList[Observation] | ReadFailure:
    return _nodes_observations(tracker, page.nodes)


def _family_at(
    tracker: Tracker, number: int
) -> FrozenList[Observation] | ReadFailure:
    client = tracker.issues
    repository = client.repository
    reply = graphql(
        client,
        FAMILY_QUERY,
        {"owner": repository.owner, "name": repository.name, "number": number},
        FAMILY,
    )
    if isinstance(reply, AccessError):
        return read_failure(reply)
    found = reply.repository.issue if reply.repository is not None else None
    if found is None:
        return FrozenList()
    return _nodes_observations(tracker, (found, *found.sub_issues.nodes))


def family(
    tracker: Tracker, issue: IssueId
) -> FrozenList[Observation] | ReadFailure:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return address
    return _family_at(tracker, address)


def _numbered_at(
    tracker: Tracker, numbers: FrozenList[int]
) -> FrozenList[Observation] | ReadFailure:
    client = tracker.issues
    repository = client.repository
    reply = graphql(
        client,
        numbered_query(numbers),
        {"owner": repository.owner, "name": repository.name},
        NUMBERED,
    )
    if isinstance(reply, AccessError):
        return read_failure(reply)
    found: Iterable[IssueNode | None] = (
        reply.repository.values() if reply.repository is not None else ()
    )
    return _nodes_observations(
        tracker, FrozenList(node for node in found if node is not None)
    )


def numbered(
    tracker: Tracker, wanted: Sequence[IssueId]
) -> FrozenList[Observation] | ReadFailure:
    numbers = FrozenList(
        number
        for number in (address_of(each) for each in wanted)
        if isinstance(number, int)
    )
    return _numbered_at(tracker, numbers) if numbers else FrozenList()


def listing(tracker: Tracker) -> FrozenList[Observation] | ReadFailure:
    found: FrozenList[Observation] = FrozenList()
    after: str | None = None
    while True:
        page = _graph_page(tracker, after)
        if isinstance(page, ReadFailure):
            return page
        observed = _graph_observations(tracker, page)
        if isinstance(observed, ReadFailure):
            return observed
        found = FrozenList((*found, *observed))
        if not page.info.more:
            return found
        after = page.info.end


def fetch_issue(
    tracker: Tracker, address: int
) -> Returned | Missing | ReadFailure:
    client = tracker.issues
    reply = client.transport.request(
        "GET", address_route(address, client.repository), NO_PARAMETERS, None
    )
    match reply:
        case AccessError():
            return read_failure(reply)
        case Response(status=410):
            return Missing()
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


def _gone(tracker: Tracker, issue: IssueId) -> _Gone:
    record = Unreadable(
        issue,
        tracker.reading.project,
        None,
        None,
        None,
        str(ReadFailure.DELETED),
    )
    return _Gone(Observation(Deleted(record)))


def held_by(tracker: Tracker, node: str) -> Held | ReadFailure:
    held = held_on_board(
        tracker.items(), [node], tracker.reading.flow, tracker.reading.project
    )
    if isinstance(held, ReadFailure):
        return held
    return next(iter(held), Held())


def _found(
    tracker: Tracker, address: int, returned: Returned
) -> _Found | ReadFailure:
    mismatch = address_returned(
        address, returned.number, pull_request=returned.pull_request is not None
    )
    if mismatch is not None:
        return mismatch
    blocked_by = _blocked_by(tracker, returned)
    if isinstance(blocked_by, ReadFailure):
        return blocked_by
    held = held_by(tracker, returned.node_id)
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
    fetched = fetch_issue(tracker, address)
    match fetched:
        case Missing():
            return _gone(tracker, issue)
        case ReadFailure():
            return fetched
        case Returned():
            return _found(tracker, address, fetched)


def _verified(
    tracker: Tracker, issue: IssueId, record: Record
) -> Observation | ReadFailure:
    observed = observe(tracker.reading, record)
    if observed.project() != tracker.reading.project or observed.id() != issue:
        return ReadFailure.IDENTITY_CONFLICT
    return observed


def _with_notes(
    tracker: Tracker, observed: Observation, issue: IssueId
) -> Observation:
    posted = comments.issue_comments(tracker.issues, issue)
    if isinstance(posted, ReadFailure):
        return observed
    return noted(observed, posted)


def read(tracker: Tracker, issue: IssueId) -> Observation | ReadFailure:
    located = _located(tracker, issue)
    match located:
        case ReadFailure():
            return located
        case _Gone(observation=observation):
            return observation
        case _Found(record=record):
            observed = _verified(tracker, issue, record)
            if isinstance(observed, ReadFailure):
                return observed
            return _with_notes(tracker, observed, issue)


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
