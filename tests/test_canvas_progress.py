from ordered import FrozenList

from home.core.canvas.progress import (
    CountBar,
    Counted,
    OverTotal,
    Progress,
    Stretch,
    StretchesBar,
)


def _count(done: int, total: int) -> Progress:
    return Progress(
        label="Build", bar=CountBar(count=Counted(done=done, total=total))
    )


def _stretches(*stretches: Stretch) -> Progress:
    return Progress(
        label="Build", bar=StretchesBar(stretches=FrozenList(stretches))
    )


def test_a_count_within_its_total_passes() -> None:
    assert _count(2, 2).check() is None
    assert _count(0, 0).check() is None


def test_a_count_over_its_total_is_refused_naming_the_progress() -> None:
    refused = _count(3, 2).check()
    assert refused == OverTotal("Build", 3, 2)
    assert (
        str(refused) == "`Build` has 3 done of 2: make `done` at most `total`"
    )


def test_the_first_stretch_over_its_total_is_refused_naming_the_stretch() -> (
    None
):
    progress = _stretches(
        Stretch(label="a", done=1, total=1),
        Stretch(label="b", done=2, total=1),
        Stretch(label="c", done=9, total=1),
    )
    assert progress.check() == OverTotal("b", 2, 1)
    assert _stretches(Stretch(label="a", done=1, total=1)).check() is None


def test_a_count_is_drawn_as_ten_cells() -> None:
    assert _count(5, 10).markdown() == "**Build** `█████░░░░░` 5/10\n"
    assert _count(1, 3).markdown() == "**Build** `███░░░░░░░` 1/3\n"


def test_a_count_of_nothing_is_drawn_empty() -> None:
    assert _count(0, 0).markdown() == "**Build** `░░░░░░░░░░` 0/0\n"


def test_a_count_over_its_total_is_drawn_without_empty_cells() -> None:
    assert _count(20, 10).markdown() == f"**Build** `{'█' * 20}` 20/10\n"


def test_stretches_are_listed_each_with_its_bar() -> None:
    assert (
        _stretches(
            Stretch(label="a", done=10, total=10),
            Stretch(label="b", done=0, total=4),
        ).markdown()
        == "**Build**\n\n- a `██████████` 10/10\n- b `░░░░░░░░░░` 0/4\n"
    )
