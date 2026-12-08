from dataclasses import dataclass
lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.refusal import Refused
from home.core.table import aligned

USAGE = 'home stats collect | home stats query "<sql>"'


@dataclass(frozen=True, slots=True)
class Query:
    sql: str


@dataclass(frozen=True, slots=True)
class Collect:
    pass


type Asked = Query | Collect


def asked(arguments: Sequence[str]) -> Asked | Refused:
    match arguments:
        case ["collect"]:
            return Collect()
        case ["query", sql]:
            return Query(sql)
        case _:
            return Refused(USAGE)


def _cell(value: object) -> str:
    return str(value) if value is not None else ""


def rendered(
    columns: FrozenList[str], rows: FrozenList[FrozenList[object]]
) -> str:
    if not columns:
        return ""
    return aligned(
        FrozenList((columns, *(FrozenList(map(_cell, row)) for row in rows)))
    )
