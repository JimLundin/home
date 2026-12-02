from dataclasses import dataclass

from ordered import FrozenList

SKILLS = "skills"

SKILL_FILE = "SKILL.md"

HARNESSES = FrozenList((".claude/skills", ".agents/skills"))

LISTING = ".home-skills"

NOT_NAMES = (".", "..")

SEPARATORS = ("/", "\\")

RUST_WHITESPACE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"


@dataclass(frozen=True, slots=True)
class Plan:
    remove: FrozenList[str]
    copy: FrozenList[str]
    listing: str
    said: str


def _is_name(name: str) -> bool:
    return (
        bool(name)
        and name not in NOT_NAMES
        and not any(separator in name for separator in SEPARATORS)
    )


def plan(
    folder: str,
    listing: str | None,
    present: FrozenList[str],
    offered: FrozenList[tuple[str, bool]],
) -> Plan:
    remove = FrozenList(
        name
        for name in (
            line.strip(RUST_WHITESPACE) for line in (listing or "").split("\n")
        )
        if _is_name(name)
    )
    skills = [name for name, skill in sorted(offered) if skill]
    copy = FrozenList(
        name for name in skills if name not in present or name in remove
    )
    skipped = FrozenList(
        name for name in skills if name in present and name not in remove
    )
    said = (
        "".join(
            f"skip {name}: {folder}/{name} was not copied from the home\n"
            for name in skipped
        )
        + f"{folder}: {len(copy)} skills from the home\n"
    )
    return Plan(remove, copy, "".join(f"{name}\n" for name in copy), said)


def due[T](
    user: T | None, head: str | None, installed: str | None
) -> tuple[T, str] | None:
    if head is None or head == installed or user is None:
        return None
    return (user, head)
