from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.vocabulary import Relation, Shape
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.document import (
    Document,
    Front,
    document_new,
    document_of,
    key_text,
    relation_value,
    targets,
    toml_string,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from home.core.tracker import MARKDOWN, Ids

HOME = ProjectId("hme000")

OTHER = ProjectId("cnd000")

FIRST = "0tm7zx0a"

SECOND = "0tm7zx0b"

IDS = Ids().with_(HOME, MARKDOWN).with_(OTHER, MARKDOWN)

HAND_EDITED = (
    '+++\nid = "00000001"\n# set by hand\ntitle = "Sign in"\n'
    'status = "open"   # open, ready, active, review, done, dropped\n+++\n\n'
    "Why.\n\n## Checklist\n- [X] the protocol\n\n## Notes\n- first\n\n"
    "## Design\nKept as written.\n"
)

QUOTED = (
    "+++\n"
    "'title' = \"Sign in\" # Keep title comment\n"
    "# Keep labels comment\n"
    '"labels" = [\n'
    '    "one,two", # Keep inline note\n'
    "    # Keep standalone note\n"
    '    "three",\n'
    "] # Keep array comment\n"
    "+++\n\n## Notes\n- Real note\n"
)

PARENT = Relation(
    "parent",
    FrozenList(),
    FrozenList(),
    many=False,
    cycles=False,
    shape=Shape.HIERARCHY,
    reverse="children",
)

BLOCKED_BY = Relation(
    "blocked_by",
    FrozenList(),
    FrozenList(),
    many=True,
    cycles=False,
    shape=Shape.DEPENDENCY,
    reverse="blocks",
)


def document(text: str) -> Document:
    read = document_of(text)
    assert isinstance(read, Document)
    return read


def key(project: ProjectId, name: str) -> IssueKey:
    return IssueKey(project, IssueId(name))


def test_a_document_without_front_matter_is_refused() -> None:
    missing = Refused("it has no +++ front matter")
    assert document_of("title = 1\n") == missing
    assert document_of("+++\ntitle = 1\n") == missing
    assert document_of("") == missing


def test_a_document_reads_crlf_and_a_byte_order_mark_and_writes_back_unix() -> (
    None
):
    read = document('﻿+++\r\ntitle = "A"\r\n+++\r\nbody\r\n')
    assert read.text() == '+++\ntitle = "A"\n+++\nbody\n'
    assert read.front == FrozenList(('title = "A"',))


def test_front_matter_splits_the_known_words_from_the_rest_in_key_order() -> (
    None
):
    front = document(
        '+++\nstatus = "open"\nid = "x"\nzed = 1\nkind = 3\nalpha = [1]\n+++\n'
    ).front_matter()
    assert front == Front(
        "x",
        None,
        None,
        "open",
        None,
        FrozenOrderedDict({"alpha": [1], "zed": 1}),
    )


def test_front_matter_that_is_not_toml_is_refused() -> None:
    refused = document("+++\ntitle = \n+++\n").front_matter()
    assert isinstance(refused, Refused)
    assert refused.reason.startswith("its front matter: invalid TOML")


def test_a_new_document_writes_its_pairs_with_quoted_keys_where_needed() -> (
    None
):
    made = document_new(
        FrozenList((("title", '"A"'), ("two words", "1"))), body_of("\nBody\n")
    )
    assert made.text() == '+++\ntitle = "A"\n"two words" = 1\n+++\n\nBody\n'


def test_a_change_rewrites_only_its_own_lines_of_a_hand_edited_file() -> None:
    moved = document(HAND_EDITED).set("status", '"review"')
    assert moved is not None
    labelled = moved.set("labels", '["app"]')
    assert labelled is not None
    assert labelled.text() == HAND_EDITED.replace(
        'status = "open"   # open, ready, active, review, done, dropped\n',
        'status = "review"   # open, ready, active, review, done, dropped\nlabels = ["app"]\n',
    )


def test_an_edit_preserves_quoted_keys_comments_and_array_notes() -> None:
    labelled = document(QUOTED).set("labels", '["new"]')
    assert labelled is not None
    assert labelled.text() == QUOTED.replace(
        '[\n    "one,two", # Keep inline note\n    # Keep standalone note\n    "three",\n]',
        '[\n    # Keep inline note\n    # Keep standalone note\n    "new"\n]',
    )
    titled = labelled.set("title", '"New title"')
    assert titled is not None
    assert "'title' = \"New title\" # Keep title comment" in titled.text()
    front = titled.front_matter()
    assert isinstance(front, Front)
    assert front.title == "New title"
    assert front.rest == FrozenOrderedDict({"labels": ["new"]})


def test_a_comment_hash_inside_a_string_is_not_kept_as_a_comment() -> None:
    original = '+++\nlabels = ["a # not", "b"]\n+++\n'
    edited = document(original).set("labels", '["c"]')
    assert edited is not None
    assert edited.text() == '+++\nlabels = ["c"]\n+++\n'


def test_an_empty_array_value_keeps_only_the_comments() -> None:
    original = '+++\nlabels = [\n  # keep\n  "a",\n]\n+++\n'
    edited = document(original).set("labels", "[]")
    assert edited is not None
    assert edited.text() == "+++\nlabels = [\n    # keep\n]\n+++\n"


def test_a_value_is_replaced_by_its_span_even_when_it_is_a_table() -> None:
    original = (
        '+++\nparent = {project = "cnd000", id = "x"}\ntitle = "A"\n+++\n'
    )
    edited = document(original).set("parent", '"y"')
    assert edited is not None
    assert edited.text() == '+++\nparent = "y"\ntitle = "A"\n+++\n'


def test_a_new_key_goes_after_the_last_plain_value() -> None:
    original = '+++\ntitle = "A"\nparent = {id = "x"}\n\n[extra]\nk = 1\n+++\n'
    edited = document(original).set("status", '"open"')
    assert edited is not None
    assert edited.text() == (
        '+++\ntitle = "A"\nstatus = "open"\nparent = {id = "x"}\n\n[extra]\nk = 1\n+++\n'
    )


def test_a_new_key_in_an_empty_front_matter_leads_it() -> None:
    edited = document("+++\n+++\nbody\n").set("two words", "1")
    assert edited is not None
    assert edited.text() == '+++\n"two words" = 1\n\n+++\nbody\n'


def test_a_new_key_after_a_last_line_without_newline() -> None:
    edited = document('+++\ntitle = "A"\n+++\n').set("kind", '"task"')
    assert edited is not None
    assert edited.text() == '+++\ntitle = "A"\nkind = "task"\n+++\n'


def test_setting_in_front_matter_that_is_not_toml_gives_nothing() -> None:
    assert document("+++\ntitle = \n+++\n").set("title", '"A"') is None


def test_strings_are_written_the_way_the_rust_toml_crate_writes_them() -> None:
    assert toml_string("plain") == '"plain"'
    assert toml_string("") == '""'
    assert toml_string('He said "hi"') == "'He said \"hi\"'"
    assert toml_string("it's") == '"it\'s"'
    assert toml_string('it\'s "x"') == '"""it\'s "x""""'
    assert toml_string("a\\b") == "'a\\b'"
    assert toml_string("tab\there") == '"tab\\there"'
    assert toml_string("ctl\x01x") == '"ctl\\u0001x"'
    assert toml_string("line\nbreak") == '"""\nline\nbreak"""'
    assert toml_string("x'''y\n") == '"""\nx\'\'\'y\n"""'
    assert toml_string('q""""z\n') == "'''\nq\"\"\"\"z\n'''"
    assert toml_string('a\\b\x01\'""""') == '"a\\\\b\\u0001\'\\"\\"\\"\\""'
    assert (
        toml_string("a\x01\n'''\"\"\"\\") == '"""\na\\u0001\n\'\'\'""\\"\\\\"""'
    )


def test_keys_are_bare_only_when_toml_allows_it() -> None:
    assert key_text("labels") == "labels"
    assert key_text("a-b_9") == "a-b_9"
    assert key_text("") == '""'
    assert key_text("two words") == '"two words"'
    assert key_text("é") == '"é"'


def test_a_relation_reads_issue_ids_through_the_projects_tracker() -> None:
    assert targets(BLOCKED_BY, [FIRST, SECOND], HOME, IDS) == FrozenList((
        key(HOME, FIRST),
        key(HOME, SECOND),
    ))
    assert targets(PARENT, FIRST, HOME, IDS) == FrozenList((key(HOME, FIRST),))
    assert targets(BLOCKED_BY, FIRST, HOME, IDS) == FrozenList((
        key(HOME, FIRST),
    ))
    assert targets(PARENT, [FIRST], HOME, IDS) == Refused(
        "points to one issue, not a list"
    )
    assert targets(PARENT, 4, HOME, IDS) == Refused("is not an issue")
    assert targets(BLOCKED_BY, [FIRST, 4], HOME, IDS) == Refused(
        "is not an issue"
    )
    assert targets(PARENT, "nope", HOME, IDS) == Refused(
        f'"nope" is no issue ID of {HOME}'
    )


def test_a_relation_can_name_the_project_of_its_target() -> None:
    assert targets(PARENT, {"project": "cnd000", "id": FIRST}, HOME, IDS) == (
        FrozenList((key(OTHER, FIRST),))
    )
    assert targets(PARENT, {"id": FIRST}, HOME, IDS) == FrozenList((
        key(HOME, FIRST),
    ))
    assert targets(
        PARENT, {"project": "bad", "id": FIRST}, HOME, IDS
    ) == Refused('"bad" is no project ID')
    assert targets(PARENT, {"project": 1, "id": FIRST}, HOME, IDS) == Refused(
        "its project is no project ID"
    )
    assert targets(PARENT, {"project": "cnd000"}, HOME, IDS) == Refused(
        "names no issue ID"
    )
    assert targets(
        PARENT, {"id": FIRST, "zed": 1, "alpha": 2}, HOME, IDS
    ) == Refused('"alpha" is not a project or an id')


def test_a_relation_to_a_project_without_a_tracker_says_so() -> None:
    untracked = Ids(FrozenOrderedDict({HOME: None}))
    assert targets(PARENT, FIRST, HOME, untracked) == Refused(
        f"no tracker of {HOME} reads issue IDs"
    )


def test_relation_values_name_the_project_only_when_it_differs() -> None:
    near = key(HOME, FIRST)
    far = key(OTHER, SECOND)
    assert (
        relation_value(many=False, keys=FrozenList((near,)), origin=HOME)
        == FIRST
    )
    assert relation_value(many=True, keys=FrozenList((near,)), origin=HOME) == [
        FIRST
    ]
    assert relation_value(many=False, keys=FrozenList((far,)), origin=HOME) == {
        "id": SECOND,
        "project": "cnd000",
    }
    assert relation_value(
        many=True, keys=FrozenList((near, far)), origin=HOME
    ) == [FIRST, {"id": SECOND, "project": "cnd000"}]
    assert relation_value(many=False, keys=FrozenList(), origin=HOME) == []
