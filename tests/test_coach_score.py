# tests/test_coach_score.py
import pytest

import score
from coach.keyword_search import KeywordSearch
from coach.library import load_library
from coach.tickets import ASK, ESCALATE, NONE, Ticket

LIBRARY = load_library()


@pytest.fixture(scope="module")
def search():
    return KeywordSearch(LIBRARY)


@pytest.mark.parametrize("sop", LIBRARY.sops.values(), ids=lambda sop: sop.id)
def test_an_sops_own_title_finds_it(search, sop):
    assert search.answer(sop.title) == sop.id


@pytest.mark.parametrize("text, answer", [
    ("The whole class is stuck on a black screen", ESCALATE),
    ("Purple elephants juggle quietly", NONE),
    ("", NONE),
    ("Chromebook frozen, or maybe Wi-Fi", ASK),
])
def test_the_answers_that_are_not_an_sop(search, text, answer):
    assert search.answer(text) == answer


def test_an_urgent_phrase_must_appear_in_order(search):
    assert search.answer("The class read a whole book") != ESCALATE


def test_the_marks_count_right_answers_by_kind():
    tickets = [Ticket("a", "one", "zoom-class"), Ticket("b", "two", "zoom-class"), Ticket("c", "three", ESCALATE)]
    marks = score.mark(tickets, lambda text: "zoom-class" if text != "two" else NONE)
    assert marks.right == {"sop": 1}
    assert marks.total == {"sop": 2, ESCALATE: 1}
    assert [(ticket.id, given) for ticket, given in marks.wrong] == [("b", NONE), ("c", "zoom-class")]


def test_the_report_goes_by_topic_and_keeps_missed_escalations_apart():
    tickets = [Ticket("a", "one", "zoom-class"), Ticket("b", "two", "canvas-app"), Ticket("c", "three", ESCALATE)]
    printed = score.report(score.mark(tickets, lambda text: "zoom-class"), "Title")
    topics, rest = printed.split("By topic")[1].split("Missed escalations: 1")
    missed, others = rest.split("Other wrong answers: 1")
    assert [line.split()[0] for line in topics.strip().splitlines()] == ["canvas-app", "escalate", "zoom-class"]
    assert "three" in missed and "two" not in missed
    assert "two" in others and "three" not in others


def test_an_unnecessary_escalation_is_counted_apart():
    tickets = [Ticket("a", "one", "zoom-class"), Ticket("b", "two", ESCALATE)]
    printed = score.report(score.mark(tickets, lambda text: ESCALATE), "Title")
    assert "Missed escalations: 0" in printed
    assert "Unnecessary escalations: 1\n  a  one" in printed
    assert "Other wrong answers: 0" in printed


def test_the_score_leaves_the_held_back_tickets_alone(capsys):
    score.main([])
    printed = capsys.readouterr().out
    assert "59 practice tickets" in printed
    assert "h01" not in printed and "held-back" not in printed
