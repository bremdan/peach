"""AI 猜文件名 API 客户端：请求形状、双预设、错误分类与配置来源。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from peach.ai_filename_guess import DEFAULT_MODEL
from peach.ai_filename_guess_client import (
    DEFAULT_PRESET,
    DEFAULT_TIMEOUT,
    PRESETS,
    TEMPERATURE,
    ApiUnavailable,
    FilenameGuessClient,
    GuessClientConfig,
    GuessTimeout,
    InsufficientBalance,
    InvalidApiKey,
    InvalidApiResponse,
    MissingApiKey,
    RateLimited,
    chat_completions_url,
    preset_label,
)
from peach.http import HttpResponse
from peach import settings_file

KEY = "sk-very-secret-value"


def chat_response(content: str) -> HttpResponse:
    body = json.dumps({"choices": [{"message": {"content": content}}]})
    return HttpResponse(200, {"Content-Type": "application/json"}, body.encode("utf-8"))


class FakeTransport:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def __call__(self, request, timeout, max_bytes):
        self.calls.append((request, timeout, max_bytes))
        if self.error is not None:
            raise self.error
        return self.response


class ConfigTests(unittest.TestCase):
    def test_defaults_are_stone_relay_with_deepseek_flash(self):
        config = GuessClientConfig()
        self.assertEqual(DEFAULT_PRESET, "stone")
        self.assertEqual(config.provider, "stone")
        self.assertEqual(config.model, DEFAULT_MODEL)
        self.assertEqual(config.model, "deepseek-flash")
        self.assertEqual(config.timeout, DEFAULT_TIMEOUT)
        self.assertEqual(config.timeout, 30.0)
        self.assertFalse(config.configured)
        self.assertEqual(PRESETS, ("deepseek", "stone"))
        self.assertEqual(preset_label("deepseek"), "DeepSeek 官方")
        self.assertEqual(preset_label("stone"), "Stone 中转站")
        self.assertEqual(preset_label("other"), "other")

    def test_unknown_preset_and_bad_endpoint_are_rejected(self):
        with self.assertRaises(ValueError):
            GuessClientConfig(provider="other", endpoint="https://example.com").validate()
        with self.assertRaises(ValueError):
            GuessClientConfig(endpoint="ftp://example.com").validate()
        with self.assertRaises(ValueError):
            GuessClientConfig(endpoint="https://example.com", timeout=0).validate()

    def test_chat_url_is_openai_compatible(self):
        self.assertEqual(chat_completions_url("https://example.com/v1"),
                         "https://example.com/v1/chat/completions")
        self.assertEqual(chat_completions_url("https://example.com/"),
                         "https://example.com/chat/completions")
        self.assertEqual(chat_completions_url("https://example.com/v1/chat/completions"),
                         "https://example.com/v1/chat/completions")

    def test_settings_file_section_is_the_source_and_renders_back(self):
        with tempfile.TemporaryDirectory() as holder:
            root = Path(holder) / "peach-data"
            root.mkdir()
            (root / settings_file.SETTINGS_FILENAME).write_text(
                "[ai_filename_guess]\n"
                "provider = 'deepseek'\n"
                "endpoint = 'https://relay.example/v1'\n"
                "model = 'deepseek-chat'\n"
                "timeout = 45\n",
                encoding="utf-8")
            with mock.patch.dict(os.environ, {"PEACH_DATA_ROOT": str(root)}):
                settings_file.reset_cache()
                loaded = settings_file.load_config()
                (root / settings_file.SETTINGS_FILENAME).write_text(
                    settings_file.render(loaded), encoding="utf-8")
                reloaded = settings_file.load_config()
            settings_file.reset_cache()
        self.assertEqual(reloaded.ai_filename_guess, loaded.ai_filename_guess)
        self.assertEqual(loaded.ai_filename_guess.provider, "deepseek")
        self.assertEqual(loaded.ai_filename_guess.endpoint, "https://relay.example/v1")
        self.assertEqual(loaded.ai_filename_guess.model, "deepseek-chat")
        self.assertEqual(loaded.ai_filename_guess.timeout, 45)
        config = GuessClientConfig.from_settings(loaded)
        self.assertEqual((config.provider, config.model, config.timeout),
                         ("deepseek", "deepseek-chat", 45.0))
        self.assertIn("[ai_filename_guess]", settings_file.render(loaded))

    def test_environment_overrides_the_section_without_editing_source(self):
        with tempfile.TemporaryDirectory() as holder:
            root = Path(holder) / "peach-data"
            root.mkdir()
            with mock.patch.dict(os.environ, {
                    "PEACH_DATA_ROOT": str(root),
                    "PEACH_AI_FILENAME_GUESS_ENDPOINT": "https://env.example/v1",
                    "PEACH_AI_FILENAME_GUESS_PROVIDER": "deepseek"}):
                settings_file.reset_cache()
                loaded = settings_file.load_config()
            settings_file.reset_cache()
        self.assertEqual(loaded.ai_filename_guess.endpoint, "https://env.example/v1")
        self.assertEqual(loaded.ai_filename_guess.provider, "deepseek")


class ClientTests(unittest.TestCase):
    def test_request_shape_sends_one_basename_at_low_temperature(self):
        transport = FakeTransport(chat_response('{"ok": true}'))
        config = GuessClientConfig(endpoint="https://relay.example/v1")
        client = FilenameGuessClient(config, KEY, transport=transport)
        content = client.complete(r"R:\Films\ABP-123 标题.mp4")
        self.assertEqual(content, '{"ok": true}')
        request, timeout, max_bytes = transport.calls[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url, "https://relay.example/v1/chat/completions")
        self.assertEqual(timeout, 30.0)
        self.assertGreater(max_bytes, 0)
        body = json.loads(request.body.decode("utf-8"))
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["temperature"], TEMPERATURE)
        self.assertFalse(body["stream"])
        self.assertEqual(body["messages"][1]["content"], "文件名：ABP-123 标题.mp4")
        self.assertNotIn("R:", body["messages"][1]["content"])
        self.assertEqual(request.headers["Authorization"], f"Bearer {KEY}")

    def test_missing_key_is_reported_without_sending(self):
        transport = FakeTransport(chat_response("{}"))
        client = FilenameGuessClient(GuessClientConfig(endpoint="https://relay.example"), None,
                                     transport=transport)
        with self.assertRaises(MissingApiKey) as caught:
            client.complete("x.mp4")
        self.assertEqual(transport.calls, [])
        self.assertNotIn(KEY, str(caught.exception))

    def test_status_codes_are_classified(self):
        cases = (
            (401, InvalidApiKey), (403, InvalidApiKey), (429, RateLimited),
            (402, InsufficientBalance), (500, ApiUnavailable),
        )
        for status, kind in cases:
            with self.subTest(status=status):
                transport = FakeTransport(HttpResponse(status, {}, b"error"))
                client = FilenameGuessClient(
                    GuessClientConfig(endpoint="https://relay.example"), KEY, transport=transport)
                with self.assertRaises(kind) as caught:
                    client.complete("x.mp4")
                self.assertNotIn(KEY, str(caught.exception))
                self.assertEqual(caught.exception.status, status)

    def test_balance_hint_in_the_body_counts_as_insufficient_balance(self):
        transport = FakeTransport(HttpResponse(400, {}, b'{"error":"Insufficient Balance"}'))
        client = FilenameGuessClient(
            GuessClientConfig(endpoint="https://relay.example"), KEY, transport=transport)
        with self.assertRaises(InsufficientBalance):
            client.complete("x.mp4")

    def test_timeout_is_classified(self):
        transport = FakeTransport(error=httpx.TimeoutException("slow"))
        client = FilenameGuessClient(
            GuessClientConfig(endpoint="https://relay.example"), KEY, transport=transport)
        with self.assertRaises(GuessTimeout):
            client.complete("x.mp4")

    def test_transport_errors_are_classified(self):
        transport = FakeTransport(error=httpx.ConnectError("down"))
        client = FilenameGuessClient(
            GuessClientConfig(endpoint="https://relay.example"), KEY, transport=transport)
        with self.assertRaises(ApiUnavailable):
            client.complete("x.mp4")

    def test_invalid_payloads_are_rejected(self):
        for body in (b"not json", b"{}", b'{"choices": []}', b'{"choices": [{}]}',
                     b'{"choices": [{"message": {}}]}'):
            with self.subTest(body=body):
                transport = FakeTransport(HttpResponse(200, {}, body))
                client = FilenameGuessClient(
                    GuessClientConfig(endpoint="https://relay.example"), KEY, transport=transport)
                with self.assertRaises(InvalidApiResponse):
                    client.complete("x.mp4")


if __name__ == "__main__":
    unittest.main()
