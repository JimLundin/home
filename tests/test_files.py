lazy from pathlib import Path

import pytest
import tomlkit
from ordered import FrozenList

from home.core.checkout import Root
from home.core.configuration import Configuration
from home.core.refusal import Refused
from home.shell import files


def _home(at: Path, text: str) -> None:
    at.mkdir(parents=True, exist_ok=True)
    _ = (at / "home.toml").write_text(text, "utf-8")


def test_the_home_is_the_nearest_folder_above_holding_home_toml(
    tmp_path: Path,
) -> None:
    inner = tmp_path / "home" / "apps" / "one"
    inner.mkdir(parents=True)
    assert files.root_from(inner) is None
    _ = (tmp_path / "home" / "home.toml").write_text("title = 'é'\n", "utf-8")
    (tmp_path / "home" / "apps" / "home.toml").mkdir()
    assert files.root_from(inner) == tmp_path / "home"
    assert files.root_from(tmp_path / "home") == tmp_path / "home"
    assert files.home_file(tmp_path / "home") == "title = 'é'\n"


def test_a_root_lists_its_folders_two_deep_without_entering_hidden_ones(
    tmp_path: Path,
) -> None:
    for folder in ("b/two", "b/one", "a", ".git/objects"):
        (tmp_path / folder).mkdir(parents=True)
    _ = (tmp_path / "file").write_text("")
    _ = (tmp_path / "a" / "file").write_text("")
    assert files.root(tmp_path) == Root(
        str(tmp_path), FrozenList((".git", "a", "b", "b/one", "b/two"))
    )
    assert files.root(tmp_path / "missing") == Root(
        str(tmp_path / "missing"), FrozenList()
    )


def test_the_home_s_md_issue_files_are_read_beside_its_projects(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "issues" / "a1b2c3"
    folder.mkdir(parents=True)
    _ = (folder / "one.md").write_text("+++\n+++\n")
    _ = (folder / "notes.txt").write_text("not an issue")
    (folder / "dir.md").mkdir()
    (tmp_path / "issues" / "milestones").mkdir()
    _ = (tmp_path / "issues" / "loose.md").write_text("x")
    _home(tmp_path, "[projects.a1b2c3]\n")
    (tmp_path / "docs" / "agents").mkdir(parents=True)
    _ = (tmp_path / "docs" / "agents" / "flow.toml").write_text("")
    found = files.home_files(tmp_path)
    assert found.configuration == Configuration(
        "[projects.a1b2c3]\n", FrozenList(("docs/agents/flow.toml",))
    )
    dir_file, one = found.issues
    assert dir_file.location.path == "issues/a1b2c3/dir.md"
    assert isinstance(dir_file.text, Refused)
    assert one.location.path == "issues/a1b2c3/one.md"
    assert one.text == "+++\n+++\n"


def test_configured_carries_a_missing_home_file_as_a_refusal(
    tmp_path: Path,
) -> None:
    assert isinstance(files.configured(tmp_path).home_file, Refused)


def test_record_inserts_entries_into_a_table_and_keeps_the_rest(
    tmp_path: Path,
) -> None:
    _home(tmp_path, "# top\ntitle = 'x'\n\n[projects.a]\nname = 'a'\n")
    assert files.record(tmp_path, ("projects", "b"), "name = 'b'\n") is None
    assert files.record(tmp_path, ("projects", "a"), "title = 'A'\n") is None
    assert files.record(tmp_path, ("fresh", "inner"), "k = 1\n") is None
    assert (tmp_path / "home.toml").read_text("utf-8") == (
        "# top\ntitle = 'x'\n\n[projects.a]\nname = 'a'\ntitle = 'A'\n\n"
        "[projects.b]\nname = 'b'\n\n[fresh.inner]\nk = 1\n"
    )


def test_record_reaches_into_inline_tables(tmp_path: Path) -> None:
    _home(tmp_path, "projects = { a = { name = 'a' } }\n")
    assert files.record(tmp_path, ("projects", "a"), "title = 'A'\n") is None
    assert files.record(tmp_path, ("projects", "b", "c"), "k = 1\n") is None
    assert tomlkit.parse((tmp_path / "home.toml").read_text("utf-8")) == {
        "projects": {"a": {"name": "a", "title": "A"}, "b": {"c": {"k": 1}}}
    }


def test_record_refuses_what_it_cannot_write(tmp_path: Path) -> None:
    missing = files.record(tmp_path, ("projects",), "k = 1\n")
    assert isinstance(missing, Refused)
    assert missing == Refused(
        f"{tmp_path / 'home.toml'}: No such file or directory (os error 2)"
    )
    _home(tmp_path, "projects = 3\n")
    scalar = files.record(tmp_path, ("projects", "a"), "k = 1\n")
    assert scalar == Refused(
        f"{tmp_path / 'home.toml'}: projects.a is not a table"
    )
    assert isinstance(files.record(tmp_path, ("x",), "= ="), Refused)
    _home(tmp_path, "= =")
    assert isinstance(files.record(tmp_path, ("x",), "k = 1\n"), Refused)


def test_record_project_raises_when_the_file_is_missing(tmp_path: Path) -> None:
    with pytest.raises(OSError, match=r"home\.toml"):
        files.record_project(tmp_path, "a", "k = 1\n")


def test_record_with_nothing_to_add_leaves_no_empty_header(
    tmp_path: Path,
) -> None:
    _home(tmp_path, "[projects.a]\ntitle = 'A'\n")
    assert files.record(tmp_path, ("projects", "b"), "") is None
    assert "projects.b" not in (tmp_path / "home.toml").read_text("utf-8")
