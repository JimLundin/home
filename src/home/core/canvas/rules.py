from dataclasses import dataclass
from typing import override
lazy from collections.abc import Sequence

MOST_WORDS = 8


@dataclass(frozen=True, slots=True)
class LongLabel:
    label: str

    @override
    def __str__(self) -> str:
        return f"the label `{self.label}` is over {MOST_WORDS} words: put the detail in prose"


@dataclass(frozen=True, slots=True)
class Twice:
    part: str
    id: str

    @override
    def __str__(self) -> str:
        return f"two {self.part}s are called `{self.id}`: give each {self.part} its own id"


def distinct(part: str, ids: Sequence[str]) -> Twice | None:
    return next(
        (Twice(part, name) for at, name in enumerate(ids) if name in ids[:at]),
        None,
    )


def short(labels: Sequence[str]) -> LongLabel | None:
    return next(
        (
            LongLabel(label.strip())
            for label in labels
            if len(label.split()) > MOST_WORDS
        ),
        None,
    )


def line(text: str) -> str:
    return " ".join(text.split())


def quoted(label: str) -> str:
    return f'"{line(label).replace('"', "#quot;")}"'
