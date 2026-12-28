# coach/desk.py
"""What each request gets back. Nothing is kept between requests: the page sends the ticket again each time."""
from dataclasses import dataclass, replace

import anthropic

from coach.ai_match import AiMatch, Match
from coach.explain import ALL_TRIED, NOT_FOUND, SAFETY, UNCHECKED, WEEK_LONG, WHY, Reason, explain
from coach.follow_up import KEEP_PRIVATE, QUESTIONS
from coach.limits import Blocked
from coach.reply import MESSAGES, handoff_rows, handoff_text, said_rows, why_sent
from coach.samples import REPLIED, Sample, load_reasons, load_samples
from coach.tickets import ASK, ESCALATE, NONE, PERSON

LONGEST = 600
OUTAGE = "outage"
EMPTY = "Type what the caller said first."
TOO_LONG = f"That's too long. Keep it under {LONGEST} characters."
NOT_UNDERSTOOD = "That request didn't make sense. Refresh the page and try again."
UNAVAILABLE = {"view": "unavailable"}
TITLES = {WHY[WEEK_LONG]: "Two fixes tried, and it's been a week or more",
          WHY[ALL_TRIED]: "Everything in the guide has been tried"}
UNCLEAR = "The AI thinks this needs someone else"


class Refused(Exception):
    """A request that can't be used. Its message is shown to the visitor, and never repeats what they typed."""


@dataclass(frozen=True)
class Sent:
    text: str
    question: str | None = None
    reply: str | None = None
    sample: Sample | None = None

    @property
    def saved(self):
        """Whether its answers are already saved: a sample whose reply, if it has one, wasn't changed."""
        return self.sample is not None and self.reply in (None, self.sample.reply)


def cleaned(typed):
    """What was typed, on one line and without invisible characters, so it can't hide a word or fake a line of the
    handoff."""
    if not isinstance(typed, str):
        raise Refused(EMPTY if typed is None else NOT_UNDERSTOOD)
    if len(typed) > LONGEST:
        raise Refused(TOO_LONG)
    text = " ".join("".join(letter for letter in typed if letter.isprintable() or letter.isspace()).split())
    if not text:
        raise Refused(EMPTY)
    return text


def _one_of(name, choices):
    """The choice with that name, or None when no name was sent."""
    if name is None:
        return None
    if not isinstance(name, str) or name not in choices:
        raise Refused(NOT_UNDERSTOOD)
    return choices[name]


class Desk:
    """`connect` gives the AI client. It's called only for a typed ticket that no safety or privacy phrase settles."""

    def __init__(self, library, limits, connect):
        self.library, self.samples = library, load_samples(library)
        self._limits, self._connect, self._reasons = limits, connect, load_reasons()
        self._phrases = AiMatch(library, None)

    def answer(self, sent, visitor):
        ticket = self._ticket(sent)
        if ticket.saved:
            return self._shown(ticket.sample.match, ticket, self._reasons.get(ticket.sample.id))
        return self._decided(ticket, visitor, "ticket", lambda matcher: matcher.match(ticket.text))

    def reply(self, sent, visitor):
        ticket = self._ticket(sent, replied=True)
        if ticket.saved:
            return self._shown(ticket.sample.after, ticket, self._reasons.get(ticket.sample.id + REPLIED))
        return self._decided(ticket, visitor, "reply",
                             lambda matcher: matcher.follow_up(ticket.text, ticket.question, ticket.reply))

    def handoff(self, sent, visitor):
        """The handoff a tech chose to write. It works without the AI, which only fills in the quotes."""
        ticket = self._ticket(sent, replied="reply" in sent)
        sop = _one_of(sent.get("guide"), self.library.sops)
        done = self._done(sent.get("done", []), sop)
        rule = self._caught(ticket)
        if rule:
            return self._shown(Match(ESCALATE, rule), ticket, Reason(rule.title))
        why = why_sent(sop, done, ticket.question, ticket.reply)
        if ticket.saved:
            reason = replace(self._reasons[ticket.sample.id + (REPLIED if ticket.reply else "")], why=why)
        else:
            reason = self._chosen(ticket, sop, why, visitor)
        return {"view": "handoff", "title": sop.title if sop else "No guide fits this one",
                **self._written(ticket, reason, sop, done)}

    def _ticket(self, sent, replied=False):
        sample = _one_of(sent.get("sample"), self.samples)
        text = sample.text if sample else cleaned(sent.get("text"))
        question = sample.match.question if sample else sent.get("question")
        _one_of(question, QUESTIONS)
        if replied and not question:
            raise Refused(NOT_UNDERSTOOD)
        return Sent(text, question, cleaned(sent.get("reply")) if replied else None, sample)

    @staticmethod
    def _done(sent, sop):
        steps = range(1, len(sop.steps) + 1) if sop else ()
        if not isinstance(sent, list) or not all(type(number) is int and number in steps for number in sent):
            raise Refused(NOT_UNDERSTOOD)
        return frozenset(sent)

    def _caught(self, ticket):
        return self._phrases.caught([ticket.text, ticket.reply or ""])

    def _decided(self, ticket, visitor, kind, decide):
        """A typed ticket's answer. One that a phrase settles costs nothing, so it's never held up by a limit."""
        if self._caught(ticket):
            match = decide(self._phrases)
            return self._shown(match, ticket, Reason(match.urgent.title))
        try:
            with self._limits.ticket(self._connect(), visitor, kind) as client:
                matcher = AiMatch(self.library, client)
                match = decide(matcher)
                return self._shown(match, ticket, self._reason(matcher, match, ticket))
        except Blocked as blocked:
            return {"view": "limit", "why": blocked.why}
        except anthropic.AnthropicError:
            return UNAVAILABLE

    def _reason(self, matcher, match, ticket, chosen=None):
        try:
            return explain(matcher, self.library, match, ticket.text, ticket.reply and ticket.question, ticket.reply,
                           chosen)
        except (Blocked, anthropic.AnthropicError):
            return Reason(chosen or (match.urgent.title if match.urgent else UNCLEAR))

    def _chosen(self, ticket, sop, why, visitor):
        match = Match(sop.id if sop else NONE, guide=sop and sop.id)
        try:
            with self._limits.ticket(self._connect(), visitor, "handoff") as client:
                return self._reason(AiMatch(self.library, client), match, ticket, why)
        except (Blocked, anthropic.AnthropicError):
            return Reason(why)

    def _shown(self, match, ticket, reason):
        """The view for a decision. Safety gets its fixed message and nothing else."""
        if match.urgent and match.urgent.id == SAFETY:
            return {"view": "safety", "title": match.urgent.title, "message": match.urgent.message}
        if match.answer is None:
            return UNAVAILABLE
        if match.answer == ESCALATE:
            sop = self.library.sops.get(match.guide)
            title = match.urgent.title if match.urgent else TITLES.get(reason.why, UNCLEAR)
            return {"view": "escalate", "title": title, "message": match.urgent.message if match.urgent else "",
                    "ai": not self._caught(ticket), "guide": None if match.urgent else match.guide,
                    "outage": match.urgent is not None and match.urgent.id == OUTAGE,
                    **self._written(ticket, reason, sop)}
        if match.answer == ASK:
            return {"view": "question", "question": match.question, "asks": QUESTIONS[match.question],
                    "keep": KEEP_PRIVATE, "reply": ticket.sample.reply if ticket.sample else ""}
        if match.answer in (NONE, PERSON):
            return {"view": "nofit", "message": MESSAGES[match.answer]}
        return {"view": "guide", "guide": match.answer}

    @staticmethod
    def _written(ticket, reason, sop, done=None):
        """The handoff twice: as text to copy, and as rows to show, with quote marks around the caller's words. What
        they typed is in `said`, whole, to show beside the reason."""
        rows, said = handoff_rows(reason, sop, done), said_rows(ticket.text, ticket.reply)
        quotes = {reason.words, reason.lasted, *reason.tried} - {NOT_FOUND, UNCHECKED}
        return {"text": handoff_text(rows + said), "said": [[heading, [words]] for heading, words in said], "rows": [
            [heading, [f"“{line}”" if line in quotes else line for line in ([held] if isinstance(held, str) else held)]]
            for heading, held in rows]}
