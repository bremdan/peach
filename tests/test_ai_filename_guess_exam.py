"""AI 猜文件名调试入口：考卷读取与逐题调用。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from peach.ai_filename_guess_exam import load_exam, run_exam


class FakeService:
    def __init__(self):
        self.calls = []

    def evaluate(self, filename):
        from peach.ai_filename_guess_response import GuessResult, route_of
        self.calls.append(filename)
        if filename == "bad":
            return _evaluation(None, {"tier": "failed", "error": "invalid_response"}, 2)
        result = GuessResult("ABP-123", "作品名", ("演员甲",), 0.9, "文件名")
        return _evaluation(result, {"tier": route_of(result)}, 1)


def _evaluation(result, route, attempts):
    from peach.ai_filename_guess_service import GuessEvaluation
    return GuessEvaluation(result, route, "", attempts)


class ExamTests(unittest.TestCase):
    def write(self, text, suffix=".txt"):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        path = Path(holder.name) / f"exam{suffix}"
        path.write_text(text, encoding="utf-8")
        return path

    def test_text_exam_is_one_filename_per_line_and_skips_comments_and_blanks(self):
        path = self.write("# 考卷\nABP-123.mp4\n\n  未知文件.mkv  \n")
        self.assertEqual(load_exam(path), ["ABP-123.mp4", "未知文件.mkv"])

    def test_text_exam_keeps_hash_prefixed_filenames(self):
        path = self.write("#Yunatamago #单人 #姐姐 #颜值.mp4\n# 考卷\nABP-123.mp4\n")
        self.assertEqual(load_exam(path), ["#Yunatamago #单人 #姐姐 #颜值.mp4", "ABP-123.mp4"])

    def test_json_exam_accepts_strings_and_objects_with_filename(self):
        path = self.write(json.dumps(
            ["ABP-123.mp4", {"filename": "未知.mkv", "note": "ignored"}]), suffix=".json")
        self.assertEqual(load_exam(path), ["ABP-123.mp4", "未知.mkv"])

    def test_json_exam_accepts_a_document_with_an_items_array(self):
        path = self.write(json.dumps(
            {"items": [{"file": "ABP-123.mp4"}, "未知.mkv"]}), suffix=".json")
        self.assertEqual(load_exam(path), ["ABP-123.mp4", "未知.mkv"])

    def test_run_exam_returns_a_row_per_filename_including_failures(self):
        service = FakeService()
        rows = run_exam(service, [r"R:\Films\ABP-123.mp4", "bad"])
        self.assertEqual(service.calls, ["ABP-123.mp4", "bad"])
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0]["ok"])
        self.assertEqual(rows[0]["code"], "ABP-123")
        self.assertEqual(rows[0]["route"], "auto")
        self.assertEqual(rows[0]["attempts"], 1)
        self.assertFalse(rows[1]["ok"])
        self.assertEqual(rows[1]["error"], "invalid_response")


if __name__ == "__main__":
    unittest.main()
