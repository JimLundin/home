from pathlib import Path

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


def _read(target: Store, path: Path, found: Transcript, cursor: str) -> int:
    start = sessions.offset(store.position(target, cursor))
    chunk = files.tail(path, start)
    if isinstance(chunk, Refused):
        return 0
    lines = sessions.complete(chunk)
    if not lines:
        return 0
    tally = sessions.tallied(lines)
    _ = target.begin()
    _ = target.execute(
        sessions.UPSERT,
        sessions.row(found, tally, sessions.description(_meta(path))),
    )
    store.advance(target, cursor, str(start + len(lines)))
    _ = target.commit()
    return 1


def collect(target: Store, sources: Sources) -> str:
    root = sources.home / PROJECTS
    read = 0
    for pattern in PATTERNS:
        for path in sorted(root.glob(pattern)):
            relative = path.relative_to(root)
            found = sessions.transcript(relative.parts)
            if found is not None:
                read += _read(
                    target, path, found, sessions.source(relative.as_posix())
                )
    return f"agent_sessions: {read} transcripts read\n"
