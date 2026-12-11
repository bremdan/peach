"""Item detail AI filename guess panel and rollback routes."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from peach.ai_filename_guess import STATUS_PENDING, STATUS_ROLLED_BACK, FilenameGuessStore
from peach.ai_filename_guess_service import FilenameGuessService
from peach.web_router import dispatch_api_get, dispatch_api_post
from peach.web_state import WebContract
from support.ledger import fresh_ledger


def result_json(**overrides) -> str:
    value = {
        "code": "ABP-123", "title": "Example title", "performers": ["Example performer"],
        "confidence": 0.9, "basis": "The filename matches the code.",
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


class WebAiFilenameGuessTests(unittest.TestCase):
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

    def test_detail_query_returns_the_full_trace_and_marks_auto_ingest(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")
        payload = dispatch_api_get(self.contract, "/api/item-ai-guess", {"id": "1"})

        self.assertEqual(payload["asset_id"], 1)
        self.assertTrue(payload["auto_ingest"])
        self.assertEqual(len(payload["records"]), 1)
        item = payload["records"][0]
        self.assertEqual(item["id"], record.id)
        self.assertEqual(item["raw_response"], result_json())
        self.assertEqual(item["parsed_result"]["title"], "Example title")
        self.assertEqual(item["confidence"], 0.9)
        self.assertEqual(item["basis"], "The filename matches the code.")
        self.assertEqual(item["route"]["tier"], "auto")
        self.assertIsNone(item["review"])
        self.assertTrue(item["can_rollback"])
        detail = dispatch_api_get(self.contract, "/api/item", {"id": "1"})
        self.assertEqual(detail["ai_filename_guess"], {"auto_ingest": True, "count": 1})

    def test_review_tier_exposes_the_decision_without_a_rollback_entry(self):
        record = self.service(result_json(confidence=0.5)).guess(1, "ABP-123.mp4")
        item = dispatch_api_get(
            self.contract, "/api/item-ai-guess", {"id": "1"})["records"][0]

        self.assertEqual(self.store.review(record.id).status, STATUS_PENDING)
        self.assertEqual(item["review"]["status"], STATUS_PENDING)
        self.assertFalse(item["can_rollback"])

    def test_missing_asset_returns_an_empty_list(self):
        payload = dispatch_api_get(self.contract, "/api/item-ai-guess", {"id": "999"})
        self.assertEqual(payload, {"asset_id": 999, "auto_ingest": False, "records": []})

    def test_rollback_restores_the_three_fields_and_records_the_action(self):
        record = self.service(result_json()).guess(1, "ABP-123.mp4")
        result = dispatch_api_post(
            self.contract, "/api/item-ai-guess/rollback", {"id": 1, "guess_id": record.id})

        self.assertEqual(set(result["restored"]), {"code", "title", "performers"})
        self.assertEqual(result["item"]["code"], "")
        self.assertEqual(result["item"]["catalog_title"], "")
        self.assertEqual(result["item"]["ai_filename_guess"], {"auto_ingest": False, "count": 1})
        self.assertFalse(self.store.asset_state(1).auto_ingest)
        self.assertEqual(self.store.review(record.id).status, STATUS_ROLLED_BACK)
        after = dispatch_api_get(
            self.contract, "/api/item-ai-guess", {"id": "1"})["records"][0]
        self.assertEqual(after["review"]["status"], STATUS_ROLLED_BACK)
        self.assertFalse(after["can_rollback"])
        self.assertEqual((self.asset()["code"], self.asset()["catalog_title"]), ("", ""))

    def test_rollback_without_an_active_auto_ingest_is_rejected(self):
        self.service(result_json(confidence=0.5)).guess(1, "ABP-123.mp4")
        with self.assertRaises(ValueError):
            dispatch_api_post(
                self.contract, "/api/item-ai-guess/rollback", {"id": 1})


if __name__ == "__main__":
    unittest.main()
