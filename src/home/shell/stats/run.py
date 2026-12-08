from pathlib import Path
from typing import TYPE_CHECKING

from ordered import FrozenList

from home.core.refusal import Refused
from home.core.stats.command import Collect, Query, asked, rendered
from home.shell.stats import agents, github, issues, store
from home.shell.stats.sources import Sources

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

    from home.shell.github.client import Host
    from home.shell.stats.store import Store

FAILED = 1

USAGE_EXIT = 2

NO_HOME = "home: no home folder: set HOME\n"

COLLECTORS: FrozenList[Callable[[Store, Sources], str]] = FrozenList((
    agents.collect,
    github.collect,
    issues.collect,
))


def _query(target: Store, sql: str) -> tuple[str, int]:
    match store.query(target, sql):
        case Refused(reason):
            return f"home: {reason}\n", FAILED
        case columns, rows:
            return rendered(columns, rows), 0


def answered(
    arguments: Sequence[str],
    user: str | None,
    root: Path | None,
    host: Host | Refused,
    now: datetime,
) -> tuple[str, int]:
    if user is None:
        return NO_HOME, USAGE_EXIT
    wanted = asked(arguments)
    if isinstance(wanted, Refused):
        return f"usage: {wanted.reason}\n", USAGE_EXIT
    home = Path(user)
    with store.opened(home) as target:
        match wanted:
            case Query(sql):
                return _query(target, sql)
            case Collect():
                sources = Sources(home, root, host, now)
                return "".join(
                    collector(target, sources) for collector in COLLECTORS
                ), 0
