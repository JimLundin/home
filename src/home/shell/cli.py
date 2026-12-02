import os
import random
import sys
import time
from pathlib import Path
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict

from home.core import configuration, repos, scan
from home.core.checkout import candidates
from home.core.clock import UnixMillis, secs
from home.core.flow.change import Context
from home.core.flow.command import VERIFY_UNPORTED, Local, homeless
from home.core.flow.snapshot import Inputs, snapshot_of
from home.core.ids import DRAWS
from home.core.refusal import Refused
from home.shell import checkouts, commands, files, skills
from home.shell.commands import Environment
from home.shell.credentials import HostCredentials, data_dir
from home.shell.github.tracker import connecting
lazy from home.core.project import Listing
lazy from home.core.vcs import Probe

REFUSED = 2

NANOS_PER_MILLI = 1_000_000


def _probes(root: Path) -> FrozenList[Probe]:
    shown = str(root)
    paths = candidates(FrozenList((files.root(root),)), FrozenList((shown,)))
    return repos.local(shown, checkouts.probes(paths))


def _status(root: Path, listing: Listing) -> int:
    placed = repos.placed(listing.projects, _probes(root))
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
    placed = repos.placed(listing.projects, _probes(root))
    failures = FrozenList(
        failure
        for fetch in repos.sync(placed)
        if (failure := _cloned(root, fetch)) is not None
    )
    _ = sys.stdout.write("".join(failures))
    return int(bool(failures))


def _new(root: Path, probe: Probe, chance: random.Random) -> scan.New:
    return scan.New(
        probe,
        files.names(root / probe.path),
        FrozenList(chance.getrandbits(64) for _ in range(DRAWS)),
    )


def _scan(root: Path, listing: Listing) -> int:
    chance = random.SystemRandom()
    done = scan.scan(
        scan.Scanning(
            root.name,
            listing.projects,
            FrozenList(
                _new(root, probe, chance)
                for probe in scan.unmatched(listing.projects, _probes(root))
            ),
            listing.problems,
            files.text(root / scan.DOC),
        )
    )
    if isinstance(done, Refused):
        _ = sys.stdout.write(f"home: {done.reason}\n")
        return 1
    for key, table in done.projects:
        files.record_project(root, key, table)
    if done.doc is not None:
        files.write(root / scan.DOC, done.doc)
    _ = sys.stdout.write(done.said)
    return 0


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


def _local(root: Path, listing: Listing, local: Local, user: str | None) -> int:
    match local:
        case Local.STATUS:
            return _status(root, listing)
        case Local.SYNC:
            return _sync(root, listing)
        case Local.SCAN:
            return _scan(root, listing)
        case Local.SKILLS:
            return _skills(root, user)
        case Local.VERIFY:
            return _said(VERIFY_UNPORTED, REFUSED)


def main(
    arguments: FrozenList[str], start: Path, environment: Environment
) -> int:
    root = files.root_from(start.resolve())
    if root is None:
        return _said(*homeless())
    configured = configuration.read(files.configured(root))
    home = snapshot_of(Inputs(configured.flow, configured.projects))
    match commands.answered(root, home, arguments, environment):
        case Local() as local:
            return _local(root, home.listing, local, environment.user)
        case (text, code):
            return _said(text, code)


def _context(variables: Mapping[str, str]) -> Context:
    host = variables.get("COMPUTERNAME", variables.get("HOSTNAME", "host"))
    return Context(
        UnixMillis(time.time_ns() // NANOS_PER_MILLI),
        variables.get("HOME_BY", f"{host.lower()}·cli"),
    )


def _environment(variables: Mapping[str, str]) -> Environment:
    context = _context(variables)
    data = data_dir(None, variables)
    host = (
        HostCredentials(data, secs(context.now).value)
        if isinstance(data, Path)
        else data
    )
    return Environment(
        variables.get("HOME", variables.get("USERPROFILE")),
        data,
        context,
        connecting(host),
    )


def run() -> None:
    sys.exit(
        main(FrozenList(sys.argv[1:]), Path.cwd(), _environment(os.environ))
    )
