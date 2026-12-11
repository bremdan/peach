"""AI filename guess batch: serial calls, interval, cancellation, dedupe and 429 stop."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

from peach.ai_filename_guess import FilenameGuessStore
from peach.ai_filename_guess_batch import FilenameGuessBatch, run_batch
from peach.ai_filename_guess_client import GuessTimeout, RateLimited
from peach.ai_filename_guess_service import FilenameGuessService
from support.ledger import fresh_ledger


def result_json(**overrides) -> str:
    value = {
        "code": "ABP-123", "title": "Example title", "performers": ["Example performer"],
        "confidence": 0.5, "basis": "The filename carries the code.",
    }
    value.update(overrides)
    return json.dumps(value, ensure_ascii=False)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, filename, *, format_retry=False):
        self.calls.append((filename, format_retry))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class BatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.db = fresh_ledger(self.root)
        self.store = FilenameGuessStore(self.db)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            for asset_id, name in ((1, "a.mp4"), (2, "b.mp4"), (3, "c.mp4")):
                connection.execute(
                    "INSERT INTO asset(id,location,path,name,medium,size) "
                    "VALUES(?,?,?,?,?,1)",
                    (asset_id, "local", rf"R:\media\{name}", name, "video"))

    def service(self, *responses):
        client = FakeClient(responses)
        return client, FilenameGuessService(
            client, self.store, provider="deepseek", model="deepseek-flash")

    def test_calls_run_serially_and_wait_between_items(self):
        client, service = self.service(result_json(), result_json(), result_json())
        sleeps = []

        outcome = run_batch(
            service, [(1, "a.mp4"), (2, "b.mp4"), (3, "c.mp4")],
            interval=2, sleep=sleeps.append)

        self.assertEqual([name for name, _ in client.calls], ["a.mp4", "b.mp4", "c.mp4"])
        self.assertEqual(sleeps, [2.0, 2.0])
        self.assertEqual(outcome["status"], "complete")
        self.assertEqual(outcome["succeeded"], 3)

    def test_completed_items_are_not_called_again(self):
        client, service = self.service(result_json(), result_json())
        run_batch(service, [(1, "a.mp4"), (2, "b.mp4")], interval=1, sleep=lambda _: None)
        client.calls.clear()

        outcome = run_batch(
            service, [(1, "a.mp4"), (2, "b.mp4")], interval=1, sleep=lambda _: None)

        self.assertEqual(client.calls, [])
        self.assertEqual(outcome["skipped"], 2)
        self.assertEqual(outcome["succeeded"], 0)

    def test_cancellation_stops_calls_that_have_not_been_sent(self):
        client, service = self.service(result_json(), result_json(), result_json())

        def cancelled():
            return len(client.calls) >= 1

        outcome = run_batch(
            service, [(1, "a.mp4"), (2, "b.mp4"), (3, "c.mp4")],
            interval=1, cancelled=cancelled, sleep=lambda _: None)

        self.assertEqual([name for name, _ in client.calls], ["a.mp4"])
        self.assertEqual(outcome["status"], "cancelled")
        self.assertEqual(outcome["succeeded"], 1)

    def test_rate_limit_stops_the_batch_and_keeps_the_asset_pending(self):
        client, service = self.service(result_json(), RateLimited("limited"), result_json())

        outcome = run_batch(
            service, [(1, "a.mp4"), (2, "b.mp4"), (3, "c.mp4")],
            interval=1, sleep=lambda _: None)

        self.assertEqual([name for name, _ in client.calls], ["a.mp4", "b.mp4"])
        self.assertEqual(outcome["status"], "rate_limited")
        self.assertEqual(outcome["last_error"], "rate_limited")
        record = self.store.for_asset(2)[0]
        self.assertIn("rate_limited", record.route)
        with closing(sqlite3.connect(self.db)) as connection:
            code, title = connection.execute(
                "SELECT code,catalog_title FROM asset WHERE id=2").fetchone()
        self.assertEqual((code, title), (None, None))

    def test_other_api_errors_do_not_stop_later_items(self):
        client, service = self.service(GuessTimeout("slow"), result_json())

        outcome = run_batch(
            service, [(2, "b.mp4"), (3, "c.mp4")],
            interval=1, sleep=lambda _: None)

        self.assertEqual([name for name, _ in client.calls], ["b.mp4", "c.mp4"])
        self.assertEqual(outcome["status"], "complete")
        self.assertEqual(outcome["failed"], 1)
        self.assertEqual(outcome["succeeded"], 1)

    def test_only_the_basename_is_sent(self):
        client, service = self.service(result_json())

        run_batch(service, [(1, r"R:\media\folder\a.mp4")], interval=1,
                  sleep=lambda _: None)

        self.assertEqual(client.calls[0][0], "a.mp4")

    def test_manager_start_is_idempotent_while_running(self):
        entered, release = threading.Event(), threading.Event()

        class BlockingClient:
            def __init__(self):
                self.calls = []

            def complete(self, filename, *, format_retry=False):
                self.calls.append(filename)
                entered.set()
                release.wait(5)
                return result_json()

        client = BlockingClient()
        service = FilenameGuessService(
            client, self.store, provider="deepseek", model="deepseek-flash")
        batch = FilenameGuessBatch(sleep=lambda _: None)
        first = batch.start(service, [(1, "a.mp4"), (2, "b.mp4")],
                            interval=1, limit=10, pending_total=2)
        self.assertTrue(entered.wait(5))
        second = batch.start(service, [(1, "a.mp4")], interval=1, limit=10)
        self.assertEqual(first["batch_id"], second["batch_id"])
        batch.cancel()
        release.set()
        batch.wait(5)
        self.assertEqual(client.calls, ["a.mp4"])
        self.assertEqual(batch.snapshot()["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
