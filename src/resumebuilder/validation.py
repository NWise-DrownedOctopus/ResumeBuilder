"""Shared building blocks for the JSON files: strict models and plain-language error messages."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# Text that may be empty, with surrounding spaces dropped, so "  " counts as empty.
Text = Annotated[str, StringConstraints(strip_whitespace=True)]
# A month ("2021-06") or just a year ("2021").
YearMonth = Annotated[str, StringConstraints(pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$")]


def has_month(year_month: str) -> bool:
    """Whether a YearMonth names a month ("2021-06"), not just a year ("2021")."""
    return "-" in year_month


class Strict(BaseModel):
    # Unknown fields are errors, so a typo in hand-edited JSON is reported, not ignored.
    model_config = ConfigDict(extra="forbid")


def explain_errors(raw: Any, exc: ValidationError, root: str) -> list[str]:
    """Turn a validation failure into one plain-language message per problem, naming the item."""
    return [_explain(raw, error, root) for error in exc.errors()]


_FIELD_NAMES = {
    "schema_version": "schema version",
    "contact": "contact details",
    "summary": "Summary",
    "job_posting": "Job Posting",
    "sections": "list of Sections",
    "positions": "list of Positions",
    "highlights": "list of Highlights",
    "skill_groups": "list of Skill Groups",
    "skills": "list of Skills",
    "links": "list of links",
    "start": "start date",
    "end": "end date",
    "tech_stack": "tech stack",
    "id": "ID",
    "url": "URL",
    "source": "original",
    "source_text": "original text",
    "source_name": "original name",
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


def _explain(raw: Any, error: dict, root: str) -> str:
    loc = tuple(error["loc"])
    kind = error["type"]
    if kind == "extra_forbidden":
        where, fields = _where(raw, loc[:-1])
        prefix = " › ".join(p for p in [where, *fields] if p) or root
        return f'{prefix}: has an unknown field "{loc[-1]}" (check its spelling)'
    where, fields = _where(raw, loc)
    problem = _PROBLEMS.get(kind) or error["msg"][:1].lower() + error["msg"][1:]
    if fields:
        field = " ".join(_FIELD_NAMES.get(f, f) for f in fields)
        return f"{where or root}: {field} {problem}"
    return f"{where or root} {problem}"


def field_problems(exc: ValidationError) -> list[tuple[tuple, str]]:
    """Each problem with one item, for showing beside its field in a form: (location, message).

    The message names the field, such as "URL must not be empty".
    """
    found = []
    for error in exc.errors():
        loc = tuple(error["loc"])
        field = next((part for part in reversed(loc) if isinstance(part, str)), "")
        name = _FIELD_NAMES.get(field, field.replace("_", " "))
        problem = _PROBLEMS.get(error["type"]) or error["msg"][:1].lower() + error["msg"][1:]
        found.append((loc, f"{name[:1].upper()}{name[1:]} {problem}"))
    return found
