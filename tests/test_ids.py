from itertools import chain, islice, repeat

from hypothesis import given
from hypothesis import strategies as st
from ordered import FrozenList

from home.core.ids import (
    DIGITS,
    DRAWS,
    ProjectId,
    Slug,
    mint,
    project_id,
    project_id_new,
    slug_new,
    slug_read,
)


def test_a_project_id_is_six_base_32_digits() -> None:
    assert project_id("a1b2c3") == ProjectId("a1b2c3")
    assert str(ProjectId("a1b2c3")) == "a1b2c3"


def test_other_lengths_and_letters_outside_the_alphabet_are_no_id() -> None:
    for text in ("", "a1b2c", "a1b2c3d", "a1b2ci", "a1b2cl", "A1B2C3"):
        assert project_id(text) is None, text


def base_32(text: str) -> FrozenList[int]:
    return FrozenList(DIGITS.index(digit) for digit in text)


@given(
    st.text(DIGITS, min_size=6, max_size=6),
    st.text(DIGITS, min_size=6, max_size=6),
)
def test_ids_order_as_their_base_32_values(one: str, other: str) -> None:
    assert (ProjectId(one) < ProjectId(other)) == (
        base_32(one) < base_32(other)
    )


def draws(given: FrozenList[int]) -> FrozenList[int]:
    last = next(iter(reversed(given)), 0)
    return FrozenList(islice(chain(given, repeat(last)), DRAWS))


def test_a_project_id_reads_back_as_it_is_written() -> None:
    minted = mint(draws(FrozenList((0x3FFF_FFFF,))), FrozenList())
    assert minted == ProjectId("zzzzzz")
    assert project_id("a1b2c3") == ProjectId("a1b2c3")


def test_a_project_id_keeps_only_30_bits() -> None:
    assert project_id_new(0xFFFF_FFFF_FFFF_FFFF) == ProjectId("zzzzzz")
    assert project_id_new(1 << 30) == ProjectId("000000")
    assert project_id_new(0) == ProjectId("000000")


def test_only_6_lower_case_base_32_digits_are_a_project_id() -> None:
    for text in (
        "01m7r5n23kp17wyfj138e0bcnf",
        "a1b2c",
        "a1b2c3d",
        "A1B2C3",
        "a1b2l3",
    ):
        assert project_id(text) is None, text


def test_minting_a_project_id_the_home_has_draws_again() -> None:
    held = FrozenList((ProjectId("000001"),))
    assert mint(draws(FrozenList((1, 2))), held) == ProjectId("000002")


def test_minting_without_a_free_draw_gives_nothing() -> None:
    held = FrozenList((ProjectId("000001"),))
    assert mint(draws(FrozenList((1,))), held) is None
    assert mint(FrozenList(), FrozenList()) is None


def test_a_slug_is_eight_base_32_digits() -> None:
    assert slug_new(0xFF_FFFF_FFFF) == Slug("zzzzzzzz")
    assert slug_new(1 << 40) == Slug("00000000")
    assert str(slug_new(1)) == "00000001"


def test_only_8_lower_case_base_32_digits_are_a_slug() -> None:
    assert slug_read("0tm7aaaa") == Slug("0tm7aaaa")
    for text in ("146", "team42/7", "0TM7AAAA", "0tm7aaa", "0tm7aaaaa"):
        assert slug_read(text) is None, text
