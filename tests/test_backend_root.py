from ordered import FrozenList

from home.core.backend.root import (
    Availability,
    Backend,
    Backends,
    BackendUnavailable,
    Binding,
    Capability,
    CapabilityUnavailable,
    CredentialExpired,
    CredentialMissing,
    CredentialRef,
    CredentialState,
    DuplicateBackend,
    HostingNotConfigured,
    InvalidConfiguration,
    Selection,
    TrackerNotConfigured,
    VersionControlNotConfigured,
    access_requested,
    backends_read,
    backends_selected,
    backends_validate,
    board_requested,
    capability_backend,
    capability_label,
    credential_ref,
    is_fleet,
    preflight,
    refusal_label,
    register,
    report,
    requested,
    selection_validate,
)
from home.core.decoding import Invalid
from home.core.refusal import Refused


def selected() -> Selection:
    return Selection("local-vcs", "/projects/local")


def words(*text: str) -> FrozenList[str]:
    return FrozenList(text)


def test_an_available_credential_must_have_a_host_reference() -> None:
    selection = selected()
    backends = Backends(tracker=selection)
    bindings = FrozenList((
        Binding(
            Backend.ISSUE_TRACKER,
            selection,
            FrozenList((Capability.READ_ISSUES,)),
            CredentialState.AVAILABLE,
        ),
    ))
    assert preflight(backends, bindings, Capability.READ_ISSUES) == (
        CredentialMissing(Backend.ISSUE_TRACKER, None)
    )


def test_capturing_a_local_snapshot_does_not_resolve_the_transport_credential() -> (
    None
):
    reference = credential_ref("host/remote")
    assert isinstance(reference, CredentialRef)
    selection = Selection("local-vcs", "/projects/local", reference)
    backends = Backends(version_control=selection)
    binding = Binding(
        Backend.VERSION_CONTROL,
        selection,
        FrozenList((Capability.CAPTURE_SNAPSHOT,)),
        CredentialState.MISSING,
    )
    assert (
        preflight(backends, FrozenList((binding,)), Capability.CAPTURE_SNAPSHOT)
        == binding
    )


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


def test_project_capabilities_is_a_configuration_query() -> None:
    assert requested(words("project", "capabilities", "local")) == "local"
    assert requested(words("project", "capabilities")) is None
    assert requested(words("issue", "new", "local")) is None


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


def test_fleet_references_are_recognised() -> None:
    assert is_fleet(CredentialRef("fleet/shared"))
    assert not is_fleet(CredentialRef("host/shared"))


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
    assert preflight(backends, FrozenList(), Capability.READ_ISSUES) == (
        InvalidConfiguration(Backend.ISSUE_TRACKER)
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


def test_capabilities_belong_to_their_backends() -> None:
    assert capability_backend(Capability.PREPARE_WORKSPACE) is (
        Backend.VERSION_CONTROL
    )
    assert capability_backend(Capability.PRESERVE_WORKSPACE) is (
        Backend.VERSION_CONTROL
    )
    assert capability_backend(Capability.WRITE_ISSUES) is Backend.ISSUE_TRACKER
    assert capability_backend(Capability.READ_CHECKS) is (
        Backend.REPOSITORY_HOSTING
    )


def test_selected_picks_the_matching_selection() -> None:
    selection = selected()
    backends = Backends(hosting=selection)
    assert backends_selected(backends, Backend.REPOSITORY_HOSTING) == selection
    assert backends_selected(backends, Backend.VERSION_CONTROL) is None
    assert backends_selected(backends, Backend.ISSUE_TRACKER) is None


def test_preflight_refuses_unconfigured_and_unavailable_backends() -> None:
    selection = selected()
    assert preflight(Backends(), FrozenList(), Capability.CAPTURE_SNAPSHOT) == (
        VersionControlNotConfigured()
    )
    assert preflight(Backends(), FrozenList(), Capability.READ_ISSUES) == (
        TrackerNotConfigured()
    )
    assert preflight(Backends(), FrozenList(), Capability.READ_CHECKS) == (
        HostingNotConfigured()
    )
    assert preflight(
        Backends(hosting=selection), FrozenList(), Capability.READ_CHECKS
    ) == BackendUnavailable(Backend.REPOSITORY_HOSTING, "local-vcs")


def test_preflight_checks_credentials_and_capabilities() -> None:
    reference = CredentialRef("host/token")
    selection = Selection("local-vcs", "/projects/local", reference)
    backends = Backends(hosting=selection)

    def bound(state: CredentialState) -> FrozenList[Binding]:
        return FrozenList((
            Binding(
                Backend.REPOSITORY_HOSTING,
                selection,
                FrozenList((Capability.READ_CHECKS,)),
                state,
            ),
        ))

    assert preflight(
        backends, bound(CredentialState.EXPIRED), Capability.READ_CHECKS
    ) == CredentialExpired(Backend.REPOSITORY_HOSTING, reference)
    assert preflight(
        backends, bound(CredentialState.NOT_REQUIRED), Capability.READ_CHECKS
    ) == CredentialMissing(Backend.REPOSITORY_HOSTING, reference)
    assert preflight(
        backends, bound(CredentialState.AVAILABLE), Capability.READ_WORKFLOWS
    ) == CapabilityUnavailable(Capability.READ_WORKFLOWS)
    assert isinstance(
        preflight(
            backends, bound(CredentialState.AVAILABLE), Capability.READ_CHECKS
        ),
        Binding,
    )


def test_a_credential_that_is_not_required_must_have_no_reference() -> None:
    selection = selected()
    backends = Backends(hosting=selection)
    bindings = FrozenList((
        Binding(
            Backend.REPOSITORY_HOSTING,
            selection,
            FrozenList((Capability.READ_CHECKS,)),
            CredentialState.NOT_REQUIRED,
        ),
    ))
    assert isinstance(
        preflight(backends, bindings, Capability.READ_CHECKS), Binding
    )


def test_register_refuses_invalid_mismatched_and_duplicate_bindings() -> None:
    binding = Binding(
        Backend.ISSUE_TRACKER,
        selected(),
        FrozenList((Capability.READ_ISSUES,)),
        CredentialState.NOT_REQUIRED,
    )
    assert register(FrozenList(), binding) is None
    assert register(FrozenList((binding,)), binding) == DuplicateBackend(
        Backend.ISSUE_TRACKER, "local-vcs"
    )
    wrong = Binding(
        Backend.ISSUE_TRACKER,
        selected(),
        FrozenList((Capability.READ_CHECKS,)),
        CredentialState.NOT_REQUIRED,
    )
    assert register(FrozenList(), wrong) == InvalidConfiguration(
        Backend.ISSUE_TRACKER
    )
    blank = Binding(
        Backend.ISSUE_TRACKER,
        Selection("", "x"),
        FrozenList(),
        CredentialState.NOT_REQUIRED,
    )
    assert register(FrozenList(), blank) == InvalidConfiguration(
        Backend.ISSUE_TRACKER
    )


def test_refusals_have_labels() -> None:
    assert refusal_label(VersionControlNotConfigured()) == (
        "version control not configured"
    )
    assert refusal_label(TrackerNotConfigured()) == "tracker not configured"
    assert refusal_label(HostingNotConfigured()) == "hosting not configured"
    assert refusal_label(InvalidConfiguration(Backend.ISSUE_TRACKER)) == (
        "invalid backend configuration"
    )
    assert refusal_label(BackendUnavailable(Backend.ISSUE_TRACKER, "x")) == (
        'adapter "x" is unavailable'
    )
    assert refusal_label(DuplicateBackend(Backend.ISSUE_TRACKER, "x")) == (
        'adapter "x" is already registered'
    )
    assert refusal_label(CredentialMissing(Backend.ISSUE_TRACKER, None)) == (
        "host credential is missing"
    )
    assert refusal_label(CredentialExpired(Backend.ISSUE_TRACKER, None)) == (
        "host credential has expired"
    )
    assert refusal_label(CapabilityUnavailable(Capability.READ_ISSUES)) == (
        "read issues is unavailable"
    )


def test_a_report_lists_each_capability_with_its_outcome() -> None:
    capabilities = FrozenList((
        Availability(Capability.CAPTURE_SNAPSHOT),
        Availability(Capability.READ_ISSUES, TrackerNotConfigured()),
        Availability(Capability.READ_CHECKS, HostingNotConfigured()),
    ))
    assert report("local", capabilities, None) == (
        "local\n  capture snapshot: available\n"
        "  read issues: tracker not configured\n"
        "  read checks: hosting not configured\n"
    )
    assert report("local", capabilities, "offline") == (
        "local\n  capture snapshot: available\n"
        "  read issues: offline\n"
        "  read checks: hosting not configured\n"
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


def test_adapter_labels_use_rust_debug_escaping() -> None:
    assert (
        refusal_label(BackendUnavailable(Backend.ISSUE_TRACKER, 'a"b\\c\n\x01'))
        == 'adapter "a\\"b\\\\c\\n\\u{1}" is unavailable'
    )
    assert (
        refusal_label(DuplicateBackend(Backend.ISSUE_TRACKER, "a\u00a0b"))
        == 'adapter "a\\u{a0}b" is already registered'
    )


def test_capability_label_is_the_text() -> None:
    assert capability_label(Capability.READ_ISSUES) == "read issues"
