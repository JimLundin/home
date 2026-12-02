from collections.abc import Sequence
from typing import TYPE_CHECKING

from ordered import FrozenList
from pydantic import TypeAdapter

from home.core.github.access import AccessError, read_failure
from home.core.github.milestone import (
    Assign,
    Native,
    numbered,
    record,
    route,
    write,
)
from home.core.issue.comment import SendInvalid, SendRejected
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.shell.github.client import (
    Client,
    Response,
    decoded,
    fetch,
    pages,
    sent,
)
lazy from home.core.issue.comment import SendFailure

if TYPE_CHECKING:
    from home.core.milestone.root import Milestone, Record

NATIVES = TypeAdapter(Sequence[Native])

NATIVE = TypeAdapter(Native)


def _refused(failure: object) -> Refused:
    return Refused(f"GitHub's milestones: {failure}")


def _native_milestones(client: Client) -> FrozenList[Native] | ReadFailure:
    return pages(client, route(client.repository), {"state": "all"}, NATIVES)


def _writer(client: Client) -> Refused | None:
    if client.writes:
        return None
    return Refused(
        f"the credential of {client.repository} doesn't write issues"
    )


def _records(natives: Sequence[Native]) -> FrozenList[Record] | Refused:
    found: FrozenList[Record] = FrozenList()
    for native in natives:
        kept = record(native)
        if isinstance(kept, Refused):
            return _refused(kept.reason)
        found = FrozenList((*found, kept))
    return found


def listed(client: Client) -> FrozenList[Record] | Refused:
    natives = _native_milestones(client)
    if isinstance(natives, ReadFailure):
        return _refused(natives)
    return _records(natives)


def _wanted(client: Client, title: str) -> int | SendFailure:
    held = _native_milestones(client)
    if isinstance(held, ReadFailure):
        return SendRejected(held)
    number = numbered(held, title)
    return number if number is not None else SendInvalid()


def _assign(
    client: Client, number: int, milestone: int | None
) -> SendFailure | None:
    reply = sent(
        client,
        "PATCH",
        f"/repos/{client.repository}/issues/{number}",
        Assign(milestone=milestone).model_dump_json(),
    )
    return None if isinstance(reply, Response) else reply


def set_milestone(
    client: Client, number: int, to: str | None
) -> SendFailure | None:
    if to is None:
        return _assign(client, number, None)
    wanted = _wanted(client, to)
    if isinstance(wanted, int):
        return _assign(client, number, wanted)
    return wanted


def open_milestone(client: Client, opened: Milestone) -> Record | Refused:
    unwritable = _writer(client)
    if unwritable is not None:
        return unwritable
    reply = fetch(
        client,
        "POST",
        route(client.repository),
        body=write(opened).model_dump_json(),
    )
    if isinstance(reply, AccessError):
        return _refused(read_failure(reply))
    native = decoded(reply, NATIVE)
    if isinstance(native, AccessError):
        return _refused(ReadFailure.INVALID_RESPONSE)
    kept = record(native)
    return _refused(kept.reason) if isinstance(kept, Refused) else kept


def save(client: Client, kept: Record) -> Refused | None:
    unwritable = _writer(client)
    if unwritable is not None:
        return unwritable
    reply = fetch(
        client,
        "PATCH",
        f"{route(client.repository)}/{kept.key}",
        body=write(kept.milestone).model_dump_json(),
    )
    if isinstance(reply, AccessError):
        return _refused(read_failure(reply))
    return None
