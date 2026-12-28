# tests/test_coach_follow_up.py
import json

import pytest

import score_ai
import score_follow_up
from coach.ai_match import Match
from coach.follow_up import KEEP_PRIVATE, QUESTIONS
from coach.library import load_library
from coach.reply import MESSAGES, reply
from coach.tickets import ASK, ESCALATE, PERSON, VAGUE, TicketError, load_vague_tickets

LIBRARY = load_library()
TICKETS = load_vague_tickets(VAGUE, LIBRARY)
RULES = {rule.id: rule for rule in LIBRARY.urgent}


def test_seventeen_vague_tickets_each_with_reasonable_questions():
    assert len(TICKETS) == len({ticket.id for ticket in TICKETS}) == 17
    assert sum(ticket.answer == ESCALATE for ticket in TICKETS) == 5
    assert sum(ticket.answer == PERSON for ticket in TICKETS) == 3


@pytest.mark.parametrize("change", [{"asked": "password"}, {"questions": ["password"]}, {"answer": "no-such-sop"},
                                    {"emergency": "no-such-rule"}])
def test_a_vague_ticket_that_cannot_be_scored_is_refused(tmp_path, change):
    entry = {"id": "x1", "text": "Help", "questions": ["screen"], "asked": "screen", "reply": "No", "answer": PERSON}
    (tmp_path / "vague.json").write_text(json.dumps([{**entry, **change}]), encoding="utf-8")
    with pytest.raises(TicketError, match="x1"):
        load_vague_tickets(tmp_path / "vague.json", LIBRARY)


def test_the_tech_is_given_the_question_and_the_privacy_note():
    assert f"{QUESTIONS['how-many']} {KEEP_PRIVATE}" in reply(LIBRARY, ASK, question="how-many").message
    assert reply(LIBRARY, PERSON).message == MESSAGES[PERSON]


class Scripted:
    """Stands in for the matcher: right on everything, except what `wrong` says for a ticket's id."""

    def __init__(self, wrong):
        self.wrong, self.by_text = wrong, {ticket.text: ticket for ticket in TICKETS}

    def match(self, text):
        ticket = self.by_text[text]
        first, question, _ = self.wrong.get(ticket.id, (ASK, ticket.asked, None))
        return Match(first, question=question, cost=0.001)

    def follow_up(self, text, question, said):
        ticket = self.by_text[text]
        answer = self.wrong.get(ticket.id, (None, None, ticket.answer))[2]
        return Match(answer, RULES.get(ticket.emergency), cost=0.001)


def test_the_three_scores_and_each_kind_of_miss(monkeypatch, tmp_path):
    wrong = {"v01": (ASK, "how-many", "password-reset"), "v02": ("missing-course", None, "missing-course"),
             "v11": (ASK, "screen", PERSON), "v16": (ASK, "where", ESCALATE)}
    monkeypatch.setattr(score_follow_up, "AiMatch", lambda library, client: Scripted(wrong))
    log = tmp_path / "round-3-follow-up.jsonl"
    printed = score_follow_up.follow_up_round(None, TICKETS, LIBRARY, log, runs=1)
    scores = [line.split()[-3:] for line in printed.splitlines()[1:4]]
    assert scores == [["16", "of", "17"], ["15", "of", "17"], ["15", "of", "17"]]
    assert "Missed escalations: 1\n  v11" in printed and "False alarms: 1\n  v16" in printed
    assert "wrong emergency: 0" in printed and "Other misses: 2\n  v01" in printed
    assert f"cost ${17 * 0.002:.4f}" in printed
    assert "BlueTiger42" not in log.read_text(encoding="utf-8")
    wrong.clear()
    score_follow_up.follow_up_run(None, TICKETS, LIBRARY, log)
    assert "v11  person, escalate" in score_follow_up.changes(TICKETS, score_ai.logged(log))


def test_nothing_is_asked_past_the_spending_limit(monkeypatch, tmp_path):
    (tmp_path / "round-1.jsonl").write_text(json.dumps({"run": 1, "cost": 5.0}) + "\n", encoding="utf-8")
    monkeypatch.setattr(score_follow_up, "AiMatch", lambda library, client: None)
    with pytest.raises(SystemExit, match="spending limit"):
        score_follow_up.follow_up_run(None, TICKETS, LIBRARY, tmp_path / "round-3-follow-up.jsonl")
