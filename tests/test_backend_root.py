from ordered import FrozenList

from home.core.backend.root import (
    Backend,
    Backends,
    CredentialRef,
    InvalidConfiguration,
    Selection,
    access_requested,
    backends_read,
    backends_selected,
    backends_validate,
    board_requested,
    credential_ref,
    debug_quoted,
    refusal_label,
    selection_validate,
)
from home.core.decoding import Invalid
from home.core.refusal import Refused


def selected() -> Selection:
    return Selection("local-vcs", "/projects/local")


def words(*text: str) -> FrozenList[str]:
    return FrozenList(text)


def test_inline_remote_credentials_are_not_project_configuration() -> None:
    selection = Selection(
        "local-vcs", "https://name:synthetic-token@example.test/repo"
    )
    assert selection_validate(selection, Backend.VERSION_CONTROL) == (
        InvalidConfiguration(Backend.VERSION_CONTROL)
    )


def test_resources_with_a_query_or_fragment_are_invalid() -> None:
    for resource in ("https://example.test/repo?token=x", "https://a/b#c"):
        assert selection_validate(
            Selection("local-vcs", resource), Backend.ISSUE_TRACKER
        ) == InvalidConfiguration(Backend.ISSUE_TRACKER)
    assert (
        selection_validate(
            Selection("local-vcs", "https://example.test/a@b"),
            Backend.ISSUE_TRACKER,
        )
        is None
    )
    assert (
        selection_validate(Selection("local-vcs", "   "), Backend.ISSUE_TRACKER)
        is not None
    )


def test_host_credential_references_cannot_be_paths_outside_the_host_store() -> (
    None
):
    for reference in (
        "/etc/token",
        "../token",
        "host/../token",
        "host//token",
        ".",
        "",
        "x" * 129,
        "bad name",
    ):
        assert credential_ref(reference) == Refused(
            "invalid host credential reference"
        ), reference
    assert credential_ref("host/team-token") == CredentialRef("host/team-token")


def test_independent_backend_configuration_retains_only_host_credential_references() -> (
    None
):
    table = {
        "version_control": {
            "adapter": "local-vcs",
            "resource": "/projects/local",
        },
        "tracker": {
            "adapter": "remote-issues",
            "resource": "team/issues",
            "credential": "host/issue-token",
        },
        "hosting": {"adapter": "build-host", "resource": "team/builds"},
    }
    backends = backends_read(table)
    assert backends == Backends(
        Selection("local-vcs", "/projects/local"),
        Selection(
            "remote-issues", "team/issues", CredentialRef("host/issue-token")
        ),
        Selection("build-host", "team/builds"),
    )
    assert isinstance(backends, Backends)
    assert backends_validate(backends) is None
    inline = {
        "tracker": {
            "adapter": "remote-issues",
            "resource": "team/issues",
            "token": "synthetic-inline-secret",
        }
    }
    assert isinstance(backends_read(inline), Invalid)
    bad_reference = {
        "tracker": {"adapter": "a", "resource": "b", "credential": "../token"}
    }
    assert isinstance(backends_read(bad_reference), Invalid)
    assert isinstance(backends_read({"other": {}}), Invalid)
    assert backends_read({}) == Backends()


def test_a_blank_adapter_is_an_invalid_configuration() -> None:
    backends = Backends(tracker=Selection("", "team/issues"))
    assert backends_validate(backends) == InvalidConfiguration(
        Backend.ISSUE_TRACKER
    )


def test_a_board_option_and_options_are_read() -> None:
    table = {
        "tracker": {
            "adapter": "a",
            "resource": "b",
            "options": "x",
            "board": "main",
        }
    }
    assert backends_read(table) == Backends(
        tracker=Selection("a", "b", None, "x", "main")
    )


def test_selected_picks_the_matching_selection() -> None:
    selection = selected()
    backends = Backends(hosting=selection)
    assert backends_selected(backends, Backend.REPOSITORY_HOSTING) == selection
    assert backends_selected(backends, Backend.VERSION_CONTROL) is None
    assert backends_selected(backends, Backend.ISSUE_TRACKER) is None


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


def test_a_control_character_resource_is_valid_and_ideographic_space_is_blank() -> (
    None
):
    assert (
        selection_validate(Selection("a", "\x1f"), Backend.ISSUE_TRACKER)
        is None
    )
    assert selection_validate(
        Selection("a", "\u3000"), Backend.ISSUE_TRACKER
    ) == InvalidConfiguration(Backend.ISSUE_TRACKER)


def test_the_one_refusal_has_a_label() -> None:
    assert refusal_label(InvalidConfiguration(Backend.ISSUE_TRACKER)) == (
        "invalid backend configuration"
    )


def test_a_string_is_quoted_with_rust_debug_escaping() -> None:
    assert debug_quoted('a"b\\c\n\x01') == '"a\\"b\\\\c\\n\\u{1}"'
    assert debug_quoted("a\u00a0b") == '"a\\u{a0}b"'
    assert debug_quoted("a b") == '"a b"'
