"""A stand-in for Claude in Import tests."""

from resumebuilder.ai import AIUnavailable


class FakeAI:
    """Stands in for Claude: replies with whatever the test gives it, or fails as told."""

    def __init__(self, reply=None, error: str | None = None):
        self.reply, self.error = reply, error
        self.calls = []

    def extract_career_record(self, text):
        self.calls.append(text)
        if self.error:
            raise AIUnavailable(self.error)
        return self.reply
