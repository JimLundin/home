from collections.abc import Sequence
from typing import TYPE_CHECKING

from ordered import FrozenList
from pydantic import TypeAdapter

from home.core.github.access import AccessError
from home.core.github.milestone import (
    Assign,
    Native,
    numbered,
    record,
    route,
    written,
)
from home.core.issue.comment import SendInvalid, SendRejected, send_text
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.shell.github.client import Client, Response, decoded, pages, sent
lazy from home.core.issue.comment import SendFailure

if TYPE_CHECKING:
    from home.core.milestone.root import Milestone, Record

NATIVES = TypeAdapter(Sequence[Native])

NATIVE = TypeAdapter(Native)


def _refused(failure: object) -> Refused:
    return Refused(f"GitHub's milestones: {failure}")


def _native_milestones(client: Client) -> FrozenList[Native] | ReadFailure:
    return pages(client, route(client.repository), {"state": "all"}, NATIVES)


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
    match sent(client, "POST", route(client.repository), written(opened)):
        case Response() as reply:
            native = decoded(reply, NATIVE)
        case failure:
            return _refused(send_text(failure))
    if isinstance(native, AccessError):
        return _refused(ReadFailure.INVALID_RESPONSE)
    kept = record(native)
    return _refused(kept.reason) if isinstance(kept, Refused) else kept


def save(client: Client, kept: Record) -> Refused | None:
    reply = sent(
        client,
        "PATCH",
        f"{route(client.repository)}/{kept.key}",
        written(kept.milestone),
    )
    return None if isinstance(reply, Response) else _refused(send_text(reply))
