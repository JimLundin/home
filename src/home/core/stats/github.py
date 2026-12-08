from dataclasses import dataclass
from datetime import UTC, datetime
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedSet

lazy from home.core.github.access import Repository

RUNS = "github:runs:"

PULLS = "github:pulls:"

COMPLETED = "completed"

QUEUE_BRANCH = "gh-readonly-queue/"

QUEUE_PULL = "pr-"

QUEUE_EVENTS = FrozenOrderedSet((
    "added_to_merge_queue",
    "removed_from_merge_queue",
    "merged",
))

STAMP = "%Y-%m-%dT%H:%M:%SZ"

RUN_UPSERT = (
    "insert or replace into runs values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

JOB_UPSERT = "insert or replace into jobs values (?, ?, ?, ?, ?, ?, ?, ?)"

PULL_UPSERT = (
    "insert or replace into pulls values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

QUEUE_CLEAR = "delete from queue_events where repo = ? and pr = ?"

QUEUE_ADD = "insert into queue_events values (?, ?, ?, ?, ?)"

RUN_COMPLETED = "select completed_at from runs where run_id = ?"


@dataclass(frozen=True, slots=True)
class Numbered:
    number: int


@dataclass(frozen=True, slots=True)
class Run:
    id: int
    name: str
    event: str
    status: str
    conclusion: str | None
    head_branch: str | None
    head_sha: str
    pull_requests: Sequence[Numbered]
    created_at: datetime
    run_started_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class Runs:
    workflow_runs: Sequence[Run]


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    run_id: int
    name: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    conclusion: str | None


@dataclass(frozen=True, slots=True)
class Jobs:
    jobs: Sequence[Job]


@dataclass(frozen=True, slots=True)
class Changed:
    number: int
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class Branch:
    ref: str


@dataclass(frozen=True, slots=True)
class Pull:
    number: int
    title: str
    base: Branch
    head: Branch
    created_at: datetime
    merged_at: datetime | None
    closed_at: datetime | None
    additions: int
    deletions: int


@dataclass(frozen=True, slots=True)
class Event:
    event: str
    created_at: datetime | None = None


def runs_route(repository: Repository) -> str:
    return f"/repos/{repository}/actions/runs"


def jobs_route(repository: Repository, run: int) -> str:
    return f"{runs_route(repository)}/{run}/jobs"


def pulls_route(repository: Repository) -> str:
    return f"/repos/{repository}/pulls"


def pull_route(repository: Repository, number: int) -> str:
    return f"{pulls_route(repository)}/{number}"


def timeline_route(repository: Repository, number: int) -> str:
    return f"/repos/{repository}/issues/{number}/timeline"


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(STAMP)


def since(position: str | None, now: datetime) -> datetime:
    if position is not None:
        return datetime.fromisoformat(position)
    day = now.astimezone(UTC)
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _queued_pull(branch: str | None) -> int | None:
    if branch is None or not branch.startswith(QUEUE_BRANCH):
        return None
    _, _, last = branch.rpartition("/")
    number, _, _ = last.removeprefix(QUEUE_PULL).partition("-")
    return int(number) if number.isdecimal() else None


def run_pull(run: Run) -> int | None:
    first = next(iter(run.pull_requests), None)
    return first.number if first is not None else _queued_pull(run.head_branch)


def completed_at(run: Run) -> datetime | None:
    return run.updated_at if run.status == COMPLETED else None


def needs_jobs(run: Run, stored: datetime | None) -> bool:
    finished = completed_at(run)
    return finished is not None and finished != stored


def runs_cursor(runs: Sequence[Run], previous: datetime) -> datetime:
    running = FrozenList(
        run.created_at for run in runs if completed_at(run) is None
    )
    if running:
        return min(running)
    return max((run.created_at for run in runs), default=previous)


def changed(page: Sequence[Changed], after: datetime) -> FrozenList[Changed]:
    return FrozenList(pull for pull in page if pull.updated_at >= after)


def reaches(after: datetime, page: Sequence[Changed]) -> bool:
    return all(pull.updated_at >= after for pull in page)


def pulls_cursor(found: Sequence[Changed], previous: datetime) -> datetime:
    return max((pull.updated_at for pull in found), default=previous)


def run_row(repository: Repository, run: Run) -> FrozenList[object]:
    return FrozenList((
        str(repository),
        run.id,
        run.name,
        run.event,
        run.head_branch,
        run.head_sha,
        run_pull(run),
        run.created_at,
        run.run_started_at,
        completed_at(run),
        run.conclusion,
    ))


def job_row(repository: Repository, job: Job) -> FrozenList[object]:
    return FrozenList((
        str(repository),
        job.id,
        job.run_id,
        job.name,
        job.created_at,
        job.started_at,
        job.completed_at,
        job.conclusion,
    ))


def pull_row(repository: Repository, pull: Pull) -> FrozenList[object]:
    return FrozenList((
        str(repository),
        pull.number,
        pull.title,
        pull.base.ref,
        pull.head.ref,
        pull.created_at,
        pull.merged_at,
        pull.closed_at,
        pull.additions,
        pull.deletions,
    ))


def queue_rows(
    repository: Repository, number: int, events: Sequence[Event]
) -> FrozenList[FrozenList[object]]:
    return FrozenList(
        FrozenList((
            str(repository),
            number,
            event.event,
            event.created_at,
            None,
        ))
        for event in events
        if event.event in QUEUE_EVENTS
    )
