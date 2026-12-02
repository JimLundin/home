from ordered import FrozenList
from pydantic import BaseModel, ValidationError

from home.core.canvas.changes import (
    Change,
    ChangeGroup,
    ChangeKind,
    Changes,
    OutOfOrder,
    Tag,
    Twice,
)
from home.core.canvas.code import CodeRef
lazy from home.core.canvas.wire import Listed


class Words(BaseModel, frozen=True, extra="forbid"):
    kinds: Listed[ChangeKind]
    tags: Listed[Tag]


CHANGE = Change(code=CodeRef(path="a.py", lines=(1, 2)), note="moved")


def _group(kind: ChangeKind, *entries: Change) -> ChangeGroup:
    return ChangeGroup(kind=kind, entries=FrozenList(entries))


def _changes(*kinds: ChangeKind) -> Changes:
    return Changes(groups=FrozenList(_group(kind) for kind in kinds))


def test_a_change_group_s_kind_and_a_change_s_tag_are_written_as_their_words() -> (
    None
):
    text = '{"kinds":["core","wiring","mechanical"],"tags":["subtle","breaking","race","perf"]}'
    words = Words.model_validate_json(text, strict=True)
    assert words.kinds == FrozenList(ChangeKind)
    assert words.tags == FrozenList(Tag)
    assert words.model_dump_json() == text


def _refusal(schema: type[BaseModel], text: str) -> str | None:
    try:
        _ = schema.model_validate_json(text, strict=True)
    except ValidationError as error:
        return next(iter(error.errors())).get("msg")
    return None


def test_a_kind_that_is_not_one_of_the_words_is_refused() -> None:
    assert (
        _refusal(ChangeGroup, '{"kind":"tests","entries":[]}')
        == "unknown variant `tests`, expected one of `core`, `wiring`, `mechanical`"
    )


def test_a_tag_that_is_not_one_of_the_words_is_refused() -> None:
    assert (
        _refusal(Change, '{"code":{"path":"a"},"note":"n","tag":"slow"}')
        == "unknown variant `slow`, expected one of `subtle`, `breaking`, `race`, `perf`"
    )


def test_groups_in_order_core_wiring_mechanical_pass() -> None:
    assert (
        _changes(
            ChangeKind.CORE, ChangeKind.WIRING, ChangeKind.MECHANICAL
        ).check()
        is None
    )
    assert _changes(ChangeKind.WIRING).check() is None
    assert _changes().check() is None


def test_a_group_that_comes_twice_is_refused() -> None:
    refused = _changes(ChangeKind.CORE, ChangeKind.CORE).check()
    assert refused == Twice(ChangeKind.CORE)
    assert str(refused) == "the `core` group comes twice: merge them into one"


def test_a_group_out_of_order_is_refused() -> None:
    refused = _changes(ChangeKind.WIRING, ChangeKind.CORE).check()
    assert refused == OutOfOrder(ChangeKind.CORE, ChangeKind.WIRING)
    assert (
        str(refused)
        == "the `core` group comes after `wiring`: order the groups core, wiring, mechanical"
    )


def test_changes_are_marked_down_by_group_with_their_tags() -> None:
    tagged = Change(code=CodeRef(path="b.py"), note="raced", tag=Tag.RACE)
    changes = Changes(
        groups=FrozenList((
            _group(ChangeKind.CORE, CHANGE, tagged),
            _group(ChangeKind.MECHANICAL, CHANGE),
        ))
    )
    assert changes.markdown() == (
        "**Core**\n\n- [a.py:1-2](a.py#L1-L2): moved\n- [b.py](b.py): raced (race)\n\n"
        "**Mechanical**\n\n- [a.py:1-2](a.py#L1-L2): moved\n"
    )


def test_an_untagged_change_omits_its_tag_when_written() -> None:
    assert (
        CHANGE.model_dump_json()
        == '{"code":{"path":"a.py","lines":[1,2]},"note":"moved"}'
    )
