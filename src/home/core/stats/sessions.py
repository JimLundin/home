from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.decoding import Invalid, decode_json

SOURCE = "claude:"

TRANSCRIPT = ".jsonl"

SUB_AGENT = "agent-"

TOOL_CALL = "tool_use"

TURN = "assistant"

PROJECTS = "projects"

WORKTREES = "/.claude/worktrees/"

COUNTED = " "

PROJECTS_HELD = (
    "select distinct project from agent_sessions where project is not null"
)

PROJECT_MOVE = "update agent_sessions set project = ? where project = ?"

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
class Position:
    offset: int
    counted: str | None


@dataclass(frozen=True, slots=True)
class Tally:
    project: str | None
    started: datetime | None
    ended: datetime | None
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    counted: str | None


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


def position_read(text: str | None) -> Position:
    if text is None:
        return Position(0, None)
    offset, _, counted = text.partition(COUNTED)
    return Position(int(offset), counted or None)


def position_text(position: Position) -> str:
    return f"{position.offset}{COUNTED}{position.counted or ''}"


def repository(cwd: str, home: PurePath) -> str:
    within, _, _ = cwd.partition(WORKTREES)
    path = PurePath(within)
    projects = home / PROJECTS
    if path.is_relative_to(projects) and path != projects:
        first, *_ = path.relative_to(projects).parts
        return str(projects / first)
    return within


def moved(held: Sequence[str], home: PurePath) -> FrozenList[tuple[str, str]]:
    return FrozenList(
        (found, project)
        for project in held
        if (found := repository(project, home)) != project
    )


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


def tallied(chunk: bytes, counted: str | None, home: PurePath) -> Tally:
    entries = _entries(FrozenList(chunk.splitlines()))
    times = FrozenList(
        datetime.fromisoformat(entry.timestamp)
        for _, entry in entries
        if entry.timestamp is not None
    )
    messages = _messages(entries)
    usages = FrozenOrderedDict(
        (message.id, message.usage)
        for message in messages
        if message.id != counted
    ).values()
    cwd = next(
        (entry.cwd for _, entry in entries if entry.cwd is not None), None
    )
    return Tally(
        repository(cwd, home) if cwd is not None else None,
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
        next((message.id for message in reversed(messages)), counted),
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
