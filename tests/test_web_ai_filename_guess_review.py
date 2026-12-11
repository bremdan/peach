"""AI filename guess review queue: pending listing and per-guess decisions."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from peach.ai_filename_guess import (
    STATUS_ACCEPTED,
    STATUS_MODIFIED_ACCEPTED,
    STATUS_PENDING,
    STATUS_REJECTED,
    FilenameGuessStore,
)
from peach.ai_filename_guess_service import FilenameGuessService
from peach.user_messages import UserValueError
from peach.web_router import dispatch_api_get, dispatch_api_post
from peach.web_state import WebContract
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

    def complete(self, filename, *, format_retry=False):
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class WebAiFilenameGuessReviewTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.db = fresh_ledger(self.root)
        self.contract = WebContract(self.db)
        self.store = FilenameGuessStore(self.contract.database)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "INSERT INTO asset(id,location,path,name,medium,size) "
                "VALUES(1,'local',?,'ABP-123.mp4','video',1)",
                (r"R:\media\ABP-123.mp4",))

    def service(self, *responses):
        return FilenameGuessService(
            FakeClient(responses), self.store, provider="deepseek", model="deepseek-flash")

    def asset(self):
        with closing(sqlite3.connect(self.db)) as connection:
            connection.row_factory = sqlite3.Row
            return connection.execute(
                "SELECT code,catalog_title FROM asset WHERE id=1").fetchone()

    def queue(self):
        return dispatch_api_get(
            self.contract, "/api/ai-filename-guess/review-queue", {})

    def decide(self, guess_id, decision, **fields):
        return dispatch_api_post(
            self.contract, "/api/ai-filename-guess/review-queue/decide",
            {"guess_id": guess_id, "decision": decision, **fields})

    def test_queue_lists_review_tier_fields_without_touching_metadata(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")

        payload = self.queue()

        self.assertEqual(payload["total"], 1)
        item = payload["items"][0]
        self.assertEqual(item["guess_id"], record.id)
        self.assertEqual(item["review_id"], self.store.review(record.id).id)
        self.assertEqual(item["asset_id"], 1)
        self.assertEqual(item["filename"], "ABP-123.mp4")
        self.assertEqual(item["code"], "ABP-123")
        self.assertEqual(item["title"], "Example title")
        self.assertEqual(item["performers"], ["Example performer"])
        self.assertEqual(item["basis"], "The filename carries the code.")
        self.assertEqual(item["confidence"], 0.5)
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), (None, None))

    def test_low_confidence_and_refusals_stay_out_of_the_queue(self):
        self.service(result_json(confidence=0.2)).guess(1, "low.mp4")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "INSERT INTO asset(id,location,path,name,medium,size) "
                "VALUES(2,'local',?,'refusal.mp4','video',1)", (r"R:\media\refusal.mp4",))
        self.service(result_json(code=None, title=None, performers=[], confidence=0.99)).guess(
            2, "refusal.mp4")

        self.assertEqual(self.queue(), {"total": 0, "items": []})

    def test_a_pending_row_outside_the_review_band_is_not_listed(self):
        self.store.record(
            1, "high.mp4", confidence=0.9, route={"tier": "review"},
            parsed_result=result_json(confidence=0.9), review_status=STATUS_PENDING)

        self.assertEqual(self.queue()["total"], 0)

    def test_accept_writes_the_three_fields_and_records_the_decision(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")

        result = self.decide(record.id, STATUS_ACCEPTED)

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], STATUS_ACCEPTED)
        self.assertEqual(set(result["written"]), {"code", "title", "performers"})
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]),
                         ("ABP-123", "Example title"))
        self.assertEqual(self.store.review(record.id).status, STATUS_ACCEPTED)
        self.assertEqual(self.queue()["total"], 0)

    def test_modified_accept_writes_the_edited_values(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")

        result = self.decide(
            record.id, STATUS_MODIFIED_ACCEPTED,
            code="ABP-999", title="Edited title", performers=["Edited performer"])

        self.assertEqual(result["status"], STATUS_MODIFIED_ACCEPTED)
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]),
                         ("ABP-999", "Edited title"))
        self.assertEqual(self.store.review(record.id).status, STATUS_MODIFIED_ACCEPTED)
        self.assertEqual(self.queue()["total"], 0)

    def test_reject_writes_only_the_decision(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")

        result = self.decide(record.id, STATUS_REJECTED)

        self.assertEqual(result["status"], STATUS_REJECTED)
        self.assertEqual(result["written"], [])
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), (None, None))
        self.assertEqual(self.store.review(record.id).status, STATUS_REJECTED)
        self.assertEqual(self.queue()["total"], 0)

    def test_a_guess_can_only_be_decided_once(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")
        self.decide(record.id, STATUS_REJECTED)

        with self.assertRaises(UserValueError):
            self.decide(record.id, STATUS_ACCEPTED)

    def test_a_guess_outside_the_review_band_cannot_be_decided(self):
        record = self.service(result_json(confidence=0.2)).guess(1, "low.mp4")

        with self.assertRaises(UserValueError):
            self.decide(record.id, STATUS_ACCEPTED)

    def test_modified_fields_must_be_typed(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")

        with self.assertRaises(UserValueError):
            self.decide(record.id, STATUS_MODIFIED_ACCEPTED, performers="not-a-list")


if __name__ == "__main__":
    unittest.main()
