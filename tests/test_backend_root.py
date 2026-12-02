from ordered import FrozenList

from home.core.backend.root import (
    Backends,
    Selection,
    access_requested,
    backends_read,
    board_requested,
)
from home.core.decoding import Invalid


def words(*text: str) -> FrozenList[str]:
    return FrozenList(text)


def _tracker(**fields: str) -> dict[str, dict[str, str]]:
    return {"tracker": {"adapter": "a", "resource": "b", **fields}}


def test_resources_with_credentials_or_blank_are_invalid() -> None:
    for resource in (
        "https://name:token@example.test/repo",
        "https://example.test/repo?token=x",
        "https://a/b#c",
        "   ",
    ):
        assert isinstance(
            backends_read(_tracker(resource=resource)), Invalid
        ), resource
    assert isinstance(
        backends_read(_tracker(resource="https://example.test/a@b")), Backends
    )


def test_backend_configuration_retains_only_host_credential_references() -> (
    None
):
    backends = backends_read(
        _tracker(resource="team/issues", credential="host/issue-token")
    )
    assert backends == Backends(
        tracker=Selection(
            adapter="a", resource="team/issues", credential="host/issue-token"
        )
    )
    assert isinstance(backends_read(_tracker(extra="x")), Invalid)
    assert isinstance(backends_read(_tracker(credential="../token")), Invalid)
    assert isinstance(backends_read(_tracker(adapter="")), Invalid)
    assert isinstance(backends_read({"other": {}}), Invalid)
    assert backends_read({}) == Backends()


def test_a_board_option_and_options_are_read() -> None:
    assert backends_read(_tracker(options="x", board="main")) == Backends(
        tracker=Selection(adapter="a", resource="b", options="x", board="main")
    )


def test_project_board_takes_a_project_and_an_optional_host_data_dir() -> None:
    assert board_requested(words("project", "board", "sample")) == (
        "sample",
        None,
    )
    assert board_requested(words("project", "board", "sample", "data")) == (
        "sample",
        "data",
    )
    assert board_requested(words("project", "board", "a", "b", "c")) is None
    assert board_requested(words("project", "access", "a")) is None
    assert board_requested(words("project")) is None


def test_project_access_takes_a_project_and_an_optional_host_data_dir() -> None:
    assert access_requested(words("project", "access", "sample")) == (
        "sample",
        None,
    )
    assert access_requested(words("project", "access", "s", "data")) == (
        "s",
        "data",
    )
    assert access_requested(words("project", "board", "s")) is None
