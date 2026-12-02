from home.core.layout import project


def test_paths_are_named_from_the_home() -> None:
    assert project("a1b2c3") == "home.toml [projects.a1b2c3]"
