from dataclasses import dataclass
from string import ascii_letters, digits
from typing import Annotated
lazy from collections.abc import Mapping, Sequence

from pydantic import AfterValidator, BaseModel
lazy from ordered import FrozenList

from home.core.backend.kinds import (
    Backend,
    Capability,
    CredentialRef,
    CredentialState,
)
from home.core.backend.refusals import (
    BackendUnavailable,
    CapabilityUnavailable,
    CredentialExpired,
    CredentialMissing,
    DuplicateBackend,
    HostingNotConfigured,
    InvalidConfiguration,
    Refusal,
    TrackerNotConfigured,
    VersionControlNotConfigured,
    refusal_label,
)
from home.core.decoding import Invalid, TomlValue, validate
from home.core.refusal import Refused

MOST_NAME_LENGTH = 128

NAME_CHARACTERS = ascii_letters + digits + "-_./"

CREDENTIAL_REASON = "invalid host credential reference"


@dataclass(frozen=True, slots=True)
class Selection:
    adapter: str
    resource: str
    credential: CredentialRef | None = None
    options: str = ""
    board: str | None = None


@dataclass(frozen=True, slots=True)
class Backends:
    version_control: Selection | None = None
    tracker: Selection | None = None
    hosting: Selection | None = None


@dataclass(frozen=True, slots=True)
class Binding:
    backend: Backend
    selection: Selection
    capabilities: FrozenList[Capability]
    credential: CredentialState


@dataclass(frozen=True, slots=True)
class Availability:
    capability: Capability
    refusal: Refusal | None = None


def _valid_name(name: str) -> bool:
    return (
        bool(name)
        and len(name) <= MOST_NAME_LENGTH
        and all(part not in {"", ".", ".."} for part in name.split("/"))
        and all(character in NAME_CHARACTERS for character in name)
    )


def _credential_name(name: str) -> str:
    if not _valid_name(name):
        raise ValueError(CREDENTIAL_REASON)
    return name


type CredentialName = Annotated[str, AfterValidator(_credential_name)]


class SelectionTable(BaseModel, frozen=True, extra="forbid"):
    adapter: str
    resource: str
    credential: CredentialName | None = None
    options: str = ""
    board: str | None = None


class BackendsTable(BaseModel, frozen=True, extra="forbid"):
    version_control: SelectionTable | None = None
    tracker: SelectionTable | None = None
    hosting: SelectionTable | None = None


def credential_ref(text: str) -> CredentialRef | Refused:
    if _valid_name(text):
        return CredentialRef(text)
    return Refused(CREDENTIAL_REASON)


def is_fleet(reference: CredentialRef) -> bool:
    return reference.value.startswith("fleet/")


def _selection(table: SelectionTable | None) -> Selection | None:
    return (
        Selection(
            table.adapter,
            table.resource,
            CredentialRef(table.credential)
            if table.credential is not None
            else None,
            table.options,
            table.board,
        )
        if table is not None
        else None
    )


def backends_read(table: Mapping[str, TomlValue]) -> Backends | Invalid:
    decoded = validate(table, BackendsTable)
    if isinstance(decoded, Invalid):
        return decoded
    return Backends(
        _selection(decoded.version_control),
        _selection(decoded.tracker),
        _selection(decoded.hosting),
    )


def capability_backend(capability: Capability) -> Backend:
    match capability:
        case Capability.READ_ISSUES | Capability.WRITE_ISSUES:
            return Backend.ISSUE_TRACKER
        case (
            Capability.READ_STATUSES
            | Capability.READ_CHECKS
            | Capability.READ_WORKFLOWS
        ):
            return Backend.REPOSITORY_HOSTING
        case _:
            return Backend.VERSION_CONTROL


def backends_selected(backends: Backends, backend: Backend) -> Selection | None:
    match backend:
        case Backend.VERSION_CONTROL:
            return backends.version_control
        case Backend.ISSUE_TRACKER:
            return backends.tracker
        case Backend.REPOSITORY_HOSTING:
            return backends.hosting


def _embedded_credentials(resource: str) -> bool:
    _, separator, address = resource.partition("://")
    authority, _, _ = address.partition("/")
    return bool(separator) and (
        "@" in authority or "?" in address or "#" in address
    )


def selection_validate(
    selection: Selection, backend: Backend
) -> InvalidConfiguration | None:
    if (
        not _valid_name(selection.adapter)
        or not selection.resource.strip()
        or _embedded_credentials(selection.resource)
    ):
        return InvalidConfiguration(backend)
    return None


def backends_validate(backends: Backends) -> InvalidConfiguration | None:
    refusals = (
        selection_validate(selection, backend)
        for backend in Backend
        if (selection := backends_selected(backends, backend)) is not None
    )
    return next((refusal for refusal in refusals if refusal), None)


def _not_configured(
    backend: Backend,
) -> VersionControlNotConfigured | TrackerNotConfigured | HostingNotConfigured:
    match backend:
        case Backend.VERSION_CONTROL:
            return VersionControlNotConfigured()
        case Backend.ISSUE_TRACKER:
            return TrackerNotConfigured()
        case Backend.REPOSITORY_HOSTING:
            return HostingNotConfigured()


def _credential(
    binding: Binding,
) -> CredentialMissing | CredentialExpired | None:
    backend = binding.backend
    reference = binding.selection.credential
    match binding.credential:
        case CredentialState.NOT_REQUIRED if reference is None:
            return None
        case CredentialState.AVAILABLE if reference is not None:
            return None
        case CredentialState.EXPIRED:
            return CredentialExpired(backend, reference)
        case _:
            return CredentialMissing(backend, reference)


def preflight(
    backends: Backends, bindings: Sequence[Binding], capability: Capability
) -> Binding | Refusal:
    invalid = backends_validate(backends)
    if invalid is not None:
        return invalid
    backend = capability_backend(capability)
    selection = backends_selected(backends, backend)
    if selection is None:
        return _not_configured(backend)
    binding = next(
        (
            candidate
            for candidate in bindings
            if candidate.backend == backend and candidate.selection == selection
        ),
        None,
    )
    if binding is None:
        return BackendUnavailable(backend, selection.adapter)
    if backend is not Backend.VERSION_CONTROL:
        refusal = _credential(binding)
        if refusal is not None:
            return refusal
    if capability not in binding.capabilities:
        return CapabilityUnavailable(capability)
    return binding


def register(bindings: Sequence[Binding], binding: Binding) -> Refusal | None:
    invalid = selection_validate(binding.selection, binding.backend)
    if invalid is not None:
        return invalid
    if any(
        capability_backend(capability) != binding.backend
        for capability in binding.capabilities
    ):
        return InvalidConfiguration(binding.backend)
    if any(
        other.backend == binding.backend
        and other.selection == binding.selection
        for other in bindings
    ):
        return DuplicateBackend(binding.backend, binding.selection.adapter)
    return None


def requested(args: Sequence[str]) -> str | None:
    match args:
        case ["project", "capabilities", project]:
            return project
        case _:
            return None


def _outcome(available: Availability, tracker_error: str | None) -> str:
    if (
        tracker_error is not None
        and capability_backend(available.capability) is Backend.ISSUE_TRACKER
    ):
        return tracker_error
    if available.refusal is None:
        return "available"
    return refusal_label(available.refusal)


def report(
    name: str, capabilities: Sequence[Availability], tracker_error: str | None
) -> str:
    lines = (
        f"  {available.capability.value}: {_outcome(available, tracker_error)}\n"
        for available in capabilities
    )
    return f"{name}\n" + "".join(lines)


def _with_host_data(
    args: Sequence[str], wanted: str
) -> tuple[str, str | None] | None:
    match args:
        case ["project", command, project, *extra] if command == wanted:
            match extra:
                case []:
                    return project, None
                case [directory]:
                    return project, directory
                case _:
                    return None
        case _:
            return None


def access_requested(args: Sequence[str]) -> tuple[str, str | None] | None:
    return _with_host_data(args, "access")


def board_requested(args: Sequence[str]) -> tuple[str, str | None] | None:
    return _with_host_data(args, "board")
