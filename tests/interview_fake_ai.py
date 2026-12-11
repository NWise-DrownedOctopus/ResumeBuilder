"""A stand-in for Claude in Career Interview tests."""

import copy

from resumebuilder.ai import AIUnavailable


class FakeAI:
    """Stands in for Claude: gives the scripted replies in turn; an exception in the script is raised instead.

    calls records what each turn was given: the conversation so far, the Career Record as it then stood, and
    the interview's aim (None for the whole Career Record).
    """

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def interview_turn(self, conversation, career_record, target=None):
        self.calls.append(
            {"conversation": copy.deepcopy(conversation), "career_record": career_record, "target": target}
        )
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def says(message, proposal=None, finished=False):
    """An interviewer reply, as Claude gives it."""
    return {"message": message, "proposal": proposal, "finished": finished}


def offline():
    return AIUnavailable("Claude couldn't be reached; check your internet connection.")
