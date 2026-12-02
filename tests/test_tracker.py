from ordered import FrozenList, FrozenOrderedSet

from home.core.backend.root import Backends, Selection
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId
from home.core.project import Project
from home.core.tracker import GITHUB, Ids, Unread, ids_of, positive_number
from tests.helpers import ROOT

HERE = ProjectId("000001")

THERE = ProjectId("000002")


def tracked(key: ProjectId, adapter: str | None) -> Project:
    backends = (
        Backends(tracker=Selection(adapter, "team/issues"))
        if adapter is not None
        else Backends()
    )
    return Project(key, "x", "X", ROOT, backends=backends)


def test_a_positive_number_has_no_sign_no_leading_zero_and_fits_64_bits() -> (
    None
):
    assert positive_number("146") == 146
    assert positive_number(str(2**64 - 1)) == 2**64 - 1
    for text in (
        "",
        "0",
        "007",
        "+7",
        "7 ",
        "0tm7aaaa",
        "٣",
        "18446744073709551616",
    ):
        assert positive_number(text) is None, text


def test_a_tracked_project_reads_issue_numbers_only() -> None:
    ids = Ids(FrozenOrderedSet((HERE,)))
    assert ids.read(HERE, "146") == IssueId("146")
    assert ids.read(HERE, "0tm7aaaa") is Unread.UNKNOWN
    assert ids.read(HERE, "") is Unread.UNKNOWN


def test_a_project_that_is_not_tracked_reads_nothing() -> None:
    assert Ids(FrozenOrderedSet((HERE,))).read(THERE, "146") is Unread.UNTRACKED


def test_the_tracked_projects_are_those_with_a_github_tracker_in_order() -> (
    None
):
    projects = FrozenList((
        tracked(THERE, GITHUB),
        tracked(HERE, GITHUB),
        tracked(ProjectId("000003"), "unheard-of"),
        tracked(ProjectId("000004"), None),
    ))
    assert list(ids_of(projects).tracked) == [HERE, THERE]


def test_an_unread_id_says_why() -> None:
    assert Unread.UNTRACKED.said(HERE, "x") == "000001 has no GitHub tracker"
    assert Unread.UNKNOWN.said(HERE, 'a"b') == (
        '"a\\"b" is no issue ID of 000001'
    )
