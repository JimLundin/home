from ordered import FrozenList
from pydantic import BaseModel, Field

from home.core.github.access import AccessError
from home.core.lane import QUEUE_REFS, Entry, Queue
from home.core.refusal import Refused
from home.shell.github.client import Envelope, connect, graphql
lazy from home.core.backend.root import Selection
lazy from home.shell.github.board import Nodes
lazy from home.shell.github.client import Host

MERGE_QUEUE = "query($owner: String!, $name: String!, $refs: String!) { repository(owner: $owner, name: $name) { defaultBranchRef { name } mergeQueue { entries(first: 100) { nodes { position pullRequest { number } } } } refs(refPrefix: $refs, first: 100) { nodes { name } } } }"


class Numbered(BaseModel, frozen=True):
    number: int


class EntryNode(BaseModel, frozen=True):
    position: int
    pull: Numbered = Field(alias="pullRequest")


class Entries(BaseModel, frozen=True):
    entries: Nodes[EntryNode]


class Named(BaseModel, frozen=True):
    name: str


class QueueRepository(BaseModel, frozen=True):
    default: Named = Field(alias="defaultBranchRef")
    queue: Entries | None = Field(alias="mergeQueue")
    refs: Nodes[Named]


class QueueRead(BaseModel, frozen=True):
    repository: QueueRepository

    def queue(self) -> Queue:
        found = self.repository
        nodes = found.queue.entries.nodes if found.queue is not None else ()
        return Queue(
            found.default.name,
            FrozenList(
                Entry(node.position, node.pull.number) for node in nodes
            ),
            FrozenList(ref.name for ref in found.refs.nodes),
        )


QUEUED = Envelope[QueueRead]


def _unread(error: AccessError) -> Refused:
    return Refused(f"merge queue: {error}")


def queued(host: Host, selection: Selection) -> Queue | Refused:
    client = connect(host, selection)
    if isinstance(client, AccessError):
        return _unread(client)
    repository = client.repository
    read = graphql(
        client,
        MERGE_QUEUE,
        {
            "owner": repository.owner,
            "name": repository.name,
            "refs": QUEUE_REFS,
        },
        QUEUED,
    )
    return _unread(read) if isinstance(read, AccessError) else read.queue()
