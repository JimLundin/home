lazy from pathlib import Path

from ordered import FrozenList

from home.core import skills
from home.core.refusal import Refused
from home.shell import files

NO_USER = "no HOME or USERPROFILE to install skills in"

NOT_COPYABLE = (
    "the source path is neither a regular file nor a symlink to a regular file"
)


def _listing(folder: Path) -> str | None:
    try:
        return (folder / skills.LISTING).read_bytes().decode("utf-8")
    except OSError, UnicodeDecodeError:
        return None


def _display(user: str, harness: str) -> str:
    return (
        f"{user}{harness}"
        if not user or user.endswith("/")
        else f"{user}/{harness}"
    )


def _offered(source: Path) -> FrozenList[tuple[str, bool]]:
    try:
        folders = sorted(
            entry.name for entry in source.iterdir() if entry.is_dir()
        )
    except OSError:
        folders = []
    return FrozenList(
        (name, (source / name / skills.SKILL_FILE).is_file())
        for name in folders
    )


def _clear(path: Path) -> None:
    for entry in path.iterdir():
        if entry.is_dir(follow_symlinks=False):
            _clear(entry)
            entry.rmdir()
        else:
            entry.unlink()


def _remove(path: Path) -> None:
    if path.is_symlink():
        path.unlink()
        return
    _clear(path)
    path.rmdir()


def _copy(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        into = target / entry.name
        if entry.is_dir(follow_symlinks=False):
            _copy(entry, into)
        elif not entry.is_file():
            raise OSError(NOT_COPYABLE)
        else:
            _ = into.write_bytes(entry.read_bytes())
            into.chmod(entry.stat().st_mode)


def _harnessed(
    shown: str, source: Path, offered: FrozenList[tuple[str, bool]]
) -> str:
    folder = Path(shown)
    folder.mkdir(parents=True, exist_ok=True)
    planned = skills.plan(shown, _listing(folder), files.names(folder), offered)
    for name in planned.remove:
        if (folder / name).exists():
            _remove(folder / name)
    _ = (folder / skills.LISTING).write_bytes(planned.listing.encode("utf-8"))
    for name in planned.copy:
        _copy(source / name, folder / name)
    return planned.said


def _failure(error: OSError) -> str:
    match error.strerror:
        case str() as reason:
            return f"{reason} (os error {error.errno})"
        case _:
            return str(error)


def install(home: Path, user: str) -> str | Refused:
    source = home / skills.SKILLS
    offered = _offered(source)
    said: list[str] = []
    for harness in skills.HARNESSES:
        shown = _display(user, harness)
        try:
            said.append(_harnessed(shown, source, offered))
        except OSError as error:
            return Refused(f"{shown}: {_failure(error)}")
    return "".join(said)
