from pathlib import Path
from typing import Protocol, cast, override

import pygit2
from ordered import FrozenList
from pygit2.enums import CredentialType, RepositoryOpenFlag

from home.core import repos
from home.core.checkout import candidates
from home.core.vcs import Checkout, Distance, Probe, Upstream
from home.shell import files

HEAD = "HEAD"

HEADS = "refs/heads/"

REMOTES = "refs/remotes/"

ORIGIN = "origin"

SSH_USER = "git"


def _opened(at: Path, flags: RepositoryOpenFlag) -> pygit2.Repository | None:
    try:
        return pygit2.Repository(str(at), flags)
    except pygit2.GitError:
        return None


def _first_parent(
    repo: pygit2.Repository, commit: pygit2.Commit
) -> pygit2.Commit | None:
    first = next(iter(commit.parent_ids), None)
    found = repo.get(first) if first is not None else None
    return found.peel(pygit2.Commit) if found is not None else None


def _root_commit(repo: pygit2.Repository) -> str | None:
    if repo.head_is_unborn:
        return None
    commit = repo.head.peel(pygit2.Commit)
    while (parent := _first_parent(repo, commit)) is not None:
        commit = parent
    return str(commit.id)


def _origin(repo: pygit2.Repository) -> str | None:
    url = next(
        (remote.url for remote in repo.remotes if remote.name == ORIGIN), None
    )
    return (url or "").strip() or None


def _probe(path: str) -> Probe | None:
    try:
        at = Path(path).resolve(strict=True)
    except OSError:
        return None
    repo = _opened(at, RepositoryOpenFlag.NO_SEARCH)
    if repo is None or repo.is_bare or Path(repo.workdir).resolve() != at:
        return None
    root = _root_commit(repo)
    return (
        Probe(str(at), FrozenList((root,)), _origin(repo))
        if root is not None
        else None
    )


def found(root: Path) -> FrozenList[Probe]:
    shown = str(root)
    paths = candidates(FrozenList((files.root(root),)), FrozenList((shown,)))
    return repos.local(shown, probes(paths))


def probes(paths: FrozenList[str]) -> FrozenList[Probe]:
    return FrozenList(
        probe for probe in map(_probe, paths) if probe is not None
    )


def _distance(
    repo: pygit2.Repository, branch: pygit2.Branch, tracked: str
) -> Distance | None:
    try:
        theirs = repo.lookup_reference(tracked)
    except KeyError:
        return None
    ahead, behind = repo.ahead_behind(
        branch.peel(pygit2.Commit).id, theirs.peel(pygit2.Commit).id
    )
    return Distance(ahead, behind)


def _upstream(repo: pygit2.Repository, name: str | None) -> Upstream | None:
    branch = repo.branches.local.get(name) if name is not None else None
    if branch is None:
        return None
    try:
        tracked = branch.upstream_name
    except KeyError:
        return None
    return Upstream(
        tracked.removeprefix(REMOTES).removeprefix(HEADS),
        _distance(repo, branch, tracked),
    )


def _branch(repo: pygit2.Repository) -> str | None:
    target = repo.lookup_reference(HEAD).target
    if isinstance(target, str) and target.startswith(HEADS):
        return target.removeprefix(HEADS)
    return None


def status(at: Path) -> Checkout | None:
    repo = _opened(at, RepositoryOpenFlag.DEFAULT)
    if repo is None or repo.is_bare:
        return None
    branch = _branch(repo)
    return Checkout(
        None if repo.head_is_unborn else str(repo.head.peel(pygit2.Commit).id),
        branch,
        _upstream(repo, branch),
        len(repo.status(untracked_files="normal")),
    )


class Cloning(Protocol):
    def __call__(
        self, url: str, path: Path, *, callbacks: pygit2.RemoteCallbacks
    ) -> pygit2.Repository: ...


class Ambient(pygit2.RemoteCallbacks):
    @override
    def credentials(
        self,
        url: str,
        username_from_url: str | None,
        allowed_types: CredentialType,
    ) -> pygit2.Username | pygit2.KeypairFromAgent:
        user = username_from_url or SSH_USER
        offered = (
            (CredentialType.USERNAME, pygit2.Username(user)),
            (CredentialType.SSH_KEY, pygit2.KeypairFromAgent(user)),
        )
        for kind, credential in offered:
            if kind in allowed_types:
                return credential
        message = f"no credential opens {url}"
        raise pygit2.GitError(message)


def _cloning() -> Cloning:
    return cast("Cloning", pygit2.clone_repository)


def clone(remote: str, into: Path) -> str | None:
    callbacks = Ambient()
    try:
        _ = _cloning()(remote, into, callbacks=callbacks)
    except (pygit2.GitError, ValueError, KeyError) as error:
        return str(error)
    return None


class Switching(Protocol):
    def __call__(self, name: str) -> None: ...


def _checking(repo: pygit2.Repository) -> Switching:
    return cast("Switching", repo.checkout)


def _tracking(
    repo: pygit2.Repository, origin: pygit2.Remote, branch: str
) -> pygit2.Branch:
    _ = origin.fetch(callbacks=Ambient())
    tracked = repo.lookup_reference(f"{REMOTES}{ORIGIN}/{branch}")
    local = repo.branches.local.create(branch, tracked.peel(pygit2.Commit))
    remote = repo.branches.remote.get(f"{ORIGIN}/{branch}")
    if remote is not None:
        local.upstream = remote
    return local


def switch(at: Path, branch: str) -> str | None:
    repo = _opened(at, RepositoryOpenFlag.DEFAULT)
    if repo is None:
        return f"{at} is not a git checkout"
    origin = next((each for each in repo.remotes if each.name == ORIGIN), None)
    if origin is None:
        return f"{at} has no origin to fetch the branch from"
    try:
        _checking(repo)(_tracking(repo, origin, branch).name)
    except (pygit2.GitError, ValueError, KeyError) as error:
        return str(error)
    return None
