from dataclasses import dataclass
from functools import reduce
from typing import override

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

EDIT_ID_DIGITS = 26

BITS_PER_DIGIT = 5

U128_BITS = 128

DIGIT_MASK = (1 << BITS_PER_DIGIT) - 1


def _digit(at: int) -> str:
    return CROCKFORD[at : at + 1]


@dataclass(frozen=True, order=True, slots=True)
class EditId:
    value: int

    @override
    def __str__(self) -> str:
        return "".join(
            _digit((self.value >> (place * BITS_PER_DIGIT)) & DIGIT_MASK)
            for place in reversed(range(EDIT_ID_DIGITS))
        )


def edit_id(text: str) -> EditId | None:
    upper = text.upper()
    if (
        not text.isascii()
        or len(upper) != EDIT_ID_DIGITS
        or not all(digit in CROCKFORD for digit in upper)
    ):
        return None
    value = reduce(
        lambda sum_, digit: (sum_ << BITS_PER_DIGIT) | CROCKFORD.index(digit),
        upper,
        0,
    )
    return None if value >> U128_BITS else EditId(value)
