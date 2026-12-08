from ordered import FrozenList
from pydantic import AwareDatetime, BaseModel, Field

from home.core.github.access import AccessError
from home.core.lane import Opened, Pull
from home.core.refusal import Refused
from home.shell.github.client import Envelope, connect, graphql
lazy from home.core.backend.root import Selection
lazy from home.shell.github.board import Nodes
lazy from home.shell.github.client import Host

OPEN_PULLS = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { defaultBranchRef { name } pullRequests(states: OPEN, first: 100) { nodes { number headRefName baseRefName createdAt files(first: 100) { nodes { path } } } } } }"


class Changed(BaseModel, frozen=True):
    path: str


class PullNode(BaseModel, frozen=True):
    number: int
    head: str = Field(alias="headRefName")
    base: str = Field(alias="baseRefName")
    created: AwareDatetime = Field(alias="createdAt")
    files: Nodes[Changed]

    def pull(self) -> Pull:
        return Pull(
            self.number,
            self.head,
            self.base,
            self.created,
            FrozenList(changed.path for changed in self.files.nodes),
        )


class Branch(BaseModel, frozen=True):
    name: str


class PullRepository(BaseModel, frozen=True):
    default: Branch = Field(alias="defaultBranchRef")
    pulls: Nodes[PullNode] = Field(alias="pullRequests")


class PullsRead(BaseModel, frozen=True):
    repository: PullRepository

    def opened(self) -> Opened:
        found = self.repository
        return Opened(
            found.default.name,
            FrozenList(node.pull() for node in found.pulls.nodes),
        )


PULLS = Envelope[PullsRead]


def _unread(error: AccessError) -> Refused:
    return Refused(f"pull requests: {error}")


def opened(host: Host, selection: Selection) -> Opened | Refused:
    client = connect(host, selection)
    if isinstance(client, AccessError):
        return _unread(client)
    repository = client.repository
    read = graphql(
        client,
        OPEN_PULLS,
        {"owner": repository.owner, "name": repository.name},
        PULLS,
    )
    return _unread(read) if isinstance(read, AccessError) else read.opened()
