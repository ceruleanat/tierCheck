# score.py
import argparse
import sys
from collections import Counter
from dataclasses import dataclass, field

from coach.keyword_search import KeywordSearch
from coach.library import load_library
from coach.tickets import ASK, ESCALATE, HELD_BACK, NONE, PRACTICE, load_tickets

KINDS = {
    "sop": "Picks the right SOP",
    ESCALATE: "Escalates when it should",
    NONE: "Says no SOP fits when none does",
    ASK: "Asks a question when it's too vague",
}
MISSED, ALARMS, OTHERS = "Missed escalations", "False alarms", "Other wrong answers"


@dataclass
class Marks:
    right: Counter = field(default_factory=Counter)
    total: Counter = field(default_factory=Counter)
    wrong: list = field(default_factory=list)
    topics: Counter = field(default_factory=Counter)
    topics_right: Counter = field(default_factory=Counter)


def mark(tickets, answer):
    """Marks one way of answering, a function from a ticket's text to its answer."""
    marks = Marks()
    for ticket in tickets:
        kind = ticket.answer if ticket.answer in KINDS else "sop"
        given = answer(ticket.text)
        marks.total[kind] += 1
        marks.topics[ticket.answer] += 1
        if given == ticket.answer:
            marks.right[kind] += 1
            marks.topics_right[ticket.answer] += 1
        else:
            marks.wrong.append((ticket, given))
    return marks


def _table(rows):
    return [f"  {label:<38}{right:>3} of {total:<3}{right / total:>5.0%}" for label, right, total in rows]


def _wrong(heading, missed):
    said = ["", f"{heading}: {len(missed)}"]
    for ticket, given in missed:
        said += [f"  {ticket.id}  {ticket.text}", f"       said {given}, should be {ticket.answer}"]
    return said


def report(marks, title):
    """The marks as text: by kind, by topic, then the wrong ones, escalations apart."""
    kinds = [(label, marks.right[kind], marks.total[kind]) for kind, label in KINDS.items() if marks.total[kind]]
    kinds.append(("Everything", marks.right.total(), marks.total.total()))
    topics = [(topic, marks.topics_right[topic], total) for topic, total in sorted(marks.topics.items())]
    missed = [pair for pair in marks.wrong if pair[0].answer == ESCALATE]
    unneeded = [pair for pair in marks.wrong if pair[1] == ESCALATE]
    others = [pair for pair in marks.wrong if ESCALATE not in (pair[0].answer, pair[1])]
    said = [title, *_table(kinds), "", "By topic", *_table(topics)]
    said += _wrong(MISSED, missed) + _wrong("Unnecessary escalations", unneeded)
    return "\n".join(said + _wrong(OTHERS, others)) + "\n"


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Scores the keyword search on the test tickets.")
    parser.add_argument("--held-back", action="store_true", help="score the held-back tickets: for the final result only")
    chosen = parser.parse_args(arguments)
    library = load_library()
    tickets = load_tickets(HELD_BACK if chosen.held_back else PRACTICE, library)
    name = "held-back" if chosen.held_back else "practice"
    title = f"Keyword search on {len(tickets)} {name} tickets"
    sys.stdout.write(report(mark(tickets, KeywordSearch(library).answer), title))


if __name__ == "__main__":
    main()
