from dataclasses import dataclass
from datetime import datetime
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.decoding import Invalid, decode_json

SOURCE = "claude:"

TRANSCRIPT = ".jsonl"

SUB_AGENT = "agent-"

TOOL_CALL = "tool_use"

TURN = "assistant"

UPSERT = """insert into agent_sessions values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
on conflict (session_id) do update set
    parent_session = coalesce(agent_sessions.parent_session, excluded.parent_session),
    project = coalesce(agent_sessions.project, excluded.project),
    description = coalesce(excluded.description, agent_sessions.description),
    started_at = least(agent_sessions.started_at, excluded.started_at),
    ended_at = greatest(agent_sessions.ended_at, excluded.ended_at),
    tool_calls = agent_sessions.tool_calls + excluded.tool_calls,
    input_tokens = agent_sessions.input_tokens + excluded.input_tokens,
    output_tokens = agent_sessions.output_tokens + excluded.output_tokens,
    cache_read_tokens = agent_sessions.cache_read_tokens + excluded.cache_read_tokens"""


@dataclass(frozen=True, slots=True)
class Entry:
    type: str
    timestamp: str | None = None
    cwd: str | None = None


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Block:
    type: str


@dataclass(frozen=True, slots=True)
class Message:
    id: str
    usage: Usage
    content: Sequence[Block]


@dataclass(frozen=True, slots=True)
class Turn:
    message: Message


@dataclass(frozen=True, slots=True)
class Meta:
    description: str | None = None


@dataclass(frozen=True, slots=True)
class Transcript:
    session: str
    parent: str | None


@dataclass(frozen=True, slots=True)
class Tally:
    project: str | None
    started: datetime | None
    ended: datetime | None
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int


def transcript(parts: Sequence[str]) -> Transcript | None:
    match parts:
        case [_, name] if name.endswith(TRANSCRIPT):
            return Transcript(name.removesuffix(TRANSCRIPT), None)
        case [_, parent, "subagents", name] if name.startswith(
            SUB_AGENT
        ) and name.endswith(TRANSCRIPT):
            return Transcript(
                name.removeprefix(SUB_AGENT).removesuffix(TRANSCRIPT), parent
            )
        case _:
            return None


def source(relative: str) -> str:
    return SOURCE + relative


def offset(position: str | None) -> int:
    return int(position) if position is not None else 0


def complete(chunk: bytes) -> bytes:
    return chunk[: chunk.rfind(b"\n") + 1]


def description(meta: bytes | None) -> str | None:
    decoded = decode_json(meta, Meta) if meta is not None else None
    return decoded.description if isinstance(decoded, Meta) else None


def _entries(lines: FrozenList[bytes]) -> FrozenList[tuple[bytes, Entry]]:
    return FrozenList(
        (line, entry)
        for line in lines
        if not isinstance(entry := decode_json(line, Entry), Invalid)
    )


def _messages(entries: FrozenList[tuple[bytes, Entry]]) -> FrozenList[Message]:
    return FrozenList(
        turn.message
        for line, entry in entries
        if entry.type == TURN
        and not isinstance(turn := decode_json(line, Turn), Invalid)
    )


def tallied(chunk: bytes) -> Tally:
    entries = _entries(FrozenList(chunk.splitlines()))
    times = FrozenList(
        datetime.fromisoformat(entry.timestamp)
        for _, entry in entries
        if entry.timestamp is not None
    )
    messages = _messages(entries)
    usages = FrozenOrderedDict(
        (message.id, message.usage) for message in messages
    ).values()
    return Tally(
        next(
            (entry.cwd for _, entry in entries if entry.cwd is not None), None
        ),
        min(times, default=None),
        max(times, default=None),
        sum(
            block.type == TOOL_CALL
            for message in messages
            for block in message.content
        ),
        sum(usage.input_tokens for usage in usages),
        sum(usage.output_tokens for usage in usages),
        sum(usage.cache_read_input_tokens for usage in usages),
    )


def row(
    found: Transcript, tally: Tally, described: str | None
) -> FrozenList[object]:
    return FrozenList((
        found.session,
        found.parent,
        tally.project,
        described,
        tally.started,
        tally.ended,
        tally.tool_calls,
        tally.input_tokens,
        tally.output_tokens,
        tally.cache_read_tokens,
    ))
