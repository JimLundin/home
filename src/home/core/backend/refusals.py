from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from home.core.backend.kinds import Backend, Capability, CredentialRef


@dataclass(frozen=True, slots=True)
class VersionControlNotConfigured:
    pass


@dataclass(frozen=True, slots=True)
class TrackerNotConfigured:
    pass


@dataclass(frozen=True, slots=True)
class HostingNotConfigured:
    pass


@dataclass(frozen=True, slots=True)
class InvalidConfiguration:
    backend: Backend


@dataclass(frozen=True, slots=True)
class BackendUnavailable:
    backend: Backend
    adapter: str


@dataclass(frozen=True, slots=True)
class DuplicateBackend:
    backend: Backend
    adapter: str


@dataclass(frozen=True, slots=True)
class CredentialMissing:
    backend: Backend
    reference: CredentialRef | None


@dataclass(frozen=True, slots=True)
class CredentialExpired:
    backend: Backend
    reference: CredentialRef | None


@dataclass(frozen=True, slots=True)
class CapabilityUnavailable:
    capability: Capability


type Refusal = (
    VersionControlNotConfigured
    | TrackerNotConfigured
    | HostingNotConfigured
    | InvalidConfiguration
    | BackendUnavailable
    | DuplicateBackend
    | CredentialMissing
    | CredentialExpired
    | CapabilityUnavailable
)


def refusal_label(refusal: Refusal) -> str:
    match refusal:
        case VersionControlNotConfigured():
            label = "version control not configured"
        case TrackerNotConfigured():
            label = "tracker not configured"
        case HostingNotConfigured():
            label = "hosting not configured"
        case InvalidConfiguration():
            label = "invalid backend configuration"
        case BackendUnavailable(adapter=adapter):
            label = f'adapter "{adapter}" is unavailable'
        case DuplicateBackend(adapter=adapter):
            label = f'adapter "{adapter}" is already registered'
        case CredentialMissing():
            label = "host credential is missing"
        case CredentialExpired():
            label = "host credential has expired"
        case CapabilityUnavailable(capability=capability):
            label = f"{capability.value} is unavailable"
    return label
