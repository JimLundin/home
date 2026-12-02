from ordered import FrozenList, FrozenOrderedSet

from home.core.github.mapping.footer import relate, relation_value, targets
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from home.core.tracker import Ids
from tests.github_mapping import (
    HERE,
    OTHER,
    REMOTE,
    editable,
    flow_of,
    ids,
    read,
    record,
    with_native,
)
lazy from home.core.flow.vocabulary import Relation
lazy from home.core.ids import ProjectId

PROSE = "Read me"

FOOTER = "Read me\n\n```project-data\nschema = 1\n[fields]\nbranch = 'kept'\n[relations]\nparent = { project = '000001', id = '42' }\n```\n"


def relation(name: str) -> Relation:
    match flow_of().relation(name):
        case (found, _):
            return found
        case None:
            raise AssertionError(name)


def key(identity: str) -> IssueKey:
    return IssueKey(REMOTE, IssueId(identity))


def key_in(project: ProjectId, identity: str) -> IssueKey:
    return IssueKey(project, IssueId(identity))


def test_a_footer_relation_write_keeps_the_prose_the_fields_and_the_other_relations() -> (
    None
):
    kept = key("41")
    body = relate(
        FOOTER, relation("blocked_by"), HERE, ids(), FrozenList([kept])
    )
    assert isinstance(body, str)
    assert '[[relations.blocked_by]]\nid = "41"\nproject = "000001"\n' in body
    changed = with_native(record(), body=body)
    issue = editable(read(changed))
    assert issue.branch == "kept"
    assert issue.links.get("parent") == FrozenList([key("42")])
    assert issue.links.get("blocked_by") == FrozenList([kept])
    assert body.startswith(PROSE + "\n\n```project-data\nschema = 1\n")


def test_an_unchanged_relation_plans_no_write() -> None:
    wanted = FrozenList([key("42")])
    assert relate(FOOTER, relation("parent"), HERE, ids(), wanted) is None


def test_clearing_the_only_footer_entries_drops_the_footer() -> None:
    text = "Read me\n\n```project-data\nschema = 1\n[relations]\nparent = '7'\n```\n"
    cleared = relate(text, relation("parent"), HERE, ids(), FrozenList())
    assert cleared == PROSE


def test_a_relation_is_added_to_a_body_without_a_footer() -> None:
    body = relate(
        PROSE,
        relation("parent"),
        HERE,
        ids(),
        FrozenList([IssueKey(HERE, IssueId("9"))]),
    )
    assert (
        body
        == f'{PROSE}\n\n```project-data\nschema = 1\n\n[relations]\nparent = "9"\n```\n'
    )
    assert isinstance(body, str)
    issue = editable(read(with_native(record(), body=body)))
    assert issue.links.get("parent") == FrozenList([
        IssueKey(HERE, IssueId("9"))
    ])


def test_an_empty_prose_leaves_no_gap_before_the_footer() -> None:
    body = relate(
        "",
        relation("parent"),
        HERE,
        ids(),
        FrozenList([IssueKey(HERE, IssueId("9"))]),
    )
    assert isinstance(body, str)
    assert body.startswith("```project-data\n")


def test_a_broken_footer_cannot_take_a_relation() -> None:
    wanted = FrozenList([IssueKey(HERE, IssueId("9"))])
    for text in (
        "x\n```project-data\nschema=1",
        "x\n```project-data\nnot toml\n```\n",
        "x\n```project-data\nschema=1\nrelations=5\n```\n",
        "x\n```project-data\nschema=1\n[relations]\nparent=''\n```\n",
    ):
        assert isinstance(
            relate(text, relation("parent"), HERE, ids(), wanted), Refused
        ), text
    assert relate(
        "x\n```project-data\nschema=1\nrelations=5\n```\n",
        relation("parent"),
        HERE,
        ids(),
        wanted,
    ) == Refused("relations is not a table")


def test_a_relation_reads_issue_ids_through_the_projects_tracker() -> None:
    parent = relation("parent")
    blocked_by = relation("blocked_by")
    assert targets(blocked_by, ["41", "42"], HERE, ids()) == FrozenList((
        key_in(HERE, "41"),
        key_in(HERE, "42"),
    ))
    assert targets(parent, "41", HERE, ids()) == FrozenList((
        key_in(HERE, "41"),
    ))
    assert targets(blocked_by, "41", HERE, ids()) == FrozenList((
        key_in(HERE, "41"),
    ))
    assert targets(parent, ["41"], HERE, ids()) == Refused(
        "points to one issue, not a list"
    )
    assert targets(parent, 4, HERE, ids()) == Refused("is not an issue")
    assert targets(blocked_by, ["41", 4], HERE, ids()) == Refused(
        "is not an issue"
    )
    assert targets(parent, "nope", HERE, ids()) == Refused(
        f'"nope" is no issue ID of {HERE}'
    )


def test_a_relation_can_name_the_project_of_its_target() -> None:
    parent = relation("parent")
    named = {"project": str(OTHER), "id": "41"}
    assert targets(parent, named, HERE, ids()) == FrozenList((
        key_in(OTHER, "41"),
    ))
    assert targets(parent, {"id": "41"}, HERE, ids()) == FrozenList((
        key_in(HERE, "41"),
    ))
    assert targets(parent, {"project": "bad", "id": "41"}, HERE, ids()) == (
        Refused('"bad" is no project ID')
    )
    assert targets(parent, {"project": 1, "id": "41"}, HERE, ids()) == Refused(
        "its project is no project ID"
    )
    assert targets(parent, {"project": str(OTHER)}, HERE, ids()) == Refused(
        "names no issue ID"
    )
    assert targets(
        parent, {"id": "41", "zed": 1, "alpha": 2}, HERE, ids()
    ) == Refused('"alpha" is not a project or an id')


def test_a_relation_to_a_project_without_a_github_tracker_says_so() -> None:
    untracked = Ids(FrozenOrderedSet())
    assert targets(relation("parent"), "41", HERE, untracked) == Refused(
        f"{HERE} has no GitHub tracker"
    )


def test_relation_values_name_the_project_only_when_it_differs() -> None:
    near = key_in(HERE, "41")
    far = key_in(OTHER, "42")
    assert (
        relation_value(many=False, keys=FrozenList((near,)), origin=HERE)
        == "41"
    )
    assert relation_value(many=True, keys=FrozenList((near,)), origin=HERE) == [
        "41"
    ]
    assert relation_value(many=False, keys=FrozenList((far,)), origin=HERE) == {
        "id": "42",
        "project": str(OTHER),
    }
    assert relation_value(
        many=True, keys=FrozenList((near, far)), origin=HERE
    ) == ["41", {"id": "42", "project": str(OTHER)}]
    assert relation_value(many=False, keys=FrozenList(), origin=HERE) == []
