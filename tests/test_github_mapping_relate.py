from dataclasses import replace
lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.backend.root import RUST_WHITESPACE
from home.core.github.access import Repositories, Repository
from home.core.github.mapping.read import Reading
from home.core.github.mapping.relate import (
    DEPENDENCIES,
    LEVELS,
    SUB_ISSUES,
    Adopt,
    AdoptChange,
    Block,
    BlockChange,
    Body,
    Change,
    Nested,
    Orphan,
    OrphanChange,
    Parent,
    Plan,
    Unblock,
    UnblockChange,
    adoptable,
    blockable,
    blocker_of,
    deeper,
    effect,
    plan,
    steps,
)
from home.core.github.native import Elsewhere, Here, Native
from home.core.issue.relation import RelationChange, Unheld
from home.core.issue_ids import IssueId, IssueKey
from tests.github_mapping import (
    HERE,
    OTHER,
    REMOTE,
    body_text,
    configured,
    editable,
    flow_of,
    ids,
    read,
    record,
    with_native,
)
lazy from home.core.ids import ProjectId

FOOTER = "Read me\n\n```project-data\nschema = 1\n[fields]\nbranch = 'kept'\n[relations]\nparent = { project = 'hyn162', id = '0trfecpc' }\n```\n"

MINE = Repository("owner", "mine")

THEIRS = Repository("Owner", "theirs")

STRANGER = Repository("elsewhere", "theirs")


def key(project: ProjectId, identity: str) -> IssueKey:
    return IssueKey(project, IssueId(identity))


def reading(repositories: Repositories | None = None) -> Reading:
    flow = flow_of()
    return Reading(
        flow,
        configured(flow),
        ids(),
        repositories if repositories is not None else Repositories(),
        HERE,
    )


def repositories(there: Repository) -> Repositories:
    return Repositories().with_(HERE, MINE).with_(OTHER, there)


def change(name: str, *targets: IssueKey) -> RelationChange:
    return RelationChange(name, FrozenList(targets))


def planned(subject: RelationChange, held: Reading | None = None) -> Plan:
    result = plan(held if held is not None else reading(), record(), subject)
    assert isinstance(result, Plan)
    return result


def unheld(result: Plan | Unheld) -> str:
    assert isinstance(result, Unheld)
    return result.reason


def changes_of(
    subject: RelationChange,
    parent: Native | None,
    blocked: Sequence[Native] | None,
    held: Reading | None = None,
) -> FrozenList[Change]:
    base = replace(
        record(),
        parent=parent,
        blocked_by=FrozenList(blocked) if blocked is not None else None,
    )
    result = plan(held if held is not None else reading(), base, subject)
    assert isinstance(result, Plan)
    return result.changes


def test_a_footer_relation_write_keeps_the_prose_the_fields_and_the_other_relations() -> (
    None
):
    kept = key(REMOTE, "0tm7aaaa")
    base = with_native(record(), body=FOOTER)
    result = plan(reading(), base, change("blocked_by", kept))
    assert isinstance(result, Plan)
    assert result.changes == FrozenList()
    assert result.footer is not None
    request = result.footer.request
    assert isinstance(request, Body)
    assert (
        '[[relations.blocked_by]]\nid = "0tm7aaaa"\nproject = "hyn162"\n'
        in request.text
    )
    observed = read(with_native(record(), body=request.text))
    assert body_text(observed).strip(RUST_WHITESPACE) == "Read me"
    issue = editable(observed)
    assert issue.branch == "kept"
    assert issue.links.get("parent") == FrozenList([key(REMOTE, "0trfecpc")])
    assert issue.links.get("blocked_by") == FrozenList([kept])


def test_a_blocked_by_bound_for_the_footer_plans_without_a_dependency_summary() -> (
    None
):
    base = replace(record(), blocked_by=None)
    result = plan(
        reading(), base, change("blocked_by", key(REMOTE, "0tm7aaaa"))
    )
    assert isinstance(result, Plan)
    assert result.changes == FrozenList()
    assert result.footer is not None
    assert result.footer.effect == "footer blocked_by = [0tm7aaaa in hyn162]"


def test_an_unknown_relation_is_unheld() -> None:
    assert (
        unheld(plan(reading(), record(), change("sibling")))
        == 'no relation is called "sibling"'
    )


def test_the_reverse_of_a_relation_is_unheld() -> None:
    assert (
        unheld(plan(reading(), record(), change("blocks")))
        == 'no relation is called "blocks"'
    )


def test_a_relation_to_one_issue_refuses_a_list() -> None:
    result = plan(
        reading(), record(), change("parent", key(HERE, "1"), key(HERE, "2"))
    )
    assert unheld(result) == 'relation "parent" points to one issue, not a list'


def test_a_new_parent_in_this_project_is_adopted() -> None:
    assert changes_of(change("parent", key(HERE, "5")), None, []) == FrozenList([
        AdoptChange(Here(5), replace=False)
    ])


def test_a_different_parent_replaces_the_current_one() -> None:
    assert changes_of(
        change("parent", key(HERE, "5")), Here(3), []
    ) == FrozenList([AdoptChange(Here(5), replace=True)])


def test_the_same_parent_changes_nothing() -> None:
    assert (
        changes_of(change("parent", key(HERE, "3")), Here(3), [])
        == FrozenList()
    )


def test_no_target_orphans_the_current_parent() -> None:
    assert changes_of(change("parent"), Here(3), []) == FrozenList([
        OrphanChange(Here(3))
    ])


def test_no_target_and_no_parent_changes_nothing() -> None:
    assert changes_of(change("parent"), None, []) == FrozenList()


def test_an_unlocated_current_parent_is_not_orphaned() -> None:
    stranger = Elsewhere(STRANGER, 4)
    assert changes_of(change("parent"), stranger, []) == FrozenList()


def test_a_parent_in_a_repository_of_the_same_owner_is_adopted_natively() -> (
    None
):
    held = reading(repositories(THEIRS))
    assert changes_of(
        change("parent", key(OTHER, "9")), None, [], held
    ) == FrozenList([AdoptChange(Elsewhere(THEIRS, 9), replace=False)])


def test_a_parent_in_a_repository_of_another_owner_goes_to_the_footer() -> None:
    result = planned(
        change("parent", key(OTHER, "9")), reading(repositories(STRANGER))
    )
    assert result.changes == FrozenList()
    assert result.footer is not None
    assert result.footer.effect == "footer parent = [9 in 000001]"


def test_a_parent_in_an_untracked_project_goes_to_the_footer() -> None:
    result = planned(change("parent", key(OTHER, "9")))
    assert result.changes == FrozenList()
    assert result.footer is not None


def test_a_blocker_in_another_repository_is_never_native() -> None:
    result = planned(
        change("blocked_by", key(OTHER, "9")), reading(repositories(THEIRS))
    )
    assert result.changes == FrozenList()
    assert result.footer is not None


def test_blockers_are_added_and_removed_against_the_read_ones() -> None:
    assert changes_of(
        change("blocked_by", key(HERE, "2"), key(HERE, "3")),
        None,
        [Here(3), Here(8)],
    ) == FrozenList([BlockChange(2), UnblockChange(8)])


def test_blockers_elsewhere_are_not_removed() -> None:
    assert (
        changes_of(change("blocked_by"), None, [Elsewhere(THEIRS, 8)])
        == FrozenList()
    )


def test_unread_dependencies_hold_no_blocker_change() -> None:
    assert changes_of(change("blocked_by"), None, None) == FrozenList()


def test_unread_dependencies_refuse_a_wanted_blocker() -> None:
    result = plan(
        reading(),
        replace(record(), blocked_by=None),
        change("blocked_by", key(HERE, "2")),
    )
    assert unheld(result) == "GitHub reported no dependencies for this issue"


def test_too_many_blockers_are_refused() -> None:
    wanted = [key(HERE, str(number)) for number in range(1, DEPENDENCIES + 2)]
    result = plan(reading(), record(), change("blocked_by", *wanted))
    assert (
        unheld(result)
        == f"an issue can be blocked by at most {DEPENDENCIES} issues"
    )


def test_a_broken_footer_is_unheld() -> None:
    broken = with_native(record(), body="```project-data\nrelations = 3\n```\n")
    result = plan(reading(), broken, change("blocked_by", key(REMOTE, "7")))
    assert unheld(result).startswith("the project-data footer: ")


def test_steps_carry_typed_requests_and_the_footer_last() -> None:
    result = planned(change("blocked_by", key(HERE, "2"), key(REMOTE, "7")))
    assert result.changes == FrozenList([BlockChange(2)])
    built = steps(result, 42, {2: 902})
    assert built is not None
    assert [step.effect for step in built] == [
        "blocked by 2",
        "footer blocked_by = [7 in hyn162]",
    ]
    block, footer = built
    assert block.request == Block(902)
    assert isinstance(footer.request, Body)


def test_steps_for_edges_carry_the_child() -> None:
    adopt = Plan(FrozenList([AdoptChange(Here(1), replace=True)]), None)
    orphan = Plan(FrozenList([OrphanChange(Here(1)), UnblockChange(4)]), None)
    adopted = steps(adopt, 42, {})
    orphaned = steps(orphan, 42, {4: 77})
    assert adopted is not None
    assert orphaned is not None
    assert [step.request for step in adopted] == [
        Adopt(Here(1), 42, replace=True)
    ]
    assert [step.request for step in orphaned] == [
        Orphan(Here(1), 42),
        Unblock(77),
    ]


def test_steps_without_a_blocker_id_are_unavailable() -> None:
    assert steps(Plan(FrozenList([BlockChange(2)]), None), 42, {}) is None
    assert steps(Plan(FrozenList([UnblockChange(2)]), None), 42, {}) is None


def test_effects_and_blockers_of_changes() -> None:
    assert effect(AdoptChange(Here(1), replace=False)) == "sub-issue of 1"
    assert effect(OrphanChange(Elsewhere(THEIRS, 2))) == (
        "not a sub-issue of Owner/theirs#2"
    )
    assert effect(BlockChange(3)) == "blocked by 3"
    assert effect(UnblockChange(3)) == "not blocked by 3"
    assert blocker_of(BlockChange(3)) == 3
    assert blocker_of(UnblockChange(4)) == 4
    assert blocker_of(AdoptChange(Here(1), replace=False)) is None
    assert blocker_of(OrphanChange(Here(1))) is None


def test_a_full_parent_is_not_adoptable() -> None:
    result = adoptable(Parent(Here(9), SUB_ISSUES, 0), 0)
    assert result == Unheld(f"issue 9 already has {SUB_ISSUES} sub-issues")
    assert adoptable(Parent(Here(9), SUB_ISSUES - 1, 0), 0) is None


def test_a_deep_nesting_is_not_adoptable() -> None:
    assert adoptable(Parent(Here(9), 0, LEVELS - 1), 0) is None
    assert adoptable(Parent(Here(9), 0, LEVELS - 1), 1) == Unheld(
        f"sub-issues nest at most {LEVELS} levels deep"
    )


def test_the_next_level_skips_leaves_and_stops_at_the_bound() -> None:
    level = FrozenList([
        Nested(Here(1), 0),
        Nested(Here(2), 3),
        Nested(Here(3), None),
    ])
    assert deeper(1, level) == FrozenList([Here(2), Here(3)])
    assert deeper(1, FrozenList()) is None
    assert deeper(LEVELS + 1, level) is None


def test_a_busy_blocker_is_not_blockable() -> None:
    assert blockable(7, DEPENDENCIES - 1) is None
    assert blockable(7, DEPENDENCIES) == Unheld(
        f"issue 7 already blocks {DEPENDENCIES} issues"
    )
