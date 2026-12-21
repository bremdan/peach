"""AI 猜文件名的调试入口：把考卷逐个喂给功能本体。

考卷是文件名的清单（JSON 数组或一行一个的文本），调用现有提示词 v2、默认预设与
默认模型，跑完整的返回校验与格式重试；输出每次的结果与路由档位，供工单 4 按规格
第 8 节验收。这里不写账本，也不触发自动入库。
"""
from __future__ import annotations

import json
from pathlib import Path

from .ai_filename_guess_prompt import basename
from .ai_filename_guess_service import FilenameGuessService


def load_exam(path: Path | str) -> list[str]:
    """读考卷；JSON 支持字符串数组或带 `filename` 的对象数组，其余按一行一个。"""
    text = Path(path).read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("["):
        items = _json_items(json.loads(text))
    elif stripped.startswith("{"):
        document = json.loads(text)
        items = next((_json_items(document[key]) for key in ("items", "questions", "filenames")
                      if isinstance(document.get(key), list)), None)
        if items is None:
            raise ValueError("exam JSON object must carry an items, questions or filenames array")
    else:
        items = [line.strip() for line in text.splitlines()
                 if line.strip() and not line.lstrip().startswith("# ")]
    return [name for name in items if name]


def _json_items(payload: object) -> list[str]:
    if not isinstance(payload, list):
        raise ValueError("exam JSON must be an array")
    return [_item_name(item) for item in payload]


def _item_name(item: object) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        return str(item.get("filename") or item.get("file") or "").strip()
    raise ValueError("exam items must be filenames or objects with a filename")


def run_exam(service: FilenameGuessService, filenames: list[str]) -> list[dict[str, object]]:
    """逐个调用功能本体，返回每个文件名的结果与路由；失败也返回一行。"""
    results: list[dict[str, object]] = []
    for filename in filenames:
        name = basename(filename)
        evaluation = service.evaluate(name)
        item: dict[str, object] = {
            "filename": name,
            "ok": evaluation.result is not None,
            "route": evaluation.route.get("tier"),
            "attempts": evaluation.attempts,
        }
        if evaluation.result is not None:
            item.update(evaluation.result.to_dict())
        else:
            item["error"] = evaluation.route.get("error")
        results.append(item)
    return results
