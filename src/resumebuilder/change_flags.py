"""Change flags: how a Resume's frozen copies compare with the Career Record they came from.

Every included item keeps its original's wording at the time it was copied (its "source"). Comparing
the Career Record's current wording with that source tells whether the original has changed since;
comparing the Resume's own copy with the source tells whether it was reworded for this Resume.
Nothing here saves anything: the Resume changes only when a flag is accepted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from .career_record import CareerRecord
from .formatting import date_range
from .resume import PositionSource, Resume


@dataclass(frozen=True)
class ChangeFlag:
    item_id: str
    kind: Literal["Section", "Position", "Highlight", "Skill Group", "Skill"]
    status: Literal["changed", "deleted"]
    was: str  # the original's wording when it was copied
    now: str | None  # the original's wording in the Career Record today; None once deleted
    reworded: bool  # the Resume's copy differs from the original it was copied from


@dataclass
class _Tracked:
    """One included item, with what is needed to flag it and to accept its change."""

    item_id: str
    kind: str
    copy: str
    source: str
    now: str | None
    take_new_version: Callable[[], None]
    remove: Callable[[], None]
    parent_id: str | None = None

    def flag(self) -> ChangeFlag | None:
        if self.now is None:
            status = "deleted"
        elif self.now != self.source:
            status = "changed"
        else:
            return None
        return ChangeFlag(self.item_id, self.kind, status, self.source, self.now, self.copy != self.source)


def find_changes(resume: Resume, record: CareerRecord) -> list[ChangeFlag]:
    """Every included item whose Career Record original has changed or gone, in Resume order.

    Items inside a deleted item aren't flagged separately: removing the parent removes them too.
    """
    flags, deleted = [], set()
    for tracked in _track(resume, record):
        if tracked.parent_id in deleted:
            deleted.add(tracked.item_id)
            continue
        if (flag := tracked.flag()) is not None:
            flags.append(flag)
            if flag.status == "deleted":
                deleted.add(tracked.item_id)
    return flags


class NotFlagged(Exception):
    pass


class WouldDiscardRewording(Exception):
    pass


def accept_change(resume: Resume, record: CareerRecord, item_id: str, discard_rewording: bool) -> None:
    """Bring one flagged item in step with the Career Record: take the new version, or remove a deleted item.

    Refuses (WouldDiscardRewording) to overwrite a copy reworded for this Resume unless told to discard it.
    """
    tracked = next((t for t in _track(resume, record) if t.item_id == item_id), None)
    flag = tracked.flag() if tracked else None
    if flag is None:
        raise NotFlagged(item_id)
    if flag.status == "deleted":
        tracked.remove()
    elif flag.reworded and not discard_rewording:
        raise WouldDiscardRewording(item_id)
    else:
        tracked.take_new_version()


def _describe_position(title: str, organization: str, start: str, end: str | None) -> str:
    return f"{title}, {organization} ({date_range(start, end)})"


def _track(resume: Resume, record: CareerRecord) -> list[_Tracked]:
    sections = {s.id: s for s in record.sections}
    positions = {p.id: p for s in record.sections for p in s.positions}
    highlights = {h.id: h for s in record.sections for p in s.positions for h in p.highlights}
    groups = {g.id: g for g in record.skill_groups}
    skills = {k.id: k for g in record.skill_groups for k in g.skills}
    tracked: list[_Tracked] = []

    for section in resume.sections:
        original = sections.get(section.id)

        def take_section(section=section, original=original):
            section.name = section.source_name = original.name

        def remove_section(section=section):
            resume.sections.remove(section)

        tracked.append(
            _Tracked(section.id, "Section", section.name, section.source_name,
                     original.name if original else None, take_section, remove_section)
        )

        for position in section.positions:
            original_position = positions.get(position.id)

            def take_position(position=position, original=original_position):
                position.organization, position.title = original.organization, original.title
                position.start, position.end = original.start, original.end
                position.source = PositionSource(
                    organization=original.organization, title=original.title, start=original.start, end=original.end
                )  # newest-first order is restored when the Resume is next loaded

            def remove_position(section=section, position=position):
                section.positions.remove(position)
                if not section.positions:
                    resume.sections.remove(section)

            src = position.source
            tracked.append(
                _Tracked(
                    position.id, "Position",
                    _describe_position(position.title, position.organization, position.start, position.end),
                    _describe_position(src.title, src.organization, src.start, src.end),
                    _describe_position(original_position.title, original_position.organization,
                                       original_position.start, original_position.end)
                    if original_position else None,
                    take_position, remove_position, parent_id=section.id,
                )
            )

            for item in position.highlights:
                original_highlight = highlights.get(item.id)

                def take_highlight(item=item, original=original_highlight):
                    item.text = item.source_text = original.text

                def remove_highlight(position=position, item=item):
                    position.highlights.remove(item)

                tracked.append(
                    _Tracked(item.id, "Highlight", item.text, item.source_text,
                             original_highlight.text if original_highlight else None,
                             take_highlight, remove_highlight, parent_id=position.id)
                )

    for group in resume.skill_groups:
        original_group = groups.get(group.id)

        def take_group(group=group, original=original_group):
            group.name = group.source_name = original.name

        def remove_group(group=group):
            resume.skill_groups.remove(group)

        tracked.append(
            _Tracked(group.id, "Skill Group", group.name, group.source_name,
                     original_group.name if original_group else None, take_group, remove_group)
        )

        for skill in group.skills:
            original_skill = skills.get(skill.id)

            def take_skill(skill=skill, original=original_skill):
                skill.name = skill.source_name = original.name

            def remove_skill(group=group, skill=skill):
                group.skills.remove(skill)
                if not group.skills:
                    resume.skill_groups.remove(group)

            tracked.append(
                _Tracked(skill.id, "Skill", skill.name, skill.source_name,
                         original_skill.name if original_skill else None, take_skill, remove_skill,
                         parent_id=group.id)
            )

    return tracked
