from pathlib import Path

import duckdb
from ordered import FrozenList

from home.core.refusal import Refused
from home.core.stats.schema import CURSOR_READ, CURSOR_WRITE, TABLES, UTC

STORE = Path(".local", "share", "home", "stats.duckdb")

type Store = duckdb.DuckDBPyConnection


def opened(home: Path) -> Store:
    path = home / STORE
    path.parent.mkdir(parents=True, exist_ok=True)
    store = duckdb.connect(path)
    for table in (UTC, *TABLES):
        _ = store.execute(table)
    return store


def position(store: Store, source: str) -> str | None:
    match store.execute(CURSOR_READ, (source,)).fetchone():
        case (str() as at,):
            return at
        case _:
            return None


def advance(store: Store, source: str, at: str) -> None:
    _ = store.execute(CURSOR_WRITE, (source, at))


def query(
    store: Store, sql: str
) -> tuple[FrozenList[str], FrozenList[FrozenList[object]]] | Refused:
    try:
        result = store.execute(sql)
        described = result.description or ()
        rows = result.fetchall() if described else ()
    except duckdb.Error as error:
        return Refused(str(error))
    return (
        FrozenList(column for column, *_ in described),
        FrozenList(FrozenList(row) for row in rows),
    )
