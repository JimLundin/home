from typing import NoReturn
lazy from collections.abc import Callable
lazy from pathlib import Path

import pygit2
from ordered import FrozenList
from pygit2.enums import FileStatus
lazy import pytest

from home.core.ids import DRAWS
from home.core.refusal import Refused
from home.shell import record
from tests.helpers import commit


def _repository(at: Path) -> pygit2.Repository:
    (at / "issues").mkdir(parents=True)
    _ = (at / "issues" / "one.md").write_text("one")
    repo = pygit2.init_repository(str(at), initial_head="main")
    _ = commit(repo, "HEAD", "first")
    return repo


def _head(at: Path) -> pygit2.Commit:
    return pygit2.Repository(str(at)).head.peel(pygit2.Commit)


def _at_head(at: Path, path: str) -> str:
    repo = pygit2.Repository(str(at))
    return repo.revparse_single(f"HEAD:{path}").peel(pygit2.Blob).data.decode()


def _opened(at: Path) -> record.Home:
    home = record.open_home(at)
    assert isinstance(home, record.Home)
    return home


def test_a_commit_records_only_the_named_paths_signed_by_their_writer(
    tmp_path: Path,
) -> None:
    _ = _repository(tmp_path)
    _ = (tmp_path / "issues" / "one.md").write_text("changed")
    _ = (tmp_path / "issues" / "two.md").write_text("two")
    _ = (tmp_path / "other").write_text("other")
    made = record.commit(
        _opened(tmp_path),
        FrozenList(("issues/one.md", "issues/two.md")),
        "dev·cli",
        "Note on one",
    )
    head = _head(tmp_path)
    assert made == str(head.id)
    assert (head.author.name, head.author.email, head.message) == (
        "dev·cli",
        "home@conductor.invalid",
        "Note on one",
    )
    assert _at_head(tmp_path, "issues/one.md") == "changed"
    assert _at_head(tmp_path, "issues/two.md") == "two"
    assert pygit2.Repository(str(tmp_path)).status() == {
        "other": FileStatus.WT_NEW
    }


def test_a_commit_of_unchanged_paths_makes_nothing(tmp_path: Path) -> None:
    _ = _repository(tmp_path)
    before = _head(tmp_path).id
    done = record.commit(
        _opened(tmp_path), FrozenList(("issues/one.md",)), "a", "m"
    )
    assert done is None
    assert _head(tmp_path).id == before


def test_a_deleted_path_is_recorded_as_removed(tmp_path: Path) -> None:
    _ = _repository(tmp_path)
    (tmp_path / "issues" / "one.md").unlink()
    done = record.commit(
        _opened(tmp_path), FrozenList(("issues/one.md",)), "a", "gone"
    )
    assert isinstance(done, str)
    assert "issues/one.md" not in _head(tmp_path).tree


def test_a_home_inside_a_repository_commits_under_its_prefix(
    tmp_path: Path,
) -> None:
    _ = _repository(tmp_path)
    inner = tmp_path / "inner"
    inner.mkdir()
    _ = (inner / "note").write_text("n")
    done = record.commit(_opened(inner), FrozenList(("note",)), "a", "inner")
    assert isinstance(done, str)
    assert _at_head(tmp_path, "inner/note") == "n"


def test_the_first_commit_of_an_unborn_branch_has_no_parent(
    tmp_path: Path,
) -> None:
    _ = pygit2.init_repository(str(tmp_path), initial_head="main")
    _ = (tmp_path / "a").write_text("a")
    done = record.commit(_opened(tmp_path), FrozenList(("a",)), "a", "first")
    assert isinstance(done, str)
    assert not _head(tmp_path).parent_ids


def test_a_home_that_is_not_a_repository_cannot_be_opened(
    tmp_path: Path,
) -> None:
    done = record.open_home(tmp_path)
    assert isinstance(done, Refused)
    assert done.reason.startswith("opening the home's repository: ")


def test_a_commit_that_fails_unstages_what_it_staged(tmp_path: Path) -> None:
    repo = _repository(tmp_path)
    _ = (tmp_path / "issues" / "one.md").write_text("changed")
    _ = (tmp_path / "issues" / "two.md").write_text("two")
    _ = (tmp_path / ".git" / "refs" / "heads" / "main.lock").write_text("")
    done = record.commit(
        _opened(tmp_path),
        FrozenList(("issues/one.md", "issues/two.md")),
        "a",
        "m",
    )
    assert isinstance(done, Refused)
    assert pygit2.Repository(str(tmp_path)).status() == {
        "issues/one.md": FileStatus.WT_MODIFIED,
        "issues/two.md": FileStatus.WT_NEW,
    }
    assert repo.head.peel(pygit2.Commit).message == "first"


def test_prior_remembers_bytes_and_the_folders_a_write_would_create(
    tmp_path: Path,
) -> None:
    _ = (tmp_path / "kept").write_bytes(b"\xff\x00")
    assert record.prior(tmp_path, "kept") == record.Prior(
        "kept", b"\xff\x00", None
    )
    assert record.prior(tmp_path, "a/b/c.json") == record.Prior(
        "a/b/c.json", None, tmp_path / "a"
    )
    (tmp_path / "a").mkdir()
    assert record.prior(tmp_path, "a/b/c.json") == record.Prior(
        "a/b/c.json", None, tmp_path / "a" / "b"
    )
    folder = record.prior(tmp_path, "a")
    assert isinstance(folder, Refused)
    assert folder.reason == f"{tmp_path / 'a'}: Is a directory (os error 21)"


def test_restoring_puts_back_bytes_and_removes_what_was_made(
    tmp_path: Path,
) -> None:
    _ = (tmp_path / "kept").write_text("before")
    kept = record.prior(tmp_path, "kept")
    made = record.prior(tmp_path, "new/dir/file")
    assert isinstance(kept, record.Prior)
    assert isinstance(made, record.Prior)
    _ = (tmp_path / "kept").write_text("after")
    (tmp_path / "new" / "dir").mkdir(parents=True)
    _ = (tmp_path / "new" / "dir" / "file").write_text("x")
    failed = Refused("boom")
    assert record.restored(tmp_path, FrozenList((kept, made)), failed) == failed
    assert (tmp_path / "kept").read_text() == "before"
    assert not (tmp_path / "new").exists()
    assert record.restore(tmp_path, made) is None
    assert record.restore(tmp_path, kept) is None


def test_a_restore_that_cannot_write_says_so_after_the_original_failure(
    tmp_path: Path,
) -> None:
    (tmp_path / "blocked").mkdir()
    stuck = record.Prior("blocked", b"x", None)
    done = record.restored(tmp_path, FrozenList((stuck,)), Refused("boom"))
    assert isinstance(done, Refused)
    assert (
        done.reason
        == f"boom; restoring the home: {tmp_path / 'blocked'}: Is a directory (os error 21)"
    )


def test_the_writer_is_named_by_home_by_or_the_host() -> None:
    assert record.author({"HOME_BY": "me"}) == "me"
    assert record.author({"HOSTNAME": "DEVBOX"}) == "devbox·cli"
    assert record.author({"COMPUTERNAME": "PC", "HOSTNAME": "x"}) == "pc·cli"
    assert record.author({}) == "host·cli"
    assert len(record.draws()) == DRAWS


def test_a_missing_home_cannot_be_opened(tmp_path: Path) -> None:
    done = record.open_home(tmp_path / "missing")
    assert done == Refused(
        "opening the home's repository: No such file or directory (os error 2)"
    )


def _fail(reason: str) -> Callable[..., NoReturn]:
    def raiser(*_: object) -> NoReturn:
        raise pygit2.GitError(reason)

    return raiser


def test_a_commit_and_its_undoing_that_both_fail_say_the_commit_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = _repository(tmp_path)
    _ = (tmp_path / "issues" / "two.md").write_text("two")
    home = _opened(tmp_path)
    monkeypatch.setattr(record, "_signed", _fail("commit failed"))
    monkeypatch.setattr(record, "_unstage", _fail("undo failed"))
    done = record.commit(home, FrozenList(("issues/two.md",)), "a", "m")
    assert done == Refused("commit failed: undo failed")
