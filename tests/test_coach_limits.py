# tests/test_coach_limits.py
from concurrent.futures import ThreadPoolExecutor

import anthropic
import httpx2
import pytest
from starlette.datastructures import Headers

from coach.ai_match import AiMatch, Match
from coach.explain import explain
from coach.ledger import CloudLedger, FileLedger, LedgerError, shared_ledger
from coach.limits import (DAY_CAP, DAY_FULL, HOLD, TICKETS_EACH, UNCOUNTED, VISITOR_FULL, Blocked, Limits, Visitors,
                          visitor_address, worst_cost)
from coach.tickets import ESCALATE

from .test_coach_ai import COST, LIBRARY, Stand

DAY = "2026-12-27"
SPENT = round(COST * 1_000_000)


@pytest.fixture
def ai():
    return Stand().reset()


@pytest.fixture
def ledger(tmp_path):
    return FileLedger(tmp_path / "spending.sqlite3")


def limits(ledger, day=DAY):
    return Limits(ledger, today=lambda: day)


def ask(rules, client, visitor="192.0.2.1", kind="ticket"):
    with rules.ticket(client, visitor, kind) as meter:
        return AiMatch(LIBRARY, meter).match("No sound in class")


def test_the_day_is_charged_what_a_ticket_really_cost(ai, ledger):
    ask(limits(ledger), ai.client)
    ask(limits(ledger), ai.client)
    assert ledger.spent(DAY) == 2 * SPENT


def test_a_restart_or_a_second_copy_counts_in_the_same_place(ai, ledger, tmp_path):
    assert ledger.hold(DAY, DAY_CAP - HOLD, DAY_CAP)
    second = FileLedger(tmp_path / "spending.sqlite3")
    ask(limits(second), ai.client)
    with pytest.raises(Blocked) as blocked:
        ask(limits(FileLedger(tmp_path / "spending.sqlite3")), ai.client)
    assert blocked.value.why == DAY_FULL and len(ai.sent) == 1, "the AI isn't called once the day is full"


def test_tickets_at_the_same_moment_cannot_go_past_the_cap(tmp_path):
    room = 5

    def hold(_):
        return FileLedger(tmp_path / "spending.sqlite3").hold(DAY, HOLD, room * HOLD)

    with ThreadPoolExecutor(20) as pool:
        assert sum(pool.map(hold, range(40))) == room


def test_the_cap_starts_again_the_next_day(ai, ledger):
    ledger.hold(DAY, DAY_CAP, DAY_CAP)
    assert ask(limits(ledger, "2026-12-28"), ai.client).answer == "zoom-class"


class Broken:
    def hold(self, *_):
        raise LedgerError("the database is down")


def test_a_count_that_cannot_be_checked_blocks_the_ticket(ai, tmp_path):
    for ledger in (Broken(), FileLedger(tmp_path / "no such folder" / "spending.sqlite3")):
        with pytest.raises(Blocked) as blocked:
            ask(limits(ledger), ai.client)
        assert blocked.value.why == UNCOUNTED
    assert ai.sent == []


def test_a_blocked_ticket_is_not_taken_from_the_visitor(ai, ledger):
    rules = limits(Broken())
    for _ in range(TICKETS_EACH + 1):
        with pytest.raises(Blocked) as blocked:
            ask(rules, ai.client)
    assert blocked.value.why == UNCOUNTED


def test_a_visitor_gets_ten_tickets_and_others_still_get_theirs(ai, ledger):
    rules = limits(ledger)
    for _ in range(10):
        ask(rules, ai.client)
    with pytest.raises(Blocked) as blocked:
        ask(rules, ai.client)
    assert blocked.value.why == VISITOR_FULL and len(ai.sent) == 10
    assert ask(rules, ai.client, visitor="192.0.2.2").answer == ask(rules, ai.client, kind="reply").answer


def test_visitors_start_again_each_day_and_their_addresses_are_never_kept():
    visitors = Visitors()
    assert all(visitors.take("192.0.2.1", "ticket", DAY) for _ in range(TICKETS_EACH))
    assert not visitors.take("192.0.2.1", "ticket", DAY)
    assert "192.0.2.1" not in repr(vars(visitors))
    assert visitors.take("192.0.2.1", "ticket", "2026-12-28")


@pytest.mark.parametrize("sent, address", [
    ([], "10.0.0.9"),
    (["1.2.3.4, 203.0.113.7"], "203.0.113.7"),
    (["1.2.3.4", "203.0.113.7"], "203.0.113.7"),
    (["2001:db8:1:2:aaaa::1"], "2001:db8:1:2::"),
    (["made up"], "unknown"),
])
def test_a_visitor_cannot_pick_their_own_address(sent, address):
    headers = Headers(raw=[(b"x-forwarded-for", line.encode()) for line in sent])
    assert visitor_address(headers, "10.0.0.9", behind_google=True) == address
    assert visitor_address(headers, "10.0.0.9", behind_google=False) == "10.0.0.9"


def failing(respond):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(respond))
    return anthropic.Anthropic(api_key="made-up", http_client=http, max_retries=0)


def test_a_refused_request_is_free_and_one_that_never_answered_is_charged_in_full(ledger):
    def refuse(request):
        return httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}})

    def hang(request):
        raise httpx2.ReadTimeout("too slow", request=request)

    with pytest.raises(anthropic.APIStatusError):
        ask(limits(ledger), failing(refuse))
    assert ledger.spent(DAY) == 0
    with pytest.raises(anthropic.APITimeoutError):
        ask(limits(ledger), failing(hang))
    assert SPENT < ledger.spent(DAY) <= HOLD, "it may still be billed, so the most it could cost is counted"


@pytest.mark.parametrize("garbled", [b'{"id":', b'{"id": "x", "type": "message"}'])
def test_an_answer_that_cannot_be_read_is_charged_in_full(ledger, garbled):
    def respond(request):
        return httpx2.Response(200, content=garbled, headers={"content-type": "application/json"})

    with pytest.raises((ValueError, AttributeError)):
        ask(limits(ledger), failing(respond))
    assert SPENT < ledger.spent(DAY) <= HOLD, "it was probably billed, so the most it could cost is counted"


def test_no_ticket_can_cost_more_than_is_set_aside(ai):
    longest = "😀" * 600
    ai.says = {"emergency": "stolen-account", "guide": "zoom-class", "answer": ESCALATE, "kind": "private-data"}
    matcher = AiMatch(LIBRARY, ai.client)
    match = matcher.follow_up(longest, "where", longest)
    ai.says = {"kind": "other", "words": "", "tried": [], "lasted": ""}
    explain(matcher, LIBRARY, Match(ESCALATE, match.urgent, guide="zoom-class"), longest, "where", longest)
    escalated = list(ai.sent)
    ai.reset().says = {"emergency": "no", "guide": "none", "answer": "ask", "question": "where"}
    matcher.match(longest)
    assert (len(escalated), len(ai.sent)) == (3, 2)
    for requests in (escalated, ai.sent):
        assert sum(map(worst_cost, requests)) <= HOLD


def test_a_ticket_that_asks_for_more_than_was_set_aside_is_stopped(ai, ledger):
    with pytest.raises(Blocked), limits(ledger).ticket(ai.client, "192.0.2.1", "ticket") as meter:
        meter.messages.create(model="claude-haiku-5-5", max_tokens=HOLD * 3, messages=[])
    assert ai.sent == []


def test_the_shared_count_is_the_database_on_the_server_and_a_file_here(monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    assert isinstance(shared_ledger(), FileLedger)
    monkeypatch.setenv("K_SERVICE", "tier-check")
    assert isinstance(shared_ledger(), CloudLedger)
