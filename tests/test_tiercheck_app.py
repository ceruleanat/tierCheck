# tests/test_tiercheck_app.py
import logging
import os

import anthropic
import pytest
from fastapi.testclient import TestClient

from coach.explain import NOT_FOUND, UNCHECKED, WEEK_LONG, WHY
from coach.ledger import FileLedger, LedgerError
from coach.limits import DAY_CAP, TICKETS_EACH, _today
from coach.reply import MESSAGES
from coach.samples import SHOWN
from tiercheck_app import MAX_BYTES, connect, make_app

from .test_coach_ai import LIBRARY, Stand

SAFETY = next(rule for rule in LIBRARY.urgent if rule.id == "safety")
VAGUE = {"emergency": "no", "guide": "none", "answer": "ask", "question": "where"}
WEEK = "No sound for ten days. She rejoined and restarted."
ESCALATED = {"emergency": "no", "guide": "zoom-class", "answer": "escalate", "kind": WEEK_LONG,
             "words": "No sound for ten days", "tried": ["She rejoined", "restarted"], "lasted": "ten days"}


class NoLedger:
    def spent(self, day):
        raise LedgerError("gone")

    def hold(self, day, amount, cap):
        raise LedgerError("gone")


def no_ai():
    raise AssertionError("the AI was asked for")


def signed_out():
    raise anthropic.AnthropicError("no key")


@pytest.fixture
def ai():
    return Stand().reset()


@pytest.fixture
def ledger(tmp_path):
    return FileLedger(tmp_path / "spending.sqlite3")


@pytest.fixture
def site(ai, ledger):
    return TestClient(make_app(ledger, lambda: ai.client))


def rows(said):
    return dict(said["rows"])


def test_the_page_opens_with_safe_headers(site):
    page = site.get("/")
    assert page.status_code == 200 and "Tier Check" in page.text
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert site.get("/docs").status_code == site.get("/openapi.json").status_code == 404
    assert all(f'"id": "{name}"' in page.text for name in SHOWN)


@pytest.mark.parametrize("connect", [no_ai, signed_out])
def test_samples_never_reach_the_ai_or_the_limits(connect):
    site = TestClient(make_app(NoLedger(), connect))
    said = {name: site.post("/answer", json={"sample": name}).json() for name in SHOWN}
    assert [said[name]["view"] for name in SHOWN] == ["guide", "question", "escalate", "escalate", "safety", "nofit"]
    assert said["p12"]["guide"] == "zoom-class"
    assert rows(said["p58"])["In the caller's words"] == ["“No sound in Zoom for ten days”"]
    assert "outage" in said["p25"]["message"]
    assert "What was tried" not in rows(said["p25"]), "the caller didn't say, so there is no line for it"
    assert [name for name in SHOWN if said[name].get("outage")] == ["p25"]
    reply = said["v04"]["reply"]
    assert site.post("/reply", json={"sample": "v04", "reply": reply}).json()["view"] == "guide"
    for sent in ({"sample": "p12", "guide": "zoom-class", "done": [1, 2]}, {"sample": "v04"}, {"sample": "p31"},
                 {"sample": "v04", "reply": reply, "guide": "zoom-class"}):
        handoff = site.post("/handoff", json=sent)
        assert handoff.status_code == 200 and handoff.json()["view"] == "handoff"
        assert "not mentioned" not in handoff.text
        assert [title for title, _ in handoff.json()["said"]] == ["The ticket"] + ["They also said"] * ("reply" in sent)


@pytest.mark.parametrize("path, sent, calls", [
    ("/answer", {"text": "He says he wants to hurt himself"}, 0),
    ("/answer", {"text": "He wants to hurt\u200b himself"}, 0),
    ("/reply", {"text": "It broke", "question": "where", "reply": "She was threatened"}, 0),
    ("/handoff", {"text": "He says he wants to hurt himself"}, 0),
    ("/answer", {"text": "Something the phrases miss"}, 1),
])
def test_safety_shows_only_its_fixed_message(site, ai, ledger, path, sent, calls):
    ai.says = {"emergency": "safety", "guide": "zoom-class", "answer": "zoom-class"}
    said = site.post(path, json=sent).json()
    assert said == {"view": "safety", "title": SAFETY.title, "message": SAFETY.message}
    assert len(ai.sent) == calls and bool(ledger.spent(_today())) == bool(calls)


def test_a_question_is_asked_only_once(site, ai):
    ai.says = VAGUE
    first = site.post("/answer", json={"text": "It broke"}).json()
    assert (first["view"], first["question"]) == ("question", "where") and "Canvas" in first["asks"]
    second = site.post("/reply", json={"text": "It broke", "question": "where", "reply": "I don't know"}).json()
    assert second == {"view": "nofit", "message": MESSAGES["person"]}
    text = site.post("/handoff", json={"text": "It broke", "question": "where", "reply": "I don't know"}).json()["text"]
    assert text.endswith("The ticket: It broke\nThey also said: I don't know")


def test_a_typed_escalation_says_why_in_the_callers_words(site, ai):
    ai.says = ESCALATED
    said = site.post("/answer", json={"text": WEEK}).json()
    assert (said["view"], said["ai"], said["guide"]) == ("escalate", True, "zoom-class")
    assert rows(said)["Why it's escalated"] == [WHY[WEEK_LONG]]
    assert rows(said)["What was tried"] == ["“She rejoined”", "“restarted”"]
    assert rows(said)["How long it's been going on"] == ["“ten days”"]
    assert said["said"] == [["The ticket", [WEEK]]] and WEEK in said["text"]
    assert "Guide steps left" not in rows(said), "nobody has worked through the guide yet"
    ai.says = {**ESCALATED, "words": "The school is on fire"}
    assert rows(site.post("/answer", json={"text": WEEK}).json())["In the caller's words"] == [NOT_FOUND]


def test_an_escalation_still_shows_when_its_reason_cannot_be_written(site, ai):
    ai.says, ai.fail_after = ESCALATED, 1
    said = site.post("/answer", json={"text": WEEK}).json()
    assert said["view"] == "escalate" and rows(said)["In the caller's words"] == [UNCHECKED]


@pytest.mark.parametrize("emergency, outage", [("outage", True), ("stolen-account", False), ("private-data", False)])
def test_only_an_outage_can_be_called_a_mistake(site, ai, emergency, outage):
    ai.says = {**ESCALATED, "emergency": emergency, "kind": emergency}
    said = site.post("/answer", json={"text": "Something is wrong"}).json()
    assert (said["view"], said["outage"], said["guide"]) == ("escalate", outage, None)


def test_a_privacy_phrase_escalates_without_the_ai(site, ai):
    said = site.post("/answer", json={"text": "A neighbor who is not on the account wants her schedule"}).json()
    assert (said["view"], said["ai"], said["outage"]) == ("escalate", False, False) and "Share nothing" in said["message"]
    assert ai.sent == []


def test_a_handoff_lists_the_steps_checked_off(site, ai):
    ai.says = ESCALATED
    said = site.post("/handoff", json={"text": WEEK, "guide": "zoom-class", "done": [1, 3]}).json()
    steps = [step.do for step in LIBRARY.sops["zoom-class"].steps]
    assert rows(said)["Steps checked off"] == [steps[0], steps[2]]
    assert rows(said)["Guide steps left"] == [steps[1], *steps[3:]]
    assert rows(said)["Why it's escalated"] == ["Still stuck after 2 of 6 steps."]


def test_a_changed_sample_reply_counts_as_typed(site, ai):
    ai.says = {"emergency": "no", "guide": "canvas-app", "answer": "canvas-app"}
    assert site.post("/reply", json={"sample": "v04", "reply": "In Canvas"}).json()["guide"] == "canvas-app"
    assert len(ai.sent) == 1 and "In Canvas" in ai.sent[0]["messages"][0]["content"]


@pytest.mark.parametrize("ledger_now, why, status", [("full", "day", 429), ("gone", "uncounted", 503)])
def test_a_blocked_ticket_says_why(ai, ledger, ledger_now, why, status):
    if ledger_now == "full":
        assert ledger.hold(_today(), DAY_CAP, DAY_CAP)
    site = TestClient(make_app(ledger if ledger_now == "full" else NoLedger(), lambda: ai.client))
    for path, sent in (("/answer", {}), ("/reply", {"question": "where", "reply": "Zoom"})):
        said = site.post(path, json={"text": "It broke", **sent})
        assert (said.status_code, said.json()) == (status, {"view": "limit", "why": why})
    handoff = site.post("/handoff", json={"text": "It broke"}).json()
    assert handoff["view"] == "handoff" and rows(handoff)["In the caller's words"] == [UNCHECKED]
    assert ai.sent == [] and site.post("/answer", json={"sample": "p12"}).json()["view"] == "guide"


def test_a_visitor_gets_ten_typed_tickets(site):
    said = [site.post("/answer", json={"text": "No sound"}).json() for _ in range(TICKETS_EACH + 1)]
    assert [each["view"] for each in said] == ["guide"] * TICKETS_EACH + ["limit"]
    assert said[-1]["why"] == "visitor"


def test_the_ai_being_down_is_not_an_answer(ai, ledger):
    ai.fail_after = 0
    for connect in (lambda: ai.client, signed_out):
        site = TestClient(make_app(ledger, connect))
        said = site.post("/answer", json={"text": "No sound"})
        assert (said.status_code, said.json()) == (503, {"view": "unavailable"})
        assert site.post("/handoff", json={"text": "No sound"}).json()["view"] == "handoff"
    ai.reset().stop = "max_tokens"
    site = TestClient(make_app(ledger, lambda: ai.client))
    assert site.post("/answer", json={"text": "No sound"}).json() == {"view": "unavailable"}


@pytest.mark.parametrize("path, sent, status", [
    ("/answer", {}, 422), ("/answer", {"text": "  \u200b\n"}, 422), ("/answer", {"text": "a" * 601}, 422),
    ("/answer", {"text": 5}, 422), ("/answer", {"sample": "h01"}, 422), ("/answer", {"sample": ["p12"]}, 422),
    ("/answer", [], 400), ("/reply", {"text": "It broke", "reply": "Zoom"}, 422),
    ("/reply", {"text": "It broke", "question": "made-up", "reply": "Zoom"}, 422),
    ("/reply", {"text": "It broke", "question": "where", "reply": ""}, 422),
    ("/reply", {"sample": "p12", "reply": "Zoom"}, 422), ("/handoff", {"text": "It broke", "guide": "made-up"}, 422),
    ("/handoff", {"text": "It broke", "guide": {}}, 422),
    ("/handoff", {"text": "It broke", "guide": "zoom-class", "done": [7]}, 422),
    ("/handoff", {"text": "It broke", "guide": "zoom-class", "done": [True]}, 422),
    ("/handoff", {"text": "It broke", "done": "12"}, 422),
])
def test_a_bad_request_is_refused(site, ai, path, sent, status):
    said = site.post(path, json=sent)
    assert said.status_code == status and said.json()["error"].endswith(".")
    assert ai.sent == []


def test_a_missing_ai_sign_in_is_the_ai_being_down(ledger, monkeypatch, tmp_path):
    for name in [name for name in os.environ if name.startswith("ANTHROPIC")]:
        monkeypatch.delenv(name)
    for name in ("USERPROFILE", "HOME", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path))
    connect.cache_clear()
    site = TestClient(make_app(ledger, connect))
    typed = {"text": "It broke", "question": "where", "reply": "In Zoom"}
    for path in ("/answer", "/reply"):
        said = site.post(path, json=typed)
        assert (said.status_code, said.json()) == (503, {"view": "unavailable"})
    said = site.post("/handoff", json={"text": "It broke", "guide": "zoom-class", "done": [1]})
    assert (said.status_code, said.json()["view"]) == (200, "handoff")


def test_a_request_that_is_not_json_or_is_too_big_is_refused(site):
    json_type = {"content-type": "application/json"}
    assert site.post("/answer", content='{"text": "hi"}', headers={"content-type": "text/plain"}).status_code == 415
    assert site.post("/answer", content="{", headers=json_type).status_code == 400
    assert site.post("/answer", content=b'"\xff"', headers=json_type).status_code == 400
    assert site.post("/answer", content="[" * (MAX_BYTES + 1), headers=json_type).status_code == 413
    assert site.post("/answer", content="[" * 9000, headers=json_type).status_code == 400
    assert site.post("/answer", content='{"text": "\\ud800"}', headers=json_type).status_code == 422


def test_typed_words_are_never_logged_or_saved(site, ai, ledger, caplog, capfd, tmp_path):
    caplog.set_level(logging.INFO)
    secret, typed = "marmalade", {"text": "marmalade broke", "question": "where", "reply": "marmalade"}
    for path in ("/answer", "/reply", "/handoff"):
        site.post(path, json=typed)
    ai.fail_after = 0
    site.post("/answer", json=typed)
    broken = TestClient(make_app(ledger, lambda: 1 / 0), raise_server_exceptions=False)
    failed = broken.post("/answer", json=typed)
    assert (failed.status_code, failed.json()["error"][-1]) == (500, ".")
    printed = capfd.readouterr()
    assert "ZeroDivisionError" in caplog.text, "what went wrong is still logged, by its name only"
    for kept in (caplog.text, printed.out, printed.err, failed.text):
        assert secret not in kept and "division by zero" not in kept
    assert all(secret.encode() not in file.read_bytes() for file in tmp_path.rglob("*") if file.is_file())
