from enum import Enum, auto

lazy from ordered import FrozenList

from home.core.layout import HOME_FILE

HOMELESS = f"home: no home here: no folder above holds {HOME_FILE}\n"


class Local(Enum):
    STATUS = auto()
    SYNC = auto()
    SCAN = auto()
    SKILLS = auto()


def asked(arguments: FrozenList[str]) -> Local | None:
    match arguments:
        case ("repos",):
            return Local.STATUS
        case ("repos", "sync"):
            return Local.SYNC
        case ("repos", "scan"):
            return Local.SCAN
        case ("skills",):
            return Local.SKILLS
        case _:
            return None


def unported(arguments: FrozenList[str]) -> str:
    return (
        f"home: `home {' '.join(arguments)}` is not in the Python build yet; "
        "run it with the Rust build under rust/\n"
    )
