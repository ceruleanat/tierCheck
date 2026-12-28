# tests/test_coach_cloud_ledger.py
"""Google's own library against a small stand-in database on this computer. Skipped unless the library is installed."""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import pytest

import try_ledger
from coach import ledger as ledgers
from coach.ledger import CloudLedger, LedgerError

pytest.importorskip("google.cloud.firestore")
import grpc  # noqa: E402
from google.cloud.firestore_v1 import types  # noqa: E402

DAY = "2026-12-27"
SERVICE = "google.firestore.v1.Firestore"


class StandInDatabase:
    """Keeps one number, and refuses a save that expected a different version of it."""

    def __init__(self):
        self.spent, self.version, self.refused, self.lock, self.lose_replies = None, 1, 0, Lock(), False
        self.server = grpc.server(ThreadPoolExecutor(20))
        self.port = self.server.add_insecure_port("127.0.0.1:0")
        unary, stream = grpc.unary_unary_rpc_method_handler, grpc.unary_stream_rpc_method_handler
        calls = {"BatchGetDocuments": (stream, self.get, types.BatchGetDocumentsRequest, types.BatchGetDocumentsResponse),
                 "Commit": (unary, self.commit, types.CommitRequest, types.CommitResponse)}
        self.server.add_generic_rpc_handlers([grpc.method_handlers_generic_handler(SERVICE, {
            name: kind(does, request_deserializer=asked.deserialize, response_serializer=told.serialize)
            for name, (kind, does, asked, told) in calls.items()})])
        self.server.start()

    def get(self, request, context):
        with self.lock:
            spent, changed = self.spent, {"seconds": self.version}
        if spent is None:
            yield types.BatchGetDocumentsResponse(missing=request.documents[0], read_time=changed)
        else:
            fields = {"spent": types.Value(integer_value=spent)}
            found = types.Document(name=request.documents[0], fields=fields, create_time=changed, update_time=changed)
            yield types.BatchGetDocumentsResponse(found=found, read_time=changed)

    def commit(self, request, context):
        with self.lock:
            write, = request.writes
            expected = types.Precondition.pb(write.current_document)
            kind = expected.WhichOneof("condition_type")
            if kind == "exists" and expected.exists != (self.spent is not None):
                self.refused += 1
                context.abort(grpc.StatusCode.NOT_FOUND if expected.exists else grpc.StatusCode.ALREADY_EXISTS, "no")
            if kind == "update_time" and expected.update_time.seconds != self.version:
                self.refused += 1
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, "changed by someone else")
            self.version += 1
            if write.delete:
                self.spent = None
            if write.update.fields:
                self.spent = write.update.fields["spent"].integer_value
            for change in write.update_transforms:
                self.spent += change.increment.integer_value
            if self.lose_replies:
                context.abort(grpc.StatusCode.UNAVAILABLE, "saved, but the answer was lost")
            now = {"seconds": self.version}
        return types.CommitResponse(write_results=[types.WriteResult(update_time=now)], commit_time=now)


@pytest.fixture
def database(monkeypatch):
    standing_in = StandInDatabase()
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", f"127.0.0.1:{standing_in.port}")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "made-up")
    yield standing_in
    standing_in.server.stop(None).wait()


def test_money_is_held_up_to_the_cap_and_given_back(database):
    ledger = CloudLedger()
    assert ledger.spent(DAY) == 0
    assert ledger.hold(DAY, 60, 100) and not ledger.hold(DAY, 60, 100)
    ledger.give_back(DAY, 50)
    assert ledger.spent(DAY) == 10 and ledger.hold(DAY, 60, 100)
    assert CloudLedger().spent(DAY) == 70, "a restarted copy reads the same total"


def test_the_check_for_the_real_database_passes_here_and_leaves_nothing(database, capsys):
    assert try_ledger.main(["--project", "made-up"]) == 0
    assert "WRONG" not in capsys.readouterr().out and database.spent is None


def test_copies_of_the_server_that_ask_together_never_pass_the_cap(database):
    def hold(_):
        try:
            return CloudLedger().hold(DAY, 10, 50)
        except LedgerError:
            return False

    with ThreadPoolExecutor(8) as pool:
        held = sum(pool.map(hold, range(24)))
    assert database.spent == held * 10 == 50
    assert database.refused, "at least two copies did read the total at the same time"


def test_a_save_whose_answer_is_lost_is_not_sent_again(database):
    database.spent, database.lose_replies = 50, True
    with pytest.raises(LedgerError):
        CloudLedger().give_back(DAY, 10)
    assert database.spent == 40


def test_a_total_that_makes_no_sense_is_an_error(database):
    database.spent = -5
    with pytest.raises(LedgerError):
        CloudLedger().hold(DAY, 10, 50)


@pytest.mark.parametrize("ask", [lambda it: it.spent(DAY), lambda it: it.hold(DAY, 10, 50),
                                 lambda it: it.give_back(DAY, 10)], ids=["spent", "hold", "give_back"])
def test_a_database_that_is_gone_is_an_error_soon(database, monkeypatch, ask):
    monkeypatch.setattr(ledgers, "SECONDS", 1)
    database.server.stop(None).wait()
    began = time.monotonic()
    with pytest.raises(LedgerError):
        ask(CloudLedger())
    assert time.monotonic() - began < 5, "a visitor isn't left waiting on the library's own long retries"
