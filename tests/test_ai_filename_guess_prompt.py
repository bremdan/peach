"""AI 猜文件名提示词 v2：只送文件名，版本号随留痕。"""
from __future__ import annotations

import unittest

from peach.ai_filename_guess import PROMPT_VERSION
from peach.ai_filename_guess_prompt import (
    FORMAT_REMINDER,
    PROMPT_V2,
    basename,
    guess_messages,
    user_message,
)


class PromptTests(unittest.TestCase):
    def test_version_is_the_finalised_v2(self):
        self.assertEqual(PROMPT_VERSION, "filename-guess-v2")

    def test_basename_drops_directories_on_both_separators_and_keeps_extension(self):
        self.assertEqual(basename(r"R:\Films\ABP-123 标题.mp4"), "ABP-123 标题.mp4")
        self.assertEqual(basename("/media/films/ABP-123.mp4"), "ABP-123.mp4")
        self.assertEqual(basename("ABP-123.mp4"), "ABP-123.mp4")
        self.assertEqual(basename(""), "")

    def test_request_only_carries_the_basename_and_the_five_field_contract(self):
        messages = guess_messages(r"Q:\Cloud\unknown file.mkv")
        self.assertEqual([item["role"] for item in messages], ["system", "user"])
        self.assertIn("code", PROMPT_V2)
        self.assertIn("title", PROMPT_V2)
        self.assertIn("performers", PROMPT_V2)
        self.assertIn("confidence", PROMPT_V2)
        self.assertIn("basis", PROMPT_V2)
        self.assertIn("只输出一个 JSON 对象", PROMPT_V2)
        self.assertEqual(messages[1]["content"], "文件名：unknown file.mkv")
        self.assertNotIn("Q:", messages[1]["content"])

    def test_format_retry_repeats_the_json_only_instruction(self):
        self.assertIn(FORMAT_REMINDER, user_message("x.mp4", format_retry=True))
        self.assertNotIn(FORMAT_REMINDER, user_message("x.mp4"))


if __name__ == "__main__":
    unittest.main()
