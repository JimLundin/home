from ordered import FrozenList

from home.core.layout import RETIRED, project, retired


def test_paths_are_named_from_the_home() -> None:
    assert project("a1b2c3") == "home.toml [projects.a1b2c3]"


def test_a_retired_file_is_named_with_what_replaced_it() -> None:
    assert FrozenList(("docs/agents/flow.toml", "projects/")) == RETIRED
    assert retired("projects/") == (
        "projects/: retired by home.toml; move what it holds into home.toml, then delete it"
    )
