lazy from pathlib import Path

from ordered import FrozenList

from home.core.checkout import Root
from home.core.layout import HOME_FILE


def root_from(at: Path) -> Path | None:
    return next(
        (
            folder
            for folder in (at, *at.parents)
            if (folder / HOME_FILE).is_file()
        ),
        None,
    )


def home_file(root: Path) -> str:
    return (root / HOME_FILE).read_text(encoding="utf-8")


def _folders(path: Path) -> FrozenList[str]:
    try:
        return FrozenList(
            sorted(entry.name for entry in path.iterdir() if entry.is_dir())
        )
    except OSError:
        return FrozenList()


def _within(path: Path, name: str) -> FrozenList[str]:
    if name.startswith("."):
        return FrozenList((name,))
    return FrozenList((
        name,
        *(f"{name}/{inner}" for inner in _folders(path / name)),
    ))


def root(path: Path) -> Root:
    return Root(
        str(path),
        FrozenList(
            sorted(
                entry
                for name in _folders(path)
                for entry in _within(path, name)
            )
        ),
    )
