from ordered import FrozenList

from home.core.checkout import Root, candidates, is_checkout
from home.core.ids import ProjectId
from home.core.project import Project
from home.core.vcs import Probe
from tests.helpers import OTHER, ROOT


def test_candidates_are_the_known_paths_then_each_root_s_open_folders() -> None:
    root = Root(
        "/home/me/",
        FrozenList((
            ".git",
            "Archives",
            "Archives/gone",
            "_old",
            "_old/two",
            "apps",
            "apps/.cache",
            "apps/one",
            "known",
        )),
    )
    assert candidates(
        FrozenList((root,)), FrozenList(("/home/me", "/home/me/known"))
    ) == FrozenList((
        "/home/me",
        "/home/me/known",
        "/home/me/apps",
        "/home/me/apps/one",
    ))


def test_a_checkout_shares_the_project_s_root_and_remote() -> None:
    project = Project(
        ProjectId("a00000"), "a", "A", ROOT, "https://example.com/a.git"
    )
    local = Project(ProjectId("b00000"), "b", "B", ROOT)
    same = Probe("a", FrozenList((OTHER, ROOT)), "git@example.com:a")
    assert is_checkout(project, same)
    assert not is_checkout(local, same)
    assert is_checkout(local, Probe("b", FrozenList((ROOT,))))
    assert not is_checkout(project, Probe("b", FrozenList((ROOT,))))
    assert not is_checkout(
        project, Probe("a", FrozenList((OTHER,)), "git@example.com:a")
    )
