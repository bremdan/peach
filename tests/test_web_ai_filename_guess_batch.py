"""AI filename guess pending list and manual batch endpoints."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest import mock

from peach import settings_file
from peach import web_ai_filename_guess_batch as batch_web
from peach.ai_filename_guess_batch import FilenameGuessBatch
from peach.ai_filename_guess_client import RateLimited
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


class FakeKeyStore:
    def load(self, *, provider):
        return "sk-test-key"


class Factory:
    def __init__(self):
        self.responses = []
        self.calls = []
        self.created = 0

    def __call__(self, _config, _key):
        self.created += 1
        return self

    def complete(self, filename, *, format_retry=False):
        self.calls.append(filename)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class WebAiFilenameGuessBatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.db = fresh_ledger(self.root)
        self.contract = WebContract(self.db)
        self.contract.ai_filename_guess_batch = FilenameGuessBatch(sleep=lambda _: None)
        self.contract.ai_filename_guess_key_store = FakeKeyStore()
        self.factory = Factory()
        self.contract.ai_filename_guess_client_factory = self.factory
        with closing(sqlite3.connect(self.db)) as connection, connection:
            for asset_id, name in ((1, "a.mp4"), (2, "b.mp4"), (3, "c.mp4")):
                connection.execute(
                    "INSERT INTO asset(id,location,path,name,medium,size) "
                    "VALUES(?,?,?,?,?,1)",
                    (asset_id, "local", rf"R:\media\{name}", name, "video"))
                connection.execute("INSERT INTO scan_pending_asset(asset_id) VALUES(?)",
                                   (asset_id,))
        self.config = settings_file.PeachConfig(
            self.root, self.root / "config.toml", present=True)
        self.config = replace(self.config, ai_filename_guess=replace(
            self.config.ai_filename_guess, enabled=True, provider="stone",
            endpoint="https://relay.example/v1", model="deepseek-flash",
            batch_interval=1, batch_limit=200, verified_signature="test"))
        active = mock.patch.object(batch_web.settings_file, "active", lambda: self.config)
        active.start()
        self.addCleanup(active.stop)

    def status(self):
        return dispatch_api_get(self.contract, "/api/ai-filename-guess/batch", {})

    def start(self):
        return dispatch_api_post(self.contract, "/api/ai-filename-guess/batch",
                                 {"action": "start"})

    def wait(self):
        self.contract.ai_filename_guess_batch.wait(5)

    def test_pending_list_reports_the_batch_eligible_count(self):
        payload = self.status()

        self.assertEqual(payload["pending_total"], 3)
        self.assertEqual(payload["total"], 3)
        self.assertEqual([item["name"] for item in payload["items"]],
                         ["a.mp4", "b.mp4", "c.mp4"])
        self.assertEqual(payload["interval"], 1)
        self.assertEqual(payload["limit"], 200)
        self.assertIsNone(payload["batch"])

    def test_start_runs_the_batch_and_a_second_start_does_not_call_again(self):
        self.factory.responses = [result_json(), result_json(), result_json()]

        started = self.start()
        self.assertEqual(started["total"], 3)
        self.assertEqual(started["batch"]["status"], "running")
        self.wait()

        payload = self.status()
        self.assertEqual(payload["batch"]["status"], "complete")
        self.assertEqual(payload["batch"]["succeeded"], 3)
        self.assertEqual(self.factory.calls, ["a.mp4", "b.mp4", "c.mp4"])
        self.assertEqual(payload["total"], 0)
        self.assertEqual(payload["pending_total"], 3)

        again = self.start()
        self.wait()
        self.assertEqual(self.factory.calls, ["a.mp4", "b.mp4", "c.mp4"])
        self.assertEqual(again["total"], 0)
        self.assertEqual(self.status()["batch"]["status"], "complete")

    def test_the_configured_limit_caps_one_batch(self):
        self.config = replace(self.config, ai_filename_guess=replace(
            self.config.ai_filename_guess, batch_limit=2))
        self.factory.responses = [result_json(), result_json()]

        started = self.start()
        self.wait()

        self.assertEqual(started["total"], 3)
        self.assertEqual(started["batch"]["total"], 2)
        self.assertEqual(self.factory.calls, ["a.mp4", "b.mp4"])
        payload = self.status()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["batch"]["status"], "complete")

    def test_rate_limit_stops_the_batch_and_is_reported(self):
        self.factory.responses = [result_json(), RateLimited("limited"), result_json()]

        self.start()
        self.wait()

        payload = self.status()
        self.assertEqual(payload["batch"]["status"], "rate_limited")
        self.assertEqual(payload["batch"]["last_error"], "rate_limited")
        self.assertEqual(self.factory.calls, ["a.mp4", "b.mp4"])
        self.assertEqual(payload["total"], 2)

    def test_start_requires_the_feature_switch(self):
        self.config = replace(self.config, ai_filename_guess=replace(
            self.config.ai_filename_guess, enabled=False))

        with self.assertRaises(UserValueError) as raised:
            self.start()

        self.assertEqual(raised.exception.code, "api.aiFilenameGuessBatch.disabled")


if __name__ == "__main__":
    unittest.main()
