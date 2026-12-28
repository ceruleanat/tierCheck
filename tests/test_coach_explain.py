# tests/test_coach_explain.py
import json
from dataclasses import replace

import pytest

import score_reason
from coach.ai_match import AiMatch, Match
from coach.explain import ALL_TRIED, NOT_FOUND, OTHER, UNCHECKED, WEEK_LONG, WHY, Reason, explain
from coach.tickets import ASK, ESCALATE, NONE, PERSON

from .test_coach_ai import COST, LIBRARY, Stand

STAND = Stand()
RULES = {rule.id: rule for rule in LIBRARY.urgent}
TICKET = "No sound for ten days. She rejoined, checked the speaker, and restarted."
SAID = {"kind": WEEK_LONG, "words": "No sound for ten days", "tried": ["She rejoined", "restarted"],
        "lasted": "ten days"}
MATCH = Match(ESCALATE, guide="zoom-class")


@pytest.fixture
def ai():
    return STAND.reset()


def note(ai, match=MATCH, text=TICKET, **said):
    ai.says = {**SAID, **said}
    return explain(AiMatch(LIBRARY, ai.client), LIBRARY, match, text)


def test_it_says_why_what_was_tried_and_how_long_in_the_callers_words(ai):
    assert note(ai) == Reason(WHY[WEEK_LONG], "No sound for ten days", ("She rejoined", "restarted"), "ten days",
                              pytest.approx(COST))
    assert "Restart the device" in ai.sent[0]["messages"][0]["content"], "it is sent the guide it chose"


def test_what_was_not_said_is_left_empty(ai):
    reason = note(ai, Match(ESCALATE, RULES["outage"]), "Nobody can get into Canvas", words="Nobody can get into Canvas",
                  tried=[], lasted="")
    assert (reason.why, reason.tried, reason.lasted) == (RULES["outage"].title, (), "")
    assert note(ai, tried=["", "..."], lasted=" ").tried == ()


def test_a_quote_that_is_not_word_for_word_is_not_found(ai):
    reason = note(ai, words="The school is closed", tried=["restarted", "cleared the cache"], lasted="two weeks")
    assert (reason.words, reason.tried, reason.lasted) == (NOT_FOUND, ("restarted", NOT_FOUND), NOT_FOUND)
    assert note(ai, tried=["cleared the cache", "swapped it"]).tried == (NOT_FOUND,), "said once"
    assert note(ai, tried=["she restarted"]).tried == (NOT_FOUND,), "each word is there, but not side by side"
    assert note(ai, words="sound for ten day").words == NOT_FOUND, "part of a word is not the caller's word"


def test_the_words_shown_are_copied_from_the_ticket_and_not_from_the_ai(ai):
    said = "It’s STILL broken -- she rejoined"
    reason = note(ai, text=said, words="it's still broken", tried=["She  Rejoined!"], lasted="")
    assert (reason.words, reason.tried) == ("It’s STILL broken", ("she rejoined",))


def test_a_handoff_the_tech_chose_keeps_its_fixed_reason(ai):
    match, ai.says = Match("zoom-class", guide="zoom-class"), SAID
    reason = explain(AiMatch(LIBRARY, ai.client), LIBRARY, match, TICKET, chosen="Still stuck after 3 of 6 steps.")
    assert (reason.why, reason.lasted) == ("Still stuck after 3 of 6 steps.", "ten days")
    ai.reset()
    caught = explain(AiMatch(LIBRARY, ai.client), LIBRARY, Match(NONE), "He is not on the account", chosen="No guide.")
    assert caught == Reason("No guide.") and ai.sent == []


@pytest.mark.parametrize("said", [
    {"lasted": ""}, {"tried": []}, {"kind": ALL_TRIED, "tried": []}, {"kind": OTHER}, {"lasted": "two weeks"},
    {"tried": ["restarted", "cleared the cache"]},
])
def test_a_reason_the_quotes_do_not_back_up_is_called_unclear(ai, said):
    assert note(ai, **said).why == WHY[OTHER]


@pytest.mark.parametrize("match", [
    Match(ESCALATE, RULES["safety"]), Match("zoom-class"), Match(ASK), Match(NONE), Match(PERSON), Match(None),
])
def test_a_safety_ticket_and_a_ticket_not_escalated_skip_the_step(ai, match):
    assert note(ai, match) is None
    assert ai.sent == []


def test_a_privacy_phrase_never_reaches_the_ai_and_the_note_says_to_read_the_ticket(ai):
    reason = note(ai, Match(ESCALATE, RULES["private-data"]), "A caller not on the account wants her login")
    assert reason == Reason(RULES["private-data"].title) and ai.sent == []


@pytest.mark.parametrize("stop, fail_after", [("refusal", None), ("end_turn", 0)])
def test_a_step_that_fails_leaves_the_decision_and_the_ticket_to_read(ai, stop, fail_after):
    ai.stop, ai.fail_after, before = stop, fail_after, replace(MATCH)
    reason = note(ai)
    assert (reason.words, reason.tried, reason.lasted) == (UNCHECKED, (UNCHECKED,), UNCHECKED)
    assert MATCH == before


def test_the_reply_is_quoted_too_and_a_password_is_never_sent(ai):
    ai.says = {**SAID, "words": "Zoom", "tried": [], "lasted": "two weeks"}
    reason = explain(AiMatch(LIBRARY, ai.client), LIBRARY, MATCH, "My password is BlueTiger42", "where",
                     "Zoom, for two weeks")
    assert (reason.words, reason.lasted) == ("Zoom", "two weeks")
    assert "BlueTiger42" not in json.dumps(ai.sent)


def test_two_answers_cannot_be_joined_into_one_quote(ai):
    ai.says = {**SAID, "words": "broke Zoom"}
    assert explain(AiMatch(LIBRARY, ai.client), LIBRARY, MATCH, "It broke", "where",
                   "Zoom").words == NOT_FOUND


def test_the_right_notes_cover_every_escalated_ticket_and_sample_in_the_callers_words():
    cases = score_reason.cases(LIBRARY)
    assert {case.id for case in cases} == set(score_reason.KEY)
    assert {"p12", "p31", "v04", "v04+reply"} <= set(score_reason.KEY), "the samples a tech can hand off"
    for case in cases:
        key, said = score_reason.KEY[case.id], f"{case.text} {case.reply}".lower()
        assert all(part in said for part in key["tried"] + key["lasted"]), case.id


@pytest.mark.parametrize("tried, lasted, wrong", [
    (("She rejoined", "checked the speaker settings", "restarted"), "for ten days", 0),
    (("She rejoined, checked the speaker settings, and restarted",), "ten days", 1),
    (("She rejoined",), "", 2), ((), "ten days", 1), ((NOT_FOUND,), NOT_FOUND, 2), ((UNCHECKED,), "ten days", 1),
])
def test_a_fix_missed_joined_or_made_up_is_marked_wrong(tried, lasted, wrong):
    assert len(score_reason.wrong(score_reason.KEY["p58"], Reason("", "", tried, lasted))) == wrong


def test_a_round_is_logged_and_shows_every_note(ai, tmp_path):
    ai.says = {**SAID, "words": "", "tried": [], "lasted": ""}
    log = tmp_path / "round-6-reason.jsonl"
    printed = score_reason.reason_round(ai.client, LIBRARY, log, runs=1)
    entries = score_reason.logged(log)
    assert len(entries) == len(score_reason.KEY) and f"${sum(entry['cost'] for entry in entries):.4f}" in printed
    assert f"of {len(entries) - 1}\nNever sent to the AI: 1" in printed, "p47 has a privacy phrase"
    assert "No sound in Zoom for ten days." in printed, "each note sits by its ticket"
