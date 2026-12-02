from dataclasses import replace
from enum import Enum

import pytest
from ordered import FrozenList, FrozenOrderedDict

from home.core.ids import ProjectId
from home.core.project import Project, listed
from home.core.repos import Placed, placed
from home.core.vcs import Checkout, Distance, Probe, Upstream
from home.core.verify import (
    CheckFailed,
    Missing,
    NoLevelCheckout,
    Ran,
    Verify,
    Verifying,
    asks,
    verdict,
    verifying,
)

STANDARDS = "5d923acab7b653f45219ab8ee5feeb5b5ddd9318"

APP = "6094e296778e04d108490df49fa9a20d4b382c60"

HEAD = "1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b"

PROVEN = '{"status":"proven","missing":[],"checks":[],"suites":[]}'

ERROR = '{"status":"error","missing":[],"checks":[],"suites":[]}'

STANDARDS_OFF = "standards at /h/standards isn't clean at origin/main; fix: bring it level with origin\n"


class State(Enum):
    LEVEL = "level"
    BEHIND = "behind"
    DIRTY = "dirty"
    WORK = "work"


def checkout(state: State) -> Checkout:
    branch = "work" if state is State.WORK else "main"
    return Checkout(
        HEAD,
        branch,
        Upstream(
            f"origin/{branch}", Distance(0, 1 if state is State.BEHIND else 0)
        ),
        1 if state is State.DIRTY else 0,
    )


def project(key: str, name: str, root: str) -> Project:
    return Project(ProjectId(key), name, name, root)


def strings(*names: str) -> FrozenList[str]:
    return FrozenList(names)


def probe(path: str, root: str) -> Probe:
    return Probe(path, strings(root))


def home(profiles: FrozenList[str], *checkouts: str) -> FrozenList[Placed]:
    standards = replace(
        project("wcyv7j", "standards", STANDARDS),
        provides=strings("python", "rust"),
    )
    app = replace(project("2rr5p0", "app", APP), profiles=profiles)
    probes = FrozenList((
        *(probe(path, STANDARDS) for path in checkouts),
        probe("app", APP),
    ))
    return placed(FrozenList((standards, app)), probes)


def states(*of: tuple[str, State]) -> FrozenOrderedDict[str, Checkout | None]:
    return FrozenOrderedDict((path, checkout(state)) for path, state in of)


def defaults(*paths: str) -> FrozenOrderedDict[str, str]:
    return FrozenOrderedDict((path, "main") for path in paths)


def app_verify(profile: str) -> Verify:
    return Verify("app", profile, "1a2b3c4", "/h/app", "/h/standards")


def said(verifies: FrozenList[Verifying]) -> list[str]:
    return [
        f"run {verify}" if isinstance(verify, Verify) else str(verify)
        for verify in verifies
    ]


def test_each_profile_of_a_project_level_at_its_default_head_is_verified_from_the_standards_checkout() -> (
    None
):
    assert verifying(
        "/h",
        home(strings("python", "rust"), "standards"),
        states(("standards", State.LEVEL), ("app", State.LEVEL)),
        defaults("standards", "app"),
    ) == FrozenList((app_verify("python"), app_verify("rust")))


def test_verification_uses_declared_package_paths_or_the_checkout() -> None:
    listing = listed(f"""
[projects.wcyv7j]
name = "standards"
title = "Standards"
root = "{STANDARDS}"
profiles = ["python", "rust"]
provides = ["python", "rust"]
[projects.wcyv7j.profile_paths]
python = ["checks", "python/ordered"]
""")
    assert not listing.problems
    runs = verifying(
        "/h",
        placed(listing.projects, FrozenList((probe("standards", STANDARDS),))),
        states(("standards", State.LEVEL)),
        defaults("standards"),
    )
    assert [
        (run.profile, run.package) for run in runs if isinstance(run, Verify)
    ] == [
        ("python", "/h/standards/checks"),
        ("python", "/h/standards/python/ordered"),
        ("rust", "/h/standards"),
    ]


@pytest.mark.parametrize("state", [State.BEHIND, State.WORK, State.DIRTY])
def test_a_project_whose_checkout_is_off_its_default_head_or_changed_is_unchecked(
    state: State,
) -> None:
    assert said(
        verifying(
            "/h",
            home(strings("python"), "standards"),
            states(("standards", State.LEVEL), ("app", state)),
            defaults("standards", "app"),
        )
    ) == [
        "app: no checkout clean at origin/main, so its recorded passes go unchecked\n"
    ]


@pytest.mark.parametrize("state", [State.BEHIND, State.DIRTY])
def test_a_behind_or_dirty_standards_checkout_gives_only_its_own_line(
    state: State,
) -> None:
    assert said(
        verifying(
            "/h",
            home(strings("python", "rust"), "standards"),
            states(("standards", state), ("app", State.BEHIND)),
            defaults("standards", "app"),
        )
    ) == [STANDARDS_OFF]


def test_a_level_standards_checkout_is_used_when_the_first_one_is_not() -> None:
    assert verifying(
        "/h",
        home(strings("python"), "standards-work", "standards"),
        states(
            ("standards-work", State.BEHIND),
            ("standards", State.LEVEL),
            ("app", State.LEVEL),
        ),
        defaults("standards-work", "standards", "app"),
    ) == FrozenList((app_verify("python"),))


def test_a_profile_nobody_provides_is_told_apart_from_a_provider_not_checked_out() -> (
    None
):
    assert said(
        verifying(
            "/h",
            home(strings("cobol"), "standards"),
            states(("standards", State.LEVEL), ("app", State.LEVEL)),
            defaults("standards", "app"),
        )
    ) == ["app: nobody provides cobol, so its recorded passes go unchecked\n"]
    assert said(
        verifying(
            "/h",
            home(strings("python")),
            states(("app", State.LEVEL)),
            defaults("app"),
        )
    ) == [
        "app: standards isn't checked out here, so its python passes go unchecked\n"
    ]


def test_a_project_without_profiles_is_not_verified() -> None:
    assert not verifying(
        "/h",
        home(strings(), "standards"),
        states(("standards", State.LEVEL), ("app", State.LEVEL)),
        defaults("standards", "app"),
    )


def test_a_checkout_without_a_known_state_or_default_is_not_level() -> None:
    found = home(strings("python"), "standards")
    assert said(
        verifying(
            "/h",
            found,
            FrozenOrderedDict((("standards", None), ("app", None))),
            defaults("standards", "app"),
        )
    ) == [STANDARDS_OFF]
    assert said(
        verifying("/h", found, states(("app", State.LEVEL)), defaults())
    ) == [
        "standards at /h/standards isn't clean at origin's default branch; fix: bring it level with origin\n"
    ]


def test_a_project_off_with_no_known_default_names_origin_s_default_branch() -> (
    None
):
    assert verifying(
        "/h",
        home(strings("python"), "standards"),
        states(("standards", State.LEVEL), ("app", State.BEHIND)),
        defaults("standards"),
    ) == FrozenList((NoLevelCheckout("app", None),))


def test_a_home_directory_checkout_and_absolute_paths_join_as_the_standards_say() -> (
    None
):
    standards = replace(
        project("wcyv7j", "standards", STANDARDS),
        profiles=strings("rust"),
        provides=strings("rust"),
        profile_paths=FrozenOrderedDict((
            ("rust", strings("a", "/abs", "C:/win")),
        )),
    )
    runs = verifying(
        "/h/",
        placed(FrozenList((standards,)), FrozenList((probe(".", STANDARDS),))),
        states((".", State.LEVEL)),
        defaults("."),
    )
    assert [run.package for run in runs if isinstance(run, Verify)] == [
        "/h/a",
        "/abs",
        "C:/win",
    ]


def test_only_checkouts_of_projects_with_or_providing_profiles_are_asked_their_default() -> (
    None
):
    assert asks(home(strings("python"), "standards")) == FrozenList((
        "app",
        "standards",
    ))
    assert asks(home(strings())) == FrozenList()


def ran(exit_code: int, out: str, err: str = "") -> Ran:
    return Ran(exit_code, out.encode(), err)


def test_a_head_with_every_commit_unit_recorded_shows_no_report() -> None:
    passed = ran(0, PROVEN, "irrelevant FAIL revised summary")
    assert verdict(app_verify("python"), passed) is None


def test_missing_passes_name_checks_and_suites_once_and_suggest_the_command_to_run() -> (
    None
):
    missing = ran(
        1,
        """{"status":"missing","missing":[
            {"scope":".","unit":"purity","key":"3665a1b2c3d4e5f60718293a4b5c6d7e8f901234"},
            {"scope":".","unit":"web","key":"-"},
            {"scope":"web app","unit":"web","key":"70aa1b2c3d4e5f60718293a4b5c6d7e8f9012345"}
        ],"checks":["purity"],"suites":["web"]}""",
        "irrelevant FAIL revised summary",
    )
    reason = verdict(app_verify("python"), missing)
    assert reason == Missing(
        app_verify("python"), FrozenList(("purity", "web"))
    )
    assert str(reason) == (
        "app: no recorded `commit` pass for python at 1a2b3c4 (purity, web); "
        "fix: run `python/check.sh commit /h/app` from /h/standards\n"
    )


def test_a_verifier_error_reports_the_diagnostics() -> None:
    failed = ran(2, ERROR, "\nchecks.toml: names no pinned tool OXFMT\nmore\n")
    assert str(verdict(app_verify("rust"), failed)) == (
        "app: rust/check.sh failed on /h/app: checks.toml: names no pinned tool OXFMT\nmore\n"
    )


def test_a_verifier_error_without_diagnostics_says_it_exited_without_saying_why() -> (
    None
):
    assert verdict(app_verify("rust"), ran(2, ERROR)) == CheckFailed(
        "app", "rust", "/h/app", "it exited without saying why"
    )


def test_an_invalid_plan_reports_its_diagnostics_when_there_are_any() -> None:
    assert verdict(app_verify("rust"), ran(0, "nonsense")) == CheckFailed(
        "app", "rust", "/h/app", "invalid verification plan"
    )
    assert verdict(
        app_verify("rust"), ran(0, "nonsense", " boom \n")
    ) == CheckFailed("app", "rust", "/h/app", "invalid verification plan\nboom")


@pytest.mark.parametrize(
    ("exit_code", "out"),
    [
        (0, "format  ok    passed (recorded)"),
        (0, '["proven",[],[],[]]'),
        (
            1,
            '{"status":"missing","missing":[[".","lint","-"]],"checks":["lint"],"suites":[]}',
        ),
        (
            1,
            '{"status":"missing","missing":[{"scope":".","unit":"lint,format","key":"-"}],"checks":["lint,format"],"suites":[]}',
        ),
        (
            1,
            '{"status":"missing","missing":[{"scope":"","unit":"lint","key":"-"}],"checks":["lint"],"suites":[]}',
        ),
        (
            1,
            '{"status":"missing","missing":[{"scope":".","unit":"lint","key":"abc"}],"checks":["lint"],"suites":[]}',
        ),
        (0, '{"status":"proven","missing":[],"checks":[]}'),
        (0, f"{PROVEN} {{}}"),
        (
            0,
            '{"status":"proven","missing":[],"checks":[],"suites":[],"extra":1}',
        ),
        (0, '{"status":"missing","missing":[],"checks":[],"suites":[]}'),
        (1, PROVEN),
        (1, '{"status":"missing","missing":[],"checks":["lint"],"suites":[]}'),
        (0, '{"status":"proven","missing":[],"checks":["lint"],"suites":[]}'),
    ],
)
def test_malformed_or_inconsistent_plans_fail_verification(
    exit_code: int, out: str
) -> None:
    assert isinstance(
        verdict(app_verify("rust"), ran(exit_code, out)), CheckFailed
    )


def test_a_plan_without_an_exit_status_fails_verification() -> None:
    assert isinstance(
        verdict(app_verify("rust"), Ran(None, PROVEN.encode(), "")), CheckFailed
    )


def test_diagnostics_are_trimmed_of_white_space_only() -> None:
    assert verdict(
        app_verify("rust"), ran(0, "nonsense", "\x1fboom\x1f")
    ) == CheckFailed(
        "app", "rust", "/h/app", "invalid verification plan\n\x1fboom\x1f"
    )
    assert verdict(app_verify("rust"), ran(2, ERROR, "\x1f")) == CheckFailed(
        "app", "rust", "/h/app", "\x1f"
    )
