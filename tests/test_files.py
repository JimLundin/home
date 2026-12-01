lazy from pathlib import Path

from ordered import FrozenList

from home.core.checkout import Root
from home.shell import files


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
