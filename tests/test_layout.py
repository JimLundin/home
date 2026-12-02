from ordered import FrozenList

from home.core.ids import ProjectId, Slug
from home.core.layout import (
    RETIRED,
    IssueLocation,
    issue_file,
    issue_files,
    issue_folder,
    issue_stem,
    issues,
    milestone_file,
    milestones,
    project,
    retired,
)

ALPHA = ProjectId("a1b2c3")


def test_only_md_files_of_a_project_s_issues_folder_are_issues_by_name() -> (
    None
):
    names = FrozenList(("b.md", "notes.txt", "a.md", ".md.swp"))
    assert issue_files(ALPHA, names) == FrozenList((
        IssueLocation(ALPHA, "a", "issues/a1b2c3/a.md"),
        IssueLocation(ALPHA, "b", "issues/a1b2c3/b.md"),
    ))


def test_an_issue_s_stem_is_its_file_s_name_without_md() -> None:
    assert issue_stem("issues/a1b2c3/a.md") == "a"
    assert issue_stem("issues/a1b2c3/a/why.json") is None


def test_paths_are_named_from_the_home() -> None:
    assert project("a1b2c3") == "home.toml [projects.a1b2c3]"
    assert issues(ALPHA) == "issues/a1b2c3"
    assert milestones(ALPHA) == "issues/a1b2c3/milestones"
    assert milestone_file(ALPHA, Slug("0tm7aaaa")) == (
        "issues/a1b2c3/milestones/0tm7aaaa.md"
    )
    assert issue_file(ALPHA, "a") == "issues/a1b2c3/a.md"


def test_an_issue_folder_is_a_folder_that_is_not_the_milestones() -> None:
    assert issue_folder("0tm7aaaa", folder=True)
    assert not issue_folder("milestones", folder=True)
    assert not issue_folder("0tm7aaaa", folder=False)


def test_a_retired_file_is_named_with_what_replaced_it() -> None:
    assert FrozenList(("docs/agents/flow.toml", "projects/")) == RETIRED
    assert retired("projects/") == (
        "projects/: retired by home.toml; move what it holds into home.toml and issues/<id>/, then delete it"
    )
