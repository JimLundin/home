from ordered import FrozenList

from home.core.backend.root import Backends, Selection
from home.core.github.number import ISSUER, ISSUERS
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId
from home.core.project import Project
from home.core.tracker import MARKDOWN, Ids, Issuers, Unread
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


def test_the_markdown_tracker_reads_slugs_only() -> None:
    assert MARKDOWN.read("0tm7aaaa") == IssueId("0tm7aaaa")
    assert MARKDOWN.read("146") is None
    assert MARKDOWN.read("") is None


def test_a_project_without_a_tracker_reads_markdown_ids() -> None:
    ids = Ids()
    assert ids.read(HERE, "0tm7aaaa") == IssueId("0tm7aaaa")
    assert ids.read(HERE, "146") is Unread.UNKNOWN


def test_a_project_with_a_known_adapter_reads_that_adapter_s_ids() -> None:
    ids = Ids().with_(HERE, ISSUER)
    assert ids.read(HERE, "146") == IssueId("146")
    assert ids.read(HERE, "0tm7aaaa") is Unread.UNKNOWN
    assert ids.read(THERE, "0tm7aaaa") == IssueId("0tm7aaaa")


def test_with_replaces_the_issuer_and_keeps_projects_in_order() -> None:
    ids = (
        Ids().with_(THERE, MARKDOWN).with_(HERE, MARKDOWN).with_(THERE, ISSUER)
    )
    assert list(ids.issuers.items()) == [(HERE, MARKDOWN), (THERE, ISSUER)]


def test_issuers_give_each_tracked_project_its_adapter_or_none() -> None:
    projects = FrozenList((
        tracked(THERE, "unheard-of"),
        tracked(HERE, "github"),
        tracked(ProjectId("000003"), None),
    ))
    ids = ISSUERS.ids(projects)
    assert list(ids.issuers.items()) == [(HERE, ISSUER), (THERE, None)]
    assert ids.read(THERE, "146") is Unread.UNTRACKED
    assert Issuers().ids(projects).read(HERE, "146") is Unread.UNTRACKED


def test_an_unread_id_says_why() -> None:
    assert Unread.UNTRACKED.said(HERE, "x") == (
        "no tracker of 000001 reads issue IDs"
    )
    assert Unread.UNKNOWN.said(HERE, 'a"b') == (
        '"a\\"b" is no issue ID of 000001'
    )
