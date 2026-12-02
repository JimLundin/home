lazy from pathlib import Path

from home.shell import skills
lazy from home.core.refusal import Refused


def skill(at: Path, text: str) -> None:
    at.mkdir(parents=True)
    _ = (at / "SKILL.md").write_text(text)


def test_install_replaces_its_own_copies_and_keeps_skills_installed_some_other_way(
    tmp_path: Path,
) -> None:
    home, user = tmp_path / "home", tmp_path / "user"
    source = home / "skills"
    skill(source / "build", "build")
    skill(source / "tdd", "tdd")
    (source / "tdd" / "more").mkdir()
    _ = (source / "tdd" / "more" / "cycle.md").write_text("red, green")
    skill(source / "theirs", "the home's")
    (source / "notes").mkdir()
    folders = [user / ".claude" / "skills", user / ".agents" / "skills"]
    claude, agents = folders
    skill(claude / "theirs", "installed by hand")

    assert not isinstance(skills.install(home, str(user)), Refused)
    for folder in folders:
        assert (folder / "build" / "SKILL.md").read_text() == "build"
        assert (folder / "tdd" / "more" / "cycle.md").read_text() == (
            "red, green"
        )
        assert not (folder / "notes").exists()
    assert (claude / "theirs" / "SKILL.md").read_text() == "installed by hand"
    assert (agents / "theirs" / "SKILL.md").read_text() == "the home's"

    for entry in sorted((source / "tdd").rglob("*"), reverse=True):
        entry.unlink() if entry.is_file() else entry.rmdir()
    (source / "tdd").rmdir()
    _ = (source / "build" / "SKILL.md").write_text("build again")
    outside = user / ".claude" / "outside"
    outside.mkdir()
    listing = claude / ".home-skills"
    _ = listing.write_text(f"{listing.read_text()}../outside\n")
    said = skills.install(home, str(user))
    assert isinstance(said, str)
    assert outside.is_dir()
    for folder in folders:
        assert not (folder / "tdd").exists()
        assert (folder / "build" / "SKILL.md").read_text() == "build again"
    assert (claude / "theirs" / "SKILL.md").read_text() == "installed by hand"
    assert (
        f"skip theirs: {claude}/theirs was not copied from the home\n" in said
    )


def test_install_says_how_many_skills_each_folder_got(tmp_path: Path) -> None:
    skill(tmp_path / "home" / "skills" / "tdd", "tdd")
    said = skills.install(tmp_path / "home", str(tmp_path / "user"))
    claude = tmp_path / "user" / ".claude" / "skills"
    agents = tmp_path / "user" / ".agents" / "skills"
    assert said == (
        f"{claude}: 1 skills from the home\n{agents}: 1 skills from the home\n"
    )
    assert (claude / ".home-skills").read_text() == "tdd\n"


def test_install_without_a_skills_folder_copies_nothing(tmp_path: Path) -> None:
    said = skills.install(tmp_path / "home", str(tmp_path / "user"))
    assert isinstance(said, str)
    assert said.count("0 skills from the home\n") == len(said.splitlines())


def test_install_refuses_when_a_folder_cannot_be_made(tmp_path: Path) -> None:
    _ = (tmp_path / "user").write_text("")
    refused = skills.install(tmp_path / "home", str(tmp_path / "user"))
    assert isinstance(refused, Refused)
    assert refused.reason.startswith(
        f"{tmp_path / 'user' / '.claude' / 'skills'}: "
    )
    assert "(os error " in refused.reason


def test_a_listed_name_that_is_a_file_is_refused_and_kept(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "user" / ".claude" / "skills"
    folder.mkdir(parents=True)
    _ = (folder / ".home-skills").write_text("file\n")
    _ = (folder / "file").write_text("")
    refused = skills.install(tmp_path / "home", str(tmp_path / "user"))
    assert isinstance(refused, Refused)
    assert refused.reason.endswith(": Not a directory (os error 20)")
    assert (folder / "file").is_file()


def test_a_listed_link_is_removed_unless_it_dangles(tmp_path: Path) -> None:
    folder = tmp_path / "user" / ".claude" / "skills"
    folder.mkdir(parents=True)
    _ = (folder / ".home-skills").write_text("link\ngone\n")
    (folder / "link").symlink_to(tmp_path)
    (folder / "gone").symlink_to(tmp_path / "missing")
    assert not isinstance(
        skills.install(tmp_path / "home", str(tmp_path / "user")), Refused
    )
    assert not (folder / "link").is_symlink()
    assert (folder / "gone").is_symlink()
    assert tmp_path.is_dir()


def test_a_link_to_a_folder_inside_a_skill_is_refused(tmp_path: Path) -> None:
    skill(tmp_path / "home" / "skills" / "tdd", "tdd")
    (tmp_path / "home" / "skills" / "tdd" / "link").symlink_to(tmp_path)
    refused = skills.install(tmp_path / "home", str(tmp_path / "user"))
    assert isinstance(refused, Refused)
    assert refused.reason.endswith(
        ": the source path is neither a regular file nor a symlink to a regular file"
    )


def test_a_lone_carriage_return_does_not_split_a_listed_name(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "user" / ".claude" / "skills"
    (folder / "a").mkdir(parents=True)
    _ = (folder / ".home-skills").write_bytes(b"a\rb\n")
    assert not isinstance(
        skills.install(tmp_path / "home", str(tmp_path / "user")), Refused
    )
    assert (folder / "a").is_dir()


def test_the_user_folder_is_shown_as_given(tmp_path: Path) -> None:
    skill(tmp_path / "home" / "skills" / "tdd", "tdd")
    user = f"{tmp_path}//u/./x/"
    said = skills.install(tmp_path / "home", user)
    assert said == (
        f"{user}.claude/skills: 1 skills from the home\n{user}.agents/skills: 1 skills from the home\n"
    )
