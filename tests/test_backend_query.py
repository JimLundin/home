from ordered import FrozenList

from home.core.backend.query import LIST, IssueQuery, issue_query
from home.core.refusal import Refused


def words(*text: str) -> FrozenList[str]:
    return FrozenList(text)


def test_other_commands_are_not_issue_queries() -> None:
    assert issue_query(words("issue", "new", "local")) is None
    assert issue_query(words("project", "list")) is None
    assert issue_query(words()) is None


def test_a_project_alone_is_a_query() -> None:
    assert issue_query(words("issue", "list", "local")) == IssueQuery(
        "local", offline=False, data=None
    )


def test_flags_may_come_in_either_order() -> None:
    expected = IssueQuery("local", offline=True, data="data")
    assert (
        issue_query(
            words("issue", "list", "local", "--offline", "--data-dir", "data")
        )
        == expected
    )
    assert (
        issue_query(
            words("issue", "list", "local", "--data-dir", "data", "--offline")
        )
        == expected
    )


def test_malformed_queries_are_refused_with_the_usage() -> None:
    usage = Refused(LIST)
    for rest in (
        (),
        ("",),
        ("--offline",),
        ("local", "--offline", "--offline"),
        ("local", "--data-dir"),
        ("local", "--data-dir", "--offline"),
        ("local", "--data-dir", "a", "--data-dir", "b"),
        ("local", "--unknown"),
        ("local", "extra"),
    ):
        assert issue_query(words("issue", "list", *rest)) == usage, rest
