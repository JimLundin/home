from urllib.parse import parse_qs, urlsplit

LAST = 'rel="last"'


def _page_of(target: str) -> int | None:
    url = target.strip().removeprefix("<").removesuffix(">")
    found = parse_qs(urlsplit(url).query).get("page", [])
    return next((int(text) for text in found if text.isdecimal()), None)


def last_page(link: str) -> int | None:
    pages = (
        _page_of(target)
        for target, _, relation in (
            entry.partition(";") for entry in link.split(",")
        )
        if LAST in relation.replace(" ", "")
    )
    return next((page for page in pages if page is not None), None)
