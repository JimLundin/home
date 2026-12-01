lazy from pathlib import Path

import pytest
from ordered import FrozenList

from home.shell import cli
from tests.helpers import project_table, repository


def home(root: Path) -> Path:
    _, first = repository(root / "one")
    _ = (root / "home.toml").write_text(
        project_table("000001", "one", str(first))
        + project_table("000002", "copy", str(first), str(root / "one"))
        + project_table("000003", "gone", str(first), str(root / "missing"))
        + project_table("bad", "bad", str(first))
    )
    return root


def test_repos_reports_each_project_s_checkouts_from_inside_the_home(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = home(tmp_path)
    assert cli.main(FrozenList(("repos",)), root / "one" / "inner") == 0
    assert capsys.readouterr().out == (
        "home: home.toml [projects.bad]: "
        "the table's key is not a project id of 6 base 32 digits\n"
        f"{'copy':<22} not checked out here\n"
        f"{'gone':<22} not checked out here\n"
        f"{'one':<22} one: main\n"
    )


def test_sync_clones_what_is_missing_and_fails_on_a_remote_it_cannot_reach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = home(tmp_path)
    assert cli.main(FrozenList(("repos", "sync")), root) == 1
    said = capsys.readouterr().out
    missing = root / "missing"
    assert said.startswith(
        f"clone {root / 'one'} into copy\nclone {missing} into gone\nhome: cloning {missing} into gone failed: "
    )
    assert said.count("\n") == len(("copy", "gone", "failure"))
    assert cli.main(FrozenList(("repos",)), root) == 0
    assert f"{'copy':<22} copy: main...origin/main\n" in capsys.readouterr().out

    _ = (root / "home.toml").write_text(
        (root / "home.toml").read_text().replace("missing", "one")
    )
    assert cli.main(FrozenList(("repos", "sync")), root) == 0
    assert not capsys.readouterr().out


def test_a_command_outside_a_home_or_not_yet_ported_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    refused = 2
    assert cli.main(FrozenList(("repos",)), tmp_path) == refused
    assert capsys.readouterr().out == (
        "home: no home here: no folder above holds home.toml\n"
    )
    root = home(tmp_path)
    assert cli.main(FrozenList(("check",)), root) == refused
    assert capsys.readouterr().out == (
        "home: `home check` is not in the Python build yet; "
        "run it with the Rust build under rust/\n"
    )


def test_run_answers_the_process_s_arguments_from_its_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(home(tmp_path))
    monkeypatch.setattr("sys.argv", ["home", "repos"])
    with pytest.raises(SystemExit) as stopped:
        cli.run()
    assert stopped.value.code == 0
    assert f"{'one':<22} one: main\n" in capsys.readouterr().out
