import json
from typing import TYPE_CHECKING
lazy from pathlib import Path

from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.milestone.root import (
    AskedClose,
    AskedList,
    AskedNew,
    AskedShow,
    Due,
)
from home.core.project import Project, listed
from home.core.refusal import Refused
from home.shell import milestones
from tests.fake_transport import reply
from tests.shell_tracker import tracker
from tests.test_milestone_membership import FLOW_TEXT, TABLE, flow, home, issue
lazy from home.shell.github.issues import Tracker

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from home.core.github.access import AccessError
    from home.core.milestone.root import Asked
    from home.shell.github.client import Response

LISTING = "GET /repos/owner/work/milestones?state=all&per_page=100&page=1"

CREATE = "POST /repos/owner/work/milestones"

SAVE = "PATCH /repos/owner/work/milestones/1"

TABLES = json.dumps([
    {
        "number": 1,
        "state": "open",
        "title": "1. Tables",
        "description": None,
        "due_on": None,
    },
    {
        "number": 2,
        "state": "open",
        "title": "2. Loading",
        "description": "Soon",
        "due_on": "2026-12-01T08:00:00Z",
    },
])

CLOSED_TABLES = json.dumps([
    {
        "number": 1,
        "state": "closed",
        "title": "1. Tables",
        "description": None,
        "due_on": None,
    }
])

MADE = json.dumps({
    "number": 3,
    "state": "open",
    "title": "3. Sound",
    "description": None,
    "due_on": None,
})

SHOWN = '{\n  "title": "1. Tables",\n  "due": null,\n  "state": "open",\n  "description": ""\n}\n'

UNKNOWN_NINE = 'home: conductor has no milestone "9"; its milestones are "2. Loading", "1. Tables"\n'


def _connecting(
    built: Tracker,
) -> Callable[[Snapshot, Project], Tracker | Refused]:
    def connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
        return built

    return connect


def _answer(
    asked: Asked,
    script: Mapping[str, Sequence[Response | AccessError]],
    snapshot: Snapshot | None = None,
) -> tuple[str, int]:
    built, _ = tracker(script)
    return milestones.answered(
        snapshot if snapshot is not None else home(), asked, _connecting(built)
    )


def test_an_unknown_project_is_refused() -> None:
    assert _answer(AskedList("nowhere"), {}) == (
        'home: unknown project "nowhere"\n',
        1,
    )


def test_an_unknown_project_names_the_first_listing_problem() -> None:
    broken = snapshot_of(
        Inputs(
            flow(),
            listed(f"{FLOW_TEXT}\n{TABLE}\n[projects.Bad]\n[projects.Worse]\n"),
        )
    )
    first = next(iter(broken.listing.problems))
    assert _answer(AskedList("nowhere"), {}, broken) == (f"home: {first}\n", 1)


def test_a_project_the_connection_refuses_is_refused() -> None:
    def connect(_home: Snapshot, _project: Project) -> Tracker | Refused:
        return Refused("conductor has no GitHub tracker")

    said = milestones.answered(home(), AskedList("conductor"), connect)
    assert said == ("home: conductor has no GitHub tracker\n", 1)


def test_a_failed_milestone_read_is_refused() -> None:
    said, code = _answer(AskedList("conductor"), {})
    assert code == 1
    assert said.startswith("home: GitHub's milestones: ")


def test_milestone_list_prints_the_listing_with_tallies() -> None:
    said, code = _answer(
        AskedList("conductor"),
        {LISTING: [reply(200, TABLES)]},
        home(issue("40", "task", "open", "1. Tables")),
    )
    assert code == 0
    assert said == (
        '{\n  "milestones": [\n    {\n      "title": "2. Loading",\n      "due": "2026-12-01",\n      "state": "open",\n      "description": "Soon",\n      "open": 0,\n      "closed": 0\n    },\n    {\n      "title": "1. Tables",\n      "due": null,\n      "state": "open",\n      "description": "",\n      "open": 1,\n      "closed": 0\n    }\n  ]\n}\n'
    )


def test_milestone_list_without_a_flow_is_refused() -> None:
    unflowed = snapshot_of(Inputs(Refused("no flow"), listed(TABLE)))
    said = _answer(
        AskedList("conductor"), {LISTING: [reply(200, TABLES)]}, unflowed
    )
    assert said == ("home: no flow\n", 1)


def test_milestone_show_prints_one_milestone() -> None:
    said = _answer(
        AskedShow("conductor", "1. Tables"), {LISTING: [reply(200, TABLES)]}
    )
    assert said == (SHOWN, 0)


def test_milestone_show_names_the_milestones_it_has_when_the_title_is_unknown() -> (
    None
):
    said = _answer(AskedShow("conductor", "9"), {LISTING: [reply(200, TABLES)]})
    assert said == (UNKNOWN_NINE, 1)


def test_milestone_new_opens_a_milestone_and_says_so() -> None:
    script = {LISTING: [reply(200, TABLES)], CREATE: [reply(201, MADE)]}
    said = _answer(
        AskedNew("conductor", "3. Sound", Due(2026, 12, 1), None), script
    )
    assert said == ('wrote conductor milestone "3. Sound"\n', 0)


def test_milestone_new_reads_its_description_from_a_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "about.md"
    _ = path.write_text("Ship it\n")
    built, transport = tracker({
        LISTING: [reply(200, TABLES)],
        CREATE: [reply(201, MADE)],
    })
    said = milestones.answered(
        home(),
        AskedNew("conductor", "3. Sound", None, str(path)),
        _connecting(built),
    )
    assert said == ('wrote conductor milestone "3. Sound"\n', 0)
    posted = next(sent for sent in transport.requests if sent.method == "POST")
    assert posted.body is not None
    assert '"description":"Ship it"' in posted.body


def test_milestone_new_names_an_unreadable_file(tmp_path: Path) -> None:
    missing = tmp_path / "nothing.md"
    said, code = _answer(
        AskedNew("conductor", "3. Sound", None, str(missing)),
        {LISTING: [reply(200, TABLES)]},
    )
    assert code == 1
    assert said == f"home: {missing}: No such file or directory (os error 2)\n"


def test_milestone_new_names_a_file_that_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "binary.md"
    _ = path.write_bytes(b"\xff")
    said = _answer(
        AskedNew("conductor", "3. Sound", None, str(path)),
        {LISTING: [reply(200, TABLES)]},
    )
    assert said == (f"home: {path}: stream did not contain valid UTF-8\n", 1)


def test_milestone_new_refuses_a_title_already_held() -> None:
    said = _answer(
        AskedNew("conductor", "1. Tables", None, None),
        {LISTING: [reply(200, TABLES)]},
    )
    assert said == ('home: conductor already has a milestone "1. Tables"\n', 1)


def test_milestone_new_names_a_rejected_write() -> None:
    said, code = _answer(
        AskedNew("conductor", "3. Sound", None, None),
        {LISTING: [reply(200, TABLES)]},
    )
    assert code == 1
    assert said.startswith("home: GitHub's milestones: ")


def test_milestone_close_closes_the_milestone() -> None:
    built, transport = tracker({
        LISTING: [reply(200, TABLES)],
        SAVE: [reply(200, "{}")],
    })
    said = milestones.answered(
        home(), AskedClose("conductor", "1. Tables"), _connecting(built)
    )
    assert said == ('closed conductor milestone "1. Tables"\n', 0)
    patched = next(
        sent for sent in transport.requests if sent.method == "PATCH"
    )
    assert patched.body is not None
    assert '"state":"closed"' in patched.body


def test_milestone_close_refuses_an_unknown_milestone() -> None:
    said = _answer(
        AskedClose("conductor", "9"), {LISTING: [reply(200, TABLES)]}
    )
    assert said == (UNKNOWN_NINE, 1)


def test_milestone_close_refuses_one_already_closed() -> None:
    said = _answer(
        AskedClose("conductor", "1. Tables"),
        {LISTING: [reply(200, CLOSED_TABLES)]},
    )
    assert said == ('home: milestone "1. Tables" is already closed\n', 1)


def test_milestone_close_names_a_rejected_write() -> None:
    said, code = _answer(
        AskedClose("conductor", "1. Tables"), {LISTING: [reply(200, TABLES)]}
    )
    assert code == 1
    assert said.startswith("home: GitHub's milestones: ")
