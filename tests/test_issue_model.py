from ordered import FrozenList, FrozenOrderedDict

from home.core.ids import ProjectId
from home.core.issue.model import (
    Bool,
    Issue,
    Text,
    Texts,
    datum_text,
    issue_text,
)
from home.core.issue_ids import IssueId
from tests.helpers import issue_texts


def issue(status: str) -> Issue:
    return Issue(
        IssueId("a"),
        ProjectId("a1fa00"),
        None,
        "title",
        "task",
        status,
        None,
        FrozenOrderedDict({
            "priority": Text("high"),
            "areas": Texts(FrozenList(("app",))),
            "flag": Bool(flag=True),
        }),
        FrozenOrderedDict(),
        "",
        FrozenList(),
        FrozenList(),
        "main",
    )


def test_a_datum_gives_text_only_when_it_is_text() -> None:
    assert datum_text(Text("high")) == "high"
    assert datum_text(Texts(FrozenList(("a",)))) is None
    assert datum_text(Bool(flag=False)) is None


def test_an_issue_reads_its_text_and_texts_fields() -> None:
    held = issue("open")
    assert issue_text(held, "priority") == "high"
    assert issue_text(held, "flag") is None
    assert issue_text(held, "missing") is None
    assert issue_texts(held, "areas") == FrozenList(("app",))
    assert issue_texts(held, "priority") == FrozenList()
    assert issue_texts(held, "missing") == FrozenList()
