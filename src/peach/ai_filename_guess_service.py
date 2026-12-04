"""AI 猜文件名的服务层：调用、格式重试、留痕与三层路由。

一次调用只处理一个文件名。首次返回不合格时按规格补发一次并在提示里重申「只输出
JSON」；仍不合格就记一条失败留痕、保持待补全，不再重试。API 报错同样只记日志与
留痕，不阻塞其它作品。

留痕走工单 1 的 `FilenameGuessStore`；自动入库与回滚见 `ai_filename_guess_routing`。
`evaluate` 不写账本，给工单 4 的考卷调试入口复用。
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from .ai_filename_guess import (
    PROMPT_VERSION,
    STATUS_PENDING,
    STATUS_ROLLED_BACK,
    FilenameGuessStore,
    GuessRecord,
)
from .ai_filename_guess_client import FilenameGuessClient, GuessApiError
from .ai_filename_guess_prompt import basename
from .ai_filename_guess_response import (
    AUTO_INGEST_THRESHOLD,
    REVIEW_THRESHOLD,
    GuessResult,
    InvalidGuessResponse,
    parse_guess,
    route_of,
)
from .ai_filename_guess_routing import (
    ROUTE_AUTO,
    ROUTE_FAILED,
    ROUTE_REVIEW,
    ROUTE_UNRECOGNIZED,
    apply_auto_ingest,
    rollback_auto_ingest,
)

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class GuessEvaluation:
    """一次（含格式重试）调用的结果；`result` 为 None 表示失败。"""

    result: GuessResult | None
    route: dict[str, object]
    raw_response: str
    attempts: int


class FilenameGuessService:
    """把客户端、返回校验、三层路由与留痕串起来。"""

    def __init__(self, client: FilenameGuessClient | object, store: FilenameGuessStore,
                 *, provider: str, model: str, prompt_version: str = PROMPT_VERSION,
                 auto_threshold: float = AUTO_INGEST_THRESHOLD,
                 review_threshold: float = REVIEW_THRESHOLD) -> None:
        self.client = client
        self.store = store
        self.provider = provider
        self.model = model
        self.prompt_version = prompt_version
        self.auto_threshold = auto_threshold
        self.review_threshold = review_threshold

    def evaluate(self, filename: object) -> GuessEvaluation:
        """调用并校验；只有格式不合格才补发一次。不写账本，供考卷调试入口使用。"""
        name = basename(filename)
        raw, error = self._complete(name, format_retry=False)
        if error is not None:
            return GuessEvaluation(
                None, {"tier": ROUTE_FAILED, "error": error.kind}, "", 1)
        try:
            result = parse_guess(raw)
        except InvalidGuessResponse:
            raw_retry, retry_error = self._complete(name, format_retry=True)
            if retry_error is not None:
                return GuessEvaluation(
                    None, {"tier": ROUTE_FAILED, "error": retry_error.kind},
                    raw_retry, 2)
            try:
                result = parse_guess(raw_retry)
            except InvalidGuessResponse:
                return GuessEvaluation(
                    None, {"tier": ROUTE_FAILED, "error": "invalid_response"},
                    raw_retry, 2)
            return GuessEvaluation(result, self._route(result), raw_retry, 2)
        return GuessEvaluation(result, self._route(result), raw, 1)

    def guess(self, asset_id: int, filename: object, *, force: bool = False) -> GuessRecord | None:
        """处理一件作品；同一文件名、预设、model 与提示词版本已有留痕时不再调用。"""
        name = basename(filename)
        existing = None if force else self._matching(asset_id, name)
        if existing is not None:
            return existing
        evaluation = self.evaluate(name)
        if evaluation.result is None:
            LOGGER.warning(
                "AI filename guess failed for asset %s (%s)", int(asset_id),
                evaluation.route.get("error"))
            return self.store.record(
                int(asset_id), name, provider=self.provider, model=self.model,
                prompt_version=self.prompt_version, raw_response=evaluation.raw_response,
                parsed_result="", confidence=None, route=evaluation.route,
                review_status=None)
        result = evaluation.result
        if evaluation.route["tier"] == ROUTE_AUTO:
            with self.store.ledger.write_transaction() as connection:
                trace = apply_auto_ingest(
                    connection, int(asset_id), result, prompt_version=self.prompt_version)
            route = {"tier": ROUTE_AUTO, **trace}
            record = self.store.record(
                int(asset_id), name, provider=self.provider, model=self.model,
                prompt_version=self.prompt_version, raw_response=evaluation.raw_response,
                parsed_result=result.to_dict(), confidence=result.confidence,
                route=route, review_status=None)
            self.store.mark_auto_ingest(int(asset_id), True)
            return record
        if evaluation.route["tier"] == ROUTE_REVIEW:
            record = self.store.record(
                int(asset_id), name, provider=self.provider, model=self.model,
                prompt_version=self.prompt_version, raw_response=evaluation.raw_response,
                parsed_result=result.to_dict(), confidence=result.confidence,
                route={"tier": ROUTE_REVIEW}, review_status=STATUS_PENDING)
            self.store.attach_review_to_asset(int(asset_id), record.id)
            return record
        return self.store.record(
            int(asset_id), name, provider=self.provider, model=self.model,
            prompt_version=self.prompt_version, raw_response=evaluation.raw_response,
            parsed_result=result.to_dict(), confidence=result.confidence,
            route={"tier": ROUTE_UNRECOGNIZED}, review_status=None)

    def rollback(self, asset_id: int, guess_id: int | None = None) -> dict[str, object]:
        """撤回某条自动入库留痕涉及的写入，恢复写入前的原值。"""
        record = (self.store.get(int(guess_id)) if guess_id is not None
                  else self._auto_record(int(asset_id)))
        if record is None or record.asset_id != int(asset_id):
            raise KeyError(f"no automatic AI filename guess for asset: {asset_id}")
        route = _route_payload(record.route)
        original = route.get("original")
        if not isinstance(original, dict):
            raise ValueError("this guess has no original values to roll back")
        with self.store.ledger.write_transaction() as connection:
            outcome = rollback_auto_ingest(connection, int(asset_id), original)
        self.store.mark_auto_ingest(int(asset_id), False)
        self.store.set_review(record.id, STATUS_ROLLED_BACK)
        return outcome

    def _complete(self, filename: str, *, format_retry: bool):
        try:
            return self.client.complete(filename, format_retry=format_retry), None
        except GuessApiError as error:
            return "", error

    def _route(self, result: GuessResult) -> dict[str, object]:
        return {"tier": route_of(
            result, auto_threshold=self.auto_threshold, review_threshold=self.review_threshold)}

    def _matching(self, asset_id: int, filename: str) -> GuessRecord | None:
        for record in self.store.for_asset(int(asset_id)):
            if (record.filename == filename and record.provider == self.provider
                    and record.model == self.model
                    and record.prompt_version == self.prompt_version):
                return record
        return None

    def _auto_record(self, asset_id: int) -> GuessRecord | None:
        for record in self.store.for_asset(int(asset_id)):
            route = _route_payload(record.route)
            if route.get("tier") == ROUTE_AUTO and isinstance(route.get("original"), dict):
                return record
        return None


def _route_payload(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    try:
        payload = json.loads(str(value or ""))
    except (ValueError, TypeError):
        return {}
    return payload if isinstance(payload, dict) else {}


__all__ = ["FilenameGuessService", "GuessEvaluation"]
