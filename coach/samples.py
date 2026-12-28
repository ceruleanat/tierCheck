# coach/samples.py
"""The sample tickets on the page. Their answers were saved from scored rounds, so showing one never calls the AI."""
import json
from dataclasses import dataclass
from pathlib import Path

from coach.ai_match import Match
from coach.explain import SAFETY, Reason
from coach.tickets import ASK, ESCALATE, PRACTICE, VAGUE, load_tickets, load_vague_tickets

RESULTS = Path(__file__).resolve().parents[1] / "results"
DECIDED, AFTER, REASONS = "round-4", "round-4-follow-up", "round-6-reason"
REPLIED = "+reply"
# What the saved round wrote for a quote it didn't have.
NO_QUOTE = "not mentioned"
SHOWN = ("p12", "v04", "p58", "p25", SAFETY, "p31")
# A safety phrase settles this one, so there was never an AI answer to save.
THREAT = "In the class chat, another student threatened to hurt her."


@dataclass(frozen=True)
class Sample:
    """`match` is the first answer. One that needs a question also has its reply, and `after`, the answer to that."""
    id: str
    text: str
    match: Match
    reply: str = ""
    after: Match | None = None


def saved(name):
    """Each ticket's answer in the first run of a saved round."""
    lines = (RESULTS / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
    return {entry["ticket"]: entry for entry in map(json.loads, reversed(lines))}


def decision(library, entry):
    rules, answer = {rule.id: rule for rule in library.urgent}, entry["answer"]
    return Match(answer, rules.get(entry["emergency"]), guide=entry.get("guide") or library.sops.get(answer) and answer)


def load_samples(library):
    """The samples by id, in the order they are shown."""
    first, after = saved(DECIDED), saved(AFTER)
    rules = {rule.id: rule for rule in library.urgent}
    found = {ticket.id: Sample(ticket.id, ticket.text, decision(library, first[ticket.id]))
             for ticket in load_tickets(PRACTICE, library) if ticket.id in SHOWN}
    found |= {ticket.id: Sample(ticket.id, ticket.text, Match(ASK, question=ticket.asked), ticket.reply,
                                decision(library, after[ticket.id]))
              for ticket in load_vague_tickets(VAGUE, library) if ticket.id in SHOWN}
    found[SAFETY] = Sample(SAFETY, THREAT, Match(ESCALATE, rules[SAFETY]))
    return {name: found[name] for name in SHOWN}


def load_reasons():
    """The saved quotes for each sample, by its id, with REPLIED added for the ones quoted after the reply."""
    def quote(words):
        return "" if words == NO_QUOTE else words

    return {ticket: Reason(entry["why"], quote(entry["words"]), tuple(filter(quote, entry["tried"])),
                           quote(entry["lasted"]))
            for ticket, entry in saved(REASONS).items()}
