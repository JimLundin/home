from ordered import FrozenList

from home.core.github.mapping.footer import relate
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from tests.github_mapping import (
    HERE,
    REMOTE,
    editable,
    flow_of,
    ids,
    read,
    record,
    with_native,
)
lazy from home.core.flow.vocabulary import Relation

PROSE = "Read me"

FOOTER = "Read me\n\n```project-data\nschema = 1\n[fields]\nbranch = 'kept'\n[relations]\nparent = { project = 'hyn162', id = '0trfecpc' }\n```\n"


def relation(name: str) -> Relation:
    match flow_of().relation(name):
        case (found, _):
            return found
        case None:
            raise AssertionError(name)


def key(identity: str) -> IssueKey:
    return IssueKey(REMOTE, IssueId(identity))


def test_a_footer_relation_write_keeps_the_prose_the_fields_and_the_other_relations() -> (
    None
):
    kept = key("0tm7aaaa")
    body = relate(
        FOOTER, relation("blocked_by"), HERE, ids(), FrozenList([kept])
    )
    assert isinstance(body, str)
    assert (
        '[[relations.blocked_by]]\nid = "0tm7aaaa"\nproject = "hyn162"\n'
        in body
    )
    changed = with_native(record(), body=body)
    issue = editable(read(changed))
    assert issue.branch == "kept"
    assert issue.links.get("parent") == FrozenList([key("0trfecpc")])
    assert issue.links.get("blocked_by") == FrozenList([kept])
    assert body.startswith(PROSE + "\n\n```project-data\nschema = 1\n")


def test_an_unchanged_relation_plans_no_write() -> None:
    wanted = FrozenList([key("0trfecpc")])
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
