import pytest
from ordered import FrozenList, FrozenOrderedDict

from home.core.ids import ProjectId
from home.core.project import Listing, Project, listed
from tests.helpers import OTHER, REMOTE, ROOT, project_table


def test_projects_are_listed_by_id_with_their_remote() -> None:
    home = project_table("zeta00", "zeta", OTHER) + project_table(
        "a1fa00", "alpha", ROOT, REMOTE
    )
    assert listed(f'[flow]\nkinds = ["task"]\n{home}') == Listing(
        FrozenList((
            Project(ProjectId("a1fa00"), "alpha", "Alpha", ROOT, REMOTE),
            Project(ProjectId("zeta00"), "zeta", "Zeta", OTHER),
        ))
    )


def test_a_home_without_projects_lists_none() -> None:
    assert listed("") == Listing()


def test_a_table_that_does_not_read_is_a_problem_naming_it() -> None:
    home = (
        project_table("a1fa00", "alpha", ROOT)
        + project_table("bad", "short", ROOT)
        + project_table("r00t00", "rooted", "HEAD")
        + project_table("caps00", "upper", ROOT.upper())
        + '\n[projects.m1ss00]\nname = "missing"\nroot = 1\n'
    )
    listing = listed(home)
    assert [project.name for project in listing.projects] == ["alpha"]
    assert listing.problems == FrozenList((
        "home.toml [projects.bad]: the table's key is not a project id of 6 base 32 digits",
        "home.toml [projects.r00t00]: root is not a commit id",
        "home.toml [projects.caps00]: root is not a commit id",
        "home.toml [projects.m1ss00]: title: Field required, root: Input should be a valid string",
    ))


def test_a_sha_256_root_is_a_commit_id() -> None:
    listing = listed(project_table("a1fa00", "alpha", "ab" * 32))
    assert listing.problems == FrozenList()
    assert [project.root for project in listing.projects] == ["ab" * 32]


def test_projects_sharing_a_name_are_problems_and_not_listed() -> None:
    home = (
        project_table("b00000", "same", ROOT)
        + project_table("a00000", "same", OTHER)
        + project_table("c00000", "own", OTHER)
    )
    assert listed(home) == Listing(
        FrozenList((Project(ProjectId("c00000"), "own", "Own", OTHER),)),
        FrozenList((
            'home.toml [projects.a00000]: another project is also called "same"',
            'home.toml [projects.b00000]: another project is also called "same"',
        )),
    )


def test_a_home_file_that_is_not_toml_is_one_problem() -> None:
    assert listed("[projects\n") == Listing(
        problems=FrozenList(("home.toml: invalid TOML at line 1, column 10",))
    )
    assert listed("projects = 1\n") == Listing(
        problems=FrozenList((
            "home.toml: projects: Input should be a valid dictionary",
        ))
    )


def test_profiles_profile_paths_and_provides_are_read_with_paths_in_name_order() -> (
    None
):
    home = f"""
[projects.a1fa00]
name = "alpha"
title = "Alpha"
root = "{ROOT}"
profiles = ["python", "rust"]
provides = ["rust"]
[projects.a1fa00.profile_paths]
rust = ["z", "a"]
python = ["checks"]
"""
    listing = listed(home)
    assert listing.problems == FrozenList()
    assert listing.projects == FrozenList((
        Project(
            ProjectId("a1fa00"),
            "alpha",
            "Alpha",
            ROOT,
            None,
            FrozenList(("python", "rust")),
            FrozenOrderedDict((
                ("python", FrozenList(("checks",))),
                ("rust", FrozenList(("z", "a"))),
            )),
            FrozenList(("rust",)),
        ),
    ))


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ('python = ["checks"]', 'lists undeclared profile "python"'),
        ("rust = []", 'for "rust" must list a directory'),
        ('rust = [""]', 'for "rust" must be relative to the checkout: ""'),
        (
            'rust = ["/outside"]',
            'for "rust" must be relative to the checkout: "/outside"',
        ),
        (
            'rust = ["C:/outside"]',
            'for "rust" must be relative to the checkout: "C:/outside"',
        ),
        (
            "rust = ['a\\\\b']",
            'for "rust" must be relative to the checkout: "a\\\\\\\\b"',
        ),
        (
            'rust = ["nested/../../outside"]',
            'for "rust" must be relative to the checkout: "nested/../../outside"',
        ),
    ],
)
def test_profile_paths_require_a_declared_profile_and_relative_directories(
    entry: str, problem: str
) -> None:
    home = f"""
[projects.a1fa00]
name = "alpha"
title = "Alpha"
root = "{ROOT}"
profiles = ["rust"]
[projects.a1fa00.profile_paths]
{entry}
"""
    listing = listed(home)
    assert listing.projects == FrozenList()
    assert listing.problems == FrozenList((
        f"home.toml [projects.a1fa00]: profile_paths {problem}",
    ))
