import re
from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import override
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList
from pydantic import BaseModel, ValidationError

from home.core.repos import HOME, Placed
from home.core.vcs import Checkout, is_level

_SHORT_COMMIT = 7

_UNIT_NAME = re.compile(r"[a-z][a-z0-9-]*")

_PASS_KEY = re.compile(r"-|[0-9a-fA-F]{40}")


class _Exit(IntEnum):
    PROVEN = 0
    MISSING = 1
    ERROR = 2


_WHITE_SPACE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"

_SEPARATORS = "/\\"


@dataclass(frozen=True, slots=True)
class Verify:
    project: str
    profile: str
    commit: str
    package: str
    standards: str


@dataclass(frozen=True, slots=True)
class Ran:
    exit: int | None
    out: bytes
    err: str


def _at(default: str | None) -> str:
    return (
        f"origin/{default}"
        if default is not None
        else "origin's default branch"
    )


@dataclass(frozen=True, slots=True)
class NoLevelCheckout:
    project: str
    default: str | None

    @override
    def __str__(self) -> str:
        return f"{self.project}: no checkout clean at {_at(self.default)}, so its recorded passes go unchecked\n"


@dataclass(frozen=True, slots=True)
class NobodyProvides:
    project: str
    profile: str

    @override
    def __str__(self) -> str:
        return f"{self.project}: nobody provides {self.profile}, so its recorded passes go unchecked\n"


@dataclass(frozen=True, slots=True)
class ProviderAbsent:
    project: str
    profile: str
    provider: str

    @override
    def __str__(self) -> str:
        return f"{self.project}: {self.provider} isn't checked out here, so its {self.profile} passes go unchecked\n"


@dataclass(frozen=True, slots=True)
class ProviderOff:
    provider: str
    path: str
    default: str | None

    @override
    def __str__(self) -> str:
        return f"{self.provider} at {self.path} isn't clean at {_at(self.default)}; fix: bring it level with origin\n"


@dataclass(frozen=True, slots=True)
class Missing:
    verify: Verify
    units: FrozenList[str]

    @override
    def __str__(self) -> str:
        verify = self.verify
        return f"{verify.project}: no recorded `commit` pass for {verify.profile} at {verify.commit} ({', '.join(self.units)}); fix: run `{verify.profile}/check.sh commit {verify.package}` from {verify.standards}\n"


@dataclass(frozen=True, slots=True)
class CheckFailed:
    project: str
    profile: str
    package: str
    why: str

    @override
    def __str__(self) -> str:
        return f"{self.project}: {self.profile}/check.sh failed on {self.package}: {self.why}\n"


type Reason = (
    NoLevelCheckout
    | NobodyProvides
    | ProviderAbsent
    | ProviderOff
    | Missing
    | CheckFailed
)

type Verifying = Verify | Reason


def asks(placed: FrozenList[Placed]) -> FrozenList[str]:
    return FrozenList(
        path
        for project in placed
        if project.profiles or project.provides
        for path in project.checkouts
    )


def _joined(home: str, path: str) -> str:
    top = home.rstrip(_SEPARATORS)
    anywhere = path.startswith(("/", "\\")) or path[1:2] == ":"
    if path == HOME:
        return top
    return path if anywhere else f"{top}/{path}"


def _level(
    project: Placed,
    states: Mapping[str, Checkout | None],
    defaults: Mapping[str, str],
) -> tuple[str, str] | None:
    for path in project.checkouts:
        match (states.get(path), defaults.get(path)):
            case (Checkout(commit=str() as commit) as state, str() as default):
                if is_level(state, default):
                    return path, commit
            case _:
                pass
    return None


def _default_of(project: Placed, defaults: Mapping[str, str]) -> str | None:
    return next(
        (
            default
            for path in project.checkouts
            if (default := defaults.get(path)) is not None
        ),
        None,
    )


def _providers(
    placed: FrozenList[Placed], verified: FrozenList[Placed]
) -> FrozenList[Placed]:
    declared = FrozenList(
        profile for project in verified for profile in project.profiles
    )
    return FrozenList(
        project
        for project in placed
        if project.checkouts
        and any(name in declared for name in project.provides)
    )


def _provider(
    placed: FrozenList[Placed],
    project: str,
    profile: str,
    states: Mapping[str, Checkout | None],
    defaults: Mapping[str, str],
) -> str | Reason:
    providing = FrozenList(
        candidate for candidate in placed if profile in candidate.provides
    )
    first = next(iter(providing), None)
    if first is None:
        return NobodyProvides(project, profile)
    for candidate in providing:
        match _level(candidate, states, defaults):
            case (path, _):
                return path
            case None:
                pass
    return ProviderAbsent(project, profile, first.name)


def _profile_runs(
    project: Placed, profile: str, commit: str, checkout: str, standards: str
) -> FrozenList[Verifying]:
    paths = project.profile_paths.get(profile)
    packages = (
        FrozenList(_joined(checkout, path) for path in paths)
        if paths is not None
        else FrozenList((checkout,))
    )
    return FrozenList(
        Verify(
            project.name, profile, commit[:_SHORT_COMMIT], package, standards
        )
        for package in packages
    )


def _runs_of(
    home: str,
    project: Placed,
    profile: str,
    found: tuple[str, str],
    standards: str | Reason,
) -> FrozenList[Verifying]:
    path, commit = found
    match standards:
        case str():
            return _profile_runs(
                project,
                profile,
                commit,
                _joined(home, path),
                _joined(home, standards),
            )
        case reason:
            return FrozenList((reason,))


def _project_runs(
    home: str,
    placed: FrozenList[Placed],
    project: Placed,
    states: Mapping[str, Checkout | None],
    defaults: Mapping[str, str],
) -> FrozenList[Verifying]:
    match _level(project, states, defaults):
        case None:
            return FrozenList((
                NoLevelCheckout(project.name, _default_of(project, defaults)),
            ))
        case found:
            return FrozenList(
                run
                for profile in project.profiles
                for run in _runs_of(
                    home,
                    project,
                    profile,
                    found,
                    _provider(placed, project.name, profile, states, defaults),
                )
            )


def verifying(
    home: str,
    placed: FrozenList[Placed],
    states: Mapping[str, Checkout | None],
    defaults: Mapping[str, str],
) -> FrozenList[Verifying]:
    verified = FrozenList(
        project for project in placed if project.profiles and project.checkouts
    )
    off = FrozenList(
        ProviderOff(
            provider.name,
            _joined(home, next(iter(provider.checkouts), HOME)),
            _default_of(provider, defaults),
        )
        for provider in _providers(placed, verified)
        if _level(provider, states, defaults) is None
    )
    if off:
        return FrozenList(off)
    return FrozenList(
        run
        for project in verified
        for run in _project_runs(home, placed, project, states, defaults)
    )


class _PlanStatus(Enum):
    PROVEN = "proven"
    MISSING = "missing"
    ERROR = "error"


class _MissingPass(BaseModel, frozen=True, extra="forbid"):
    scope: str
    unit: str
    key: str


class _Plan(BaseModel, frozen=True, extra="forbid"):
    status: _PlanStatus
    missing: Sequence[_MissingPass]
    checks: Sequence[str]
    suites: Sequence[str]


def _valid(missing: _MissingPass) -> bool:
    return (
        bool(missing.scope)
        and _UNIT_NAME.fullmatch(missing.unit) is not None
        and _PASS_KEY.fullmatch(missing.key) is not None
    )


def _missing_agrees(plan: _Plan) -> bool:
    selected = sorted(dict.fromkeys([*plan.checks, *plan.suites]))
    units = sorted(dict.fromkeys(found.unit for found in plan.missing))
    return (
        bool(units)
        and selected == units
        and all(_valid(found) for found in plan.missing)
    )


def _agrees_with(plan: _Plan, exit_code: int | None) -> bool:
    match (plan.status, exit_code):
        case (_PlanStatus.PROVEN, _Exit.PROVEN) | (
            _PlanStatus.ERROR,
            _Exit.ERROR,
        ):
            return not (plan.missing or plan.checks or plan.suites)
        case (_PlanStatus.MISSING, _Exit.MISSING):
            return _missing_agrees(plan)
        case _:
            return False


def _plan(ran: Ran) -> _Plan | None:
    try:
        plan = _Plan.model_validate_json(ran.out, strict=True)
    except ValidationError:
        return None
    return plan if _agrees_with(plan, ran.exit) else None


def _failure(plan: _Plan | None, diagnostic: str) -> str:
    match (plan, diagnostic):
        case (_Plan(), ""):
            return "it exited without saying why"
        case (_Plan(), _):
            return diagnostic
        case (None, ""):
            return "invalid verification plan"
        case _:
            return f"invalid verification plan\n{diagnostic}"


def verdict(verify: Verify, ran: Ran) -> Reason | None:
    plan = _plan(ran)
    match plan:
        case _Plan(status=_PlanStatus.PROVEN):
            return None
        case _Plan(status=_PlanStatus.MISSING, missing=missing):
            return Missing(
                verify,
                FrozenList(dict.fromkeys(found.unit for found in missing)),
            )
        case _:
            return CheckFailed(
                verify.project,
                verify.profile,
                verify.package,
                _failure(plan, ran.err.strip(_WHITE_SPACE)),
            )
