lazy from collections.abc import Sequence

from ordered import FrozenList
from pydantic import BaseModel, Field, TypeAdapter

from home.core.flow.command import ME
from home.core.github.access import AccessError, read_failure
from home.core.github.routes import address_of, address_route
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.shell.github.board import ACKNOWLEDGED
from home.shell.github.client import (
    Client,
    Envelope,
    Response,
    decoded,
    fetch,
    graphql,
    sent,
)
from home.shell.github.write import failed
lazy from home.core.issue_ids import IssueId

HEAD = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { id defaultBranchRef { target { oid } } } }"

LINK = "mutation($issue: ID!, $repository: ID!, $oid: GitObjectID!, $name: String!) { createLinkedBranch(input: {issueId: $issue, repositoryId: $repository, oid: $oid, name: $name}) { linkedBranch { id } } }"


class Login(BaseModel, frozen=True):
    login: str


class Assignees(BaseModel, frozen=True):
    assignees: Sequence[str]


class Target(BaseModel, frozen=True):
    oid: str


class Ref(BaseModel, frozen=True):
    target: Target


class Head(BaseModel, frozen=True):
    id: str
    default: Ref | None = Field(default=None, alias="defaultBranchRef")


class Headed(BaseModel, frozen=True):
    repository: Head | None = None


USER = TypeAdapter(Login)

HEADED = Envelope[Headed]


def _unreached(error: AccessError | ReadFailure) -> Refused:
    reason = read_failure(error) if isinstance(error, AccessError) else error
    return Refused(f"the tracker: {reason}")


def _login(client: Client, user: str) -> str | Refused:
    if user != ME:
        return user
    reply = fetch(client, "GET", "/user")
    if isinstance(reply, AccessError):
        return _unreached(reply)
    me = decoded(reply, USER)
    return _unreached(me) if isinstance(me, AccessError) else me.login


def assign(
    client: Client, issue: IssueId, users: Sequence[str]
) -> Refused | None:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return _unreached(address)
    logins = FrozenList(_login(client, user) for user in users)
    refused = next((each for each in logins if isinstance(each, Refused)), None)
    if refused is not None:
        return refused
    route = f"{address_route(address, client.repository)}/assignees"
    body = Assignees(assignees=[str(each) for each in logins])
    reply = sent(client, "POST", route, body.model_dump_json())
    return None if isinstance(reply, Response) else failed(reply)


def link_branch(client: Client, node: str, branch: str) -> Refused | None:
    repository = client.repository
    head = graphql(
        client,
        HEAD,
        {"owner": repository.owner, "name": repository.name},
        HEADED,
    )
    if isinstance(head, AccessError):
        return _unreached(head)
    match head.repository:
        case Head(id=found, default=Ref(target=Target(oid=oid))):
            pass
        case _:
            return Refused(f"{repository} has no default branch to branch from")
    made = graphql(
        client,
        LINK,
        {"issue": node, "repository": found, "oid": oid, "name": branch},
        ACKNOWLEDGED,
    )
    return _unreached(made) if isinstance(made, AccessError) else None
