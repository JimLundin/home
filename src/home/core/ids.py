from dataclasses import dataclass
from typing import override

DIGITS = "0123456789abcdefghjkmnpqrstvwxyz"

PROJECT_DIGITS = 6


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
