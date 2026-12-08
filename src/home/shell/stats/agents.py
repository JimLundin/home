from itertools import chain
from pathlib import Path

from ordered import FrozenList

from home.core.refusal import Refused
from home.core.stats import sessions
from home.shell import files
from home.shell.stats import store
lazy from home.core.stats.sessions import Transcript
lazy from home.shell.stats.sources import Sources
lazy from home.shell.stats.store import Store

PROJECTS = Path(".claude", "projects")

PATTERNS = ("*/*.jsonl", "*/*/subagents/*.jsonl")


def _meta(path: Path) -> bytes | None:
    meta = path.with_suffix(".meta.json")
    read = files.tail(meta, 0) if meta.is_file() else None
    return None if isinstance(read, Refused) else read


def _read(
    target: Store, path: Path, found: Transcript, cursor: str, home: Path
) -> int:
    start = sessions.position_read(store.position(target, cursor))
    chunk = files.tail(path, start.offset)
    if isinstance(chunk, Refused):
        return 0
    lines = sessions.complete(chunk)
    if not lines:
        return 0
    tally = sessions.tallied(lines, start.counted, home)
    _ = target.begin()
    _ = target.execute(
        sessions.UPSERT,
        sessions.row(found, tally, sessions.description(_meta(path))),
    )
    store.advance(
        target,
        cursor,
        sessions.position_text(
            sessions.Position(start.offset + len(lines), tally.counted)
        ),
    )
    _ = target.commit()
    return 1


def _rederive(target: Store, home: Path) -> None:
    held = target.execute(sessions.PROJECTS_HELD).fetchall()
    for move in sessions.moved(FrozenList(map(str, chain(*held))), home):
        _ = target.execute(sessions.PROJECT_MOVE, move)


def collect(target: Store, sources: Sources) -> str:
    home = sources.home
    _rederive(target, home)
    root = home / PROJECTS
    read = 0
    for pattern in PATTERNS:
        for path in sorted(root.glob(pattern)):
            relative = path.relative_to(root)
            found = sessions.transcript(relative.parts)
            if found is not None:
                read += _read(
                    target,
                    path,
                    found,
                    sessions.source(relative.as_posix()),
                    home,
                )
    return f"agent_sessions: {read} transcripts read\n"
