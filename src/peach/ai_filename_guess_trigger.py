"""AI 猜文件名的触发挂接：现有采集管线的全来源失败终点。

挂接只发生在采集收尾：一趟任务已经结算完候选后，对「本趟没有取得任何证据、也
不是可重试失败」的作品各触发一次。刮削成功的作品在完成断点里，永远不调用；同一
件作品在同一次调用里只会被遍历一次。跨采集周期的重复由留痕判断：文件名、预设、
model 与提示词版本都没变时不再调用（用户手动重新猜测或更换其中任一项除外）。

API key 或 endpoint 缺失、系统凭据库不可用、调用报错都只记日志，不改变本趟的
待补全状态，也不阻塞其它作品。
"""
from __future__ import annotations

import logging

from .ai_filename_guess_client import FilenameGuessClient, GuessClientConfig
from .ai_filename_guess_credentials import ApiKeyStore, CredentialStoreUnavailable
from .ai_filename_guess_prompt import basename
from .ai_filename_guess_response import AUTO_INGEST_THRESHOLD, REVIEW_THRESHOLD
from .ai_filename_guess_service import FilenameGuessService
from .ai_filename_guess import FilenameGuessStore

LOGGER = logging.getLogger(__name__)


def _needs_guess(row: dict) -> bool:
    """作品仍缺 AI 能补的三项之一：code、标题、出演者。"""
    return (not str(row.get("code") or "").strip()
            or not str(row.get("catalog_title") or "").strip()
            or not str(row.get("performers") or "").strip())


class FilenameGuessTrigger:
    """在采集收尾按作品触发；条件不满足时立刻返回。"""

    def __init__(self, service: FilenameGuessService) -> None:
        self.service = service

    def finish(self, rows, *, completed: object = (), blocked: object = ()) -> int:
        """处理本趟未完成的作品，返回实际发起的调用数。"""
        completed_ids = {_key_id(key) for key in completed or ()}
        blocked_ids = {int(value) for value in blocked or ()}
        called = 0
        for row in rows:
            asset_id = int(row["id"])
            if asset_id in completed_ids or asset_id in blocked_ids:
                continue
            if not _needs_guess(row):
                continue
            name = basename(row.get("name"))
            if not name:
                continue
            try:
                self.service.guess(asset_id, name)
            except Exception:
                LOGGER.warning(
                    "AI filename guess failed for asset %s", asset_id, exc_info=True)
                continue
            called += 1
        return called


class _DisabledTrigger:
    def finish(self, rows, *, completed: object = (), blocked: object = ()) -> int:
        return 0


DISABLED = _DisabledTrigger()


def _key_id(key: object) -> int:
    try:
        return int(str(key).split(":", 1)[0])
    except (TypeError, ValueError):
        return -1


def library_hook(config, database, *, key_store=None, client_factory=None) -> object:
    """按当前设置组装触发；总开关关闭、未配置或凭据不可用时返回不做任何事的替身。"""
    raw = getattr(config, "ai_filename_guess", config)
    if not bool(getattr(raw, "enabled", False)):
        return DISABLED
    settings = GuessClientConfig.from_settings(config)
    if not settings.configured:
        return DISABLED
    try:
        settings.validate()
        key = (key_store or ApiKeyStore()).load(provider=settings.provider)
    except (ValueError, CredentialStoreUnavailable) as error:
        LOGGER.warning("AI filename guess is not available: %s", error)
        return DISABLED
    if not key:
        LOGGER.info("AI filename guess API key is not configured; skipping")
        return DISABLED
    client = (client_factory(settings, key) if client_factory is not None
              else FilenameGuessClient(settings, key))
    service = FilenameGuessService(
        client, FilenameGuessStore(database),
        provider=settings.provider, model=settings.model,
        auto_threshold=float(getattr(raw, "auto_threshold", AUTO_INGEST_THRESHOLD)),
        review_threshold=float(getattr(raw, "review_threshold", REVIEW_THRESHOLD)))
    return FilenameGuessTrigger(service)
