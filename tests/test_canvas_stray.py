from ordered import FrozenList

from home.core.canvas.stray import Held, Stray, StrayReason


def test_a_held_set_starts_empty() -> None:
    held: Held[str] = Held()
    assert held.canvases == FrozenList()
    assert held.strays == FrozenList()


def test_each_stray_reason_says_how_to_fix_the_place() -> None:
    assert [str(reason) for reason in StrayReason] == [
        "isn't a canvas: name it in lowercase words joined by `-`, or move it out of the issue",
        "holds a canvas marker but no canvas data: put the canvas again, or delete the comment",
        "holds a canvas an earlier comment already holds: delete it",
    ]


def test_a_held_set_keeps_its_canvases_and_strays() -> None:
    stray = Stray("x", StrayReason.UNNAMED)
    held = Held(FrozenList(("a",)), FrozenList((stray,)))
    assert held.strays == FrozenList((stray,))
    assert held.canvases == FrozenList(("a",))
