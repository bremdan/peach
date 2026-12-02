"""AI 猜文件名返回校验：五字段、类型、confidence 与围栏。"""
from __future__ import annotations

import json
import unittest

from peach.ai_filename_guess_response import (
    AUTO_INGEST_THRESHOLD,
    REVIEW_THRESHOLD,
    GuessResult,
    InvalidGuessResponse,
    parse_guess,
    route_of,
)


def payload(**overrides):
    value = {
        "code": "ABP-123",
        "title": "作品名",
        "performers": ["演员甲", "演员乙"],
        "confidence": 0.9,
        "basis": "文件名里写着 ABP-123",
    }
    value.update(overrides)
    return json.dumps(value, ensure_ascii=False)


class ParseTests(unittest.TestCase):
    def test_a_complete_object_is_accepted(self):
        result = parse_guess(payload())
        self.assertEqual(result, GuessResult("ABP-123", "作品名", ("演员甲", "演员乙"), 0.9,
                                             "文件名里写着 ABP-123"))
        self.assertEqual(result.to_dict()["performers"], ["演员甲", "演员乙"])

    def test_null_code_and_title_and_empty_performers_are_accepted(self):
        result = parse_guess(payload(code=None, title=None, performers=[]))
        self.assertIsNone(result.code)
        self.assertIsNone(result.title)
        self.assertEqual(result.performers, ())

    def test_extra_fields_are_ignored(self):
        result = parse_guess(payload(studio="厂牌", tags=["标签"]))
        self.assertEqual(result.code, "ABP-123")

    def test_confidence_accepts_the_boundaries_and_integers(self):
        self.assertEqual(parse_guess(payload(confidence=0)).confidence, 0.0)
        self.assertEqual(parse_guess(payload(confidence=1)).confidence, 1.0)

    def test_a_single_code_fence_is_stripped(self):
        self.assertEqual(parse_guess("```json\n" + payload() + "\n```").code, "ABP-123")
        self.assertEqual(parse_guess("```\n" + payload() + "\n```").code, "ABP-123")

    def test_prose_around_the_object_is_rejected(self):
        with self.assertRaises(InvalidGuessResponse):
            parse_guess("结果如下：" + payload())
        with self.assertRaises(InvalidGuessResponse):
            parse_guess(payload() + " 以上。")

    def test_an_unstrippable_fence_is_rejected(self):
        with self.assertRaises(InvalidGuessResponse):
            parse_guess("```json\n" + payload())

    def test_missing_fields_are_rejected(self):
        for field in ("code", "title", "performers", "confidence", "basis"):
            value = json.loads(payload())
            del value[field]
            with self.subTest(field=field), self.assertRaises(InvalidGuessResponse):
                parse_guess(json.dumps(value, ensure_ascii=False))

    def test_wrong_types_are_rejected(self):
        cases = (
            {"code": 123}, {"title": ["作品名"]}, {"performers": "演员"},
            {"performers": ["演员", 3]}, {"confidence": True}, {"confidence": "0.9"},
            {"confidence": -0.1}, {"confidence": 1.1}, {"basis": None},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(InvalidGuessResponse):
                parse_guess(payload(**overrides))

    def test_non_object_json_is_rejected(self):
        for text in ("[]", "[1, 2]", "null", "123", '"x"'):
            with self.subTest(text=text), self.assertRaises(InvalidGuessResponse):
                parse_guess(text)

    def test_text_that_is_not_json_is_rejected(self):
        with self.assertRaises(InvalidGuessResponse):
            parse_guess("不是 JSON")

    def test_refusal_is_all_null_and_empty(self):
        self.assertTrue(parse_guess(payload(code=None, title=None, performers=[])).refused)
        self.assertFalse(parse_guess(payload()).refused)
        self.assertFalse(parse_guess(payload(performers=[])).refused)


class RouteTests(unittest.TestCase):
    def result(self, confidence, *, code="ABP-123", title=None, performers=()):
        return GuessResult(code, title, tuple(performers), confidence, "依据")

    def test_thresholds_follow_the_three_tiers(self):
        self.assertEqual(AUTO_INGEST_THRESHOLD, 0.8)
        self.assertEqual(REVIEW_THRESHOLD, 0.4)
        self.assertEqual(route_of(self.result(0.8)), "auto")
        self.assertEqual(route_of(self.result(1.0)), "auto")
        self.assertEqual(route_of(self.result(0.79)), "review")
        self.assertEqual(route_of(self.result(0.4)), "review")
        self.assertEqual(route_of(self.result(0.39)), "unrecognized")
        self.assertEqual(route_of(self.result(0.0)), "unrecognized")

    def test_a_refusal_is_unrecognized_even_with_high_confidence(self):
        self.assertEqual(route_of(self.result(0.95, code=None, title=None)), "unrecognized")


if __name__ == "__main__":
    unittest.main()
