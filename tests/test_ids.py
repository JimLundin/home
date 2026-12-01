from hypothesis import given
from hypothesis import strategies as st
from ordered import FrozenList

from home.core.ids import DIGITS, ProjectId, project_id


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
