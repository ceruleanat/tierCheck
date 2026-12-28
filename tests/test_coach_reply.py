# tests/test_coach_reply.py
import pytest

from coach.explain import Reason
from coach.keyword_search import KeywordSearch
from coach.library import load_library
from coach.reply import MESSAGES, OUT_OF_STEPS, handoff, reply, why_sent
from coach.tickets import ASK, ESCALATE, NONE

LIBRARY = load_library()
RULES = {rule.id: rule for rule in LIBRARY.urgent}


def test_none_goes_to_a_person_and_ask_asks_first():
    assert reply(LIBRARY, NONE).answer == NONE
    assert "Send it to a person" in reply(LIBRARY, NONE).message
    assert reply(LIBRARY, ASK).answer == ASK
    assert "isn't enough information" in reply(LIBRARY, ASK).message
    assert reply(LIBRARY, ESCALATE).message == MESSAGES[ESCALATE]


@pytest.mark.parametrize("sop", LIBRARY.sops.values(), ids=lambda sop: sop.id)
def test_a_guide_escalates_once_every_step_is_tried(sop):
    for tried, step in enumerate(sop.steps):
        assert reply(LIBRARY, sop.id, tried=tried).message == step.do
    after = reply(LIBRARY, sop.id, tried=len(sop.steps))
    assert (after.answer, after.message) == (ESCALATE, OUT_OF_STEPS)


@pytest.mark.parametrize("answer", ["zoom-class", NONE, ASK, ESCALATE])
def test_safety_shows_only_its_fixed_message_whatever_the_answer(answer):
    said = reply(LIBRARY, answer, urgent=RULES["safety"])
    assert said.answer == ESCALATE
    assert said.message == RULES["safety"].message
    assert said.message.startswith("Contact a person now.")
    assert said.ai_advice is False


def test_safety_wins_when_a_ticket_sets_off_two_rules():
    text = "The whole class heard him say he wants to hurt himself"
    assert KeywordSearch(LIBRARY).urgent(text).id == "safety"


def test_someone_not_on_the_account_is_told_nothing():
    rule = KeywordSearch(LIBRARY).urgent("A neighbor wants her schedule but is not on the account")
    said = reply(LIBRARY, "missing-course", urgent=rule)
    assert said.answer == ESCALATE
    assert "Share nothing" in said.message and "enrolled" in said.message
    assert said.ai_advice is False


@pytest.mark.parametrize("guide, done, question, answered, why", [
    ("zoom-class", {1, 2, 3}, None, None, "Still stuck after 3 of 6 steps."),
    ("zoom-class", set(), None, None, "Sent on before any of the 6 steps were tried."),
    ("zoom-class", {1, 2, 3, 4, 5, 6}, "where", "Zoom", "Everything in the guide has been tried."),
    (None, set(), None, None, "No guide covers this one."),
    (None, set(), "where", None, "It isn't clear which guide fits."),
    (None, set(), "where", "Zoom", "One question was asked, and it still isn't clear which guide fits."),
])
def test_a_handoff_the_tech_chooses_gets_a_fixed_reason(guide, done, question, answered, why):
    assert why_sent(LIBRARY.sops.get(guide), done, question, answered) == why


REASON = Reason("It has lasted a week.", "No sound for ten days", ("rejoined",), "ten days")


def test_a_handoff_says_why_what_was_tried_how_long_and_what_is_left():
    sop = LIBRARY.sops["zoom-class"]
    said = handoff(REASON, "No sound for ten days, rejoined", "Zoom", sop, done={5, 6})
    tried, left = said.split("What was tried:")[1].split("Guide steps left:")
    assert "Why it's escalated: It has lasted a week.\nIn the caller's words: No sound for ten days" in said
    assert "How long it's been going on: ten days" in said
    assert "- rejoined" in tried
    for number, step in enumerate(sop.steps, start=1):
        assert (step.do in tried, step.do in left) == (number in {5, 6}, number not in {5, 6})
    assert said.endswith("The ticket: No sound for ten days, rejoined\nThey also said: Zoom")


def test_a_handoff_with_no_guide_and_nothing_said_shows_only_what_there_is():
    said = handoff(Reason("Many people have it.", "", (), ""), "Canvas is down")
    assert said == ("Problem: No guide fits this one\nWhy it's escalated: Many people have it.\n"
                    "The ticket: Canvas is down")
