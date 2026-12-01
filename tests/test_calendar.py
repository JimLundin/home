from home.core.calendar import civil


def leap(year: int) -> bool:
    return (year % 4 == 0 and year % 100 != 0) or year % 400 == 0


def days_in(year: int, month: int) -> int:
    match month:
        case 2 if leap(year):
            return 29
        case 2:
            return 28
        case 4 | 6 | 9 | 11:
            return 30
        case _:
            return 31


def test_each_day_is_the_date_after_the_one_before() -> None:
    year, month, day = 1970, 1, 1
    for days in range(200_000):
        assert civil(days) == (year, month, day), days
        if day < days_in(year, month):
            day += 1
        elif month < 12:
            month, day = month + 1, 1
        else:
            year, month, day = year + 1, 1, 1
