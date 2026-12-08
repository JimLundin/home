from home.core.github.paging import last_page


def test_the_last_link_names_the_last_page() -> None:
    link = '<https://x/?per_page=100&page=2>; rel="next", <https://x/?per_page=100&page=41>; rel="last"'
    assert last_page(link) == 41


def test_a_link_without_a_last_page_names_none() -> None:
    assert last_page('<https://x/?page=2>; rel="next"') is None
    assert last_page("") is None


def test_a_last_link_without_a_page_number_names_none() -> None:
    assert last_page('<https://x/?page=many>; rel="last"') is None
