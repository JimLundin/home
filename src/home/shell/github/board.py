from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, Field, JsonValue, TypeAdapter

from home.core.github.access import (
    AccessError,
    Repository,
    read_failure,
    repository_parse,
)
from home.core.github.board import (
    PRIORITY,
    STAGE,
    STATUS,
    Added,
    FieldName,
    FieldValue,
    Held,
    StatusField,
    StatusOption,
    View,
    Workflow,
    access_report,
    add_request,
    added_items,
    held,
    option_for,
)
from home.core.issue.comment import SendRejected, SendUnknown
from home.core.issue.tracking import ReadFailure
from home.shell.github.client import (
    Client,
    Envelope,
    connect_board,
    decoded,
    fetch,
    graphql,
)
lazy from home.core.backend.root import Selection
lazy from home.core.flow.vocabulary import Flow
lazy from home.core.ids import ProjectId
lazy from home.core.issue.comment import SendFailure
lazy from home.shell.github.client import Host

ADDED_PER_REQUEST = 10

OPEN_PAGE_SIZE = 100

VIEW = "query($board: ID!) { node(id: $board) { ... on ProjectV2 { url fields(first: 50) { nodes { ... on ProjectV2SingleSelectField { id name options { id name color description } } } } workflows(first: 50) { nodes { name enabled } } } } }"

CREATE = "mutation($owner: ID!, $repository: ID!, $title: String!) { createProjectV2(input: {ownerId: $owner, repositoryId: $repository, title: $title}) { projectV2 { id url } } }"

FIELD = "mutation($board: ID!, $name: String!, $options: [ProjectV2SingleSelectFieldOptionInput!]!) { createProjectV2Field(input: {projectId: $board, dataType: SINGLE_SELECT, name: $name, singleSelectOptions: $options}) { projectV2Field { ... on ProjectV2SingleSelectField { id } } } }"

TYPES = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { issueTypes(first: 25) { nodes { name } } } }"

OPTIONS = "mutation($field: ID!, $options: [ProjectV2SingleSelectFieldOptionInput!]!) { updateProjectV2Field(input: {fieldId: $field, singleSelectOptions: $options}) { projectV2Field { ... on ProjectV2SingleSelectField { id } } } }"

ITEMS = "query($board: ID!, $after: String) { node(id: $board) { ... on ProjectV2 { items(first: 100, after: $after) { pageInfo { hasNextPage endCursor } nodes { content { ... on Issue { id } } fieldValues(first: 20) { nodes { ... on ProjectV2ItemFieldSingleSelectValue { name field { ... on ProjectV2SingleSelectField { name } } } } } } } } } }"

FIND = "query($owner: String!, $name: String!, $number: Int!, $board: ID!, $field: String!) { repository(owner: $owner, name: $name) { issue(number: $number) { id } } node(id: $board) { ... on ProjectV2 { field(name: $field) { ... on ProjectV2SingleSelectField { id options { id name color description } } } } } }"

SET = "mutation($board: ID!, $item: ID!, $field: ID!, $option: String!) { updateProjectV2ItemFieldValue(input: {projectId: $board, itemId: $item, fieldId: $field, value: {singleSelectOptionId: $option}}) { projectV2Item { id } } }"


class Nodes[T](BaseModel, frozen=True):
    nodes: Sequence[T]


class OptionNode(BaseModel, frozen=True):
    id: str | None = None
    name: str
    color: str
    description: str = ""

    def option(self) -> StatusOption:
        return StatusOption(self.id, self.name, self.color, self.description)


class FieldNode(BaseModel, frozen=True):
    name: str | None = None
    id: str | None = None
    options: Sequence[OptionNode] | None = None

    def select(self) -> StatusField | None:
        match self:
            case FieldNode(id=str() as field_id, options=list() as options):
                return StatusField(
                    field_id, FrozenList(option.option() for option in options)
                )
            case _:
                return None


class BoardNode(BaseModel, frozen=True):
    url: str
    fields: Nodes[FieldNode]
    workflows: Nodes[Workflow]


class Viewed(BaseModel, frozen=True):
    node: BoardNode | None = None


class SelectField(BaseModel, frozen=True):
    id: str
    options: Sequence[OptionNode]


class TypeName(BaseModel, frozen=True):
    name: str


class Types(BaseModel, frozen=True):
    types: Nodes[TypeName] = Field(alias="issueTypes")


class Typed(BaseModel, frozen=True):
    repository: Types | None = None


class Made(BaseModel, frozen=True):
    id: str
    url: str


class CreatedProject(BaseModel, frozen=True):
    project: Made = Field(alias="projectV2")


class Created(BaseModel, frozen=True):
    create: CreatedProject = Field(alias="createProjectV2")


class FieldValueNode(BaseModel, frozen=True):
    name: str | None = None
    field: FieldName | None = None

    def value(self) -> FieldValue:
        return FieldValue(self.name, self.field)


class PageInfo(BaseModel, frozen=True):
    more: bool = Field(alias="hasNextPage")
    end: str | None = Field(default=None, alias="endCursor")


class ItemContent(BaseModel, frozen=True):
    id: str | None = None


class ItemNode(BaseModel, frozen=True):
    content: ItemContent | None = None
    values: Nodes[FieldValueNode] | None = Field(
        default=None, alias="fieldValues"
    )


class ItemPage(BaseModel, frozen=True):
    info: PageInfo = Field(alias="pageInfo")
    nodes: Sequence[ItemNode]


class BoardItems(BaseModel, frozen=True):
    items: ItemPage


class ItemsRead(BaseModel, frozen=True):
    node: BoardItems | None = None


class Content(BaseModel, frozen=True):
    id: str


class Found(BaseModel, frozen=True):
    issue: Content | None = None


class Fielded(BaseModel, frozen=True):
    field: SelectField | None = None


class Located(BaseModel, frozen=True):
    repository: Found | None = None
    node: Fielded | None = None


class Listed(BaseModel, frozen=True):
    node_id: str
    pull_request: JsonValue | None = None


class RepositoryOwner(BaseModel, frozen=True):
    node_id: str | None = None


class RepositoryNodes(BaseModel, frozen=True):
    full_name: str | None = None
    node_id: str | None = None
    owner: RepositoryOwner | None = None


VIEWED = Envelope[Viewed]

TYPED = Envelope[Typed]

CREATED = Envelope[Created]

ITEMS_READ = Envelope[ItemsRead]

LOCATED = Envelope[Located]

ADDED = Envelope[Mapping[str, Added]]

ACKNOWLEDGED = Envelope[Mapping[str, JsonValue]]

OPEN_ISSUES = TypeAdapter(Sequence[Listed])

REPOSITORY_NODES = TypeAdapter(RepositoryNodes)


@dataclass(frozen=True, slots=True)
class Items:
    client: Client
    id: str


@dataclass(frozen=True, slots=True)
class Holdings:
    values: FrozenOrderedDict[str, FrozenList[FieldValue]]

    def held(self, issue: str, flow: Flow, project: ProjectId) -> Held:
        return held(flow.board(project), self.values.get(issue, FrozenList()))


@dataclass(frozen=True, slots=True)
class OwnerAndRepository:
    owner: str
    repository: str


def _single_select(node: BoardNode, name: str) -> StatusField | None:
    found = next(
        (field for field in node.fields.nodes if field.name == name), None
    )
    return found.select() if found is not None else None


def board(client: Client, board_id: str) -> View | AccessError:
    viewed = graphql(client, VIEW, {"board": board_id}, VIEWED)
    if isinstance(viewed, AccessError):
        return viewed
    node = viewed.node
    if node is None:
        return AccessError.REPOSITORY_UNAVAILABLE
    return View(
        node.url,
        _single_select(node, STATUS),
        _single_select(node, STAGE),
        _single_select(node, PRIORITY),
        FrozenList(node.workflows.nodes),
    )


def create_board(
    client: Client, owner: str, repository: str, title: str
) -> Made | AccessError:
    created = graphql(
        client,
        CREATE,
        {"owner": owner, "repository": repository, "title": title},
        CREATED,
    )
    if isinstance(created, AccessError):
        return created
    return created.create.project


def _options_input(options: Sequence[StatusOption]) -> JsonValue:
    return [
        OptionNode(
            id=option.id,
            name=option.name,
            color=option.color,
            description=option.description,
        ).model_dump(exclude_none=True)
        for option in options
    ]


def set_status_options(
    client: Client, field: str, options: Sequence[StatusOption]
) -> AccessError | None:
    reply = graphql(
        client,
        OPTIONS,
        {"field": field, "options": _options_input(options)},
        ACKNOWLEDGED,
    )
    return reply if isinstance(reply, AccessError) else None


def create_field(
    client: Client, board_id: str, name: str, options: Sequence[StatusOption]
) -> AccessError | None:
    reply = graphql(
        client,
        FIELD,
        {"board": board_id, "name": name, "options": _options_input(options)},
        ACKNOWLEDGED,
    )
    return reply if isinstance(reply, AccessError) else None


def issue_types(client: Client) -> FrozenList[str] | AccessError:
    reply = graphql(
        client,
        TYPES,
        {"owner": client.repository.owner, "name": client.repository.name},
        TYPED,
    )
    if isinstance(reply, AccessError):
        return reply
    if reply.repository is None:
        return AccessError.REPOSITORY_UNAVAILABLE
    return FrozenList(named.name for named in reply.repository.types.nodes)


def _added(
    client: Client, board_id: str, chunk: Sequence[str]
) -> FrozenList[str] | AccessError:
    query, variables = add_request(board_id, chunk)
    reply = graphql(client, query, variables, ADDED)
    match reply:
        case AccessError():
            return reply
        case _:
            added = added_items(reply, len(chunk))
            return added if added is not None else AccessError.REQUEST_FAILED


def add_items(
    client: Client, board_id: str, content: Sequence[str]
) -> FrozenList[str] | AccessError:
    items: FrozenList[str] = FrozenList()
    for start in range(0, len(content), ADDED_PER_REQUEST):
        added = _added(
            client, board_id, content[start : start + ADDED_PER_REQUEST]
        )
        match added:
            case AccessError():
                return added
            case _:
                items = FrozenList((*items, *added))
    return items


def node_ids(client: Client) -> OwnerAndRepository | AccessError:
    repository = client.repository
    reply = fetch(client, "GET", f"/repos/{repository.owner}/{repository.name}")
    if isinstance(reply, AccessError):
        return reply
    match decoded(reply, REPOSITORY_NODES):
        case RepositoryNodes(
            full_name=str() as full_name,
            node_id=str() as node,
            owner=RepositoryOwner(node_id=str() as owner),
        ) if repository.matches(full_name):
            return OwnerAndRepository(owner, node)
        case RepositoryNodes():
            return AccessError.REPOSITORY_UNAVAILABLE
        case failure:
            return failure


def _open_page(
    client: Client, route: str, page: int
) -> Sequence[Listed] | AccessError:
    query = {
        "state": "open",
        "per_page": str(OPEN_PAGE_SIZE),
        "page": str(page),
    }
    reply = fetch(client, "GET", route, query)
    match reply:
        case AccessError():
            return reply
        case _:
            return decoded(reply, OPEN_ISSUES)


def open_issues(client: Client) -> FrozenList[str] | AccessError:
    repository = client.repository
    route = f"/repos/{repository.owner}/{repository.name}/issues"
    found: FrozenList[str] = FrozenList()
    page = 1
    while True:
        listed = _open_page(client, route, page)
        match listed:
            case AccessError():
                return listed
            case _:
                found = FrozenList((
                    *found,
                    *(i.node_id for i in listed if i.pull_request is None),
                ))
        if len(listed) != OPEN_PAGE_SIZE:
            return found
        page += 1


def _item_page(items: Items, after: str | None) -> ItemPage | ReadFailure:
    reply = graphql(
        items.client, ITEMS, {"board": items.id, "after": after}, ITEMS_READ
    )
    if isinstance(reply, AccessError):
        return read_failure(reply)
    if reply.node is None:
        return ReadFailure.UNAVAILABLE
    return reply.node.items


def _values(item: ItemNode) -> FrozenList[FieldValue]:
    values = item.values.nodes if item.values is not None else ()
    return FrozenList(value.value() for value in values)


def _held_items(page: ItemPage) -> Iterable[tuple[str, FrozenList[FieldValue]]]:
    return (
        (item.content.id, _values(item))
        for item in page.nodes
        if item.content is not None and item.content.id is not None
    )


def holdings(items: Items) -> Holdings | ReadFailure:
    found: list[tuple[str, FrozenList[FieldValue]]] = []
    after: str | None = None
    while True:
        page = _item_page(items, after)
        if isinstance(page, ReadFailure):
            return page
        found.extend(_held_items(page))
        if not page.info.more:
            return Holdings(FrozenOrderedDict(found))
        after = page.info.end


def held_on_board(
    items: Items, issues: Sequence[str], flow: Flow, project: ProjectId
) -> FrozenList[Held] | ReadFailure:
    if not issues:
        return FrozenList()
    read = holdings(items)
    if isinstance(read, ReadFailure):
        return read
    return FrozenList(read.held(issue, flow, project) for issue in issues)


def _unsent(error: AccessError) -> SendFailure:
    if error is AccessError.REQUEST_FAILED:
        return SendUnknown()
    return SendRejected(read_failure(error))


def _item_id(items: Items, content: Content) -> str | SendFailure:
    added = add_items(items.client, items.id, [content.id])
    match added:
        case AccessError():
            return _unsent(added)
        case _:
            return next(iter(added), SendUnknown())


def _located(items: Items, number: int, field: str) -> Located | SendFailure:
    repository = items.client.repository
    found = graphql(
        items.client,
        FIND,
        {
            "owner": repository.owner,
            "name": repository.name,
            "number": number,
            "board": items.id,
            "field": field,
        },
        LOCATED,
    )
    return _unsent(found) if isinstance(found, AccessError) else found


def _moved(
    items: Items, content: Content, field_id: str, option_id: str
) -> SendFailure | None:
    match _item_id(items, content):
        case str() as item:
            reply = graphql(
                items.client,
                SET,
                {
                    "board": items.id,
                    "item": item,
                    "field": field_id,
                    "option": option_id,
                },
                ACKNOWLEDGED,
            )
            return _unsent(reply) if isinstance(reply, AccessError) else None
        case failure:
            return failure


def _chosen(
    items: Items, content: Content, selected: SelectField | None, to: str
) -> SendFailure | None:
    options = selected.options if selected is not None else ()
    option = option_for(FrozenList(node.option() for node in options), to)
    match (selected, option):
        case (SelectField(id=field_id), StatusOption(id=str() as option_id)):
            return _moved(items, content, field_id, option_id)
        case _:
            return SendRejected(ReadFailure.INVALID_CONFIGURATION)


def set_field(
    items: Items, number: int, field: str, to: str
) -> SendFailure | None:
    match _located(items, number, field):
        case Located(repository=Found(issue=Content() as content), node=node):
            selected = node.field if node is not None else None
            return _chosen(items, content, selected, to)
        case Located():
            return SendRejected(ReadFailure.DELETED)
        case failure:
            return failure


def viewed(host: Host, selection: Selection) -> View | AccessError | None:
    match repository_parse(selection.resource):
        case Repository() as repository:
            client = connect_board(host, repository)
        case failure:
            return failure
    if isinstance(client, AccessError):
        return client
    return (
        board(client, selection.board) if selection.board is not None else None
    )


def access_line(host: Host, selection: Selection) -> tuple[str, bool]:
    return access_report(viewed(host, selection))
