"""AI 猜文件名的三层路由与自动入库写入。

- confidence ≥ 0.8：自动入库，只写 code / title / performers 三个字段，写入前把原值
  与归属一起记进留痕的 `route.original`，可按作品一键回滚；演员只在作品当前没有演员
  关联时补写，避免覆盖既有判断。
- 0.4 ≤ confidence < 0.8：只建待复核状态并挂到作品上，裁决前不写正式元数据。
- confidence < 0.4 或模型拒答：保持未识别，只留痕，不进队列。

真相字段统一走 `field_owners.write_owned_fields`，自动写入者不覆盖用户判断；回滚也
只撤掉当前仍属于自动写入者的字段，用户接手过的不动。
"""
from __future__ import annotations

from datetime import datetime, timezone

from .ai_filename_guess_response import GuessResult
from .catalog_vocabulary import PERFORMER_TAG_PREFIX
from .entities import canonicalize_entity_name, normalize_entity_name, upsert_asset_entity
from .field_owners import parse_owners, write_owned_fields

#: 自动入库的归属串；`auto:` 类别表示免复核落库，用户与复核判断可以覆盖它。
AUTO_OWNER = "auto:ai-filename-guess"
#: 自动补写的演员关联与投影标签的来源；整批撤回只认它。
AUTO_PERFORMER_SOURCE = "auto:ai-filename-guess:performer"

#: 自动入库涉及的 `asset` 列；`performers` 落在 `asset_entity` / `asset_tag`。
AUTO_COLUMNS = {"code": "code", "title": "catalog_title"}

ROUTE_AUTO = "auto"
ROUTE_REVIEW = "review"
ROUTE_UNRECOGNIZED = "unrecognized"
ROUTE_FAILED = "failed"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _original_performers(connection, asset_id: int) -> list[str]:
    return [str(row[0]) for row in connection.execute(
        "SELECT DISTINCT e.canonical_name FROM asset_entity ae "
        "JOIN entity e ON e.id=ae.entity_id "
        "WHERE ae.asset_id=? AND ae.role='performer' ORDER BY e.canonical_name", (int(asset_id),))]


def capture_original(connection, asset_id: int) -> dict[str, object]:
    """自动写入之前的原值、演员与这两个字段的归属。"""
    row = connection.execute(
        "SELECT code,catalog_title,field_owners FROM asset WHERE id=?", (int(asset_id),)).fetchone()
    if row is None:
        raise KeyError(f"asset does not exist: {asset_id}")
    owners = parse_owners(row["field_owners"])
    return {
        "code": row["code"],
        "title": row["catalog_title"],
        "performers": _original_performers(connection, asset_id),
        "owners": {column: owners.get(column, "") for column in AUTO_COLUMNS.values()},
    }


def apply_auto_ingest(connection, asset_id: int, result: GuessResult, *,
                      prompt_version: str = "filename-guess-v2") -> dict[str, object]:
    """写入自动入库的三字段，返回 `{original, written, refused}` 供留痕。"""
    original = capture_original(connection, asset_id)
    values: dict[str, str] = {}
    if result.code:
        values["code"] = result.code
    if result.title:
        values["catalog_title"] = result.title
    written: list[str] = []
    refused: list[str] = []
    if values:
        outcome = write_owned_fields(
            connection, [int(asset_id)], values, AUTO_OWNER, require_empty=True)
        written.extend("title" if column == "catalog_title" else column
                       for column in outcome.written)
        refused.extend("title" if column == "catalog_title" else column
                       for column in outcome.refused)
    if result.performers and not original["performers"]:
        seen: set[str] = set()
        stamp = _now()
        added = False
        for raw in result.performers:
            name = canonicalize_entity_name("performer", raw)
            key = normalize_entity_name(name)
            if not name or key in seen:
                continue
            seen.add(key)
            upsert_asset_entity(
                connection, kind="performer", name=name, asset_id=int(asset_id),
                role="performer", source=AUTO_PERFORMER_SOURCE,
                confidence=result.confidence,
                metadata={"source": "ai-filename-guess", "prompt_version": prompt_version},
                now=stamp, update_entity_metadata=False)
            connection.execute(
                "INSERT INTO asset_tag(asset_id,tag,confidence,source) VALUES(?,?,?,?) "
                "ON CONFLICT(asset_id,tag) DO UPDATE SET "
                "confidence=excluded.confidence,source=excluded.source "
                "WHERE asset_tag.source='filename' AND asset_tag.confidence<excluded.confidence",
                (int(asset_id), PERFORMER_TAG_PREFIX + name, result.confidence,
                 AUTO_PERFORMER_SOURCE))
            added = True
        if added:
            written.append("performers")
    elif result.performers:
        refused.append("performers")
    return {"original": original, "written": written, "refused": refused}


def _still_auto(connection, asset_id: int, column: str) -> bool:
    """这一列当前的归属仍是自动写入者；用户接手过的不回滚。"""
    row = connection.execute(
        "SELECT field_owners FROM asset WHERE id=?", (int(asset_id),)).fetchone()
    if row is None:
        return False
    return parse_owners(row["field_owners"]).get(column, "") == AUTO_OWNER


def rollback_auto_ingest(connection, asset_id: int, original: dict[str, object]) -> dict[str, object]:
    """按留痕里的原值撤回自动入库；返回实际撤回了什么。"""
    restored: list[str] = []
    owners = dict(original.get("owners") or {})
    for field, column in AUTO_COLUMNS.items():
        if not _still_auto(connection, asset_id, column):
            continue
        value = original.get(field)
        connection.execute(
            f"UPDATE asset SET {column}=? WHERE id=?",
            (value if value is not None else "", int(asset_id)))
        restored.append(field)
    if restored:
        # 归属回到写入前：原来没有归属就删掉这一键，原来是别人的就写回去。
        row = connection.execute(
            "SELECT field_owners FROM asset WHERE id=?", (int(asset_id),)).fetchone()
        payload = parse_owners(row["field_owners"] if row is not None else "{}")
        for field in restored:
            column = AUTO_COLUMNS[field]
            previous = str(owners.get(column) or "")
            if previous:
                payload[column] = previous
            else:
                payload.pop(column, None)
        connection.execute(
            "UPDATE asset SET field_owners=?, mutation_revision=mutation_revision+1 WHERE id=?",
            (_dump_owners(payload), int(asset_id)))
    removed = connection.execute(
        "DELETE FROM asset_entity WHERE asset_id=? AND role='performer' AND source=?",
        (int(asset_id), AUTO_PERFORMER_SOURCE)).rowcount
    connection.execute(
        "DELETE FROM asset_tag WHERE asset_id=? AND source=?",
        (int(asset_id), AUTO_PERFORMER_SOURCE))
    if removed:
        restored.append("performers")
    return {"restored": restored}


def _dump_owners(owners: dict[str, str]) -> str:
    import json
    return json.dumps(owners, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


__all__ = [
    "AUTO_OWNER",
    "AUTO_PERFORMER_SOURCE",
    "ROUTE_AUTO",
    "ROUTE_FAILED",
    "ROUTE_REVIEW",
    "ROUTE_UNRECOGNIZED",
    "apply_auto_ingest",
    "capture_original",
    "rollback_auto_ingest",
]
