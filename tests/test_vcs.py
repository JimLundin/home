import pytest

from home.core.vcs import Checkout, Distance, Upstream, described, is_level


@pytest.mark.parametrize(
    ("state", "said"),
    [
        (Checkout(None, "main"), "main"),
        (Checkout(), "HEAD (no branch)"),
        (
            Checkout(None, "main", Upstream("origin/main")),
            "main...origin/main [gone]",
        ),
        (
            Checkout(None, "main", Upstream("origin/main", Distance(0, 0))),
            "main...origin/main",
        ),
        (
            Checkout(None, "main", Upstream("origin/main", Distance(1, 0))),
            "main...origin/main [ahead 1]",
        ),
        (
            Checkout(None, "main", Upstream("origin/main", Distance(0, 2))),
            "main...origin/main [behind 2]",
        ),
        (
            Checkout(None, "main", Upstream("origin/main", Distance(1, 2))),
            "main...origin/main [ahead 1, behind 2]",
        ),
    ],
)
def test_a_checkout_s_state_reads_as_git_s_short_status_branch_line(
    state: Checkout, said: str
) -> None:
    assert described(state) == said


LEVEL_UPSTREAM = Upstream("origin/main", Distance(0, 0))


@pytest.mark.parametrize(
    ("state", "level"),
    [
        (Checkout("abc", "main", LEVEL_UPSTREAM), True),
        (Checkout(None, "main", LEVEL_UPSTREAM), False),
        (Checkout("abc", "main", LEVEL_UPSTREAM, 1), False),
        (Checkout("abc", "work", LEVEL_UPSTREAM), False),
        (Checkout("abc", None, LEVEL_UPSTREAM), False),
        (Checkout("abc", "main"), False),
        (
            Checkout("abc", "main", Upstream("origin/work", Distance(0, 0))),
            False,
        ),
        (Checkout("abc", "main", Upstream("origin/main")), False),
        (
            Checkout("abc", "main", Upstream("origin/main", Distance(1, 0))),
            False,
        ),
        (
            Checkout("abc", "main", Upstream("origin/main", Distance(0, 1))),
            False,
        ),
    ],
)
def test_a_checkout_is_level_when_clean_and_even_with_origin_s_default_branch(
    state: Checkout, *, level: bool
) -> None:
    assert is_level(state, "main") is level
