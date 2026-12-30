"""How values are shown to people, on the pages and in the generated .docx."""

from collections.abc import Callable

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def position_name(position, joiner: str = ", ") -> str:
    """A Position's title and, when it has one, its organization: 'Support Engineer, Northwind Logistics'.

    Works for anything with a title and organization: a Career Record Position, a Resume's copy, or a draft.
    """
    return f"{position.title}{joiner}{position.organization}" if position.organization else position.title


def counted(n: int, noun: str) -> str:
    """A count and its noun, plural unless one: '1 Position', '2 Highlights'."""
    return f"{n} {noun}{'' if n == 1 else 's'}"


def year_month(value: str | None) -> str:
    """For the pages: '2021-03' -> 'Mar 2021', '2021' -> '2021', None -> 'Present'."""
    if value is None:
        return "Present"
    year, _, month = value.partition("-")
    return f"{_MONTHS[int(month) - 1]} {year}" if month else year


def month_slash_year(value: str | None) -> str:
    """For the .docx: '2021-03' -> '03/21', '2021' -> '2021', None -> 'Present'."""
    if value is None:
        return "Present"
    year, _, month = value.partition("-")
    return f"{month}/{year[-2:]}" if month else year


def page_date_range(start: str, end: str | None) -> str:
    """A Position's dates on the pages, such as 'Mar 2021 – Present'."""
    return _range(start, end, year_month)


def docx_date_range(start: str, end: str | None) -> str:
    """A Position's dates in the generated .docx, such as '03/21 – Present'."""
    return _range(start, end, month_slash_year)


def _range(start: str, end: str | None, format_date: Callable[[str | None], str]) -> str:
    # A Position that starts and ends in the same period shows that period once; an ongoing one never does.
    if start == end:
        return format_date(start)
    return f"{format_date(start)} – {format_date(end)}"
