"""AI 猜文件名服务层：格式重试、留痕、三层路由与回滚。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from peach.ai_filename_guess import STATUS_PENDING, STATUS_ROLLED_BACK, FilenameGuessStore
from peach.ai_filename_guess_client import RateLimited
from peach.ai_filename_guess_service import FilenameGuessService
from peach.repository import LedgerDatabase
from support.ledger import fresh_ledger


def result_json(**overrides) -> str:
    value = {
        "code": "ABP-123", "title": "作品名", "performers": ["演员甲"],
        "confidence": 0.9, "basis": "文件名",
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


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.db = fresh_ledger(self.root)
        self.database = LedgerDatabase(self.db)
        self.store = FilenameGuessStore(self.database)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "INSERT INTO asset(id,location,path,name,medium,size) "
                "VALUES(1,'local',?,'ABP-123.mp4','video',1)", (r"R:\media\ABP-123.mp4",))

    def service(self, client, *, model="deepseek-flash"):
        return FilenameGuessService(
            client, self.store, provider="stone", model=model)

    def asset(self):
        with closing(sqlite3.connect(self.db)) as connection:
            connection.row_factory = sqlite3.Row
            return connection.execute(
                "SELECT code,catalog_title FROM asset WHERE id=1").fetchone()

    def test_auto_tier_writes_three_fields_and_marks_the_asset(self):
        client = FakeClient([result_json()])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual(client.calls, [("ABP-123.mp4", False)])
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]),
                         ("ABP-123", "作品名"))
        self.assertTrue(self.store.asset_state(1).auto_ingest)
        route = json.loads(record.route)
        self.assertEqual(route["tier"], "auto")
        self.assertEqual(route["original"]["code"], None)
        self.assertEqual(route["written"], ["code", "title", "performers"])
        self.assertIsNone(self.store.review(record.id))

    def test_review_tier_writes_no_metadata_but_queues_the_guess(self):
        client = FakeClient([result_json(confidence=0.5)])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), (None, None))
        review = self.store.review(record.id)
        self.assertEqual(review.status, STATUS_PENDING)
        self.assertEqual(self.store.asset_state(1).review_id, review.id)
        self.assertFalse(self.store.asset_state(1).auto_ingest)
        self.assertEqual(json.loads(record.route)["tier"], "review")

    def test_low_confidence_stays_unrecognized_and_out_of_the_queue(self):
        client = FakeClient([result_json(confidence=0.2)])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), (None, None))
        self.assertIsNone(self.store.review(record.id))
        self.assertIsNone(self.store.asset_state(1))
        self.assertEqual(json.loads(record.route)["tier"], "unrecognized")

    def test_a_refusal_stays_unrecognized_even_with_high_confidence(self):
        client = FakeClient([result_json(code=None, title=None, performers=[], confidence=0.99)])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), (None, None))
        self.assertIsNone(self.store.review(record.id))
        self.assertEqual(json.loads(record.route)["tier"], "unrecognized")

    def test_one_format_retry_is_sent_with_the_reminder(self):
        client = FakeClient(["不是 JSON", result_json()])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual(client.calls, [("ABP-123.mp4", False), ("ABP-123.mp4", True)])
        self.assertEqual(json.loads(record.parsed_result)["code"], "ABP-123")

    def test_two_invalid_responses_are_recorded_as_a_failure_without_another_retry(self):
        client = FakeClient(["不是 JSON", "还是不是 JSON"])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual(len(client.calls), 2)
        self.assertIsNone(record.confidence)
        route = json.loads(record.route)
        self.assertEqual((route["tier"], route["error"]), ("failed", "invalid_response"))
        self.assertIsNone(self.store.review(record.id))
        self.assertIsNone(self.store.asset_state(1))

    def test_an_api_error_is_terminal_and_keeps_the_asset_pending(self):
        client = FakeClient([RateLimited("rate limited", status=429)])
        record = self.service(client).guess(1, "ABP-123.mp4")
        self.assertEqual(client.calls, [("ABP-123.mp4", False)])
        route = json.loads(record.route)
        self.assertEqual((route["tier"], route["error"]), ("failed", "rate_limited"))
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), (None, None))

    def test_an_unchanged_filename_is_not_called_again_unless_forced_or_model_changes(self):
        client = FakeClient([result_json(), result_json(), result_json()])
        service = self.service(client)
        first = service.guess(1, "ABP-123.mp4")
        self.assertEqual(service.guess(1, r"R:\media\ABP-123.mp4"), first)
        self.assertEqual(len(client.calls), 1)
        service.guess(1, "ABP-123.mp4", force=True)
        self.assertEqual(len(client.calls), 2)
        other = self.service(client, model="another-model").guess(1, "ABP-123.mp4")
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(json.loads(other.route)["tier"], "auto")

    def test_rollback_restores_the_original_values_and_marks_the_guess(self):
        client = FakeClient([result_json()])
        service = self.service(client)
        record = service.guess(1, "ABP-123.mp4")
        outcome = service.rollback(1)
        self.assertEqual(set(outcome["restored"]), {"code", "title", "performers"})
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), ("", ""))
        self.assertFalse(self.store.asset_state(1).auto_ingest)
        self.assertEqual(self.store.review(record.id).status, STATUS_ROLLED_BACK)

    def test_evaluate_does_not_write_the_ledger(self):
        client = FakeClient([result_json()])
        evaluation = self.service(client).evaluate("ABP-123.mp4")
        self.assertEqual(evaluation.route["tier"], "auto")
        self.assertEqual(evaluation.attempts, 1)
        self.assertEqual(self.store.for_asset(1), [])


if __name__ == "__main__":
    unittest.main()
