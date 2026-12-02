lazy from pathlib import Path

from ordered import FrozenList

from home.shell import checkouts
from tests.helpers import commit, repository


def _origin_with_branch(tmp_path: Path, branch: str) -> Path:
    repo, first = repository(tmp_path / "origin")
    _ = commit(repo, f"refs/heads/{branch}", "work", FrozenList((first,)))
    assert checkouts.clone(str(tmp_path / "origin"), tmp_path / "copy") is None
    return tmp_path / "copy"


def test_switching_makes_the_origin_branch_current(tmp_path: Path) -> None:
    copy = _origin_with_branch(tmp_path, "issue/7-x")
    assert checkouts.switch(copy, "issue/7-x") is None
    state = checkouts.status(copy)
    assert state is not None
    assert state.branch == "issue/7-x"
    assert state.upstream is not None
    assert state.upstream.name == "origin/issue/7-x"


def test_switching_to_a_branch_origin_lacks_says_so(tmp_path: Path) -> None:
    copy = _origin_with_branch(tmp_path, "issue/7-x")
    assert checkouts.switch(copy, "issue/8-y") is not None


def test_switching_needs_a_checkout_with_an_origin(tmp_path: Path) -> None:
    assert checkouts.switch(tmp_path / "missing", "b") is not None
    _ = repository(tmp_path / "alone")
    assert checkouts.switch(tmp_path / "alone", "b") is not None
