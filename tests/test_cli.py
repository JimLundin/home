import os
lazy from pathlib import Path

from ordered import FrozenList
lazy import pytest

from home.core import configuration
from home.core.clock import UnixMillis
from home.core.configuration import Configuration
from home.core.flow.change import Context
from home.core.flow.command import USAGE
from home.core.flow.vocabulary import Flow
from home.core.refusal import Refused
from home.shell import cli, files
from home.shell.commands import Environment
from tests.helpers import project_table, repository
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.project import Project
lazy from home.shell.github.issues import Tracker

NOW = UnixMillis(1_800_000_000_000)


def _connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
    return Refused("no tracker in this test")


NO_TOKEN = Refused("no GitHub token")


def environment(user: str | None = None) -> Environment:
    return Environment(user, NO_TOKEN, Context(NOW, "tester·cli"), _connect)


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
    assert (
        cli.dispatch(
            FrozenList(("repos",)), root / "one" / "inner", environment()
        )
        == 0
    )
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
    assert cli.dispatch(FrozenList(("repos", "sync")), root, environment()) == 1
    said = capsys.readouterr().out
    missing = root / "missing"
    assert said.startswith(
        f"clone {root / 'one'} into copy\nclone {missing} into gone\nhome: cloning {missing} into gone failed: "
    )
    assert said.count("\n") == len(("copy", "gone", "failure"))
    assert cli.dispatch(FrozenList(("repos",)), root, environment()) == 0
    assert f"{'copy':<22} copy: main...origin/main\n" in capsys.readouterr().out

    _ = (root / "home.toml").write_text(
        (root / "home.toml").read_text().replace("missing", "one")
    )
    assert cli.dispatch(FrozenList(("repos", "sync")), root, environment()) == 0
    assert not capsys.readouterr().out


def test_a_command_outside_a_home_or_not_yet_ported_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    refused = 2
    assert (
        cli.dispatch(FrozenList(("repos",)), tmp_path, environment()) == refused
    )
    assert capsys.readouterr().out == (
        "home: no home here: no folder above holds home.toml\n"
    )
    root = home(tmp_path)
    assert cli.dispatch(
        FrozenList(("repos", "--verify")), root, environment()
    ) == (refused)
    assert capsys.readouterr().out == (
        "home: `home repos --verify` is not available yet; it waits on the Standards verification API\n"
    )


def test_run_answers_the_process_s_arguments_from_its_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(home(tmp_path))
    monkeypatch.setattr("sys.argv", ["home", "repos"])
    assert cli.main() == 0
    assert f"{'one':<22} one: main\n" in capsys.readouterr().out


def test_scan_registers_a_new_repository_and_rewrites_the_project_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, one = repository(tmp_path / "one")
    (tmp_path / "apps" / "Two").mkdir(parents=True)
    _ = (tmp_path / "apps" / "Two" / "Cargo.toml").write_text("")
    _, two = repository(tmp_path / "apps" / "Two")
    before = '[flow]\nkinds = ["task"]\n' + project_table(
        "000001", "one", str(one)
    )
    _ = (tmp_path / "home.toml").write_text(before)
    _ = (tmp_path / "AGENTS.md").write_text(
        "# Home\n\n<!-- repos:start -->\n<!-- repos:end -->\nafter\n"
    )
    assert (
        cli.dispatch(FrozenList(("repos", "scan")), tmp_path, environment())
        == 0
    )
    after = (tmp_path / "home.toml").read_text()
    key = after.removeprefix(before).removeprefix("\n[projects.")[:6]
    assert after == before + (
        f'\n[projects.{key}]\nname = "two"\ntitle = "Two"\nroot = "{two}"\n'
    )
    assert capsys.readouterr().out == (
        f"added two as home.toml [projects.{key}] from apps/Two\n"
        "  no GitHub tracker: not a github.com remote\n"
        "one\ntwo\n"
    )
    assert (tmp_path / "AGENTS.md").read_text() == (
        "# Home\n\n<!-- repos:start (generated by home repos scan from home.toml) -->\n| Project | Remote |\n|---|---|\n| `one` | local only |\n| `two` | local only |\n<!-- repos:end -->\nafter\n"
    )
    assert (
        cli.dispatch(FrozenList(("repos", "scan")), tmp_path, environment())
        == 0
    )
    assert capsys.readouterr().out == "one\ntwo\n"
    assert (tmp_path / "home.toml").read_text() == after


def test_init_writes_the_starter_flow_and_a_project_for_each_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, one = repository(tmp_path / "one")
    _ = repo.remotes.create("origin", "https://github.com/owner/one.git")
    assert cli.dispatch(FrozenList(("init",)), tmp_path, environment()) == 0
    written = (tmp_path / "home.toml").read_text()
    _, _, after = written.partition("[projects.")
    key, _, _ = after.partition("]")
    assert written.startswith(files.starter())
    assert (
        f'name = "one"\ntitle = "one"\nremote = "https://github.com/owner/one.git"\nroot = "{one}"\n'
        in written
    )
    assert capsys.readouterr().out == (
        f"added one as home.toml [projects.{key}] from one\n"
        "  tracker owner/one, no board: no GitHub token\n"
    )


def test_init_refuses_inside_a_home(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = (tmp_path / "home.toml").write_text("")
    (tmp_path / "inner").mkdir()
    assert (
        cli.dispatch(FrozenList(("init",)), tmp_path / "inner", environment())
        == 2
    )
    assert capsys.readouterr().out == (
        f"home: already in the home at {tmp_path}\n"
    )


def test_the_starter_flow_reads_as_a_flow() -> None:
    configured = configuration.read(Configuration(files.starter()))
    assert isinstance(configured.flow, Flow)


def test_scan_registers_nothing_while_a_project_does_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, one = repository(tmp_path / "one")
    before = project_table("bad", "one", str(one))
    _ = (tmp_path / "home.toml").write_text(before)
    assert (
        cli.dispatch(FrozenList(("repos", "scan")), tmp_path, environment())
        == 1
    )
    assert capsys.readouterr().out.startswith(
        "home: scan registers nothing while the home's projects don't read:\n"
    )
    assert (tmp_path / "home.toml").read_text() == before
    assert not (tmp_path / "AGENTS.md").exists()


def test_skills_copies_the_home_s_skills_into_the_user_s_folders(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = home(tmp_path / "home")
    skill = root / "skills" / "tdd"
    (skill / "more").mkdir(parents=True)
    _ = (skill / "SKILL.md").write_text("tdd")
    _ = (skill / "more" / "notes.md").write_text("notes")
    user = tmp_path / "user"
    assert (
        cli.dispatch(FrozenList(("skills",)), root, environment(str(user))) == 0
    )
    claude = user / ".claude" / "skills"
    assert (claude / "tdd" / "more" / "notes.md").read_text() == "notes"
    assert (claude / ".home-skills").read_text() == "tdd\n"
    assert (user / ".agents" / "skills" / "tdd" / "SKILL.md").is_file()
    assert capsys.readouterr().out.endswith(
        f"{user / '.agents' / 'skills'}: 1 skills from the home\n"
    )


def test_skills_without_a_user_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        cli.dispatch(FrozenList(("skills",)), home(tmp_path), environment())
        == 1
    )
    assert capsys.readouterr().out == (
        "home: no HOME or USERPROFILE to install skills in\n"
    )


def test_skills_reports_a_folder_it_cannot_make(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    user = tmp_path / "user"
    _ = user.write_text("")
    assert (
        cli.dispatch(
            FrozenList(("skills",)),
            home(tmp_path / "h"),
            environment(str(user)),
        )
        == 1
    )
    assert capsys.readouterr().out.startswith(
        f"home: {user / '.claude' / 'skills'}: "
    )


def test_run_installs_skills_into_the_folder_named_by_home_or_userprofile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = home(tmp_path / "h")
    skill = root / "skills" / "tdd"
    skill.mkdir(parents=True)
    _ = (skill / "SKILL.md").write_text("tdd")
    monkeypatch.chdir(root)
    monkeypatch.setattr("sys.argv", ["home", "skills"])
    monkeypatch.delenv("HOME", raising=False)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    assert cli.main() == 0
    assert (tmp_path / "profile/.claude/skills/tdd/SKILL.md").is_file()
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    assert cli.main() == 0
    assert (tmp_path / "me/.agents/skills/tdd/SKILL.md").is_file()
    monkeypatch.delenv("HOME")
    monkeypatch.delenv("USERPROFILE")
    assert cli.main() == 1
    assert capsys.readouterr().out.endswith(
        "home: no HOME or USERPROFILE to install skills in\n"
    )


def test_run_uses_an_empty_home_as_it_is(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = home(tmp_path / "h")
    skill = root / "skills" / "tdd"
    skill.mkdir(parents=True)
    _ = (skill / "SKILL.md").write_text("tdd")
    monkeypatch.chdir(root)
    monkeypatch.setattr("sys.argv", ["home", "skills"])
    monkeypatch.setenv("HOME", "")
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    assert cli.main() == 0
    assert capsys.readouterr().out == (
        ".claude/skills: 1 skills from the home\n.agents/skills: 1 skills from the home\n"
    )
    assert not (tmp_path / "profile").exists()
    assert (root / ".claude/skills/tdd/SKILL.md").is_file()


def test_help_prints_the_usage_and_succeeds_outside_a_home(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.dispatch(FrozenList(("--help",)), tmp_path, environment()) == 0
    assert capsys.readouterr().out == USAGE


def test_help_after_a_command_prints_only_its_entry_and_succeeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asked = FrozenList(("issue", "body", "--help"))
    assert cli.dispatch(asked, tmp_path, environment()) == 0
    said = capsys.readouterr().out
    assert said.startswith("  home issue body <project> <id> <text>...\n")
    assert all(
        line.startswith("  home issue body ")
        for line in said.splitlines()
        if line.startswith("  home ")
    )


def test_an_unknown_command_says_one_line_on_stderr_naming_the_nearest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asked = FrozenList(("issue", "note", "standards", "477", "text"))
    assert cli.dispatch(asked, tmp_path, environment()) == cli.REFUSED
    said = capsys.readouterr()
    assert not said.out
    assert said.err == (
        'home: no command "issue note"; did you mean "issue comment"?'
        ' Run "home issue --help".\n'
    )


def test_a_reader_that_stops_early_ends_home_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read, written = os.pipe()
    os.close(read)
    with os.fdopen(written, "w") as closed:
        monkeypatch.setattr("sys.stdout", closed)
        monkeypatch.setattr("sys.argv", ["home", "--help"])
        assert cli.main() == cli.BROKEN_PIPE
