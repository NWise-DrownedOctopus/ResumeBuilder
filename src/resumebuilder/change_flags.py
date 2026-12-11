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
from .formatting import page_date_range, position_name
from .resume import PositionSource, position_details, Resume, ResumeSection, ResumeSkillGroup

Kind = Literal["Section", "Position", "Highlight", "Skill Group", "Skill"]
Status = Literal["changed", "deleted"]


@dataclass(frozen=True)
class ChangeFlag:
    item_id: str
    kind: Kind
    status: Status
    was: str  # the original's wording when it was copied
    now: str | None  # the original's wording in the Career Record today; None once deleted
    reworded: bool  # the Resume's copy differs from the original it was copied from

    @property
    def asks_first(self) -> bool:
        """Accepting would discard wording chosen for this Resume, so it needs confirming."""
        return self.reworded


class NotFlagged(Exception):
    pass


class WouldDiscardRewording(Exception):
    pass


def find_changes(resume: Resume, record: CareerRecord) -> list[ChangeFlag]:
    """Every included item whose Career Record original has changed or gone, in Resume order.

    Deleted items inside a deleted item aren't flagged separately: removing the parent removes them too.
    """
    flags, deleted = [], set()
    for tracked in _Tracker(resume, record).track():
        flag = tracked.flag()
        if flag is None:
            continue
        if flag.status == "deleted":
            deleted.add(tracked.item_id)
            if tracked.parent_id in deleted:
                continue
        flags.append(flag)
    return flags


def accept_change(resume: Resume, record: CareerRecord, item_id: str, discard_rewording: bool) -> None:
    """Bring one flagged item in step with the Career Record: take its current wording, or remove it if deleted.

    Refuses (WouldDiscardRewording) to lose wording chosen for this Resume unless told to discard it.
    """
    tracked = next((t for t in _Tracker(resume, record).track() if t.item_id == item_id), None)
    flag = tracked.flag() if tracked else None
    if flag is None:
        raise NotFlagged(item_id)
    if flag.asks_first and not discard_rewording:
        raise WouldDiscardRewording(item_id)
    if flag.status == "deleted":
        tracked.remove()
    else:
        tracked.take_current()


@dataclass
class _Tracked:
    """One included item, with what is needed to flag it and to accept its change."""

    item_id: str
    kind: Kind
    copy: str
    source: str
    now: str | None
    take_current: Callable[[], None]
    remove: Callable[[], None]
    parent_id: str | None = None

    def flag(self) -> ChangeFlag | None:
        if self.now is None:
            status: Status = "deleted"
        elif self.now != self.source:
            status = "changed"
        else:
            return None
        return ChangeFlag(self.item_id, self.kind, status, self.source, self.now, self.copy != self.source)


def _describe(position) -> str:
    """A Position's wording, for any object with its details (a copy, its source, or the original)."""
    words = f"{position_name(position)} ({page_date_range(position.start, position.end)})"
    if position.tech_stack:
        words += f" · {position.tech_stack}"
    if position.link:
        words += f" · {position.link.label or 'link'}: {position.link.url}"
    return words


def _named(item, original, kind: Kind, remove: Callable[[], None], parent_id: str | None = None) -> _Tracked:
    """Track an item whose wording is just its name: a Section, Skill Group or Skill."""

    def take_current():
        item.name = item.source_name = original.name

    now = original.name if original else None
    return _Tracked(item.id, kind, item.name, item.source_name, now, take_current, remove, parent_id)


class _Tracker:
    def __init__(self, resume: Resume, record: CareerRecord):
        self.resume = resume
        self.sections = {s.id: s for s in record.sections}
        self.positions = {p.id: (s, p) for s in record.sections for p in s.positions}
        self.highlights = {h.id: h for s in record.sections for p in s.positions for h in p.highlights}
        self.groups = {g.id: g for g in record.skill_groups}
        self.skills = {k.id: (g, k) for g in record.skill_groups for k in g.skills}

    def track(self) -> list[_Tracked]:
        tracked: list[_Tracked] = []
        for section in self.resume.sections:
            tracked.append(
                _named(section, self.sections.get(section.id), "Section", lambda s=section: self._remove_section(s))
            )
            for position in section.positions:
                tracked.append(self._position(section, position))
                for item in position.highlights:
                    tracked.append(self._highlight(position, item))
        for group in self.resume.skill_groups:
            tracked.append(
                _named(group, self.groups.get(group.id), "Skill Group", lambda g=group: self._remove_group(g))
            )
            for skill in group.skills:
                original = self.skills.get(skill.id, (None, None))[1]
                tracked.append(
                    _named(skill, original, "Skill", lambda g=group, k=skill: self._remove_skill(g, k), group.id)
                )
        return tracked

    def _position(self, section: ResumeSection, position) -> _Tracked:
        original = self.positions.get(position.id, (None, None))[1]

        def take_current():
            for name, value in position_details(original).items():
                setattr(position, name, value)
            # newest-first order is restored when the Resume is next loaded
            position.source = PositionSource(**position_details(original))

        def remove():
            section.positions.remove(position)
            if not section.positions:
                self.resume.sections.remove(section)

        return _Tracked(
            position.id, "Position", _describe(position), _describe(position.source),
            _describe(original) if original else None, take_current, remove, section.id,
        )

    def _highlight(self, position, item) -> _Tracked:
        original = self.highlights.get(item.id)

        def take_current():
            item.text = item.source_text = original.text

        return _Tracked(
            item.id, "Highlight", item.text, item.source_text, original.text if original else None,
            take_current, lambda: position.highlights.remove(item), position.id,
        )

    def _remove_section(self, section: ResumeSection) -> None:
        """Remove a Section, keeping any of its Positions the Career Record now has in another Section."""
        self.resume.sections.remove(section)
        for position in section.positions:
            if position.id in self.positions:
                home = self.positions[position.id][0]
                self._resume_section(home).positions.append(position)

    def _resume_section(self, original) -> ResumeSection:
        existing = next((s for s in self.resume.sections if s.id == original.id), None)
        if existing is None:
            existing = ResumeSection(id=original.id, name=original.name, source_name=original.name)
            self.resume.sections.append(existing)
        return existing

    def _remove_group(self, group: ResumeSkillGroup) -> None:
        """Remove a Skill Group, keeping any of its Skills the Career Record now has in another Skill Group."""
        self.resume.skill_groups.remove(group)
        for skill in group.skills:
            if skill.id in self.skills:
                home = self.skills[skill.id][0]
                existing = next((g for g in self.resume.skill_groups if g.id == home.id), None)
                if existing is None:
                    existing = ResumeSkillGroup(id=home.id, name=home.name, source_name=home.name)
                    self.resume.skill_groups.append(existing)
                existing.skills.append(skill)

    def _remove_skill(self, group: ResumeSkillGroup, skill) -> None:
        group.skills.remove(skill)
        if not group.skills:
            self.resume.skill_groups.remove(group)
