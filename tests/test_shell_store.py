import os
lazy from pathlib import Path

from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasEntry,
    CanvasFile,
    CanvasKey,
    Json,
    ProseBlock,
    ProseText,
    canvas_file_parse,
    canvas_name,
    canvas_new,
)
from home.core.canvas.stray import Held, Stray, StrayReason
from home.core.clock import UnixMillis, UnixSecs
from home.core.ids import ProjectId, slug_new
from home.core.issue_ids import IssueId, IssueKey
from home.core.layout import issues, milestone_file
from home.core.milestone.root import Due, Milestone, Record, State, encode
from home.core.store import StoreInvalid, StoreUnavailable, Wrote
from home.shell.store import (
    FolderStore,
    canvas_touches,
    milestone_touches,
    segment,
    unsegment,
)
from tests.store_contract import (
    ALPHA,
    Folder,
    NotAnIssue,
    Plant,
    Unnamed,
    contract,
    key,
)

PROJECT = ProjectId("a1b2c3")

ISSUE = IssueId("0v29xv1q")

BETA = Milestone("Beta", None, State.OPEN, "")

NOW = UnixSecs(1_795_000_000)

DRAWS = FrozenList((1, 2, 3))


def _key(name: str) -> CanvasKey:
    return key(PROJECT, ISSUE, name)


def _file() -> CanvasFile:
    canvas = canvas_new("t", (ProseBlock(prose=ProseText(text="x")),))
    assert isinstance(canvas, Canvas)
    return CanvasFile(written=UnixMillis(5), by="devbox·claude", canvas=canvas)


def test_the_folder_store_keeps_the_store_contract(tmp_path: Path) -> None:
    store = FolderStore(tmp_path, NOW, DRAWS)

    def spoil(spoiled: CanvasKey) -> None:
        folder = tmp_path / issues(spoiled.project) / segment(spoiled.issue)
        folder.mkdir(parents=True, exist_ok=True)
        _ = (folder / f"{spoiled.name}.json").write_text("{}")

    def plant(planted: Plant) -> Stray | None:
        match planted:
            case Folder(project=project, issue=issue):
                place = f"{issues(project)}/{segment(issue)}/notes.json"
                (tmp_path / place).mkdir(parents=True)
                return Stray(place, StrayReason.FOLDER)
            case Unnamed(project=project, issue=issue):
                folder = f"{issues(project)}/{segment(issue)}"
                _ = (tmp_path / folder / "Bad Name.json").write_text("{}")
                return Stray(f"{folder}/Bad Name.json", StrayReason.UNNAMED)
            case NotAnIssue(project=project):
                place = f"{issues(project)}/not an issue"
                (tmp_path / place).mkdir(parents=True)
                return Stray(place, StrayReason.NOT_AN_ISSUE)

    contract(
        store,
        (IssueId(slug_new(1).text), IssueId(slug_new(2).text)),
        spoil,
        plant,
    )
    assert ProjectId("000001") == ALPHA


def test_a_canvas_is_kept_as_json_in_its_issue_s_folder_by_name_which_put_reports(
    tmp_path: Path,
) -> None:
    file = _file()
    wrote = FolderStore(tmp_path, NOW, DRAWS).put_canvas(
        _key("design-tree"), file
    )
    assert wrote == Wrote("issues/a1b2c3/0v29xv1q/design-tree.json")
    kept = (tmp_path / "issues/a1b2c3/0v29xv1q/design-tree.json").read_text()
    assert canvas_file_parse(kept) == file


def test_a_canvas_put_touches_the_home_file_it_will_write_before_writing_it(
    tmp_path: Path,
) -> None:
    assert canvas_touches(_key("design-tree")) == FrozenList((
        "issues/a1b2c3/0v29xv1q/design-tree.json",
    ))
    assert not list(tmp_path.iterdir())


def test_an_issue_id_with_path_characters_is_one_canvas_directory(
    tmp_path: Path,
) -> None:
    store = FolderStore(tmp_path, NOW, DRAWS)
    unsafe = key(PROJECT, IssueId("../42"), "plan")
    file = _file()
    _ = store.put_canvas(unsafe, file)
    assert (tmp_path / "issues/a1b2c3/%2E%2E%2F42/plan.json").is_file()
    assert store.canvas(unsafe) == file


def test_a_kept_file_that_isnt_a_canvas_is_refused_as_invalid_under_its_key(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "issues/a1b2c3/0v29xv1q"
    folder.mkdir(parents=True)
    _ = (folder / "design.json").write_text("{}")
    store = FolderStore(tmp_path, NOW, DRAWS)
    refused = store.canvas(_key("design"))
    assert isinstance(refused, StoreInvalid)
    assert refused.key == _key("design")
    assert isinstance(refused.error, Json)
    held = store.canvases_all()
    assert not isinstance(held, StoreUnavailable)
    assert held.canvases == FrozenList((_key("design"),))


def test_a_folder_the_store_cant_read_is_unavailable_not_empty(
    tmp_path: Path,
) -> None:
    _ = (tmp_path / "issues").write_text("not a folder")
    store = FolderStore(tmp_path, NOW, DRAWS)
    assert isinstance(
        store.canvases(IssueKey(PROJECT, ISSUE)), StoreUnavailable
    )
    assert isinstance(store.canvases_all(), StoreUnavailable)


def test_a_canvas_file_that_isnt_text_is_unavailable(tmp_path: Path) -> None:
    folder = tmp_path / "issues/a1b2c3/0v29xv1q"
    folder.mkdir(parents=True)
    _ = (folder / "design.json").write_bytes(b"\xff")
    assert store_reason(
        FolderStore(tmp_path, NOW, DRAWS).canvas(_key("design"))
    ) == (f"{folder / 'design.json'}: stream did not contain valid UTF-8")


def store_reason(
    found: CanvasFile | StoreInvalid | StoreUnavailable | None,
) -> str:
    assert isinstance(found, StoreUnavailable)
    return found.reason


def test_a_segment_escapes_every_byte_outside_letters_digits_dash_and_underscore() -> (
    None
):
    assert segment(IssueId("a-b_C9")) == "a-b_C9"
    assert segment(IssueId("../é")) == "%2E%2E%2F%C3%A9"


def test_an_escaped_segment_reads_back_only_when_it_is_whole_and_an_issue_id() -> (
    None
):
    assert unsegment("0v29xv1q") == ISSUE
    assert unsegment("0v29xv1%71") == ISSUE
    assert unsegment("0v29xv1%7") is None
    assert unsegment("0v29xv1%zz") is None
    assert unsegment("%FF%FF%FF%FF%FF%FF%FF%FF") is None
    assert unsegment("short") is None


def test_an_opened_milestone_gets_a_fresh_slug_that_names_its_file(
    tmp_path: Path,
) -> None:
    store = FolderStore(tmp_path, NOW, DRAWS)
    first = store.open_milestone(PROJECT, BETA)
    second = store.open_milestone(PROJECT, BETA)
    assert isinstance(first, Record)
    assert isinstance(second, Record)
    held = store.milestones(PROJECT)
    assert not isinstance(held, StoreUnavailable)
    assert first.key != second.key
    assert sorted(record.key for record in held) == sorted([
        first.key,
        second.key,
    ])
    assert all(
        (tmp_path / place).is_file()
        for place in milestone_touches(PROJECT, first.key)
    )


def test_a_saved_milestone_rewrites_its_file_and_reads_back(
    tmp_path: Path,
) -> None:
    store = FolderStore(tmp_path, NOW, DRAWS)
    opened = store.open_milestone(PROJECT, BETA)
    assert isinstance(opened, Record)
    closed = Record(
        opened.key, Milestone("Beta", Due(2030, 1, 2), State.CLOSED, "Done")
    )
    assert store.save_milestone(PROJECT, closed) == Wrote(
        f"issues/a1b2c3/milestones/{opened.key}.md"
    )
    assert store.milestones(PROJECT) == FrozenList((closed,))


def test_a_milestone_without_a_slug_cant_be_saved(tmp_path: Path) -> None:
    store = FolderStore(tmp_path, NOW, DRAWS)
    saved = store.save_milestone(PROJECT, Record("Beta", BETA))
    assert saved == StoreUnavailable('"Beta" isn\'t a milestone slug')
    assert milestone_touches(PROJECT, "Beta") == FrozenList()


def test_a_project_without_milestones_holds_none(tmp_path: Path) -> None:
    assert FolderStore(tmp_path, NOW, DRAWS).milestones(PROJECT) == FrozenList()


def test_a_milestones_folder_holding_anything_else_is_unavailable(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "issues/a1b2c3/milestones"
    folder.mkdir(parents=True)
    _ = (folder / "notes.txt").write_text("x")
    store = FolderStore(tmp_path, NOW, DRAWS)
    assert store.milestones(PROJECT) == StoreUnavailable(
        "issues/a1b2c3/milestones/notes.txt: isn't a milestone file"
    )


def test_a_milestone_file_that_doesnt_decode_names_why(tmp_path: Path) -> None:
    folder = tmp_path / "issues/a1b2c3/milestones"
    folder.mkdir(parents=True)
    _ = (folder / "0v29xv1q.md").write_text("nothing")
    held = FolderStore(tmp_path, NOW, DRAWS).milestones(PROJECT)
    assert isinstance(held, StoreUnavailable)
    assert held.reason.startswith("issues/a1b2c3/milestones/0v29xv1q.md: ")


def test_a_milestone_file_that_isnt_text_is_unavailable(tmp_path: Path) -> None:
    folder = tmp_path / "issues/a1b2c3/milestones"
    folder.mkdir(parents=True)
    _ = (folder / "0v29xv1q.md").write_bytes(b"\xff")
    assert FolderStore(tmp_path, NOW, DRAWS).milestones(
        PROJECT
    ) == StoreUnavailable(
        "issues/a1b2c3/milestones/0v29xv1q.md: stream did not contain valid UTF-8"
    )


def test_a_milestone_is_read_back_as_the_text_that_encodes_it(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "issues/a1b2c3/milestones"
    folder.mkdir(parents=True)
    milestone = Milestone("Beta", Due(2030, 1, 2), State.OPEN, "Words")
    _ = (tmp_path / milestone_file(PROJECT, slug_new(9))).write_text(
        encode(milestone)
    )
    assert FolderStore(tmp_path, NOW, DRAWS).milestones(PROJECT) == FrozenList((
        Record(slug_new(9).text, milestone),
    ))


def test_a_canvas_name_orders_the_listing(tmp_path: Path) -> None:
    store = FolderStore(tmp_path, NOW, DRAWS)
    for name in ["b", "a"]:
        _ = store.put_canvas(_key(name), _file())
    held = store.canvases(IssueKey(PROJECT, ISSUE))
    assert not isinstance(held, StoreUnavailable)
    assert [
        entry.name for entry in held.canvases if isinstance(entry, CanvasEntry)
    ] == [canvas_name("a"), canvas_name("b")]


def test_an_opened_milestone_takes_the_first_slug_the_draws_make_free(
    tmp_path: Path,
) -> None:
    store = FolderStore(tmp_path, NOW, FrozenList((5, 5, 6)))
    first = store.open_milestone(PROJECT, BETA)
    second = store.open_milestone(PROJECT, BETA)
    assert isinstance(first, Record)
    assert isinstance(second, Record)
    assert first.key == slug_new(((NOW.value - 1_767_225_600) << 10) | 5).text
    assert second.key == slug_new(((NOW.value - 1_767_225_600) << 10) | 6).text


def test_a_milestone_cant_be_opened_when_no_slug_is_free(
    tmp_path: Path,
) -> None:
    before_the_epoch = FolderStore(tmp_path, UnixSecs(1), DRAWS)
    assert before_the_epoch.open_milestone(PROJECT, BETA) == StoreUnavailable(
        "no slug is free for the milestone"
    )


def test_a_folder_name_that_isnt_utf8_is_a_stray_with_replacement(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "issues/a1b2c3"
    folder.mkdir(parents=True)
    (folder / os.fsdecode(b"bad\xff")).mkdir()
    held = FolderStore(tmp_path, NOW, DRAWS).canvases_all()
    assert isinstance(held, Held)
    assert [(s.reason, "\ufffd" in s.place) for s in held.strays] == [
        (StrayReason.NOT_AN_ISSUE, True)
    ]


def test_a_milestone_body_keeps_its_carriage_return(tmp_path: Path) -> None:
    folder = tmp_path / "issues/a1b2c3/milestones"
    folder.mkdir(parents=True)
    milestone = Milestone("Beta", None, State.OPEN, "one\rtwo")
    _ = (folder / "0v29xv1q.md").write_bytes(encode(milestone).encode())
    assert FolderStore(tmp_path, NOW, DRAWS).milestones(PROJECT) == FrozenList((
        Record("0v29xv1q", milestone),
    ))
