from dataclasses import dataclass
lazy from collections.abc import Sequence

from home.core.refusal import Refused

LIST = "home issue list <project> [--offline] [--data-dir <dir>]"


@dataclass(frozen=True, slots=True)
class IssueQuery:
    project: str
    offline: bool
    data: str | None


def _argument(word: str) -> str | None:
    return word if word and not word.startswith("--") else None


def _flags(project: str, flags: Sequence[str]) -> IssueQuery | None:
    offline = False
    data: str | None = None
    rest = flags
    while rest:
        match rest:
            case ["--offline", *tail] if not offline:
                offline = True
                rest = tail
            case ["--data-dir", directory, *tail] if (
                data is None and _argument(directory) is not None
            ):
                data = directory
                rest = tail
            case _:
                return None
    return IssueQuery(project, offline, data)


def _parse(args: Sequence[str]) -> IssueQuery | None:
    match args:
        case [project, *flags] if _argument(project) is not None:
            return _flags(project, flags)
        case _:
            return None


def issue_query(args: Sequence[str]) -> IssueQuery | Refused | None:
    match args:
        case ["issue", "list", *rest]:
            parsed = _parse(rest)
            return parsed if parsed is not None else Refused(LIST)
        case _:
            return None
