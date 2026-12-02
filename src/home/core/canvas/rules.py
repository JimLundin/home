import re
from dataclasses import dataclass
from typing import override
lazy from collections.abc import Sequence

MOST_WORDS = 8

WHITE_SPACE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"

SEPARATORS = re.compile(f"[{WHITE_SPACE}]+")


def trimmed(text: str) -> str:
    return text.strip(WHITE_SPACE)


def words(text: str) -> list[str]:
    return [word for word in SEPARATORS.split(trimmed(text)) if word]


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
            LongLabel(trimmed(label))
            for label in labels
            if len(words(label)) > MOST_WORDS
        ),
        None,
    )


def line(text: str) -> str:
    return " ".join(words(text))


def quoted(label: str) -> str:
    return f'"{line(label).replace('"', "#quot;")}"'
