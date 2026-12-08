"""AI 猜文件名的返回结构校验。

只接受一个 JSON 对象，五个字段齐全：`code` 为字符串或 null、`title` 为字符串或
null、`performers` 为字符串数组、`confidence` 为 0–1 的数字、`basis` 为字符串。
多余字段忽略；缺字段、类型不对、confidence 越界或围栏无法剥离的返回一律作废。

围栏只在整段内容就是一个代码块时剥离：``` 或 ```json 开头、``` 结尾。前后夹着
解释文字的内容不剥离，直接判不合格——规格要的是「只接受一个 JSON 对象」。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .ai_filename_guess_prompt import OUTPUT_FIELDS

#: 自动入库与进入复核队列的 confidence 门槛（规格第 6 节）。
AUTO_INGEST_THRESHOLD = 0.8
REVIEW_THRESHOLD = 0.4

_FENCE = re.compile(r"^```[ \t]*([A-Za-z0-9_-]*)[ \t]*\r?\n(.*)\r?\n```[ \t]*$", re.DOTALL)


class InvalidGuessResponse(ValueError):
    """返回不是规格要求的那个 JSON 对象；`reason` 只写失败类别，不含原始内容。"""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"invalid filename guess response: {reason}")


@dataclass(frozen=True)
class GuessResult:
    code: str | None
    title: str | None
    performers: tuple[str, ...]
    confidence: float
    basis: str

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "title": self.title,
            "performers": list(self.performers),
            "confidence": self.confidence,
            "basis": self.basis,
        }

    @property
    def refused(self) -> bool:
        """模型拒答：code 与 title 都是 null，performers 为空。"""
        return self.code is None and self.title is None and not self.performers


def _strip_fence(text: str) -> str:
    """整段内容是一个代码块时去掉围栏；不是就原样返回，让 JSON 解析决定成败。"""
    matched = _FENCE.match(text)
    return matched.group(2) if matched else text


def _nullable_text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidGuessResponse(f"{field} must be a string or null")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise InvalidGuessResponse(f"{field} must be a string")
    return value


def _confidence(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidGuessResponse("confidence must be a number")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise InvalidGuessResponse("confidence must be between 0 and 1")
    return number


def _performers(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise InvalidGuessResponse("performers must be an array of strings")
    return tuple(value)


def parse_guess(text: object) -> GuessResult:
    """解析并校验一次模型返回；不合格抛 `InvalidGuessResponse`。"""
    if not isinstance(text, str):
        raise InvalidGuessResponse("response must be text")
    candidate = _strip_fence(text.strip())
    try:
        payload = json.loads(candidate)
    except (ValueError, TypeError) as error:
        raise InvalidGuessResponse("response is not one JSON object") from error
    if not isinstance(payload, dict):
        raise InvalidGuessResponse("response is not one JSON object")
    missing = [field for field in OUTPUT_FIELDS if field not in payload]
    if missing:
        raise InvalidGuessResponse("missing fields: " + ",".join(missing))
    return GuessResult(
        code=_nullable_text(payload["code"], "code"),
        title=_nullable_text(payload["title"], "title"),
        performers=_performers(payload["performers"]),
        confidence=_confidence(payload["confidence"]),
        basis=_text(payload["basis"], "basis"),
    )


def route_of(result: GuessResult, *, auto_threshold: float = AUTO_INGEST_THRESHOLD,
             review_threshold: float = REVIEW_THRESHOLD) -> str:
    """三层路由的分类结果：`auto`、`review` 或 `unrecognized`。

    两条门槛可由本机设置调整；高档线不得低于 0.8，调用方负责收敛。
    """
    if result.refused:
        return "unrecognized"
    if result.confidence >= auto_threshold:
        return "auto"
    if result.confidence >= review_threshold:
        return "review"
    return "unrecognized"
