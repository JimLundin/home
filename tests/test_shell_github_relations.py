import json
from typing import TYPE_CHECKING

from ordered import FrozenList

from home.core.github.mapping.relate import (
    Adopt,
    Block,
    Body,
    Orphan,
    Step,
    Unblock,
)
from home.core.github.native import Elsewhere, Here
from home.core.issue.comment import SendInvalid, SendRejected
from home.core.issue.relation import RelationChange, Unheld, Unrelatable
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId, IssueKey
from home.shell.github import relations
from tests.fake_transport import reply
from tests.github_mapping import HERE, OTHER
from tests.shell_tracker import (
    API,
    GRAPHQL,
    ISSUE,
    PROSE,
    STANDARDS,
    Write,
    issue,
    off_board,
    one,
    tracker,
    writes,
)
lazy from home.core.github.access import AccessError
lazy from home.shell.github.client import Response

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

CHILDREN = f"GET {ISSUE}/sub_issues?per_page=100"

BLOCKERS = f"GET {ISSUE}/dependencies/blocked_by?per_page=100"

ADOPT = "/repos/owner/work/issues/140/sub_issues"

SEEN = IssueId("146")


def _child(parent: int | None = None, body: str = PROSE) -> Response:
    url = f"{API}/repos/owner/work/issues/{parent}" if parent else None
    return one(issue(146, parent_issue_url=url, body=body))


def _parent(sub_issues: int = 3, number: int = 140) -> Response:
    summary = {"total": sub_issues, "completed": 0, "percent_completed": 0}
    return one(issue(number, sub_issues_summary=summary))


def _here(number: int) -> IssueKey:
    return IssueKey(HERE, IssueId(str(number)))


def _setting(relation: str, *targets: IssueKey) -> RelationChange:
    return RelationChange(relation, FrozenList(targets))


def _steps(found: FrozenList[Step] | Unrelatable) -> FrozenList[Step]:
    assert isinstance(found, FrozenList)
    return found


def _script(
    *replies: tuple[str, Response | AccessError],
) -> Mapping[str, Sequence[Response | AccessError]]:
    script: dict[str, list[Response | AccessError]] = {GRAPHQL: [off_board()]}
    for key, answer in replies:
        script.setdefault(key, []).append(answer)
    return script


def test_setting_parent_to_an_issue_of_the_same_repository_adds_a_sub_issue() -> (
    None
):
    subject, transport = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/140", _parent()),
            (CHILDREN, one([])),
            (f"POST {ADOPT}", one({}, 201)),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert found == FrozenList([
        Step("sub-issue of 140", Adopt(Here(140), 9146, replace=False))
    ])
    assert relations.relate(subject, SEEN, next(iter(_steps(found)))) is None
    assert writes(transport) == [Write("POST", ADOPT, '{"sub_issue_id":9146}')]


def test_setting_parent_to_an_issue_of_another_tracked_repository_adds_a_sub_issue_there() -> (
    None
):
    spec = "/repos/owner/standards/issues/146"
    subject, transport = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            (f"GET {spec}", _parent(number=146)),
            (CHILDREN, one([])),
            (f"POST {spec}/sub_issues", one({}, 201)),
        )
    )
    target = IssueKey(OTHER, SEEN)
    found = relations.relating(subject, SEEN, _setting("parent", target))
    step = next(iter(_steps(found)))
    assert step.request == Adopt(Elsewhere(STANDARDS, 146), 9146, replace=False)
    assert relations.relate(subject, SEEN, step) is None
    assert writes(transport) == [
        Write("POST", f"{spec}/sub_issues", '{"sub_issue_id":9146}')
    ]


def test_setting_parent_to_a_project_no_repository_tracks_writes_the_footer() -> (
    None
):
    subject, transport = tracker(
        _script((f"GET {ISSUE}", _child()), (f"PATCH {ISSUE}", one({}))),
        tracked=False,
    )
    target = IssueKey(OTHER, SEEN)
    found = relations.relating(subject, SEEN, _setting("parent", target))
    footed = f'{PROSE}\n\n```project-data\nschema = 1\n\n[relations.parent]\nid = "146"\nproject = "{OTHER}"\n```\n'
    step = next(iter(_steps(found)))
    assert step.request == Body(footed)
    assert relations.relate(subject, SEEN, step) is None
    assert writes(transport) == [
        Write(
            "PATCH", ISSUE, json.dumps({"body": footed}, separators=(",", ":"))
        )
    ]


def test_moving_a_sub_issue_to_another_parent_replaces_its_parent() -> None:
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child(139)),
            ("GET /repos/owner/work/issues/140", _parent()),
            (CHILDREN, one([])),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert next(iter(_steps(found))).request == Adopt(
        Here(140), 9146, replace=True
    )
    step = next(iter(_steps(found)))
    sent, transport = tracker({f"POST {ADOPT}": [one({}, 201)]})
    assert relations.relate(sent, SEEN, step) is None
    assert writes(transport) == [
        Write("POST", ADOPT, '{"sub_issue_id":9146,"replace_parent":true}')
    ]


def test_clearing_a_native_parent_removes_the_sub_issue() -> None:
    orphan = "/repos/owner/work/issues/139/sub_issue"
    subject, transport = tracker(
        _script((f"GET {ISSUE}", _child(139)), (f"DELETE {orphan}", one({})))
    )
    found = relations.relating(subject, SEEN, _setting("parent"))
    step = next(iter(_steps(found)))
    assert step.request == Orphan(Here(139), 9146)
    assert relations.relate(subject, SEEN, step) is None
    assert writes(transport) == [
        Write("DELETE", orphan, '{"sub_issue_id":9146}')
    ]


def test_a_parent_holding_100_sub_issues_is_unheld() -> None:
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/140", _parent(100)),
            (CHILDREN, one([])),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert found == Unheld("issue 140 already has 100 sub-issues")


def test_a_parent_nested_too_deep_is_unheld() -> None:
    chain = tuple(
        (
            f"GET /repos/owner/work/issues/{number}",
            one(
                issue(
                    number,
                    parent_issue_url=f"{API}/repos/owner/work/issues/{number - 1}",
                )
            ),
        )
        for number in range(139, 131, -1)
    )
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            (
                "GET /repos/owner/work/issues/140",
                one(
                    issue(
                        140,
                        parent_issue_url=f"{API}/repos/owner/work/issues/139",
                        sub_issues_summary={"total": 1},
                    )
                ),
            ),
            (CHILDREN, one([])),
            *chain,
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert found == Unheld("sub-issues nest at most 8 levels deep")


def test_the_height_of_the_children_is_read_level_by_level() -> None:
    grandchild = "GET /repos/owner/work/issues/150/sub_issues?per_page=100"
    child = issue(150, sub_issues_summary={"total": 1})
    subject, transport = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/140", _parent()),
            (CHILDREN, one([child])),
            (grandchild, one([])),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert len(_steps(found)) == 1
    assert [sent.route for sent in transport.requests][-2:] == [
        f"{ISSUE}/sub_issues",
        "/repos/owner/work/issues/150/sub_issues",
    ]


def test_children_beyond_one_page_make_the_response_invalid() -> None:
    link = f'<{API}/repos/owner/work/issues/146/sub_issues?page=2>; rel="next"'
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/140", _parent()),
            (CHILDREN, one([], link=link)),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert found is ReadFailure.INVALID_RESPONSE


def test_a_parent_that_reports_no_sub_issue_count_is_invalid() -> None:
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/140", one(issue(140))),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert found is ReadFailure.INVALID_RESPONSE


def test_a_parent_that_cannot_be_read_fails_with_the_read_failure() -> None:
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/140", reply(403, "{}")),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    assert found is ReadFailure.PERMISSION_DENIED


def test_an_issue_that_cannot_be_read_cannot_be_related() -> None:
    subject, _ = tracker(_script((f"GET {ISSUE}", reply(404, "{}"))))
    found = relations.relating(subject, SEEN, _setting("parent"))
    assert found is ReadFailure.UNAVAILABLE


def test_a_relation_the_flow_lacks_is_unheld() -> None:
    subject, _ = tracker(_script((f"GET {ISSUE}", _child())))
    found = relations.relating(subject, SEEN, _setting("sibling"))
    assert isinstance(found, Unheld)
    assert "no relation is called" in found.reason


def test_blocked_by_adds_and_removes_dependencies_by_the_blockers_ids() -> None:
    blocked = one(
        issue(
            146,
            issue_dependencies_summary={
                "total_blocked_by": 1,
                "total_blocking": 0,
            },
        )
    )
    subject, transport = tracker(
        _script(
            (f"GET {ISSUE}", blocked),
            (BLOCKERS, one([{"url": f"{API}/repos/owner/work/issues/150"}])),
            ("GET /repos/owner/work/issues/151", one(issue(151))),
            ("GET /repos/owner/work/issues/150", one(issue(150))),
            (f"POST {ISSUE}/dependencies/blocked_by", one({}, 201)),
            (f"DELETE {ISSUE}/dependencies/blocked_by/9150", one({})),
        )
    )
    found = relations.relating(
        subject, SEEN, _setting("blocked_by", _here(151))
    )
    assert [step.request for step in _steps(found)] == [
        Block(9151),
        Unblock(9150),
    ]
    for step in _steps(found):
        assert relations.relate(subject, SEEN, step) is None
    assert writes(transport) == [
        Write("POST", f"{ISSUE}/dependencies/blocked_by", '{"issue_id":9151}'),
        Write("DELETE", f"{ISSUE}/dependencies/blocked_by/9150", None),
    ]


def test_a_blocker_already_blocking_fifty_issues_is_unheld() -> None:
    busy = issue(
        151,
        issue_dependencies_summary={
            "total_blocked_by": 0,
            "total_blocking": 50,
        },
    )
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/151", one(busy)),
        )
    )
    found = relations.relating(
        subject, SEEN, _setting("blocked_by", _here(151))
    )
    assert found == Unheld("issue 151 already blocks 50 issues")


def test_a_blocker_that_reports_no_dependencies_is_invalid() -> None:
    bare = {**issue(151), "issue_dependencies_summary": None}
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child()),
            ("GET /repos/owner/work/issues/151", one(bare)),
        )
    )
    found = relations.relating(
        subject, SEEN, _setting("blocked_by", _here(151))
    )
    assert found is ReadFailure.INVALID_RESPONSE


def test_an_unblocker_that_cannot_be_read_fails() -> None:
    blocked = one(
        issue(
            146,
            issue_dependencies_summary={
                "total_blocked_by": 1,
                "total_blocking": 0,
            },
        )
    )
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", blocked),
            (BLOCKERS, one([{"url": f"{API}/repos/owner/work/issues/150"}])),
            ("GET /repos/owner/work/issues/150", reply(404, "{}")),
        )
    )
    found = relations.relating(subject, SEEN, _setting("blocked_by"))
    assert found is ReadFailure.UNAVAILABLE


def test_a_parent_kept_in_the_footer_moves_to_a_sub_issue_and_leaves_the_footer() -> (
    None
):
    footed = f'{PROSE}\n\n```project-data\nschema = 1\n\n[relations]\nparent = "140"\n```\n'
    subject, _ = tracker(
        _script(
            (f"GET {ISSUE}", _child(body=footed)),
            ("GET /repos/owner/work/issues/140", _parent()),
            (CHILDREN, one([])),
        )
    )
    found = relations.relating(subject, SEEN, _setting("parent", _here(140)))
    kinds = [step.request for step in _steps(found)]
    assert kinds == [Adopt(Here(140), 9146, replace=False), Body(PROSE)]
    patch, transport = tracker({f"PATCH {ISSUE}": [one({})]})
    _, footer = _steps(found)
    assert relations.relate(patch, SEEN, footer) is None
    assert writes(transport) == [
        Write("PATCH", ISSUE, '{"body":"Visible human text"}')
    ]


def test_a_blocker_of_another_tracked_repository_stays_in_the_footer() -> None:
    subject, transport = tracker(
        _script((f"GET {ISSUE}", _child()), (f"PATCH {ISSUE}", one({})))
    )
    target = IssueKey(OTHER, SEEN)
    found = relations.relating(subject, SEEN, _setting("blocked_by", target))
    (step,) = _steps(found)
    footed = f'{PROSE}\n\n```project-data\nschema = 1\n\n[[relations.blocked_by]]\nid = "146"\nproject = "{OTHER}"\n```\n'
    assert step.request == Body(footed)
    assert relations.relate(subject, SEEN, step) is None
    assert writes(transport) == [
        Write(
            "PATCH", ISSUE, json.dumps({"body": footed}, separators=(",", ":"))
        )
    ]


def test_a_sub_issue_github_finds_invalid_is_invalid() -> None:
    subject, _ = tracker({
        f"POST {ADOPT}": [reply(422, '{"message":"Validation Failed"}')],
        f"DELETE {ISSUE}/dependencies/blocked_by/9150": [reply(404, "{}")],
    })
    step = Step("sub-issue of 140", Adopt(Here(140), 9146, replace=False))
    assert relations.relate(subject, SEEN, step) == SendInvalid()
    unblock = Step("x", Unblock(9150))
    assert relations.relate(subject, SEEN, unblock) == SendRejected(
        ReadFailure.UNAVAILABLE
    )


def test_a_relation_write_for_an_id_without_a_number_is_rejected() -> None:
    subject, transport = tracker({})
    step = Step("x", Block(9151))
    assert relations.relate(subject, IssueId("draft"), step) == SendRejected(
        ReadFailure.INVALID_RESPONSE
    )
    assert transport.requests == []
