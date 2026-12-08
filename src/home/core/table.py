from ordered import FrozenList

SEPARATOR = "  "


def aligned(rows: FrozenList[FrozenList[str]]) -> str:
    widths = FrozenList(
        max(map(len, column)) for column in zip(*rows, strict=True)
    )
    return "".join(
        SEPARATOR.join(
            cell.ljust(width) for cell, width in zip(row, widths, strict=True)
        ).rstrip()
        + "\n"
        for row in rows
    )
