# coach/ledger.py
"""What typed tickets have cost each day, in one place that every copy of the server shares. Money is in millionths of
a dollar, so adding it up is exact."""
import os
import random
import sqlite3
import time
from contextlib import closing
from functools import cached_property
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / ".spending.sqlite3"
COLLECTION = "tier-check-spending"
SECONDS = 5


class LedgerError(Exception):
    """The day's total can't be read or changed."""


class FileLedger:
    """For running on one computer. Each change is one statement, so two tickets at once can't both take the last of
    the money."""

    def __init__(self, path=LOCAL):
        self._path = path

    def _run(self, statement, values):
        try:
            with closing(sqlite3.connect(self._path, timeout=SECONDS, isolation_level=None)) as file:
                file.execute("CREATE TABLE IF NOT EXISTS days (day TEXT PRIMARY KEY, spent INTEGER NOT NULL)")
                done = file.execute(statement, values)
                return done.fetchone() if done.description else done.rowcount
        except sqlite3.Error as problem:
            raise LedgerError("the file can't be used") from problem

    def spent(self, day):
        return (self._run("SELECT spent FROM days WHERE day = ?", (day,)) or (0,))[0]

    def hold(self, day, amount, cap):
        """Adds the amount and returns True, or changes nothing and returns False if it would go past the cap."""
        self._run("INSERT OR IGNORE INTO days VALUES (?, 0)", (day,))
        return self._run("UPDATE days SET spent = spent + ? WHERE day = ? AND spent + ? <= ?",
                         (amount, day, amount, cap)) == 1

    def give_back(self, day, amount):
        self._run("UPDATE days SET spent = spent - ? WHERE day = ?", (amount, day))


class CloudLedger:
    """For the public site: one small record a day in Google's Firestore, holding only the total. Every call has a time
    limit. A save is never sent twice by the library, which could count the same money twice."""

    @cached_property
    def _google(self):
        try:
            from google.api_core import exceptions, retry
            from google.auth.exceptions import GoogleAuthError
            from google.cloud import firestore
        except ImportError as problem:
            raise LedgerError("the database library isn't installed") from problem
        failures = (exceptions.GoogleAPIError, GoogleAuthError, OSError, ValueError)
        return firestore, retry, failures, (exceptions.Conflict, exceptions.FailedPrecondition)

    @cached_property
    def _client(self):
        return self._google[0].Client()

    def _record(self, day):
        return self._client.collection(COLLECTION).document(day)

    def _read(self, record):
        """The saved record as it is now, and the total in it."""
        found = record.get(timeout=SECONDS, retry=self._google[1].Retry(initial=0.1, timeout=SECONDS))
        spent = found.get("spent") if found.exists else 0
        if type(spent) is not int or spent < 0:
            raise LedgerError("the day's total isn't a number that makes sense")
        return found, spent

    def spent(self, day):
        failures = self._google[2]
        try:
            return self._read(self._record(day))[1]
        except failures as problem:
            raise LedgerError("the database can't be read") from problem

    def hold(self, day, amount, cap):
        """As FileLedger's. The save goes through only if the total is still the one just read; if another copy of the
        server changed it meanwhile, this reads it again."""
        _, _, failures, changed = self._google
        stop = time.monotonic() + SECONDS
        try:
            record = self._record(day)
            while time.monotonic() < stop:
                found, spent = self._read(record)
                if spent + amount > cap:
                    return False
                try:
                    self._save(record, found, spent + amount)
                    return True
                except changed:
                    time.sleep(random.uniform(0, 0.05))
        except failures as problem:
            raise LedgerError("the database can't be changed") from problem
        raise LedgerError("the total kept changing")

    def _save(self, record, found, total):
        if found.exists:
            unchanged = self._client.write_option(last_update_time=found.update_time)
            record.update({"spent": total}, option=unchanged, timeout=SECONDS, retry=None)
        else:
            record.create({"spent": total}, timeout=SECONDS, retry=None)

    def give_back(self, day, amount):
        firestore, _, failures, _ = self._google
        try:
            self._record(day).update({"spent": firestore.Increment(-amount)}, timeout=SECONDS, retry=None)
        except failures as problem:
            raise LedgerError("the database can't be changed") from problem

    def forget(self, day):
        """Deletes a day. Only try_ledger.py uses it, on its made-up one."""
        try:
            self._record(day).delete(timeout=SECONDS, retry=None)
        except self._google[2] as problem:
            raise LedgerError("the database can't be changed") from problem


def shared_ledger():
    """The database on Google Cloud Run, which sets K_SERVICE, and a file anywhere else."""
    return CloudLedger() if os.environ.get("K_SERVICE") else FileLedger()
