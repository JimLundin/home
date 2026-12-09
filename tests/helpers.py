lazy from pathlib import Path

import pygit2
from ordered import FrozenList

from home.core.issue.model import Issue, Texts

ROOT = "fc27e50efb661d7ef4a45d3edbe0234ff0a6fbd5"

OTHER = "d2cef7849f3ce7cc16f17979e0acb8c21d9aed2a"

REMOTE = "https://example.test/owner/work.git"

TRACKING = '[branch "main"]\n\tremote = origin\n\tmerge = refs/heads/main\n'

NO_PARENTS: FrozenList[pygit2.Oid] = FrozenList()


def commit(
    repo: pygit2.Repository,
    reference: str,
    message: str,
    parents: FrozenList[pygit2.Oid] = NO_PARENTS,
) -> pygit2.Oid:
    repo.index.add_all()
    repo.index.write()
    author = pygit2.Signature("Home", "home@example.test")
    return repo.create_commit(
        reference, author, author, message, repo.index.write_tree(), [*parents]
    )


def repository(at: Path) -> tuple[pygit2.Repository, pygit2.Oid]:
    (at / "inner").mkdir(parents=True)
    _ = (at / "README.md").write_text("")
    _ = (at / "inner" / "kept").write_text("")
    repo = pygit2.init_repository(str(at), initial_head="main")
    return repo, commit(repo, "HEAD", "first")


def tracking(at: Path) -> tuple[pygit2.Repository, pygit2.Oid]:
    repo, first = repository(at)
    _ = repo.remotes.create("origin", REMOTE)
    _ = repo.references.create("refs/remotes/origin/main", first)
    with (at / ".git" / "config").open("a") as config:
        _ = config.write(TRACKING)
    return repo, first


def project_table(key: str, name: str, root: str, remote: str = "") -> str:
    origin = f'remote = "{remote}"\n' if remote else ""
    return (
        f'\n[projects.{key}]\nname = "{name}"\ntitle = "{name.title()}"\n'
        f'{origin}root = "{root}"\n'
    )


def issue_texts(issue: Issue, name: str) -> FrozenList[str]:
    match issue.fields.get(name):
        case Texts(values):
            return values
        case _:
            return FrozenList()


def no_pause(seconds: float) -> None:
    assert seconds > 0
