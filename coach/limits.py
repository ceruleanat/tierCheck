# coach/limits.py
"""Stops typed tickets from costing too much. The money is set aside before the AI is called, never after."""
import hashlib
import ipaddress
import json
import logging
import math
import secrets
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Lock

import anthropic

from coach.ai_match import PRICES, cost_of
from coach.ledger import LedgerError

MILLION = 1_000_000
TICKETS_EACH = 10
DAY_CAP = MILLION // 4
# Millionths of a dollar set aside for one ticket: more than its longest text and answers could cost.
HOLD = 15_000
MOST_VISITORS = 50_000
VISITOR_FULL, DAY_FULL, UNCOUNTED = "visitor", "day", "uncounted"

log = logging.getLogger("tiercheck")


class Blocked(Exception):
    """A typed ticket that wasn't sent. `why` is VISITOR_FULL, DAY_FULL or UNCOUNTED."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


def worst_cost(request):
    """The most a request could cost: no token is shorter than one byte, and the answer uses every token allowed."""
    _, written, _, output = PRICES[request["model"]]
    size = len(json.dumps(request, ensure_ascii=False).encode())
    return math.ceil(size * written + request["max_tokens"] * output)


class Meter:
    """Stands in for the AI client during one ticket, and adds up what it cost."""

    def __init__(self, client):
        self._client, self.spent, self.messages = client, 0, self

    def create(self, **request):
        worst = worst_cost(request)
        if self.spent + worst > HOLD:
            raise Blocked(DAY_FULL)
        # Counted in full until the real cost is known: a request that fails or can't be read may still be billed.
        self.spent += worst
        try:
            response = self._client.messages.create(**request)
        except anthropic.APIStatusError:
            self.spent -= worst
            raise
        self.spent += math.ceil(round(cost_of(request["model"], response.usage) * MILLION, 6)) - worst
        return response


class Visitors:
    """How much each visitor has used today, under a scrambled address, and only in memory."""

    def __init__(self):
        self._lock, self._day = Lock(), None

    def _key(self, address, kind):
        return hashlib.blake2b(f"{kind} {address}".encode(), key=self._secret).digest()

    def take(self, address, kind, day):
        """Counts one more, or returns False when this visitor has none left."""
        with self._lock:
            if day != self._day:
                self._day, self._used, self._secret = day, Counter(), secrets.token_bytes(32)
            key = self._key(address, kind)
            if self._used[key] >= TICKETS_EACH or key not in self._used and len(self._used) >= MOST_VISITORS:
                return False
            self._used[key] += 1
            return True

    def give_back(self, address, kind, day):
        with self._lock:
            if day == self._day:
                self._used[self._key(address, kind)] -= 1


def visitor_address(headers, peer, behind_google):
    """Who is asking. Google adds the real address last, so anything a visitor wrote before it is ignored, even on a
    line of its own. One home can hold a whole block of the longer IPv6 addresses, so those count together."""
    said = ",".join(headers.getlist("x-forwarded-for")).rsplit(",", 1)[-1].strip() if behind_google else ""
    try:
        address = ipaddress.ip_address(said or peer)
    except ValueError:
        return "unknown"
    if address.version == 6:
        return str(address.ipv4_mapped or ipaddress.ip_network((address, 64), strict=False).network_address)
    return str(address)


def _today():
    return datetime.now(UTC).date().isoformat()


class Limits:
    def __init__(self, ledger, today=_today):
        self._ledger, self._today, self._visitors = ledger, today, Visitors()

    @contextmanager
    def ticket(self, client, visitor, kind):
        """Yields the client to use for one typed ticket, or raises Blocked before anything is sent."""
        day = self._today()
        if not self._visitors.take(visitor, kind, day):
            raise Blocked(VISITOR_FULL)
        try:
            why = None if self._ledger.hold(day, HOLD, DAY_CAP) else DAY_FULL
        except LedgerError:
            why = UNCOUNTED
        if why:
            self._visitors.give_back(visitor, kind, day)
            log.warning("typed ticket blocked: %s", why)
            raise Blocked(why)
        meter = Meter(client)
        try:
            yield meter
        finally:
            self._settle(day, HOLD - meter.spent)

    def _settle(self, day, unused):
        """What isn't given back stays counted as spent, so a failure here can only lower the limit."""
        try:
            self._ledger.give_back(day, unused)
        except LedgerError:
            log.warning("money set aside for a ticket was not given back")
