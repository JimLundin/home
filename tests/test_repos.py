from ordered import FrozenList, FrozenOrderedDict

from home.core.ids import ProjectId
from home.core.project import Project
from home.core.repos import (
    Clone,
    Fetch,
    Placed,
    checkouts,
    local,
    placed,
    report,
    sync,
    warnings,
)
from home.core.vcs import Checkout, Distance, Probe, Upstream
from tests.helpers import OTHER, ROOT


def project(
    key: str, name: str, root: str, remote: str | None = None
) -> Project:
    return Project(ProjectId(key), name, name, root, remote)


def repository(path: str, root: str, remote: str | None = None) -> Probe:
    return Probe(path, FrozenList((root,)), remote)


def test_a_repository_is_named_by_its_path_from_the_home() -> None:
    found = FrozenList(
        repository(path, ROOT)
        for path in (
            "/home/me/projects",
            "/home/me/projects/apps/x",
            "/home/me/projects\\apps\\y",
            "/home/me/projects-old",
            "/srv/y",
        )
    )
    assert [probe.path for probe in local("/home/me/projects/", found)] == [
        ".",
        "apps/x",
        "apps\\y",
        "/home/me/projects-old",
        "/srv/y",
    ]
    assert local("/", FrozenList((repository("/srv/y", ROOT),))) == FrozenList((
        repository("srv/y", ROOT),
    ))


def test_a_checkout_has_the_project_s_root_and_its_remote_in_any_form() -> None:
    projects = FrozenList((
        project("s0p000", "sop", OTHER),
        project(
            "cnd000",
            "conductor",
            ROOT,
            "https://github.com/JimLundin/conductor.git",
        ),
    ))
    probes = FrozenList((
        repository(
            "apps/conductor", ROOT, "git@GitHub.com:JimLundin/conductor"
        ),
        repository("fork", ROOT, "https://github.com/someone/conductor"),
        repository("sop", OTHER),
        repository("unrelated", OTHER, "https://example.com/x.git"),
    ))
    found = placed(projects, probes)
    assert found == FrozenList((
        Placed(
            "conductor",
            "https://github.com/JimLundin/conductor.git",
            FrozenList(("apps/conductor",)),
        ),
        Placed("sop", None, FrozenList(("sop",))),
    ))
    assert checkouts(found) == FrozenList(("apps/conductor", "sop"))


def test_the_report_gives_each_checkout_s_branch_and_changes_by_name() -> None:
    projects = FrozenList((
        project("zeta00", "zeta", OTHER),
        project("a1fa00", "alpha", ROOT),
        project("m1d000", "mid", ROOT),
    ))
    found = placed(
        projects,
        FrozenList((repository("alpha", ROOT), repository("clean", ROOT))),
    )
    ahead = Checkout(None, "main", Upstream("origin/main", Distance(1, 0)), 2)
    states: FrozenOrderedDict[str, Checkout | None] = FrozenOrderedDict((
        ("alpha", ahead),
        ("clean", Checkout(None, "main")),
    ))
    assert report(found, states) == (
        "alpha                  alpha: main...origin/main [ahead 1]  [2 changed]\n"
        "alpha                  clean: main\n"
        "mid                    alpha: main...origin/main [ahead 1]  [2 changed]\n"
        "mid                    clean: main\n"
        "zeta                   not checked out here\n"
    )
    assert report(found, FrozenOrderedDict((("alpha", None),))) == (
        "alpha                  alpha: git status failed\n"
        "alpha                  clean: git status failed\n"
        "mid                    alpha: git status failed\n"
        "mid                    clean: git status failed\n"
        "zeta                   not checked out here\n"
    )


def test_sync_clones_each_project_with_a_remote_and_no_checkout() -> None:
    projects = FrozenList((
        project("a00000", "a", ROOT, "https://example.com/a.git"),
        project("b00000", "b", OTHER, "https://example.com/b.git"),
        project("s0p000", "sop", OTHER),
    ))
    found = placed(
        projects, FrozenList((repository("a", ROOT, "https://example.com/a"),))
    )
    assert sync(found) == FrozenList((
        Fetch(
            "clone https://example.com/b.git into b\n",
            Clone("https://example.com/b.git", "b"),
        ),
        Fetch("skip sop: local only, no remote\n"),
    ))


def test_each_listing_problem_is_a_warning_line() -> None:
    assert warnings(FrozenList(("one", "two"))) == "home: one\nhome: two\n"
    assert not warnings(FrozenList())
