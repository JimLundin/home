from dataclasses import dataclass
from typing import override

lazy from ordered import FrozenList

DIGITS = "0123456789abcdefghjkmnpqrstvwxyz"

BITS_PER_DIGIT = 5

DIGIT_MASK = (1 << BITS_PER_DIGIT) - 1

PROJECT_DIGITS = 6

SLUG_DIGITS = 8

DRAWS = 64

PROJECT_ID_SCHEMA_LENGTH = PROJECT_DIGITS

type Draws = FrozenList[int]


@dataclass(frozen=True, order=True, slots=True)
class ProjectId:
    text: str

    @override
    def __str__(self) -> str:
        return self.text


def project_id(text: str) -> ProjectId | None:
    if len(text) == PROJECT_DIGITS and all(digit in DIGITS for digit in text):
        return ProjectId(text)
    return None


@dataclass(frozen=True, order=True, slots=True)
class Slug:
    text: str

    @override
    def __str__(self) -> str:
        return self.text


MARKDOWN_TRACKER = "markdown"


@dataclass(frozen=True, order=True, slots=True)
class TrackerId:
    kind: str
    text: str

    @override
    def __str__(self) -> str:
        return self.text


def slug_tracker_id(slug: Slug) -> TrackerId:
    return TrackerId(MARKDOWN_TRACKER, slug.text)


def digit_at(at: int) -> str:
    return DIGITS[at : at + 1]


def _written(value: int, places: int) -> str:
    return "".join(
        digit_at((value >> (place * BITS_PER_DIGIT)) & DIGIT_MASK)
        for place in reversed(range(places))
    )


def _mask(places: int) -> int:
    return (1 << (places * BITS_PER_DIGIT)) - 1


def project_id_new(random: int) -> ProjectId:
    return ProjectId(_written(random & _mask(PROJECT_DIGITS), PROJECT_DIGITS))


def mint(draws: Draws, held: FrozenList[ProjectId]) -> ProjectId | None:
    return next(
        (
            minted
            for minted in (project_id_new(random) for random in draws)
            if minted not in held
        ),
        None,
    )


def slug_new(value: int) -> Slug:
    return Slug(_written(value & _mask(SLUG_DIGITS), SLUG_DIGITS))


def slug_read(text: str) -> Slug | None:
    if len(text) == SLUG_DIGITS and all(digit in DIGITS for digit in text):
        return Slug(text)
    return None
