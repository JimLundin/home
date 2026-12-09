import os
import random
import sys
import time
from dataclasses import replace
from pathlib import Path
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict

from home.core import configuration, repos, scan
from home.core.clock import UnixMillis, instant
from home.core.flow.change import Context
from home.core.flow.command import (
    VERIFY_UNPORTED,
    Local,
    helped,
    homeless,
    unknown,
)
from home.core.flow.run import refusal
from home.core.flow.snapshot import Inputs, snapshot_of
from home.core.github.mapping.root import selected
from home.core.ids import DRAWS
from home.core.layout import HOME_FILE
from home.core.refusal import Refused
from home.shell import checkouts, commands, files, skills
from home.shell.commands import Environment
from home.shell.github import setup
from home.shell.github.client import Host, host_of
from home.shell.github.tracker import connecting
from home.shell.stats import run as stats
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.github.board import View
lazy from home.core.project import Listing
lazy from home.core.vcs import Probe

REFUSED = 2

BROKEN_PIPE = 1

NANOS_PER_MILLI = 1_000_000


def _status(root: Path, listing: Listing) -> int:
    placed = repos.placed(listing.projects, checkouts.found(root))
    states = FrozenOrderedDict(
        (path, checkouts.status(root / path))
        for path in repos.checkouts(placed)
    )
    _ = sys.stdout.write(
        repos.warnings(listing.problems) + repos.report(placed, states)
    )
    return 0


def _cloned(root: Path, fetch: repos.Fetch) -> str | None:
    _ = sys.stdout.write(fetch.said)
    if fetch.clone is None:
        return None
    failed = checkouts.clone(fetch.clone.remote, root / fetch.clone.into)
    return (
        f"home: cloning {fetch.clone.remote} into {fetch.clone.into} failed: {failed}\n"
        if failed is not None
        else None
    )


def _sync(root: Path, listing: Listing) -> int:
    placed = repos.placed(listing.projects, checkouts.found(root))
    failures = FrozenList(
        failure
        for fetch in repos.sync(placed)
        if (failure := _cloned(root, fetch)) is not None
    )
    _ = sys.stdout.write("".join(failures))
    return int(bool(failures))


def _new(probe: Probe, chance: random.Random) -> scan.New:
    return scan.New(
        probe, FrozenList(chance.getrandbits(64) for _ in range(DRAWS))
    )


def _boarded(
    root: Path, home: Snapshot, host: Host, key: str
) -> View | Refused:
    chosen = selected(home, key)
    if isinstance(chosen, Refused):
        return chosen
    return setup.board(root, chosen, host)


def _tracker_line(
    root: Path, home: Snapshot, environment: Environment, added: scan.Registered
) -> str:
    tracker = added.tracker
    if isinstance(tracker, Refused):
        return f"  no GitHub tracker: {tracker.reason}\n"
    host = environment.host
    if isinstance(host, Refused):
        return f"  tracker {tracker.resource}, no board: no GitHub token\n"
    boarded = _boarded(root, home, host, added.key)
    if isinstance(boarded, Refused):
        return f"  no GitHub tracker: board set-up failed: {boarded.reason}\n"
    return f"  tracker {tracker.resource}, board {boarded.url}\n"


def _registered(
    root: Path, environment: Environment, added: FrozenList[scan.Registered]
) -> str:
    configured = configuration.read(files.configured(root))
    home = snapshot_of(Inputs(configured.flow, configured.projects))
    return "".join(
        each.said + _tracker_line(root, home, environment, each)
        for each in added
    )


def _scan(
    root: Path, listing: Listing, environment: Environment, *, listed: bool
) -> int:
    chance = random.SystemRandom()
    done = scan.scan(
        scan.Scanning(
            root.name,
            listing.projects,
            FrozenList(
                _new(probe, chance)
                for probe in scan.unmatched(
                    listing.projects, checkouts.found(root)
                )
            ),
            listing.problems,
            files.text(root / scan.DOC),
        )
    )
    if isinstance(done, Refused):
        _ = sys.stdout.write(f"home: {done.reason}\n")
        return 1
    for added in done.projects:
        files.record_project(root, added.key, added.table)
    if done.doc is not None:
        files.write(root / scan.DOC, done.doc)
    _ = sys.stdout.write(_registered(root, environment, done.projects))
    if listed or (root / scan.DOC).is_file():
        _ = sys.stdout.write(done.said)
    if listed:
        _ = sys.stdout.write(done.names)
    return 0


def _init(start: Path, environment: Environment) -> int:
    existing = files.root_from(start)
    if existing is not None:
        return _said(f"home: already in the home at {existing}\n", REFUSED)
    files.write(start / HOME_FILE, files.starter())
    configured = configuration.read(files.configured(start))
    return _scan(start, configured.projects, environment, listed=False)


def _skills(root: Path, user: str | None) -> int:
    done = (
        skills.install(root, user)
        if user is not None
        else Refused(skills.NO_USER)
    )
    if isinstance(done, Refused):
        _ = sys.stdout.write(f"home: {done.reason}\n")
        return 1
    _ = sys.stdout.write(done)
    return 0


def _said(text: str, code: int) -> int:
    _ = sys.stdout.write(text)
    return code


def _local(
    root: Path, listing: Listing, local: Local, environment: Environment
) -> int:
    match local:
        case Local.STATUS:
            return _status(root, listing)
        case Local.SYNC:
            return _sync(root, listing)
        case Local.SCAN:
            return _scan(root, listing, environment, listed=True)
        case Local.SKILLS:
            return _skills(root, environment.user)
        case Local.VERIFY:
            return _said(VERIFY_UNPORTED, REFUSED)


def _not_run(arguments: FrozenList[str]) -> int | None:
    help_text = helped(arguments)
    if help_text is not None:
        return _said(help_text, 0)
    missing = unknown(arguments)
    if missing is not None:
        _ = sys.stderr.write(refusal(missing))
        return REFUSED
    return None


def dispatch(
    arguments: FrozenList[str], start: Path, environment: Environment
) -> int:
    answered = _not_run(arguments)
    if answered is not None:
        return answered
    match arguments:
        case ["init"]:
            return _init(start.resolve(), environment)
        case ["stats", *rest]:
            return _said(
                *stats.answered(
                    rest,
                    environment.user,
                    files.root_from(start.resolve()),
                    environment.host,
                    instant(environment.context.now),
                )
            )
        case _:
            pass
    root = files.root_from(start.resolve())
    if root is None:
        return _said(*homeless())
    configured = configuration.read(files.configured(root))
    home = snapshot_of(Inputs(configured.flow, configured.projects))
    match commands.answered(home, arguments, replace(environment, root=root)):
        case Local() as local:
            return _local(root, home.listing, local, environment)
        case (text, code):
            return _said(text, code)


def _context(variables: Mapping[str, str]) -> Context:
    host = variables.get("COMPUTERNAME", variables.get("HOSTNAME", "host"))
    return Context(
        UnixMillis(time.time_ns() // NANOS_PER_MILLI),
        variables.get("HOME_BY", f"{host.lower()}·cli"),
    )


def _environment(variables: Mapping[str, str]) -> Environment:
    host = host_of(variables, time.sleep)
    return Environment(
        variables.get("HOME", variables.get("USERPROFILE")),
        host,
        _context(variables),
        connecting(host),
    )


def _silenced() -> None:
    nowhere = os.open(os.devnull, os.O_WRONLY)
    _ = os.dup2(nowhere, sys.stdout.fileno())
    os.close(nowhere)


def main() -> int:
    try:
        code = dispatch(
            FrozenList(sys.argv[1:]), Path.cwd(), _environment(os.environ)
        )
        _ = sys.stdout.flush()
    except BrokenPipeError:
        _silenced()
        return BROKEN_PIPE
    return code
