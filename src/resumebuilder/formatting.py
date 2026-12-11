"""How values are shown to people, on the pages and in the generated .docx."""

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def year_month(value: str | None) -> str:
    """'2021-03' -> 'Mar 2021', '2021' -> '2021', None -> 'Present'."""
    if value is None:
        return "Present"
    year, _, month = value.partition("-")
    return f"{_MONTHS[int(month) - 1]} {year}" if month else year


def date_range(start: str, end: str | None) -> str:
    return f"{year_month(start)} – {year_month(end)}"
