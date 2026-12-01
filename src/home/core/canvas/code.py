from pydantic import BaseModel, Field

lazy from home.core.canvas.wire import U32


def _is_none(value: object) -> bool:
    return value is None


class CodeRef(BaseModel, frozen=True, extra="forbid"):
    path: str
    lines: tuple[U32, U32] | None = Field(default=None, exclude_if=_is_none)
    commit: str | None = Field(default=None, exclude_if=_is_none)

    def link(self) -> str:
        match self.lines:
            case None:
                shown, anchor = "", ""
            case (first, last) if first == last:
                shown, anchor = f":{first}", f"#L{first}"
            case (first, last):
                shown, anchor = f":{first}-{last}", f"#L{first}-L{last}"
        at = f" at {self.commit}" if self.commit is not None else ""
        return f"[{self.path}{shown}{at}]({self.path}{anchor})"
