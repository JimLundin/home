from home.core.canvas.root import CanvasKey, CanvasName, Json
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId
from home.core.store import StoreInvalid, StoreRefused, StoreUnavailable, Wrote

KEY = CanvasKey(ProjectId("000001"), IssueId("7"), CanvasName("design"))


def test_a_write_names_the_home_file_only_when_it_changed_it() -> None:
    assert Wrote().home_file is None
    assert Wrote("text").home_file == "text"


def test_a_store_error_says_what_failed_and_for_which_canvas() -> None:
    assert str(StoreUnavailable("offline")) == "offline"
    assert str(StoreRefused(KEY, "read only")) == (
        "canvas design of 000001/7: read only"
    )
    assert str(StoreInvalid(KEY, Json("bad"))) == (
        "canvas design of 000001/7: not a canvas: bad"
    )
