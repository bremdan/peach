"""AI 猜文件名的设置页：阈值、批量、key 掩码、测试连接门槛与阈值留痕。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from peach import ai_filename_guess_settings as settings
from peach import settings_file
from peach.ai_filename_guess_response import GuessResult, route_of
from peach.user_messages import UserValueError


VALID_RESPONSE = json.dumps({
    "code": "ABP-123", "title": "测试作品", "performers": ["演员"],
    "confidence": 0.91, "basis": "test",
})


class FakeKeyStore:
    def __init__(self, value=None):
        self.value = value

    def load(self, *, provider):
        return self.value

    def save(self, key, *, provider):
        self.value = key

    def delete(self, *, provider):
        self.value = None
        return True


class FakeClient:
    def __init__(self, content=VALID_RESPONSE, error=None):
        self.content = content
        self.error = error
        self.calls = []

    def complete(self, filename, *, format_retry=False):
        self.calls.append((filename, format_retry))
        if self.error is not None:
            raise self.error
        return self.content


class SettingsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.config = settings_file.PeachConfig(self.root, self.root / "config.toml", present=True)
        self.env = mock.patch.dict(os.environ, {"PEACH_DATA_ROOT": str(self.root)})
        self.env.start()
        self.addCleanup(self.env.stop)
        settings_file.reset_cache()

    def reload(self):
        settings_file.reset_cache()
        return settings_file.load_config()

    def test_new_fields_round_trip_through_the_settings_file(self):
        updated = replace(self.config, ai_filename_guess=replace(
            self.config.ai_filename_guess, provider="stone", endpoint="https://relay.example/v1",
            model="deepseek-flash", timeout=45, enabled=True, auto_threshold=0.85,
            review_threshold=0.5, batch_interval=5, batch_limit=120,
            verified_signature="abc123"))
        settings_file.write(updated, force=True)
        loaded = self.reload().ai_filename_guess
        self.assertEqual(loaded, updated.ai_filename_guess)
        self.assertIs(loaded.enabled, True)
        self.assertEqual(loaded.auto_threshold, 0.85)

    def test_threshold_and_batch_bounds_are_enforced(self):
        store = FakeKeyStore("sk-key")
        cases = (
            ({"auto_threshold": 0.79}, "api.configuration.aiFilenameGuess.autoThresholdInvalid"),
            ({"review_threshold": 0.95}, "api.configuration.aiFilenameGuess.reviewThresholdInvalid"),
            ({"batch_interval": 0}, "api.configuration.aiFilenameGuess.batchIntervalInvalid"),
            ({"batch_limit": 201}, "api.configuration.aiFilenameGuess.batchLimitInvalid"),
            ({"provider": "other"}, "api.configuration.aiFilenameGuess.unknownPreset"),
        )
        for body, code in cases:
            with self.subTest(body=body), self.assertRaises(UserValueError) as raised:
                settings.save(body, config=self.config, key_store=store)
            self.assertEqual(raised.exception.code, code)

    def test_enabling_requires_a_matching_connection_test(self):
        store = FakeKeyStore("sk-key")
        with self.assertRaises(UserValueError) as raised:
            settings.save({
                "provider": "stone", "endpoint": "https://relay.example/v1",
                "model": "deepseek-flash", "enabled": True,
            }, config=self.config, key_store=store)
        self.assertEqual(raised.exception.code,
                         "api.configuration.aiFilenameGuess.testRequired")

    def test_test_connection_saves_the_key_and_unlocks_the_switch_without_echoing_it(self):
        store = FakeKeyStore(None)
        client = FakeClient()
        result = settings.test_connection({
            "provider": "stone", "endpoint": "https://relay.example/v1",
            "model": "deepseek-flash", "timeout": 30, "api_key": "sk-secret-value",
        }, config=self.config, key_store=store,
            client_factory=lambda _config, _key: client)
        self.assertEqual(store.value, "sk-secret-value")
        self.assertTrue(result["connection_test_passed"])
        self.assertTrue(result["key_present"])
        self.assertNotIn("sk-secret-value", json.dumps(result))
        self.assertEqual(client.calls, [(settings.TEST_FILENAME, False)])

        saved = settings.save({
            "provider": "stone", "endpoint": "https://relay.example/v1",
            "model": "deepseek-flash", "enabled": True,
        }, config=self.reload(), key_store=store)
        self.assertTrue(saved["enabled"])

    def test_a_new_key_cannot_be_saved_while_enabling(self):
        store = FakeKeyStore("old-key")
        with self.assertRaises(UserValueError) as raised:
            settings.save({
                "provider": "stone", "endpoint": "https://relay.example/v1",
                "model": "deepseek-flash", "enabled": True, "api_key": "new-key",
            }, config=self.config, key_store=store)
        self.assertEqual(raised.exception.code,
                         "api.configuration.aiFilenameGuess.testRequired")

    def test_threshold_changes_leave_an_audit_trail(self):
        store = FakeKeyStore("sk-key")
        settings.save({"auto_threshold": 0.9}, config=self.config, key_store=store)
        path = self.root / "state" / "ai-filename-guess" / settings.HISTORY_FILENAME
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        self.assertEqual(entry["auto_threshold"], 0.9)
        snapshot = settings.snapshot(self.reload(), key_store=store)
        self.assertEqual(snapshot["threshold_history"][0]["auto_threshold"], 0.9)

    def test_snapshot_never_returns_the_key(self):
        store = FakeKeyStore("sk-secret-value")
        snapshot = settings.snapshot(self.config, key_store=store)
        self.assertTrue(snapshot["key_present"])
        self.assertNotIn("sk-secret-value", json.dumps(snapshot))

    def test_route_thresholds_can_be_raised(self):
        guess = GuessResult(code="ABP-123", title="作品", performers=(), confidence=0.85,
                            basis="test")
        self.assertEqual(route_of(guess), "auto")
        self.assertEqual(route_of(guess, auto_threshold=0.9), "review")
        self.assertEqual(route_of(guess, auto_threshold=0.9, review_threshold=0.9),
                         "unrecognized")


if __name__ == "__main__":
    unittest.main()
