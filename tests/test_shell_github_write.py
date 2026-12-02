import json
from dataclasses import replace
from pathlib import Path
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.change import (
    Change,
    Mutation,
    MutationNote,
    MutationRelate,
    MutationSet,
    MutationTitle,
)
from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow
from home.core.issue.body import body_new, body_of
from home.core.issue.model import Datum, Entry, Issue, NoteEvent, Text
from home.core.issue.native import revision
from home.core.issue.observation import Observation, Valid
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId, IssueKey
from home.core.project import listed
from home.core.refusal import Refused
from home.shell.github import edits
from home.shell.github.write import Unfinished, write
from tests.fake_transport import reply
from tests.github_mapping import HERE, OTHER
from tests.helpers import ROOT
from tests.shell_tracker import (
    GRAPHQL,
    ISSUE,
    PROSE,
    Write,
    issue,
    off_board,
    one,
    tracker,
    writes,
)
lazy from home.core.github.access import AccessError
lazy from home.core.ids import ProjectId
lazy from home.shell.github.client import Response

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

TABLE = f'[projects.{HERE}]\nname = "work"\ntitle = "Work"\nroot = "{ROOT}"\n[projects.{HERE}.backends.tracker]\nadapter = "github"\nresource = "owner/work"\n'

OPEN = "/repos/owner/work/issues"

SEEN = IssueId("146")

TYPES = one({
    "data": {
        "repository": {
            "issueTypes": {"nodes": [{"name": "Task"}, {"name": "Spec"}]}
        }
    }
})

UNKNOWN = "the outcome of the write is unknown; read the issue and rerun the command if it did not land"

MILESTONES = "GET /repos/owner/work/milestones?state=all&per_page=100&page=1"

COMMENTS = f"GET {ISSUE}/comments?per_page=100&page=1"

NOTE = Entry(None, None, NoteEvent(), "moved")


def _flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def _home(*issues: Issue) -> Snapshot:
    return snapshot_of(
        Inputs(
            _flow(),
            listed(f"{FLOW_TEXT}\n{TABLE}"),
            FrozenList(
                Observation(Valid(made, body_of(""))) for made in issues
            ),
        )
    )


def _issue(name: str, project: ProjectId = HERE) -> Issue:
    return Issue(
        id=IssueId(name),
        project=project,
        created=None,
        title="Native issue",
        kind="spec",
        status="open",
        stage=None,
        fields=FrozenOrderedDict[str, Datum](),
        links=FrozenOrderedDict(),
        body="",
        sections=FrozenList(),
        checklist=FrozenList(),
        log=FrozenList(),
        notes=FrozenList(),
        branch="",
    )


def _seen() -> str:
    subject, _ = tracker({
        f"GET {ISSUE}": [one(issue(146))],
        GRAPHQL: [off_board()],
    })
    native = edits.native_issue(subject, SEEN)
    assert not isinstance(native, ReadFailure)
    return revision(native)


def _edit(*mutations: Mutation, seen: str | None) -> Change:
    observation = Observation(Valid(_issue("146"), body_of("")), revision=seen)
    return Change(observation, created=False, mutations=FrozenList(mutations))


def _opening(*mutations: Mutation) -> Change:
    body = body_new(FrozenList(["Problem"]), NOTE)
    observation = Observation(Valid(_issue("new"), body))
    return Change(observation, created=True, mutations=FrozenList(mutations))


def _reads(
    rounds: int, extra: Mapping[str, Sequence[Response | AccessError]]
) -> dict[str, list[Response | AccessError]]:
    return {
        f"GET {ISSUE}": [one(issue(146)) for _ in range(rounds)],
        GRAPHQL: [off_board() for _ in range(rounds)],
        **{key: list(replies) for key, replies in extra.items()},
    }


def _comment() -> dict[str, object]:
    return {
        "id": 1,
        "html_url": "https://github.com/owner/work/issues/1#c1",
        "created_at": "2026-01-01T12:00:00Z",
        "body": "x",
        "user": {"login": "someone"},
    }


def test_a_credential_that_cannot_write_refuses_before_any_request() -> None:
    subject, transport = tracker({})
    reader = replace(subject, issues=replace(subject.issues, writes=False))
    result = write(reader, _home(), _edit(seen=None))
    assert result == Refused(
        "the credential of owner/work doesn't write issues"
    )
    assert transport.requests == []


def test_an_edit_patches_the_issue_and_names_it() -> None:
    subject, transport = tracker(_reads(2, {f"PATCH {ISSUE}": [one({})]}))
    change = _edit(MutationTitle("New title"), seen=_seen())
    assert write(subject, _home(_issue("146")), change) == SEEN
    assert writes(transport) == [Write("PATCH", ISSUE, '{"title":"New title"}')]


def test_an_edit_of_an_issue_that_changed_since_it_was_read_is_refused() -> (
    None
):
    subject, transport = tracker(_reads(2, {}))
    change = _edit(MutationTitle("New title"), seen="stale")
    assert write(subject, _home(), change) == Refused(
        "the observed preconditions have changed"
    )
    assert writes(transport) == []


def test_an_edit_of_an_issue_read_without_a_revision_cannot_be_made() -> None:
    subject, _ = tracker(_reads(2, {}))
    change = _edit(MutationTitle("New title"), seen=None)
    assert write(subject, _home(), change) == Refused(
        "the tracker can't make the change: the issue was read without a revision to compare"
    )


def test_an_edit_the_mapping_refuses_cannot_be_made() -> None:
    subject, _ = tracker(_reads(2, {}))
    change = _edit(MutationSet("nonesuch", Text("x")), seen=_seen())
    assert write(subject, _home(), change) == Refused(
        "the tracker can't make the change: nonesuch has no GitHub mapping"
    )


def test_an_issue_that_cannot_be_read_stops_the_edit() -> None:
    subject, transport = tracker({f"GET {ISSUE}": [reply(403, "{}")]})
    change = _edit(MutationTitle("New title"), seen="any")
    assert write(subject, _home(), change) == Refused(
        "could not read the issue's comments: tracker denied permission"
    )
    assert writes(transport) == []


def test_a_rejected_write_says_how_many_writes_landed() -> None:
    subject, _ = tracker(_reads(2, {f"PATCH {ISSUE}": [reply(403, "{}")]}))
    change = _edit(MutationTitle("New title"), seen=_seen())
    assert write(subject, _home(), change) == Refused(
        "the tracker rejected the write after 0 of its writes: tracker denied permission"
    )


def test_an_invalid_write_is_reported() -> None:
    subject, _ = tracker(
        _reads(
            2,
            {f"PATCH {ISSUE}": [reply(422, '{"message":"Validation Failed"}')]},
        )
    )
    change = _edit(MutationTitle("New title"), seen=_seen())
    assert write(subject, _home(), change) == Refused(
        "the tracker found the write invalid"
    )


def test_a_write_with_no_answer_has_an_unknown_outcome() -> None:
    subject, _ = tracker(_reads(2, {f"PATCH {ISSUE}": [reply(502, "{}")]}))
    change = _edit(MutationTitle("New title"), seen=_seen())
    assert write(subject, _home(), change) == Refused(UNKNOWN)


def test_a_note_is_posted_as_a_log_comment_after_the_edit() -> None:
    subject, transport = tracker(
        _reads(2, {f"POST {ISSUE}/comments": [one(_comment(), 201)]})
    )
    change = _edit(MutationNote(NOTE), seen=_seen())
    assert write(subject, _home(), change) == SEEN
    body = json.dumps(
        {"body": f"<!-- conductor-log\n\n-->\n{NOTE}\n"}, separators=(",", ":")
    )
    assert writes(transport) == [Write("POST", f"{ISSUE}/comments", body)]


def test_a_note_that_cannot_be_posted_fails_the_write() -> None:
    subject, _ = tracker(
        _reads(2, {f"POST {ISSUE}/comments": [reply(403, "{}")]})
    )
    change = _edit(MutationNote(NOTE), seen=_seen())
    assert write(subject, _home(), change) == Refused(
        "the tracker rejected the write: tracker denied permission"
    )


def test_a_relation_is_written_until_nothing_is_left_to_do() -> None:
    footed = f'{PROSE}\n\n```project-data\nschema = 1\n\n[relations.parent]\nid = "146"\nproject = "{OTHER}"\n```\n'
    reads = [
        one(issue(146)),
        one(issue(146)),
        one(issue(146)),
        one(issue(146, body=footed)),
    ]
    script = _reads(4, {f"GET {ISSUE}": reads, f"PATCH {ISSUE}": [one({})]})
    subject, transport = tracker(script, tracked=False)
    target = FrozenList((IssueKey(OTHER, SEEN),))
    change = _edit(
        MutationRelate("parent", many=False, targets=target), seen=_seen()
    )
    assert write(subject, _home(), change) == SEEN
    assert writes(transport) == [
        Write(
            "PATCH", ISSUE, json.dumps({"body": footed}, separators=(",", ":"))
        )
    ]


def test_opening_an_issue_creates_it_and_posts_its_note() -> None:
    subject, transport = tracker({
        GRAPHQL: [TYPES],
        f"POST {OPEN}": [one(issue(147), 201)],
        f"POST {OPEN}/147/comments": [one(_comment(), 201)],
    })
    change = _opening(MutationNote(NOTE))
    assert write(subject, _home(), change) == IssueId("147")
    assert [sent.route for sent in writes(transport)] == [
        OPEN,
        f"{OPEN}/147/comments",
    ]


def test_a_child_follows_a_cleared_milestone_and_the_failure_is_reported() -> (
    None
):
    parent = FrozenList((IssueKey(HERE, SEEN),))
    child = replace(
        _issue("23"), kind="task", links=FrozenOrderedDict([("parent", parent)])
    )
    held = issue(23, milestone={"title": "Old"})
    script = _reads(
        3,
        {
            "GET /repos/owner/work/issues/23": [one(held)],
            "PATCH /repos/owner/work/issues/23": [reply(403, "{}")],
        },
    )
    subject, transport = tracker(script)
    change = _edit(MutationSet("milestone", Text("")), seen=_seen())
    result = write(subject, _home(_issue("146"), child), change)
    assert result == Refused(
        "the tracker rejected the write after 0 of its writes: tracker denied permission"
    )
    assert writes(transport) == [
        Write("PATCH", "/repos/owner/work/issues/23", '{"milestone":null}')
    ]


def test_an_opening_the_tracker_rejects_names_no_issue() -> None:
    subject, _ = tracker({GRAPHQL: [TYPES], f"POST {OPEN}": [reply(403, "{}")]})
    assert write(subject, _home(), _opening()) == Refused(
        "the tracker rejected the write: tracker denied permission"
    )


def _parenting() -> Change:
    target = FrozenList((IssueKey(OTHER, SEEN),))
    return _edit(
        MutationRelate("parent", many=False, targets=target), seen=_seen()
    )


def _milestone_list() -> Response:
    return one([
        {
            "number": 1,
            "state": "open",
            "title": "v1",
            "description": None,
            "due_on": None,
        }
    ])


def test_a_relation_the_flow_lacks_is_refused_with_its_bare_reason() -> None:
    subject, transport = tracker(_reads(3, {}), tracked=False)
    change = _edit(
        MutationRelate("sibling", many=False, targets=FrozenList()),
        seen=_seen(),
    )
    result = write(subject, _home(), change)
    assert isinstance(result, Refused)
    assert result.reason.startswith("no relation is called")
    assert writes(transport) == []


def test_a_relation_step_the_tracker_rejects_fails_the_write() -> None:
    script = _reads(3, {f"PATCH {ISSUE}": [reply(403, "{}")]})
    subject, _ = tracker(script, tracked=False)
    assert write(subject, _home(), _parenting()) == Refused(
        "the tracker rejected the write: tracker denied permission"
    )


def test_a_relation_step_still_planned_after_it_was_sent_is_unknown() -> None:
    script = _reads(4, {f"PATCH {ISSUE}": [one({})]})
    subject, transport = tracker(script, tracked=False)
    assert write(subject, _home(), _parenting()) == Refused(UNKNOWN)
    assert len(writes(transport)) == 1


def test_a_relation_that_cannot_be_read_after_a_step_is_unknown() -> None:
    reads = [
        one(issue(146)),
        one(issue(146)),
        one(issue(146)),
        reply(500, "{}"),
    ]
    script = _reads(4, {f"GET {ISSUE}": reads, f"PATCH {ISSUE}": [one({})]})
    subject, transport = tracker(script, tracked=False)
    assert write(subject, _home(), _parenting()) == Refused(UNKNOWN)
    assert len(writes(transport)) == 1


def test_an_opening_with_a_milestone_settles_it_after_the_create() -> None:
    script = {
        GRAPHQL: [TYPES, off_board()],
        f"POST {OPEN}": [one(issue(147), 201)],
        "GET /repos/owner/work/issues/147": [one(issue(147))],
        MILESTONES: [_milestone_list()],
        f"PATCH {OPEN}/147": [one({})],
    }
    subject, transport = tracker(script)
    change = _opening(MutationSet("milestone", Text("v1")))
    assert write(subject, _home(), change) == IssueId("147")
    assert [sent.method for sent in writes(transport)] == ["POST", "PATCH"]


def test_an_opening_whose_settling_write_fails_says_how_many_landed() -> None:
    script = {
        GRAPHQL: [TYPES, off_board()],
        f"POST {OPEN}": [one(issue(147), 201)],
        "GET /repos/owner/work/issues/147": [one(issue(147))],
        MILESTONES: [reply(403, "{}")],
    }
    subject, _ = tracker(script)
    change = _opening(MutationSet("milestone", Text("v1")))
    assert write(subject, _home(), change) == Unfinished(
        IssueId("147"),
        Refused(
            "the tracker rejected the write after 0 of its writes: tracker denied permission"
        ),
    )


def test_an_opening_that_cannot_read_what_it_made_stops_settling() -> None:
    script = {
        GRAPHQL: [TYPES],
        f"POST {OPEN}": [one(issue(147), 201)],
        "GET /repos/owner/work/issues/147": [reply(403, "{}")],
    }
    subject, _ = tracker(script)
    change = _opening(MutationSet("milestone", Text("v1")))
    assert write(subject, _home(), change) == Unfinished(
        IssueId("147"),
        Refused(
            "could not read the issue's comments: tracker denied permission"
        ),
    )


def test_an_opening_the_mapping_refuses_sends_nothing() -> None:
    subject, transport = tracker({GRAPHQL: [TYPES]})
    change = _opening(MutationSet("nonesuch", Text("x")))
    result = write(subject, _home(), change)
    assert isinstance(result, Refused)
    assert result.reason.startswith("the tracker can't make the change: ")
    assert writes(transport) == []


def test_an_edit_posts_the_unlogged_move_before_the_patch() -> None:
    moved = {
        "name": "ready",
        "updatedAt": "2026-11-01T10:00:00Z",
        "field": {"name": "Status"},
    }
    item = {"project": {"id": "PVT_work"}, "fieldValues": {"nodes": [moved]}}
    board = one({"data": {"nodes": [{"projectItems": {"nodes": [item]}}]}})
    script = {
        f"GET {ISSUE}": [one(issue(146)), one(issue(146))],
        GRAPHQL: [board, off_board()],
        COMMENTS: [one([])],
        f"POST {ISSUE}/comments": [one(_comment(), 201)],
        f"PATCH {ISSUE}": [one({})],
    }
    subject, transport = tracker(script)
    change = _edit(MutationTitle("New title"), seen=_seen())
    assert write(subject, _home(), change) == SEEN
    assert [(sent.method, sent.route) for sent in writes(transport)] == [
        ("POST", f"{ISSUE}/comments"),
        ("PATCH", ISSUE),
    ]


def test_an_unreadable_edit_target_after_the_move_check_stops_the_edit() -> (
    None
):
    script = {
        f"GET {ISSUE}": [one(issue(146)), reply(403, "{}")],
        GRAPHQL: [off_board()],
    }
    subject, transport = tracker(script)
    change = _edit(MutationTitle("New title"), seen="any")
    assert write(subject, _home(), change) == Refused(
        "could not read the issue's comments: tracker denied permission"
    )
    assert writes(transport) == []


def _child(name: str) -> Issue:
    parent = FrozenList((IssueKey(HERE, IssueId("new")),))
    return replace(
        _issue(name), kind="task", links=FrozenOrderedDict([("parent", parent)])
    )


def test_followers_are_written_at_the_opened_number_and_the_first_failure_wins() -> (
    None
):
    held = issue(23, milestone={"title": "Old"})
    script = {
        GRAPHQL: [TYPES, off_board(), off_board(), off_board()],
        f"POST {OPEN}": [one(issue(147), 201)],
        "GET /repos/owner/work/issues/147": [one(issue(147)), one(issue(147))],
        MILESTONES: [_milestone_list(), _milestone_list(), _milestone_list()],
        f"PATCH {OPEN}/147": [one({})],
        "GET /repos/owner/work/issues/23": [one(held)],
        "PATCH /repos/owner/work/issues/23": [reply(403, "{}")],
        "GET /repos/owner/work/issues/24": [
            one(issue(24, milestone={"title": "Old"}))
        ],
        "PATCH /repos/owner/work/issues/24": [one({})],
    }
    subject, transport = tracker(script)
    change = _opening(MutationSet("milestone", Text("v1")))
    result = write(subject, _home(_child("23"), _child("24")), change)
    assert result == Unfinished(
        IssueId("147"),
        Refused(
            "the tracker rejected the write after 0 of its writes: tracker denied permission"
        ),
    )
    assert [sent.route for sent in writes(transport)] == [
        OPEN,
        f"{OPEN}/147",
        f"{OPEN}/23",
        f"{OPEN}/24",
    ]


def _self_following() -> Change:
    named = replace(
        _issue("new"),
        kind="task",
        fields=FrozenOrderedDict({"milestone": Text("v1")}),
    )
    return Change(
        Observation(Valid(named, body_new(FrozenList(["Problem"]), NOTE))),
        created=True,
        mutations=FrozenList((
            MutationSet("milestone", Text("v1")),
            MutationRelate("parent", many=False, targets=FrozenList()),
        )),
    )


def test_an_opening_that_follows_itself_is_written_at_the_opened_number() -> (
    None
):
    script = {
        GRAPHQL: [TYPES, off_board(), off_board(), off_board()],
        f"POST {OPEN}": [one(issue(147), 201)],
        "GET /repos/owner/work/issues/147": [
            one(issue(147)),
            one(issue(147)),
            one(issue(147)),
        ],
        MILESTONES: [_milestone_list(), _milestone_list()],
        f"PATCH {OPEN}/147": [one({}), one({})],
    }
    subject, transport = tracker(script)
    assert write(subject, _home(), _self_following()) == IssueId("147")
    assert [sent.route for sent in writes(transport)] == [
        OPEN,
        f"{OPEN}/147",
        f"{OPEN}/147",
    ]
