import os
import random
import sys
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core import configuration, repos, scan
from home.core.checkout import candidates
from home.core.command import HOMELESS, Local, asked, unported
from home.core.ids import DRAWS
from home.core.refusal import Refused
from home.shell import checkouts, files, skills
lazy from home.core.project import Listing
lazy from home.core.vcs import Probe

REFUSED = 2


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


def main(
    arguments: FrozenList[str], start: Path, user: str | None = None
) -> int:
    root = files.root_from(start.resolve())
    if root is None:
        _ = sys.stdout.write(HOMELESS)
        return REFUSED
    listing = configuration.read(
        configuration.Configuration(files.home_file(root), files.retired(root))
    ).projects
    match asked(arguments):
        case Local.STATUS:
            return _status(root, listing)
        case Local.SYNC:
            return _sync(root, listing)
        case Local.SCAN:
            return _scan(root, listing)
        case Local.SKILLS:
            return _skills(root, user)
        case None:
            _ = sys.stdout.write(unported(arguments))
            return REFUSED


def _user() -> str | None:
    return os.environ.get("HOME", os.environ.get("USERPROFILE"))


def run() -> None:
    sys.exit(main(FrozenList(sys.argv[1:]), Path.cwd(), _user()))
