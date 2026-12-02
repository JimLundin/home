from ordered import FrozenList

from home.core.canvas.options import Choice, Options, PastLast, TooFew

HERE = Choice(label="Here", gets="sync", costs="size")

THERE = Choice(label="There", gets="room", costs="a server")


def _options(pick: int, *choices: Choice) -> Options:
    return Options(
        question="Where?",
        options=FrozenList(choices),
        pick=pick,
        why="it syncs",
    )


def test_two_options_with_a_pick_among_them_pass() -> None:
    assert _options(0, HERE, THERE).check() is None
    assert _options(1, HERE, THERE).check() is None


def test_fewer_than_two_options_are_refused_naming_the_question() -> None:
    for options in (_options(0), _options(0, HERE)):
        assert options.check() == TooFew("Where?")
    assert (
        str(TooFew("Where?"))
        == "`Where?` has fewer than two options: add the choices the pick is made from"
    )


def test_a_pick_past_the_last_option_is_refused_with_the_range() -> None:
    refused = _options(3, HERE, THERE).check()
    assert refused == PastLast(pick=3, last=1)
    assert (
        str(refused)
        == "`pick` is 3, past the last of 2 options: pick one from 0 to 1"
    )


def test_options_are_marked_down_with_the_pick_recommended() -> None:
    assert (
        _options(1, HERE, THERE).markdown()
        == "**Where?**\n\n- **Here**: gets sync; costs size\n- **There** (recommended): gets room; costs a server\n\nRecommended **There**: it syncs\n"
    )


def test_a_pick_past_the_end_recommends_nothing() -> None:
    assert (
        _options(5, HERE, THERE)
        .markdown()
        .endswith("\nRecommended ****: it syncs\n")
    )
