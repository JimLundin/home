from home.core.canvas.root import CanvasKey, Json
from home.core.canvas.stray import Stray, StrayReason
from home.core.ids import ProjectId, slug_new
from home.core.issue_ids import IssueId
from home.core.milestone.root import Milestone, Record, State
from home.core.store import StoreInvalid, StoreUnavailable, Wrote
from tests.memory_store import Memory
from tests.store_contract import (
    Folder,
    NotAnIssue,
    Plant,
    Unnamed,
    contract,
    file,
    key,
)

PROJECT = ProjectId("000001")

BETA = Milestone("Beta", None, State.OPEN, "")


def test_the_in_memory_store_keeps_the_store_contract() -> None:
    memory = Memory()

    def spoil(spoiled: CanvasKey) -> None:
        memory.keep(spoiled, Json("expected value"))

    def plant(planted: Plant) -> Stray | None:
        match planted:
            case Unnamed(project=project, issue=issue):
                reason, under = StrayReason.UNNAMED, issue
            case Folder(project=project, issue=issue):
                reason, under = StrayReason.FOLDER, issue
            case NotAnIssue(project=project):
                reason, under = StrayReason.NOT_AN_ISSUE, None
        stray = Stray(f"{project}/{under}/{reason.name}", reason)
        memory.stray(project, under, stray)
        return stray

    contract(
        memory,
        (IssueId(slug_new(1).text), IssueId(slug_new(2).text)),
        spoil,
        plant,
    )


def test_a_broken_canvas_is_invalid_under_its_key() -> None:
    memory = Memory()
    broken = key(PROJECT, IssueId("1"), "design")
    memory.keep(broken, Json("bad"))
    assert memory.canvas(broken) == StoreInvalid(broken, Json("bad"))
    assert memory.put_canvas(broken, file(1, "mended")) == Wrote()
    assert memory.canvas(broken) == file(1, "mended")


def test_an_opened_milestone_is_numbered_after_those_held() -> None:
    memory = Memory()
    first = memory.open_milestone(PROJECT, BETA)
    second = memory.open_milestone(PROJECT, BETA)
    assert (first.key, second.key) == (slug_new(1).text, slug_new(2).text)
    assert list(memory.milestones(PROJECT)) == [first, second]


def test_a_milestone_is_saved_only_where_it_was_opened() -> None:
    memory = Memory()
    opened = memory.open_milestone(PROJECT, BETA)
    closed = Record(opened.key, Milestone("Beta", None, State.CLOSED, ""))
    assert memory.save_milestone(PROJECT, closed) == Wrote()
    assert list(memory.milestones(PROJECT)) == [closed]
    assert memory.save_milestone(PROJECT, Record("x", BETA)) == (
        StoreUnavailable("no milestone x to save")
    )
