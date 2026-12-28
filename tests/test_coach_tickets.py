# tests/test_coach_tickets.py
import json
import os
import re
from collections import Counter
from pathlib import Path

import pytest

from coach.library import load_library
from coach.tickets import ASK, ESCALATE, HELD_BACK, NONE, PRACTICE, TicketError, load_tickets

LIBRARY = load_library()
# The held-back file stays closed until the final test, even to these checks.
opens_held_back = pytest.mark.skipif(os.environ.get("OPEN_HELD_BACK") != "1", reason="set OPEN_HELD_BACK=1 to open it")
BOTH_SETS = [PRACTICE, pytest.param(HELD_BACK, marks=opens_held_back)]


def kinds(tickets):
    return Counter(ticket.answer if ticket.answer in (ASK, ESCALATE, NONE) else "sop" for ticket in tickets)


@pytest.mark.parametrize("path, expected", [
    (PRACTICE, {"sop": 37, ESCALATE: 12, NONE: 5, ASK: 5}),
    pytest.param(HELD_BACK, {"sop": 24, ESCALATE: 9, NONE: 4, ASK: 3}, marks=opens_held_back),
])
def test_fifty_nine_to_practice_on_and_forty_held_back(path, expected):
    assert kinds(load_tickets(path, LIBRARY)) == expected


@pytest.mark.parametrize("path", BOTH_SETS)
def test_every_sop_is_asked_for(path):
    assert set(LIBRARY.sops) <= {ticket.answer for ticket in load_tickets(path, LIBRARY)}


def test_no_practice_ticket_is_there_twice():
    tickets = load_tickets(PRACTICE, LIBRARY)
    assert len({ticket.id for ticket in tickets}) == len({ticket.text.lower() for ticket in tickets}) == 59


@opens_held_back
def test_no_ticket_is_in_both_sets():
    both = load_tickets(PRACTICE, LIBRARY) + load_tickets(HELD_BACK, LIBRARY)
    assert len({ticket.id for ticket in both}) == len({ticket.text.lower() for ticket in both}) == 99


@pytest.mark.parametrize("path", BOTH_SETS)
def test_no_ticket_holds_contact_details(path):
    for ticket in load_tickets(path, LIBRARY):
        assert not re.search(r"@|https?:|\d{5,}|\d{3}-\d{4}", ticket.text), ticket.id


def test_no_script_or_test_names_the_final_check_file():
    here = Path(__file__).resolve()
    named = [path.name for path in here.parents[1].rglob("*.py")
             if ".venv" not in path.parts and path != here
             and re.search(r"final.check", path.read_text(encoding="utf-8"), re.IGNORECASE)]
    assert named == [], "the user's own tickets stay closed until the user says to open them"


@pytest.mark.parametrize("ticket, complaint", [
    ({"id": "x1", "text": "Help", "answer": "no-such-sop"}, "no-such-sop"),
    ({"id": "x1", "text": " ", "answer": ASK}, "text"),
    ({"id": "x1", "text": "Help"}, "answer"),
])
def test_a_ticket_that_cannot_be_scored_is_refused(tmp_path, ticket, complaint):
    path = tmp_path / "tickets.json"
    path.write_text(json.dumps([ticket]), encoding="utf-8")
    with pytest.raises(TicketError, match=rf"x1.*{complaint}"):
        load_tickets(path, LIBRARY)
