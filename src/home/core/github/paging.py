from urllib.parse import parse_qs, urlsplit

LAST = 'rel="last"'

NEXT = 'rel="next"'


def _parameter(target: str, name: str) -> str | None:
    url = target.strip().removeprefix("<").removesuffix(">")
    return next(iter(parse_qs(urlsplit(url).query).get(name, [])), None)


def _related(link: str, relation: str, name: str) -> str | None:
    found = (
        _parameter(target, name)
        for target, _, related in (
            entry.partition(";") for entry in link.split(",")
        )
        if relation in related.replace(" ", "")
    )
    return next((each for each in found if each is not None), None)


def last_page(link: str) -> int | None:
    page = _related(link, LAST, "page")
    return int(page) if page is not None and page.isdecimal() else None


def next_after(link: str) -> str | None:
    return _related(link, NEXT, "after")
