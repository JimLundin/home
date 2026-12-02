from dataclasses import dataclass
lazy from collections.abc import Sequence

from ordered import FrozenList

lazy from home.core.ids import ProjectId, Slug

HOME_FILE = "home.toml"

ISSUES = "issues"

PROJECTS = "projects"

MILESTONES = "milestones"

MARKDOWN_SUFFIX = ".md"

RETIRED: FrozenList[str] = FrozenList(("docs/agents/flow.toml", "projects/"))


@dataclass(frozen=True, slots=True)
class IssueLocation:
    project: ProjectId
    stem: str
    path: str


def retired(path: str) -> str:
    return f"{path}: retired by {HOME_FILE}; move what it holds into {HOME_FILE} and {ISSUES}/<id>/, then delete it"


def project(key: str) -> str:
    return f"{HOME_FILE} [{PROJECTS}.{key}]"


def issues(of: ProjectId) -> str:
    return f"{ISSUES}/{of}"


def issue_folder(name: str, *, folder: bool) -> bool:
    return folder and name != MILESTONES


def milestones(of: ProjectId) -> str:
    return f"{issues(of)}/{MILESTONES}"


def milestone_file(of: ProjectId, slug: Slug) -> str:
    return f"{milestones(of)}/{slug}{MARKDOWN_SUFFIX}"


def issue_file(of: ProjectId, stem: str) -> str:
    return f"{issues(of)}/{stem}{MARKDOWN_SUFFIX}"


def issue_stem(path: str) -> str | None:
    *_, name = path.split("/")
    if name.endswith(MARKDOWN_SUFFIX):
        return name.removesuffix(MARKDOWN_SUFFIX)
    return None


def issue_files(
    of: ProjectId, names: Sequence[str]
) -> FrozenList[IssueLocation]:
    return FrozenList(
        IssueLocation(of, stem, issue_file(of, stem))
        for stem in (issue_stem(name) for name in sorted(names))
        if stem is not None
    )
