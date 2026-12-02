import random
from dataclasses import dataclass
from functools import partial
from itertools import takewhile
from pathlib import Path, PurePath
from typing import cast
lazy from collections.abc import Iterable, Mapping

import pygit2
from ordered import FrozenList

from home.core.ids import DRAWS, Draws
from home.core.refusal import Refused
from home.shell.files import os_failure

EMAIL = "home@conductor.invalid"

HEAD = "HEAD"

AUTHOR_VARIABLE = "HOME_BY"


@dataclass(frozen=True, slots=True)
class Home:
    repo: pygit2.Repository
    prefix: Path


@dataclass(frozen=True, slots=True)
class Prior:
    place: str
    data: bytes | None
    made: Path | None


def draws() -> Draws:
    chance = random.SystemRandom()
    return FrozenList(chance.getrandbits(64) for _ in range(DRAWS))


def author(environment: Mapping[str, str]) -> str:
    host = environment.get(
        "COMPUTERNAME", environment.get("HOSTNAME", "host")
    ).lower()
    return environment.get(AUTHOR_VARIABLE, f"{host}·cli")


def open_home(root: Path) -> Home | Refused:
    try:
        resolved = root.resolve(strict=True)
    except OSError as error:
        return Refused(f"opening the home's repository: {os_failure(error)}")
    found = pygit2.discover_repository(str(root))
    if found is None:
        return Refused(
            f"opening the home's repository: could not find a repository from {root}"
        )
    repo = pygit2.Repository(found)
    if repo.is_bare:
        return Refused(
            "opening the home's repository: the home's repository has no working tree"
        )
    try:
        workdir = Path(repo.workdir).resolve(strict=True)
        prefix = resolved.relative_to(workdir)
    except OSError as error:
        return Refused(f"opening the home's repository: {os_failure(error)}")
    except ValueError:
        return Refused("opening the home's repository: prefix not found")
    return Home(repo, prefix)


def _entry(index: pygit2.Index, path: str) -> pygit2.IndexEntry | None:
    entries = cast("Iterable[pygit2.IndexEntry]", index)
    return next((entry for entry in entries if entry.path == path), None)


def _unstage(
    index: pygit2.Index,
    staged: FrozenList[str],
    before: FrozenList[pygit2.IndexEntry | None],
) -> None:
    for path, entry in zip(staged, before, strict=True):
        if _entry(index, path) is not None:
            index.remove(path)
        if entry is not None:
            index.add(entry)
    index.write()


def _tree(
    home: Home, index: pygit2.Index, staged: FrozenList[str]
) -> pygit2.Oid:
    tree = pygit2.Index()
    if not home.repo.head_is_unborn:
        tree.read_tree(home.repo.head.peel(pygit2.Tree))
    for path in staged:
        if _entry(tree, path) is not None:
            tree.remove(path)
        entry = _entry(index, path)
        if entry is not None:
            tree.add(entry)
    return tree.write_tree(home.repo)


def _signed(
    home: Home,
    index: pygit2.Index,
    staged: FrozenList[str],
    author: str,
    message: str,
) -> str | None:
    parents = (
        [] if home.repo.head_is_unborn else [home.repo.head.peel(pygit2.Commit)]
    )
    written = _tree(home, index, staged)
    if any(parent.tree_id == written for parent in parents):
        return None
    signature = pygit2.Signature(author, EMAIL)
    made = home.repo.create_commit(
        HEAD,
        signature,
        signature,
        message,
        written,
        [parent.id for parent in parents],
    )
    return str(made)


def commit(
    home: Home, paths: FrozenList[str], author: str, message: str
) -> str | Refused | None:
    staged = FrozenList((home.prefix / path).as_posix() for path in paths)
    index = home.repo.index
    before = FrozenList(_entry(index, path) for path in staged)
    try:
        index.remove_all([*staged])
        index.add_all([*staged])
        index.write()
        return _signed(home, index, staged, author, message)
    except (pygit2.GitError, OSError, KeyError, ValueError) as failed:
        try:
            _unstage(index, staged, before)
        except (pygit2.GitError, OSError, KeyError) as undone:
            return Refused(f"{failed}: {undone}")
        return Refused(str(failed))


def _made(root: Path, place: str) -> Path | None:
    created = [
        *takewhile(
            lambda folder: (
                folder != PurePath() and not (root / folder).exists()
            ),
            PurePath(place).parents,
        )
    ]
    return next((root / folder for folder in created[-1:]), None)


def prior(root: Path, place: str) -> Prior | Refused:
    path = root / place
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        data = None
    except OSError as error:
        return Refused(f"{path}: {os_failure(error)}")
    return Prior(place, data, _made(root, place))


def _remove(path: Path) -> None:
    if path.is_dir(follow_symlinks=False):
        for entry in path.iterdir():
            _remove(entry)
        path.rmdir()
    else:
        path.unlink()


def restore(root: Path, kept: Prior) -> Refused | None:
    path = root / kept.place
    try:
        if kept.data is None:
            path.unlink(missing_ok=True)
        else:
            _ = path.write_bytes(kept.data)
    except OSError as error:
        return Refused(f"{path}: {os_failure(error)}")
    if kept.made is None:
        return None
    try:
        _remove(kept.made)
    except FileNotFoundError:
        return None
    except OSError as error:
        return Refused(f"{kept.made}: {os_failure(error)}")
    return None


def restored(root: Path, before: FrozenList[Prior], failed: Refused) -> Refused:
    undone = next(
        (
            refused
            for refused in map(partial(restore, root), before)
            if isinstance(refused, Refused)
        ),
        None,
    )
    return (
        Refused(f"{failed.reason}; restoring the home: {undone.reason}")
        if undone is not None
        else failed
    )
