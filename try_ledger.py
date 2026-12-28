# try_ledger.py
"""Tries the shared daily total on Google's real Firestore, on two made-up days it deletes afterwards. It needs
requirements-cloud.txt, a Google sign-in, and a project that already has a database. It never calls the AI."""
import argparse
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

from coach.ledger import CloudLedger, LedgerError
from coach.limits import DAY_CAP, DAY_FULL, HOLD, MILLION, Blocked, Limits

COPIES = 12


def together(work):
    with ThreadPoolExecutor(COPIES) as pool:
        return list(pool.map(work, range(COPIES)))


def tried(connect, day):
    """Each check and whether it passed. `connect` makes a new ledger, as each copy of the site does."""
    def hold(_):
        try:
            return connect().hold(day, 10, 50)
        except LedgerError:
            return False

    first = connect()
    yield "a new day starts at nothing", first.spent(day) == 0
    yield "money is set aside", first.hold(day, 60, 100)
    yield "nothing is set aside past the limit", not first.hold(day, 60, 100)
    first.give_back(day, 50)
    yield "what wasn't used is given back, and another copy sees it", connect().spent(day) == 10
    held = sum(together(hold))
    yield f"{COPIES} copies asking together stop exactly at the limit", first.spent(day) == 10 + held * 10 == 50


def stopped(connect, day):
    """The site's own daily limit. Each made-up ticket is from a new visitor on a new copy of the site, and uses all
    the money set aside for it."""
    def ticket(visitor):
        try:
            with Limits(connect(), lambda: day).ticket(None, visitor, "answer") as meter:
                meter.spent = HOLD
        except Blocked as blocked:
            return blocked.why
        return "sent"

    limit, most = f"${DAY_CAP / MILLION:.2f}", DAY_CAP // HOLD
    alone = [ticket(f"alone {number}") for number in range(most - 4)]
    yield f"{len(alone)} tickets are sent while there is money", set(alone) == {"sent"}
    sent = together(lambda number: ticket(f"together {number}")).count("sent")
    yield f"of {COPIES} more at the same moment, only the 4 that fit under {limit} are sent", sent == 4
    yield f"the next ticket is refused because of the {limit} limit", ticket("late") == DAY_FULL
    spent = connect().spent(day)
    yield f"the total is ${spent / MILLION:.3f}, and one more would pass {limit}", spent <= DAY_CAP < spent + HOLD


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="the Google Cloud project that holds the database")
    os.environ["GOOGLE_CLOUD_PROJECT"] = parser.parse_args(arguments).project
    passed = []
    for checks in (tried, stopped):
        day = f"try-{uuid.uuid4().hex}"
        try:
            for check, right in checks(CloudLedger, day):
                passed.append(right)
                print("ok   " if right else "WRONG", check)
            CloudLedger().forget(day)
            print("The made-up day was deleted.")
        except LedgerError as problem:
            sys.exit(f"Stopped: {problem}. {problem.__cause__}\nIf a record named {day} was made, delete it by hand.")
    return 0 if all(passed) else 1


if __name__ == "__main__":
    sys.exit(main())
