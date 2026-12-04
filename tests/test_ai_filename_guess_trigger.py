"""AI 猜文件名触发：只处理全失败终点、跳过成功与可重试项。"""
from __future__ import annotations

import unittest

from peach.ai_filename_guess_client import GuessClientConfig
from peach.ai_filename_guess_credentials import CredentialStoreUnavailable
from peach.ai_filename_guess_trigger import (
    DISABLED,
    FilenameGuessTrigger,
    _needs_guess,
    library_hook,
)


class FakeService:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def guess(self, asset_id, filename):
        self.calls.append((asset_id, filename))
        if self.error is not None:
            raise self.error
        return object()


class FakeKeyStore:
    def __init__(self, value="sk-key"):
        self.value = value

    def load(self, *, provider):
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


def row(asset_id=1, *, name="unknown.mp4", code=None, title=None, performers=None):
    return {"id": asset_id, "name": name, "code": code,
            "catalog_title": title, "performers": performers}


class TriggerTests(unittest.TestCase):
    def test_needs_guess_covers_the_three_ai_fields(self):
        self.assertTrue(_needs_guess(row()))
        self.assertTrue(_needs_guess(row(code="ABP-123")))
        self.assertTrue(_needs_guess(row(performers="演员")))
        self.assertFalse(_needs_guess(row(code="ABP-123", title="作品名", performers="演员")))

    def test_finish_skips_completed_and_blocked_rows_and_calls_each_other_once(self):
        service = FakeService()
        trigger = FilenameGuessTrigger(service)
        called = trigger.finish(
            [row(1), row(2), row(3), row(4)],
            completed={"1:R:\\media\\1.mp4"}, blocked={2})
        self.assertEqual(called, 2)
        self.assertEqual(service.calls, [(3, "unknown.mp4"), (4, "unknown.mp4")])

    def test_finish_skips_rows_that_already_have_all_three_fields(self):
        service = FakeService()
        trigger = FilenameGuessTrigger(service)
        self.assertEqual(trigger.finish([row(code="ABP-123", title="标题", performers="演员")]), 0)
        self.assertEqual(service.calls, [])

    def test_one_failure_does_not_stop_the_rest(self):
        service = FakeService(error=RuntimeError("boom"))
        trigger = FilenameGuessTrigger(service)
        self.assertEqual(trigger.finish([row(1), row(2)]), 0)
        self.assertEqual(len(service.calls), 2)

    def test_filename_is_reduced_to_the_basename(self):
        service = FakeService()
        trigger = FilenameGuessTrigger(service)
        trigger.finish([row(name=r"R:\Films\unknown file.mp4")])
        self.assertEqual(service.calls, [(1, "unknown file.mp4")])


class HookTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        from peach.repository import LedgerDatabase
        from support.ledger import fresh_ledger
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name).resolve()
        self.ledger = LedgerDatabase(fresh_ledger(root))

    def config(self, endpoint="", provider="stone", *, enabled=True):
        from types import SimpleNamespace
        return SimpleNamespace(ai_filename_guess=SimpleNamespace(
            provider=provider, endpoint=endpoint, model="", timeout=30,
            enabled=enabled, auto_threshold=0.8, review_threshold=0.4))

    def test_feature_switch_off_means_disabled(self):
        self.assertIs(library_hook(
            self.config("https://relay.example/v1", enabled=False), self.ledger,
            key_store=FakeKeyStore("sk-key")), DISABLED)

    def test_no_endpoint_means_disabled(self):
        self.assertIs(library_hook(self.config(), self.ledger), DISABLED)

    def test_missing_key_means_disabled(self):
        self.assertIs(library_hook(
            self.config("https://relay.example/v1"), self.ledger,
            key_store=FakeKeyStore(None)), DISABLED)

    def test_unavailable_credential_store_means_disabled(self):
        self.assertIs(library_hook(
            self.config("https://relay.example/v1"), self.ledger,
            key_store=FakeKeyStore(CredentialStoreUnavailable())), DISABLED)

    def test_configured_hook_uses_the_configured_preset_and_key(self):
        seen = {}

        def factory(settings, key):
            seen["settings"], seen["key"] = settings, key
            return object()

        hook = library_hook(
            self.config("https://relay.example/v1"), self.ledger,
            key_store=FakeKeyStore("sk-key"), client_factory=factory)
        self.assertIsInstance(hook, FilenameGuessTrigger)
        self.assertEqual(seen["key"], "sk-key")
        self.assertEqual(seen["settings"].provider, "stone")
        self.assertEqual(seen["settings"].endpoint, "https://relay.example/v1")

    def test_the_guess_config_only_reads_the_local_endpoint(self):
        config = GuessClientConfig.from_settings(self.config("https://local.example/v1"))
        self.assertEqual(config.endpoint, "https://local.example/v1")


class PipelineWiringTests(unittest.TestCase):
    def test_collection_end_calls_the_trigger_once_for_unfinished_assets(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from unittest.mock import Mock, patch

        from peach import library_processing
        from peach.repository import LedgerDatabase
        from peach.settings_file import PeachConfig
        from support.ledger import fresh_ledger

        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name).resolve()
        media = root / "media"
        media.mkdir()
        names = ("unknown-one.mp4", "unknown-two.mp4")
        for name in names:
            (media / name).write_bytes(b"video")
        db = fresh_ledger(root)
        config = PeachConfig(root, root / "config.toml", present=True,
                             locations={"local": (str(media),)})
        with closing(sqlite3.connect(db)) as connection, connection:
            for asset_id, name in enumerate(names, 1):
                connection.execute(
                    "INSERT INTO asset(id,location,path,name,medium,size) VALUES(?,?,?,?,?,?)",
                    (asset_id, "local", str(media / name), name, "video", 1))

        service = FakeService()
        provider = Mock()
        with patch("peach.storage_budget.reserve_bytes", return_value=0), \
                patch("peach.ai_filename_guess_trigger.library_hook",
                      return_value=FilenameGuessTrigger(service)):
            library_processing.process_library(
                config, db, root / "generated", root / "covers", asset_ids=[1, 2],
                stage="metadata", provider_factory=lambda: provider,
                database=LedgerDatabase(db))
        self.assertEqual(sorted(service.calls), [(1, "unknown-one.mp4"), (2, "unknown-two.mp4")])


if __name__ == "__main__":
    unittest.main()
