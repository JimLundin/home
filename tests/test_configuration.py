from pathlib import Path

from ordered import FrozenList

from home.core.configuration import Configuration, Configured, read
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.project import Listing
from home.core.refusal import Refused
from tests.helpers import ROOT, project_table

FLOW = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

STATUSES = "".join(
    f'\n[[projects.a1fa00.status]]\nname = "{name}"\nrole = "{role}"\n'
    for name, role in (
        ("a", "idle"),
        ("b", "startable"),
        ("c", "active"),
        ("d", "review"),
        ("e", "terminal"),
        ("f", "dropped"),
    )
)


def configured(text: str | Refused) -> Configured:
    return read(Configuration(text))


def test_a_home_file_gives_its_flow_and_its_projects() -> None:
    done = configured(FLOW + project_table("a1fa00", "alpha", ROOT))
    assert isinstance(done.flow, Flow)
    assert [project.name for project in done.projects.projects] == ["alpha"]
    assert done.projects.problems == FrozenList()


def test_a_project_s_board_goes_to_the_flow_and_leaves_the_listing() -> None:
    done = configured(FLOW + project_table("a1fa00", "alpha", ROOT) + STATUSES)
    assert isinstance(done.flow, Flow)
    assert [board.project for board in done.flow.boards] == [
        ProjectId("a1fa00")
    ]
    assert done.projects.boards == FrozenList()


def test_a_home_file_that_is_not_toml_or_not_read_has_no_projects() -> None:
    assert configured("[flow\n") == Configured(
        Refused("home.toml: invalid TOML at line 1, column 6"), Listing()
    )
    assert configured(Refused("denied")) == Configured(
        Refused("home.toml: denied"), Listing()
    )


def test_a_flow_that_does_not_read_is_refused_beside_its_projects() -> None:
    done = configured("default_kind = 3\n" + project_table("a1fa00", "a", ROOT))
    assert done.flow == Refused(
        "home.toml: flow: default_kind: Input should be a valid string"
    )
    assert [project.name for project in done.projects.projects] == ["a"]


def test_projects_that_are_not_a_table_are_one_problem() -> None:
    done = configured(
        FLOW.replace("default_kind", "projects = 1\ndefault_kind", 1)
    )
    assert done.projects == Listing(
        problems=FrozenList((
            "home.toml: projects is not a table of projects by id",
        ))
    )


def test_retired_files_are_warned_after_the_project_problems() -> None:
    done = read(
        Configuration(
            FLOW + project_table("bad", "x", ROOT),
            FrozenList(("docs/agents/flow.toml", "projects/")),
        )
    )
    assert done.projects.problems == FrozenList((
        "home.toml [projects.bad]: the table's key is not a project id of 6 base 32 digits",
        "docs/agents/flow.toml: retired by home.toml; move what it holds into home.toml and issues/<id>/, then delete it",
        "projects/: retired by home.toml; move what it holds into home.toml and issues/<id>/, then delete it",
    ))


def partition_problem(problem: str) -> tuple[str, str, str]:
    return problem.partition(": ")


def test_project_tables_are_read_in_key_order() -> None:
    done = configured(
        FLOW + "\n[projects.zzzzzz]\n\n[projects.yyyyyy]\n\n[projects.aaaaaa]\n"
    )
    assert [
        table for table, _, _ in map(partition_problem, done.projects.problems)
    ] == [
        "home.toml [projects.aaaaaa]",
        "home.toml [projects.yyyyyy]",
        "home.toml [projects.zzzzzz]",
    ]
