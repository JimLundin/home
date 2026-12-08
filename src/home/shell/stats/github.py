import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
lazy from collections.abc import Callable, Mapping

from ordered import FrozenList, FrozenOrderedDict
from pydantic import TypeAdapter

from home.core import configuration
from home.core.github.access import (
    AccessError,
    Repository,
    read_failure,
    repositories_of,
)
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.core.stats import github
from home.core.stats.github import Changed, Event, Jobs, Pull, Run, Runs
from home.shell import files, parallel
from home.shell.github.client import (
    PAGE_SIZE,
    Client,
    Host,
    connect_board,
    decoded,
    fetch,
    has_next,
    host_of,
)
from home.shell.stats import store
lazy from home.shell.stats.store import Store

TABLES = "runs, jobs, pulls, queue_events"

RUNS_QUERY = "created"

PULLS_QUERY: FrozenOrderedDict[str, str] = FrozenOrderedDict([
    ("state", "all"),
    ("sort", "updated"),
    ("direction", "desc"),
])

RUNS = TypeAdapter(Runs)

JOBS = TypeAdapter(Jobs)

CHANGES = TypeAdapter(Sequence[Changed])

PULL = TypeAdapter(Pull)

EVENTS = TypeAdapter(Sequence[Event])


@dataclass(frozen=True, slots=True)
class Pulled:
    pull: Pull
    events: FrozenList[Event]


def _always(_page: object) -> bool:
    return True


def _page[T](
    client: Client, route: str, asked: Mapping[str, str], schema: TypeAdapter[T]
) -> tuple[T, bool] | ReadFailure:
    reply = fetch(client, "GET", route, asked)
    if isinstance(reply, AccessError):
        return read_failure(reply)
    read = decoded(reply, schema)
    if isinstance(read, AccessError):
        return ReadFailure.INVALID_RESPONSE
    return read, has_next(reply)


def _listed[T](
    client: Client,
    route: str,
    query: Mapping[str, str],
    schema: TypeAdapter[T],
    more: Callable[[T], bool] = _always,
) -> FrozenList[T] | ReadFailure:
    found: FrozenList[T] = FrozenList()
    following = True
    while following:
        asked = {**query, "per_page": PAGE_SIZE, "page": str(len(found) + 1)}
        read = _page(client, route, asked, schema)
        if isinstance(read, ReadFailure):
            return read
        items, later = read
        found = FrozenList((*found, items))
        following = later and more(items)
    return found


def _one[T](
    client: Client, route: str, schema: TypeAdapter[T]
) -> T | ReadFailure:
    reply = fetch(client, "GET", route)
    if isinstance(reply, AccessError):
        return read_failure(reply)
    read = decoded(reply, schema)
    return (
        ReadFailure.INVALID_RESPONSE if isinstance(read, AccessError) else read
    )


def _jobs(client: Client, run: int) -> FrozenList[Jobs] | ReadFailure:
    return _listed(client, github.jobs_route(client.repository, run), {}, JOBS)


def _pulled(client: Client, number: int) -> Pulled | ReadFailure:
    repository = client.repository
    pull = _one(client, github.pull_route(repository, number), PULL)
    if isinstance(pull, ReadFailure):
        return pull
    events = _listed(
        client, github.timeline_route(repository, number), {}, EVENTS
    )
    if isinstance(events, ReadFailure):
        return events
    return Pulled(pull, FrozenList(each for page in events for each in page))


def _many(
    target: Store, sql: str, rows: FrozenList[FrozenList[object]]
) -> None:
    if rows:
        _ = target.executemany(sql, rows)


def _stored_completion(target: Store, run: Run) -> datetime | None:
    match target.execute(github.RUN_COMPLETED, (run.id,)).fetchone():
        case (datetime() as at,):
            return at
        case _:
            return None


def _runs(target: Store, client: Client, now: datetime) -> str | ReadFailure:
    repository = client.repository
    cursor = github.RUNS + str(repository)
    after = github.since(store.position(target, cursor), now)
    pages = _listed(
        client,
        github.runs_route(repository),
        {RUNS_QUERY: f">={github.stamp(after)}"},
        RUNS,
    )
    if isinstance(pages, ReadFailure):
        return pages
    runs = FrozenList(run for page in pages for run in page.workflow_runs)
    wanted = FrozenList(
        run.id
        for run in runs
        if github.needs_jobs(run, _stored_completion(target, run))
    )
    jobs = parallel.each(partial(_jobs, client), wanted)
    failure = next(
        (each for each in jobs if isinstance(each, ReadFailure)), None
    )
    if failure is not None:
        return failure
    found = FrozenList(
        job
        for pages_of in jobs
        if not isinstance(pages_of, ReadFailure)
        for page in pages_of
        for job in page.jobs
    )
    _ = target.begin()
    _many(
        target,
        github.RUN_UPSERT,
        FrozenList(github.run_row(repository, run) for run in runs),
    )
    _many(
        target,
        github.JOB_UPSERT,
        FrozenList(github.job_row(repository, job) for job in found),
    )
    store.advance(target, cursor, github.stamp(github.runs_cursor(runs, after)))
    _ = target.commit()
    return f"{len(runs)} runs, {len(found)} jobs"


def _write_pulls(
    target: Store, repository: Repository, pulled: Sequence[Pulled]
) -> int:
    events = 0
    for each in pulled:
        number = each.pull.number
        rows = github.queue_rows(repository, number, each.events)
        _ = target.execute(
            github.PULL_UPSERT, github.pull_row(repository, each.pull)
        )
        _ = target.execute(github.QUEUE_CLEAR, (str(repository), number))
        _many(target, github.QUEUE_ADD, rows)
        events += len(rows)
    return events


def _pulls(target: Store, client: Client, now: datetime) -> str | ReadFailure:
    repository = client.repository
    cursor = github.PULLS + str(repository)
    after = github.since(store.position(target, cursor), now)
    pages = _listed(
        client,
        github.pulls_route(repository),
        PULLS_QUERY,
        CHANGES,
        partial(github.reaches, after),
    )
    if isinstance(pages, ReadFailure):
        return pages
    changed = github.changed(
        FrozenList(pull for page in pages for pull in page), after
    )
    pulled = parallel.each(
        partial(_pulled, client), FrozenList(pull.number for pull in changed)
    )
    failure = next(
        (each for each in pulled if isinstance(each, ReadFailure)), None
    )
    if failure is not None:
        return failure
    _ = target.begin()
    events = _write_pulls(
        target,
        repository,
        FrozenList(each for each in pulled if isinstance(each, Pulled)),
    )
    store.advance(
        target, cursor, github.stamp(github.pulls_cursor(changed, after))
    )
    _ = target.commit()
    return f"{len(changed)} pulls, {events} queue events"


def collected(target: Store, client: Client, now: datetime) -> str:
    runs = _runs(target, client, now)
    pulls = _pulls(target, client, now)
    return (
        f"github {client.repository}: "
        + ", ".join(
            each if isinstance(each, str) else str(each)
            for each in (runs, pulls)
        )
        + "\n"
    )


def _repository(
    target: Store, now: datetime, client: Client | AccessError
) -> str:
    if isinstance(client, AccessError):
        return f"github: {client}\n"
    return collected(target, client, now)


def gathered(target: Store, root: Path, host: Host) -> str:
    listing = configuration.read(files.configured(root)).projects
    now = datetime.now(UTC)
    return "".join(
        _repository(target, now, connect_board(host, repository))
        for repository in repositories_of(listing.projects).known.values()
    )


def collect(target: Store, _home: Path) -> str:
    root = files.root_from(Path.cwd().resolve())
    if root is None:
        return f"{TABLES}: skipped, not inside a home\n"
    host = host_of(os.environ)
    if isinstance(host, Refused):
        return f"{TABLES}: skipped, {host.reason}\n"
    return gathered(target, root, host)
