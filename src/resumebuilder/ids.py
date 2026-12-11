"""Handing out readable IDs for new Career Record items, never reusing one already taken."""

from __future__ import annotations

import re
from collections.abc import Iterable


class Ids:
    """Hands out IDs that are unique across a whole Career Record, as it requires."""

    def __init__(self, taken: Iterable[str] = ()) -> None:
        self.used: set[str] = set(taken)

    def take(self, item_id: str) -> str:
        self.used.add(item_id)
        return item_id

    def new(self, name: str, prefix: str) -> str:
        base = prefix + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "item")
        candidate, n = base, 2
        while candidate in self.used:
            candidate, n = f"{base}-{n}", n + 1
        return self.take(candidate)
