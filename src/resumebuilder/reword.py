"""Reword: checking the AI's suggested wording for a Highlight."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class MalformedReply(Exception):
    """The AI's reply isn't in the shape Reword asked for."""


@dataclass
class Suggestion:
    """Reword's suggested wording for a Highlight, beside the Resume's current wording."""

    highlight_id: str
    current_text: str
    suggested_text: str
    new_numbers: list[str] = field(init=False)
    """Numbers in the suggestion that the current wording doesn't have, for the user to check."""

    def __post_init__(self) -> None:
        self.new_numbers = new_numbers(self.current_text, self.suggested_text)


def parse_reply(raw: Any) -> str:
    """The suggested wording from the AI's reply, which must be {"text": "..."} with some text."""
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str) or not raw["text"].strip():
        raise MalformedReply()
    return raw["text"].strip()


def new_numbers(current: str, suggested: str) -> list[str]:
    """Numbers the suggested wording has and the current wording doesn't, in the order they appear.

    Reword may only rephrase, so a new number is a sign it added a fact. It is pointed out, not removed:
    "40%" may honestly become "40 percent", but only the user knows whether "45%" is true.
    """
    known = set(_NUMBER.findall(current))
    found = []
    for number in _NUMBER.findall(suggested):
        if number not in known and number not in found:
            found.append(number)
    return found
