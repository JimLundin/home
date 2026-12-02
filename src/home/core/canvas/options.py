from dataclasses import dataclass
from typing import Annotated, override

from pydantic import BaseModel, Field

lazy from home.core.canvas.wire import Listed


class Choice(BaseModel, frozen=True, extra="forbid"):
    label: str
    gets: str
    costs: str


@dataclass(frozen=True, slots=True)
class TooFew:
    question: str

    @override
    def __str__(self) -> str:
        return f"`{self.question}` has fewer than two options: add the choices the pick is made from"


@dataclass(frozen=True, slots=True)
class PastLast:
    pick: int
    last: int

    @override
    def __str__(self) -> str:
        return f"`pick` is {self.pick}, past the last of {self.last + 1} options: pick one from 0 to {self.last}"


type OptionsError = TooFew | PastLast


class Options(BaseModel, frozen=True, extra="forbid"):
    question: str
    options: Listed[Choice]
    pick: Annotated[int, Field(ge=0)]
    why: str

    def check(self) -> OptionsError | None:
        last = len(self.options) - 1
        if last < 1:
            return TooFew(self.question)
        return PastLast(self.pick, last) if self.pick > last else None

    def markdown(self) -> str:
        choices = "".join(
            f"- **{choice.label}**{' (recommended)' if at == self.pick else ''}: gets {choice.gets}; costs {choice.costs}\n"
            for at, choice in enumerate(self.options)
        )
        recommended = next(
            (
                choice.label
                for at, choice in enumerate(self.options)
                if at == self.pick
            ),
            "",
        )
        return f"**{self.question}**\n\n{choices}\nRecommended **{recommended}**: {self.why}\n"
