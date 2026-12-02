from home.core.github.access import Repositories, Repository, repository_parse
from home.core.github.native import Elsewhere, Here, native_key, native_read
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId, IssueKey

ONE = ProjectId("000001")

TWO = ProjectId("000002")


def parsed(resource: str) -> Repository:
    repository = repository_parse(resource)
    assert isinstance(repository, Repository)
    return repository


def test_a_native_reference_is_a_number_or_a_repository_and_number() -> None:
    assert native_read("12") == Here(12)
    assert native_read("+12") == Here(12)
    assert native_read("007") == Here(7)
    assert native_read("owner/work#9") == Elsewhere(parsed("owner/work"), 9)
    assert str(Here(12)) == "12"
    assert str(Elsewhere(parsed("owner/work"), 9)) == "owner/work#9"


def test_text_that_is_no_native_reference_reads_as_none() -> None:
    for text in (
        "",
        "+",
        "x",
        "-1",
        "1 ",
        "99999999999999999999999",
        "owner/work#",
        "owner/work#x",
        "owner#1",
        "#1",
        "٣",
    ):
        assert native_read(text) is None, text


def test_a_native_reference_keys_into_the_project_that_owns_its_repository() -> (
    None
):
    repositories = Repositories().with_(TWO, parsed("owner/work"))
    assert native_key(Here(5), ONE, repositories) == IssueKey(ONE, IssueId("5"))
    assert native_key(
        Elsewhere(parsed("Owner/Work"), 6), ONE, repositories
    ) == IssueKey(TWO, IssueId("6"))
    assert (
        native_key(Elsewhere(parsed("owner/other"), 6), ONE, repositories)
        is None
    )
    assert native_key(Here(0), ONE, repositories) is None


def test_a_reference_of_thousands_of_digits_reads_as_none() -> None:
    assert native_read("9" * 5000) is None
    assert native_read("0" * 5000 + "7") == Here(7)
