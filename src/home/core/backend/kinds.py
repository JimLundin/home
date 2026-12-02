from dataclasses import dataclass
from enum import Enum


class Backend(Enum):
    VERSION_CONTROL = "VersionControl"
    ISSUE_TRACKER = "IssueTracker"
    REPOSITORY_HOSTING = "RepositoryHosting"


class Capability(Enum):
    PREPARE_WORKSPACE = "prepare workspace"
    CAPTURE_SNAPSHOT = "capture snapshot"
    INSTALL_SNAPSHOT = "install snapshot"
    COMPARE_SNAPSHOTS = "compare snapshots"
    INTEGRATE_SESSION = "integrate session"
    PRESERVE_WORKSPACE = "preserve workspace"
    READ_ISSUES = "read issues"
    WRITE_ISSUES = "write issues"
    READ_STATUSES = "read statuses"
    READ_CHECKS = "read checks"
    READ_WORKFLOWS = "read workflows"


class CredentialState(Enum):
    NOT_REQUIRED = "NotRequired"
    AVAILABLE = "Available"
    MISSING = "Missing"
    EXPIRED = "Expired"


@dataclass(frozen=True, slots=True)
class CredentialRef:
    value: str
