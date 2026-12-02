lazy from pathlib import Path

import pygit2
from ordered import FrozenList

from home.core.vcs import Checkout, Distance, Probe, Upstream
from home.shell import checkouts
from tests.helpers import REMOTE, commit, repository, tracking


def test_a_repository_s_root_is_the_first_commit_of_its_first_parents(
    tmp_path: Path,
) -> None:
    repo, first = repository(tmp_path)
    _ = (tmp_path / "older.md").write_text("")
    older = commit(repo, "refs/heads/older", "older")
    _ = commit(repo, "HEAD", "in", FrozenList((first, older)))
    assert checkouts.probes(FrozenList((str(tmp_path),))) == FrozenList((
        Probe(str(tmp_path), FrozenList((str(first),))),
    ))


def test_only_the_top_of_a_repository_with_a_commit_is_probed(
    tmp_path: Path,
) -> None:
    repo, first = repository(tmp_path / "work")
    _ = repo.remotes.create("origin", f" {REMOTE}")
    _ = pygit2.init_repository(str(tmp_path / "empty"))
    _ = pygit2.init_repository(str(tmp_path / "bare"), bare=True)
    paths = FrozenList(
        str(tmp_path / path)
        for path in (
            "work",
            "work/inner",
            "work/.git",
            "empty",
            "bare",
            "missing",
        )
    )
    assert checkouts.probes(paths) == FrozenList((
        Probe(str(tmp_path / "work"), FrozenList((str(first),)), REMOTE),
    ))


def test_a_checkout_s_state_reads_its_branch_upstream_distance_and_changes(
    tmp_path: Path,
) -> None:
    repo, first = tracking(tmp_path)
    level = Checkout(
        str(first), "main", Upstream("origin/main", Distance(0, 0))
    )
    assert checkouts.status(tmp_path) == level
    assert checkouts.status(tmp_path / "inner") == level

    _ = (tmp_path / "README.md").write_text("ahead")
    ahead = commit(repo, "HEAD", "ahead", FrozenList((first,)))
    _ = (tmp_path / "new.py").write_text("")
    _ = (tmp_path / "inner" / "kept").write_text("edited")
    assert checkouts.status(tmp_path) == Checkout(
        str(ahead), "main", Upstream("origin/main", Distance(1, 0)), 2
    )

    repo.lookup_reference("refs/remotes/origin/main").delete()
    assert checkouts.status(tmp_path) == Checkout(
        str(ahead), "main", Upstream("origin/main"), 2
    )


def test_ignored_files_are_not_changes(tmp_path: Path) -> None:
    tmp_path.joinpath("work").mkdir()
    _ = (tmp_path / "work" / ".gitignore").write_text("*.tmp\n")
    _ = pygit2.init_repository(str(tmp_path / "work"), initial_head="main")
    repo = pygit2.Repository(str(tmp_path / "work"))
    first = commit(repo, "HEAD", "first")
    _ = (tmp_path / "work" / "scratch.tmp").write_text("")
    assert checkouts.status(tmp_path / "work") == Checkout(str(first), "main")


def test_a_detached_checkout_has_no_branch_and_a_folder_outside_git_no_state(
    tmp_path: Path,
) -> None:
    repo, first = repository(tmp_path / "detached")
    repo.set_head(first)
    assert checkouts.status(tmp_path / "detached") == Checkout(str(first))
    _ = pygit2.init_repository(str(tmp_path / "unborn"), initial_head="main")
    assert checkouts.status(tmp_path / "unborn") == Checkout(None, "main")
    _ = pygit2.init_repository(str(tmp_path / "bare"), bare=True)
    assert checkouts.status(tmp_path / "bare") is None
    assert checkouts.status(tmp_path / "missing") is None


def test_a_clone_checks_out_the_remote_s_default_branch_tracking_origin(
    tmp_path: Path,
) -> None:
    _, first = repository(tmp_path / "origin")
    assert checkouts.clone(str(tmp_path / "origin"), tmp_path / "copy") is None
    assert (tmp_path / "copy" / "inner" / "kept").is_file()
    assert checkouts.status(tmp_path / "copy") == Checkout(
        str(first), "main", Upstream("origin/main", Distance(0, 0))
    )


def test_a_clone_that_cannot_reach_its_remote_says_why(tmp_path: Path) -> None:
    failed = checkouts.clone(str(tmp_path / "missing"), tmp_path / "copy")
    assert failed is not None
    assert not (tmp_path / "copy").exists()
