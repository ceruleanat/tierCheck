# coach/tickets.py
import json
from dataclasses import dataclass
from pathlib import Path

from coach.follow_up import QUESTIONS

TICKETS = Path(__file__).resolve().parents[1] / "tickets"
PRACTICE = TICKETS / "practice.json"
HELD_BACK = TICKETS / "held-back.json"
VAGUE = TICKETS / "vague.json"

# The right answers that are not an SOP's id. PERSON is a ticket still unclear after its one question.
ESCALATE, NONE, ASK, PERSON = "escalate", "none", "ask", "person"


class TicketError(ValueError):
    """A test ticket that cannot be scored, named in the message."""


@dataclass(frozen=True)
class Ticket:
    id: str
    text: str
    answer: str


@dataclass(frozen=True)
class VagueTicket:
    """A ticket that needs a question. `questions` are all reasonable; `reply` answers the scripted one, `asked`."""
    id: str
    text: str
    questions: tuple[str, ...]
    asked: str
    reply: str
    answer: str
    emergency: str | None = None


def load_tickets(path, library):
    """The tickets in a file, each with the answer a good coach would give."""
    answers = {ESCALATE, NONE, ASK, *library.sops}
    tickets = []
    for number, entry in enumerate(json.loads(Path(path).read_text(encoding="utf-8")), start=1):
        name = entry.get("id") or f"ticket {number}"
        for key in ("id", "text", "answer"):
            if not str(entry.get(key) or "").strip():
                raise TicketError(f"{name}: {key} is missing or empty")
        if entry["answer"] not in answers:
            raise TicketError(f"{name}: no SOP is called {entry['answer']}")
        tickets.append(Ticket(entry["id"], entry["text"], entry["answer"]))
    return tickets


def load_vague_tickets(path, library):
    answers, rules = {ESCALATE, NONE, PERSON, *library.sops}, {None, *(rule.id for rule in library.urgent)}
    tickets = [VagueTicket(**{**entry, "questions": tuple(entry["questions"])})
               for entry in json.loads(Path(path).read_text(encoding="utf-8"))]
    for ticket in tickets:
        if ticket.answer not in answers or ticket.emergency not in rules:
            raise TicketError(f"{ticket.id}: its answer or emergency is not one there is")
        if not set(ticket.questions) <= set(QUESTIONS) or ticket.asked not in ticket.questions:
            raise TicketError(f"{ticket.id}: a question is not on the list")
    return tickets
