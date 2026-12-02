import pytest

from home.core.vcs import Checkout, Distance, Upstream, described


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
