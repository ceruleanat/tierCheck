# coach/reply.py
from dataclasses import dataclass

from coach.explain import ALL_TRIED, WHY
from coach.follow_up import KEEP_PRIVATE, QUESTIONS, STILL_UNCLEAR
from coach.redact import redact
from coach.tickets import ASK, ESCALATE, NONE, PERSON

MESSAGES = {
    NONE: "There's no guide for this one. Send it to a person.",
    ASK: "There isn't enough information to choose a guide yet. Ask one question first.",
    ESCALATE: "Escalate this one now.",
    PERSON: "It still isn't clear which guide fits. Send it to a person with the summary.",
}
OUT_OF_STEPS = "Every step has been tried. Escalate it, and say what you tried."


@dataclass(frozen=True)
class Reply:
    answer: str
    message: str
    ai_advice: bool


def reply(library, answer, urgent=None, tried=0, question=None):
    """What the tech is told to do. An urgent rule beats any answer, and its fixed message is all they see."""
    if urgent:
        return Reply(ESCALATE, urgent.message, ai_advice=False)
    if answer == ASK and question:
        return Reply(ASK, f"{MESSAGES[ASK]} {QUESTIONS[question]} {KEEP_PRIVATE}", ai_advice=True)
    if answer in MESSAGES:
        return Reply(answer, MESSAGES[answer], ai_advice=answer == ASK)
    sop = library.sops[answer]
    if tried >= len(sop.steps):
        return Reply(ESCALATE, OUT_OF_STEPS, ai_advice=False)
    return Reply(answer, sop.steps[tried].do, ai_advice=True)


def why_sent(sop=None, done=frozenset(), question=None, answered=None):
    """The fixed reason for a handoff the tech chose, from the guide's steps they checked off or how far it got."""
    if sop and len(done) >= len(sop.steps):
        return WHY[ALL_TRIED]
    if sop:
        return f"Still stuck after {len(done)} of {len(sop.steps)} steps." if done else (
            f"Sent on before any of the {len(sop.steps)} steps were tried.")
    if answered:
        return STILL_UNCLEAR
    return "It isn't clear which guide fits." if question else "No guide covers this one."


def said_rows(ticket, answered=None):
    """Everything the caller typed, under its headings. `answered` is what they said to the one question."""
    return [("The ticket", redact(ticket))] + ([("They also said", redact(answered))] if answered else [])


def handoff_rows(reason, sop=None, done=None):
    """What the next person needs, as headings that each hold one line of text or a list. A heading with nothing under
    it is left out. `done` holds the numbers of the guide's steps the tech checked off, counting from 1, or
    None when the ticket was escalated before anyone worked through the guide."""
    steps = list(enumerate((step.do for step in sop.steps), start=1)) if sop and done is not None else []
    rows = [("Problem", sop.title if sop else "No guide fits this one"), ("Why it's escalated", reason.why),
            ("In the caller's words", reason.words), ("How long it's been going on", reason.lasted),
            ("What was tried", list(reason.tried)),
            ("Steps checked off", [text for number, text in steps if number in done]),
            ("Guide steps left", [text for number, text in steps if number not in done]),
            ("Also include", list(sop.handoff) if sop else [])]
    return [row for row in rows if row[1]]


def handoff_text(rows):
    """The same rows as plain text, with a blank line around each list."""
    said, after_list = [], False
    for heading, value in rows:
        is_list = isinstance(value, list)
        said += [""] if is_list or after_list else []
        said += [f"{heading}:", *(f"- {line}" for line in value)] if is_list else [f"{heading}: {value}"]
        after_list = is_list
    return "\n".join(said)


def handoff(reason, ticket, answered=None, sop=None, done=None):
    return handoff_text(handoff_rows(reason, sop, done) + said_rows(ticket, answered))
