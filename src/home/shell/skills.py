lazy from pathlib import Path

from ordered import FrozenList

from home.core import skills
from home.core.refusal import Refused
from home.shell import files

NO_USER = "no HOME or USERPROFILE to install skills in"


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


def _remove(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        path.unlink()
        return
    for entry in path.iterdir():
        _remove(entry)
    path.rmdir()


def _copy(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        into = target / entry.name
        if entry.is_dir():
            _copy(entry, into)
        else:
            _ = into.write_bytes(entry.read_bytes())
            into.chmod(entry.stat().st_mode)


def _harnessed(
    folder: Path, source: Path, offered: FrozenList[tuple[str, bool]]
) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    listing = files.text(folder / skills.LISTING)
    planned = skills.plan(
        str(folder),
        None if isinstance(listing, Refused) else listing,
        files.names(folder),
        offered,
    )
    for name in planned.remove:
        if (folder / name).exists() or (folder / name).is_symlink():
            _remove(folder / name)
    files.write(folder / skills.LISTING, planned.listing)
    for name in planned.copy:
        _copy(source / name, folder / name)
    return planned.said


def _failure(error: OSError) -> str:
    match error.strerror:
        case str() as reason:
            return f"{reason} (os error {error.errno})"
        case _:
            return str(error)


def install(home: Path, user: Path) -> str | Refused:
    source = home / skills.SKILLS
    offered = _offered(source)
    said: list[str] = []
    for harness in skills.HARNESSES:
        folder = user / harness
        try:
            said.append(_harnessed(folder, source, offered))
        except OSError as error:
            return Refused(f"{folder}: {_failure(error)}")
    return "".join(said)
