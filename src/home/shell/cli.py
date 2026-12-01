import sys
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core import repos
from home.core.checkout import candidates
from home.core.command import HOMELESS, Local, asked, unported
from home.core.project import Listing, listed
from home.shell import checkouts, files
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


def main(arguments: FrozenList[str], start: Path) -> int:
    root = files.root_from(start.resolve())
    if root is None:
        _ = sys.stdout.write(HOMELESS)
        return REFUSED
    listing = listed(files.home_file(root))
    match asked(arguments):
        case Local.STATUS:
            return _status(root, listing)
        case Local.SYNC:
            return _sync(root, listing)
        case None:
            _ = sys.stdout.write(unported(arguments))
            return REFUSED


def run() -> None:
    sys.exit(main(FrozenList(sys.argv[1:]), Path.cwd()))
