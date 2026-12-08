from concurrent.futures import ThreadPoolExecutor
lazy from collections.abc import Callable, Iterable

from ordered import FrozenList

WORKERS = 8


def each[T, R](work: Callable[[T], R], items: Iterable[T]) -> FrozenList[R]:
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return FrozenList(pool.map(work, items))
