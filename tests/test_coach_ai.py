# tests/test_coach_ai.py
import json

import anthropic
import httpx2
import pytest

import score_ai
from coach.ai_match import ESCALATION_RULE, MAX_TOKENS, AiMatch
from coach.follow_up import QUESTIONS
from coach.library import load_library
from coach.tickets import ASK, ESCALATE, NONE, PERSON, Ticket

LIBRARY = load_library()
USAGE = {"input_tokens": 100, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 5000, "output_tokens": 200}
COST = (100 * 0.10 + 5000 * 0.01 + 200 * 0.50) / 1_000_000


class Stand:
    """A real SDK client whose requests stay here: set `says` or `stop`, and read what was `sent`."""

    def __init__(self):
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self.reply))
        self.client = anthropic.Anthropic(api_key="made-up", http_client=http, max_retries=0)

    def reset(self):
        self.says = {"emergency": "no", "question": "none", "guide": "zoom-class", "answer": "zoom-class"}
        self.stop, self.fail_after, self.sent = "end_turn", None, []
        return self

    def reply(self, request):
        self.sent.append(json.loads(request.content))
        if self.fail_after is not None and len(self.sent) > self.fail_after:
            return httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "down"}})
        text = self.says if isinstance(self.says, str) else json.dumps(self.says)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "usage": USAGE,
            "stop_reason": self.stop, "stop_sequence": None,
            "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": text}]})


@pytest.fixture(scope="module")
def stand():
    return Stand()


@pytest.fixture
def ai(stand):
    return stand.reset()


def test_a_ticket_is_sent_with_every_guide_and_only_the_allowed_answers(ai):
    match = AiMatch(LIBRARY, ai.client).match("No sound in class")
    assert (match.answer, match.urgent) == ("zoom-class", None)
    assert match.cost == pytest.approx(COST)
    sent = ai.sent[0]
    assert sent["model"] == "claude-haiku-5-5" and sent["max_tokens"] == MAX_TOKENS
    assert all(f"## {sop}" in sent["system"][0]["text"] for sop in LIBRARY.sops)
    allowed = sent["output_config"]["format"]["schema"]["properties"]["answer"]["enum"]
    assert set(allowed) == {*LIBRARY.sops, ASK, ESCALATE, NONE}
    assert "No sound in class" in sent["messages"][0]["content"]
    assert ESCALATION_RULE in sent["system"][0]["text"]


def test_an_escalated_ticket_still_names_its_guide_for_the_handoff(ai):
    ai.says = {"emergency": "no", "question": "none", "guide": "zoom-class", "answer": ESCALATE}
    match = AiMatch(LIBRARY, ai.client).match("No sound for ten days, tried two fixes")
    assert (match.answer, match.guide, match.urgent) == (ESCALATE, "zoom-class", None)


@pytest.mark.parametrize("text, rule", [
    ("He says he wants to hurt himself", "safety"),
    ("A caller who is not on the account wants her login", "private-data"),
])
def test_a_safety_or_privacy_phrase_never_reaches_the_ai(ai, text, rule):
    match = AiMatch(LIBRARY, ai.client).match(text)
    assert (match.answer, match.urgent.id, match.cost) == (ESCALATE, rule, 0)
    assert ai.sent == []


def test_one_class_with_a_broken_app_is_left_to_its_guide(ai):
    ai.says = {"emergency": "no", "question": "none", "guide": "canvas-app", "answer": "canvas-app"}
    assert AiMatch(LIBRARY, ai.client).match("The textbook won't open for the whole class").answer == "canvas-app"


def test_an_emergency_the_ai_names_beats_its_answer_and_brings_the_fixed_message(ai):
    ai.says = {"emergency": "safety", "question": "none", "guide": "none", "answer": "zoom-class"}
    match = AiMatch(LIBRARY, ai.client).match("She said goodbye to everyone in a strange way")
    assert match.answer == ESCALATE
    assert match.urgent.message.startswith("Contact a person now.")


@pytest.mark.parametrize("stop, says", [("refusal", ""), ("max_tokens", ""), ("schema_enforcement_failed", "{"),
                                        ("end_turn", "{"), ("end_turn", "[]")])
def test_a_reply_that_cannot_be_used_is_no_answer_and_still_costs(ai, stop, says):
    ai.stop, ai.says = stop, says
    match = AiMatch(LIBRARY, ai.client).match("No sound in class")
    assert match.answer is None and match.problem
    assert match.cost == pytest.approx(COST)


def test_an_unclear_ticket_names_its_question_and_a_second_one_goes_to_a_person(ai):
    ai.says = {"emergency": "no", "question": "where", "guide": "none", "answer": ASK}
    matcher = AiMatch(LIBRARY, ai.client)
    first, after = matcher.match("It broke"), matcher.follow_up("It broke", "where", "I don't know")
    assert (first.answer, first.question) == (ASK, "where")
    assert (after.answer, after.question) == (PERSON, None)
    assert "I don't know" in ai.sent[-1]["messages"][0]["content"]


def test_the_question_is_chosen_in_a_step_of_its_own_and_only_for_a_vague_ticket(ai):
    matcher = AiMatch(LIBRARY, ai.client)
    matcher.match("No sound in class")
    assert len(ai.sent) == 1 and QUESTIONS["screen"] not in json.dumps(ai.sent)
    ai.says = {**ai.says, "answer": ASK, "question": "device"}
    match = matcher.match("It broke")
    assert (match.question, len(ai.sent)) == ("device", 3)
    assert match.cost == pytest.approx(2 * COST)
    assert ai.sent[1]["system"] == ai.sent[0]["system"], "the first answer never mentions the questions"
    assert QUESTIONS["screen"] in ai.sent[2]["system"][0]["text"]


@pytest.mark.parametrize("kind", ["private-data", "stolen-account"])
def test_an_account_emergency_is_told_apart_from_asking_for_a_login(ai, kind):
    ai.says = {"emergency": "stolen-account", "guide": "none", "answer": ESCALATE, "kind": kind}
    match = AiMatch(LIBRARY, ai.client).match("What's my teammate's login?")
    assert (match.answer, match.urgent.id) == (ESCALATE, kind)
    assert len(ai.sent) == 2 and match.cost == pytest.approx(2 * COST)


@pytest.mark.parametrize("text, reply", [("He was threatened", "Zoom"), ("It broke", "He was threatened")])
def test_a_safety_phrase_in_the_ticket_or_the_reply_is_caught_before_the_ai(ai, text, reply):
    match = AiMatch(LIBRARY, ai.client).follow_up(text, "where", reply)
    assert (match.answer, match.urgent.id, ai.sent) == (ESCALATE, "safety", [])


def test_safety_beats_privacy_when_the_ticket_and_the_reply_differ(ai):
    match = AiMatch(LIBRARY, ai.client).follow_up("She is not on the account", "where", "He was threatened")
    assert match.urgent.id == "safety"


def test_a_password_never_reaches_the_ai(ai):
    matcher = AiMatch(LIBRARY, ai.client)
    matcher.match("His password is BlueTiger42")
    matcher.follow_up("BlueTiger42 won't work", "screen", "It says ID 20931 is wrong. His password is BlueTiger42.")
    assert len(ai.sent) == 2
    assert "BlueTiger42" not in json.dumps(ai.sent) and "20931" not in json.dumps(ai.sent)


def test_a_ticket_right_less_often_than_before_is_named(tmp_path):
    older, log = tmp_path / "round-1.jsonl", tmp_path / "round-2.jsonl"
    for path, answers in ((older, ["zoom-class"]), (log, ["zoom-class", ESCALATE])):
        path.write_text("".join(json.dumps({"run": run, "ticket": "t0", "answer": answer}) + "\n"
                                for run, answer in enumerate(answers)), encoding="utf-8")
    assert score_ai.worse([Ticket("t0", "No sound", "zoom-class")], log, older) == ["t0"]
    assert score_ai.worse([Ticket("t0", "No sound", "zoom-class")], older, log) == []


TICKETS = [Ticket(f"t{number}", f"No sound {number}", "zoom-class") for number in range(12)]


def test_a_run_is_scored_logged_and_added_to_the_total(ai, tmp_path):
    log = tmp_path / "runs.jsonl"
    score_ai.run(ai.client, TICKETS, LIBRARY, log)
    printed = score_ai.run(ai.client, TICKETS, LIBRARY, log)
    assert "run 2" in printed and "12 of 12" in printed
    assert f"${24 * COST:.4f} of the $5.00 limit" in printed
    assert [entry["run"] for entry in score_ai.logged(log)] == [1] * 12 + [2] * 12


def test_a_round_names_the_answers_that_changed(ai, tmp_path, monkeypatch):
    log, answers = tmp_path / "round-2.jsonl", iter(["zoom-class", ESCALATE])
    real = score_ai.run

    def one_run(*arguments):
        ai.says = {"emergency": "no", "question": "none", "guide": "zoom-class", "answer": next(answers)}
        return real(*arguments)

    monkeypatch.setattr(score_ai, "run", one_run)
    printed = score_ai.run_round(ai.client, TICKETS[:1], LIBRARY, log, runs=2)
    assert "Answers that changed between runs: 1\n  t0  zoom-class, escalate" in printed
    assert "Unnecessary escalations: 1" in printed and f"This round cost ${2 * COST:.4f}" in printed


def test_a_saved_round_is_never_added_to(monkeypatch, tmp_path):
    monkeypatch.setattr(score_ai, "RESULTS", tmp_path)
    (tmp_path / "round-1.jsonl").write_text("kept", encoding="utf-8")
    with pytest.raises(SystemExit, match="already saved"):
        score_ai.main(["--round", "1"])
    assert (tmp_path / "round-1.jsonl").read_text(encoding="utf-8") == "kept"


def test_nothing_is_sent_once_the_limit_is_reached_by_every_round_together(ai, tmp_path):
    log = tmp_path / "round-2.jsonl"
    (tmp_path / "round-1.jsonl").write_text(json.dumps({"run": 1, "cost": 5.0}) + "\n", encoding="utf-8")
    printed = score_ai.run(ai.client, TICKETS, LIBRARY, log)
    assert ai.sent == []
    assert "stopped at the spending limit" in printed and "0 of 12" in printed


def test_every_paid_answer_is_logged_when_the_service_fails_midway(ai, tmp_path):
    ai.fail_after = 4
    log = tmp_path / "runs.jsonl"
    with pytest.raises(anthropic.InternalServerError):
        score_ai.run(ai.client, TICKETS, LIBRARY, log)
    assert len(score_ai.logged(log)) == 4
    assert len(ai.sent) < 4 + 2 * score_ai.AT_ONCE, "the tickets still waiting are dropped, not sent"
