"""AI 猜文件名的批量补跑：串行调用、间隔、取消与限流停批。

批量只处理待补全列表里仍需要猜测的作品，一次调用仍然只发一个文件名。调用复用
`FilenameGuessService.guess`，因此三层路由、格式重试、失败留痕与幂等判断都沿用
工单 2 的语义：同一文件名、预设、model 与提示词版本已有完成留痕时不再调用，失败
留痕允许在下次手动发起时重新尝试。

429 只停这一批的后续调用；已返回的结果照常按同一分流落库。取消只阻止尚未发出的
调用，已经发出的调用会跑完并保留结果。
"""
from __future__ import annotations

import copy
import json
import logging
import threading
import time
import uuid

from .ai_filename_guess_prompt import basename
from .ai_filename_guess_routing import ROUTE_FAILED

LOGGER = logging.getLogger(__name__)

_STATUS_RUNNING = "running"
_STATUS_CANCELLING = "cancelling"
_STATUS_COMPLETE = "complete"
_STATUS_CANCELLED = "cancelled"
_STATUS_RATE_LIMITED = "rate_limited"
_STATUS_FAILED = "failed"

#: 这些 API 错误会让整批停下；其余错误只记在本件上并继续处理后续作品。
STOP_ERRORS = frozenset({"rate_limited"})


def _route_payload(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    try:
        payload = json.loads(str(value or ""))
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _failed(record: object) -> bool:
    return _route_payload(getattr(record, "route", "")).get("tier") == ROUTE_FAILED


def _error_kind(record: object) -> str:
    if record is None or not _failed(record):
        return ""
    kind = _route_payload(getattr(record, "route", "")).get("error")
    return str(kind or "")


def matching_record(store, asset_id: int, filename: str, *, provider: str, model: str,
                    prompt_version: str):
    """返回同一作品、文件名与模型坐标的最近一条留痕，没有就是 None。"""
    name = basename(filename)
    for record in store.for_asset(int(asset_id)):
        if (record.filename == name and record.provider == provider
                and record.model == model and record.prompt_version == prompt_version):
            return record
    return None


def needs_guess(store, asset_id: int, filename: str, *, provider: str, model: str,
                prompt_version: str) -> bool:
    """没有完成留痕、或最近一条是失败留痕时，这一件还需要（重新）调用。"""
    record = matching_record(store, asset_id, filename, provider=provider, model=model,
                             prompt_version=prompt_version)
    return record is None or _failed(record)


def run_batch(service, assets, *, interval: float, cancelled=lambda: False,
              sleep=None, report=None):
    """同步跑一批；`assets` 是 `(asset_id, filename)` 序列。

    `sleep` 只在两次调用之间调用一次，所以相邻调用的开始时间差不小于 `interval`。
    `report` 收到一份带计数与当前作品的投影，管理器据此更新可轮询的状态。
    """
    pause = sleep or time.sleep
    values = {
        "status": _STATUS_COMPLETE, "processed": 0, "succeeded": 0,
        "skipped": 0, "failed": 0, "last_error": "",
        "current_asset_id": None, "current_filename": "",
    }
    items = list(assets)

    def emit(**changes):
        values.update(changes)
        if report is not None:
            report(copy.deepcopy(values))

    total = len(items)
    for index, (asset_id, filename) in enumerate(items):
        asset_id = int(asset_id)
        if cancelled():
            emit(status=_STATUS_CANCELLED, current_asset_id=None, current_filename="")
            return values
        name = basename(filename)
        if not name:
            emit(processed=values["processed"] + 1, failed=values["failed"] + 1,
                 current_asset_id=None, current_filename="")
            continue
        existing = matching_record(
            service.store, asset_id, name, provider=service.provider,
            model=service.model, prompt_version=service.prompt_version)
        if existing is not None and not _failed(existing):
            emit(processed=values["processed"] + 1, skipped=values["skipped"] + 1,
                 current_asset_id=None, current_filename="")
            continue
        emit(current_asset_id=asset_id, current_filename=name)
        try:
            record = service.guess(asset_id, name, force=existing is not None)
        except Exception:
            LOGGER.warning("AI filename guess batch failed for asset %s", asset_id,
                           exc_info=True)
            emit(processed=values["processed"] + 1, failed=values["failed"] + 1,
                 current_asset_id=None, current_filename="", last_error="unexpected")
            continue
        error = _error_kind(record)
        if error:
            changed = {"processed": values["processed"] + 1,
                       "failed": values["failed"] + 1,
                       "current_asset_id": None, "current_filename": "",
                       "last_error": error}
            emit(**changed)
            if error in STOP_ERRORS:
                emit(status=_STATUS_RATE_LIMITED)
                return values
        elif record is None:
            emit(processed=values["processed"] + 1, failed=values["failed"] + 1,
                 current_asset_id=None, current_filename="", last_error="unexpected")
        else:
            emit(processed=values["processed"] + 1, succeeded=values["succeeded"] + 1,
                 current_asset_id=None, current_filename="")
        if index < total - 1:
            if cancelled():
                emit(status=_STATUS_CANCELLED)
                return values
            pause(float(interval))
    if cancelled():
        values["status"] = _STATUS_CANCELLED
    return values


class FilenameGuessBatch:
    """一次手动发起的批量补跑；状态留在内存里，随请求轮询。"""

    def __init__(self, *, sleep=None) -> None:
        self._sleep = sleep
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self.state: dict[str, object] | None = None

    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self.state) if self.state is not None else None

    def running(self) -> bool:
        with self._lock:
            return bool(self.state and self.state.get("status") in
                        (_STATUS_RUNNING, _STATUS_CANCELLING))

    def start(self, service, assets, *, interval: float, limit: int,
              pending_total: int | None = None) -> dict:
        items = list(assets)[:max(0, int(limit))]
        with self._lock:
            current = self.state
            if current is not None and current.get("status") in (
                    _STATUS_RUNNING, _STATUS_CANCELLING):
                return copy.deepcopy(current)
            batch_id = uuid.uuid4().hex
            self._cancel.clear()
            self.state = {
                "batch_id": batch_id,
                "status": _STATUS_RUNNING,
                "total": len(items),
                "pending_total": int(pending_total if pending_total is not None else len(items)),
                "processed": 0,
                "succeeded": 0,
                "skipped": 0,
                "failed": 0,
                "last_error": "",
                "current_asset_id": None,
                "current_filename": "",
                "started_at": time.time(),
                "finished_at": None,
            }
            thread = threading.Thread(
                target=self._run, args=(batch_id, service, items, float(interval)),
                daemon=True, name="PeachAiFilenameGuessBatch")
            self._thread = thread
        thread.start()
        return self.snapshot() or {}

    def cancel(self, batch_id: str | None = None) -> dict | None:
        with self._lock:
            state = self.state
            if state is None or state.get("status") != _STATUS_RUNNING:
                return copy.deepcopy(state) if state is not None else None
            if batch_id and state.get("batch_id") != batch_id:
                return copy.deepcopy(state)
            state["status"] = _STATUS_CANCELLING
            self._cancel.set()
            return copy.deepcopy(state)

    def wait(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    def stop(self) -> None:
        self.cancel()
        self.wait(2.0)

    def _update(self, batch_id: str, values: dict[str, object]) -> None:
        with self._lock:
            state = self.state
            if state is None or state.get("batch_id") != batch_id:
                return
            for key in ("processed", "succeeded", "skipped", "failed", "last_error",
                        "current_asset_id", "current_filename"):
                if key in values:
                    state[key] = values[key]

    def _run(self, batch_id: str, service, items, interval: float) -> None:
        def report(values):
            self._update(batch_id, values)

        try:
            pause = self._sleep if self._sleep is not None else self._cancel.wait
            outcome = run_batch(service, items, interval=interval,
                                cancelled=self._cancel.is_set, sleep=pause,
                                report=report)
        except Exception:
            LOGGER.exception("AI filename guess batch failed")
            outcome = {"status": _STATUS_FAILED, "processed": 0, "succeeded": 0,
                       "skipped": 0, "failed": 0, "last_error": "unexpected",
                       "current_asset_id": None, "current_filename": ""}
        with self._lock:
            state = self.state
            if state is None or state.get("batch_id") != batch_id:
                return
            for key in ("status", "processed", "succeeded", "skipped", "failed",
                        "last_error", "current_asset_id", "current_filename"):
                if key in outcome:
                    state[key] = outcome[key]
            state["finished_at"] = time.time()


__all__ = [
    "FilenameGuessBatch",
    "RUNNING",
    "matching_record",
    "needs_guess",
    "run_batch",
]

#: 公开给处理器判断是否已有批量在跑。
RUNNING = (_STATUS_RUNNING, _STATUS_CANCELLING)
