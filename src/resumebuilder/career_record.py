"""The Career Record: its shape, and validation that reports problems in plain language."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# A month ("2021-06") or just a year ("2021").
YearMonth = Annotated[str, StringConstraints(pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$")]


class _Strict(BaseModel):
    # Unknown fields are errors, so a typo in hand-edited JSON is reported, not ignored.
    model_config = ConfigDict(extra="forbid")


class Link(_Strict):
    label: str = ""
    url: NonEmpty


class Contact(_Strict):
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[Link] = Field(default_factory=list)


class Highlight(_Strict):
    id: NonEmpty
    text: NonEmpty


class Position(_Strict):
    id: NonEmpty
    organization: NonEmpty
    title: NonEmpty
    start: YearMonth
    end: YearMonth | None = None  # None means "present"
    highlights: list[Highlight] = Field(default_factory=list)


class Section(_Strict):
    id: NonEmpty
    name: NonEmpty
    positions: list[Position] = Field(default_factory=list)


class Skill(_Strict):
    id: NonEmpty
    name: NonEmpty


class SkillGroup(_Strict):
    id: NonEmpty
    name: NonEmpty
    skills: list[Skill] = Field(default_factory=list)


class CareerRecord(_Strict):
    schema_version: Literal[1] = 1
    contact: Contact = Field(default_factory=Contact)
    summary: str = ""
    sections: list[Section]
    skill_groups: list[SkillGroup] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return (
            not any(section.positions for section in self.sections)
            and not self.skill_groups
            and not self.summary.strip()
            and not self.contact.name.strip()
        )


def empty_career_record() -> CareerRecord:
    return CareerRecord(
        sections=[
            Section(id="experience", name="Experience"),
            Section(id="education", name="Education"),
            Section(id="projects", name="Projects"),
        ]
    )


def validate_career_record(raw: Any) -> tuple[CareerRecord | None, list[str]]:
    """Validate parsed JSON. Returns the Career Record, or None and every problem found."""
    try:
        record = CareerRecord.model_validate(raw)
    except ValidationError as exc:
        return None, [_explain(raw, error) for error in exc.errors()]
    problems = _check_ids(record) + _check_dates(record)
    return (None, problems) if problems else (record, [])


# --- Plain-language messages -------------------------------------------------

_FIELD_NAMES = {
    "schema_version": "schema version",
    "contact": "contact details",
    "summary": "Summary",
    "sections": "list of Sections",
    "positions": "list of Positions",
    "highlights": "list of Highlights",
    "skill_groups": "list of Skill Groups",
    "skills": "list of Skills",
    "links": "list of links",
    "start": "start date",
    "end": "end date",
    "id": "ID",
    "url": "URL",
}

_PROBLEMS = {
    "missing": "is missing",
    "string_type": "must be text",
    "string_too_short": "must not be empty",
    "string_pattern_mismatch": "must be a year like 2021 or a month like 2021-06",
    "list_type": "must be a list (in square brackets)",
    "model_type": "must be an object (in curly braces)",
    "model_attributes_type": "must be an object (in curly braces)",
    "dict_type": "must be an object (in curly braces)",
    "literal_error": "must be 1",
}


def _item_label(collection: str, index: int, item: Any) -> str:
    data = item if isinstance(item, dict) else {}
    name = _text(data.get("name"))
    match collection:
        case "sections":
            return f'Section "{name}"' if name else f"Section {index + 1}"
        case "positions":
            title, org = _text(data.get("title")), _text(data.get("organization"))
            if title and org:
                return f'Position "{title} at {org}"'
            return f'Position "{title or org}"' if title or org else f"Position {index + 1}"
        case "highlights":
            return f"Highlight {index + 1}"
        case "skill_groups":
            return f'Skill Group "{name}"' if name else f"Skill Group {index + 1}"
        case "skills":
            return f'Skill "{name}"' if name else f"Skill {index + 1}"
        case "links":
            return f"Link {index + 1}"
    return f"{collection} item {index + 1}"


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _where(raw: Any, loc: tuple) -> tuple[str, list[str]]:
    """Turn an error location into a readable path of items, plus any trailing field names."""
    parts: list[str] = []
    node = raw
    i = 0
    while i < len(loc):
        key = loc[i]
        nxt = loc[i + 1] if i + 1 < len(loc) else None
        if isinstance(key, str) and isinstance(nxt, int):
            items = node.get(key) if isinstance(node, dict) else None
            item = items[nxt] if isinstance(items, list) and 0 <= nxt < len(items) else None
            parts.append(_item_label(key, nxt, item))
            node, i = item, i + 2
        elif key == "contact" and i + 1 < len(loc):
            parts.append("Contact details")
            node, i = node.get("contact") if isinstance(node, dict) else None, i + 1
        else:
            return " › ".join(parts), [str(k) for k in loc[i:]]
    return " › ".join(parts), []


def _explain(raw: Any, error: dict) -> str:
    loc = tuple(error["loc"])
    kind = error["type"]
    if kind == "extra_forbidden":
        where, fields = _where(raw, loc[:-1])
        prefix = " › ".join(p for p in [where, *fields] if p) or "Career Record"
        return f'{prefix}: has an unknown field "{loc[-1]}" (check its spelling)'
    where, fields = _where(raw, loc)
    problem = _PROBLEMS.get(kind) or error["msg"][:1].lower() + error["msg"][1:]
    if fields:
        field = " ".join(_FIELD_NAMES.get(f, f) for f in fields)
        return f"{where or 'Career Record'}: {field} {problem}"
    return f"{where or 'Career Record'} {problem}"


# --- Checks that span more than one field ------------------------------------


def _labelled_ids(record: CareerRecord):
    for section in record.sections:
        section_label = f'Section "{section.name}"'
        yield section.id, section_label
        for position in section.positions:
            position_label = f'{section_label} › Position "{position.title} at {position.organization}"'
            yield position.id, position_label
            for n, highlight in enumerate(position.highlights, start=1):
                yield highlight.id, f"{position_label} › Highlight {n}"
    for group in record.skill_groups:
        group_label = f'Skill Group "{group.name}"'
        yield group.id, group_label
        for skill in group.skills:
            yield skill.id, f'{group_label} › Skill "{skill.name}"'


def _check_ids(record: CareerRecord) -> list[str]:
    first_use: dict[str, str] = {}
    problems = []
    for item_id, label in _labelled_ids(record):
        if item_id in first_use:
            problems.append(f'ID "{item_id}" is used by both {first_use[item_id]} and {label}; every ID must be unique')
        else:
            first_use[item_id] = label
    return problems


def _month_range(value: str) -> tuple[tuple[int, int], tuple[int, int]]:
    year, _, month = value.partition("-")
    if month:
        return (int(year), int(month)), (int(year), int(month))
    return (int(year), 1), (int(year), 12)


def _check_dates(record: CareerRecord) -> list[str]:
    problems = []
    for section in record.sections:
        for position in section.positions:
            if position.end is None:
                continue
            earliest_start, _ = _month_range(position.start)
            _, latest_end = _month_range(position.end)
            if latest_end < earliest_start:
                problems.append(
                    f'Section "{section.name}" › Position "{position.title} at {position.organization}": '
                    f"end date {position.end} is before start date {position.start}"
                )
    return problems
