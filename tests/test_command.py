from ordered import FrozenList

from home.core.command import HOMELESS, Local, asked, unported


def test_the_repos_commands_run_on_this_machine() -> None:
    assert asked(FrozenList(("repos",))) is Local.STATUS
    assert asked(FrozenList(("repos", "sync"))) is Local.SYNC
    assert asked(FrozenList(("repos", "scan"))) is Local.SCAN
    assert asked(FrozenList(("skills",))) is Local.SKILLS


def test_any_other_command_is_not_one_of_them() -> None:
    for words in (
        (),
        ("repos", "verify"),
        ("repos", "sync", "now"),
        ("check",),
        ("skills", "now"),
    ):
        assert asked(FrozenList(words)) is None, words


def test_a_command_the_python_build_lacks_names_the_rust_build() -> None:
    assert unported(FrozenList(("issue", "list", "home"))) == (
        "home: `home issue list home` is not in the Python build yet; "
        "run it with the Rust build under rust/\n"
    )


def test_a_folder_outside_any_home_is_refused() -> None:
    assert HOMELESS == "home: no home here: no folder above holds home.toml\n"
