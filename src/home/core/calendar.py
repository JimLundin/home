FEBRUARY = 2

MARCH_BASED_YEAR_END = 10


def civil(days: int) -> tuple[int, int, int]:
    z = days + 719_468
    era = z // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + 3 if mp < MARCH_BASED_YEAR_END else mp - 9
    year = yoe + era * 400 + int(month <= FEBRUARY)
    return year, month, day
