"""AI 猜文件名三层路由的自动入库写入与回滚。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from peach.ai_filename_guess_response import GuessResult
from peach.ai_filename_guess_routing import (
    apply_auto_ingest,
    capture_original,
    rollback_auto_ingest,
)
from peach.repository import LedgerDatabase
from support.ledger import fresh_ledger


def insert_asset(path: Path, *, code=None, title=None, owners=None) -> None:
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO asset(id,location,path,name,medium,size,code,catalog_title,field_owners) "
            "VALUES(1,'local',?,?,'video',1,?,?,?)",
            (r"R:\media\1.mp4", "1.mp4", code, title,
             owners or "{}"))


def add_performer(path: Path, name: str, source: str = "r18:performer") -> int:
    with closing(sqlite3.connect(path)) as connection, connection:
        cursor = connection.execute(
            "INSERT INTO entity(kind,canonical_name,normalized_name,metadata_json,created_at,updated_at) "
            "VALUES('performer',?,?,'{}','2026-11-30T00:00:00Z','2026-11-30T00:00:00Z')",
            (name, name.casefold()))
        entity_id = cursor.lastrowid
        connection.execute(
            "INSERT INTO asset_entity(asset_id,entity_id,role,source,confidence,metadata_json,"
            "first_seen_at,last_seen_at) VALUES(1,?,'performer',?,1.0,'{}',"
            "'2026-11-30T00:00:00Z','2026-11-30T00:00:00Z')", (entity_id, source))
    return entity_id


class RoutingWriteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.db = fresh_ledger(self.root)
        self.database = LedgerDatabase(self.db)

    def asset(self):
        with closing(sqlite3.connect(self.db)) as connection:
            connection.row_factory = sqlite3.Row
            return connection.execute(
                "SELECT code,catalog_title,field_owners FROM asset WHERE id=1").fetchone()

    def test_auto_ingest_writes_three_fields_and_records_the_original(self):
        insert_asset(self.db)
        with self.database.write_transaction() as connection:
            outcome = apply_auto_ingest(
                connection, 1, GuessResult("ABP-123", "作品名", ("演员甲", "演员乙"), 0.9, "依据"))
        self.assertEqual(outcome["original"]["code"], None)
        self.assertEqual(outcome["original"]["performers"], [])
        self.assertEqual(set(outcome["written"]), {"code", "title", "performers"})
        self.assertEqual(self.asset()["code"], "ABP-123")
        self.assertEqual(self.asset()["catalog_title"], "作品名")
        with closing(sqlite3.connect(self.db)) as connection:
            performers = [row[0] for row in connection.execute(
                "SELECT e.canonical_name FROM asset_entity ae JOIN entity e ON e.id=ae.entity_id "
                "WHERE ae.asset_id=1 AND ae.role='performer' ORDER BY e.canonical_name")]
            tags = [row[0] for row in connection.execute(
                "SELECT tag FROM asset_tag WHERE asset_id=1 ORDER BY tag")]
        self.assertEqual(performers, ["演员乙", "演员甲"])
        self.assertEqual(tags, ["performer:演员乙", "performer:演员甲"])

        with self.database.write_transaction() as connection:
            rollback_auto_ingest(connection, 1, outcome["original"])
        row = self.asset()
        self.assertEqual((row["code"], row["catalog_title"]), ("", ""))
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM asset_entity WHERE asset_id=1 AND role='performer'").fetchone()[0], 0)
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM asset_tag WHERE asset_id=1").fetchone()[0], 0)

    def test_auto_ingest_never_overwrites_user_owned_fields(self):
        insert_asset(self.db, code="OLD-001", title="旧标题",
                     owners='{"code":"user:manual","catalog_title":"user:manual"}')
        with self.database.write_transaction() as connection:
            outcome = apply_auto_ingest(
                connection, 1, GuessResult("NEW-002", "新标题", (), 0.95, "依据"))
        self.assertEqual(outcome["written"], [])
        self.assertEqual(set(outcome["refused"]), {"code", "title"})
        row = self.asset()
        self.assertEqual((row["code"], row["catalog_title"]), ("OLD-001", "旧标题"))
        with self.database.write_transaction() as connection:
            rollback_auto_ingest(connection, 1, outcome["original"])
        self.assertEqual(self.asset()["code"], "OLD-001")

    def test_existing_performers_are_not_replaced(self):
        insert_asset(self.db)
        add_performer(self.db, "原有演员")
        with self.database.write_transaction() as connection:
            outcome = apply_auto_ingest(
                connection, 1, GuessResult(None, None, ("AI 演员",), 0.9, "依据"))
        self.assertIn("performers", outcome["refused"])
        with closing(sqlite3.connect(self.db)) as connection:
            names = [row[0] for row in connection.execute(
                "SELECT e.canonical_name FROM asset_entity ae JOIN entity e ON e.id=ae.entity_id "
                "WHERE ae.asset_id=1 AND ae.role='performer'")]
        self.assertEqual(names, ["原有演员"])
        with self.database.write_transaction() as connection:
            rollback_auto_ingest(connection, 1, outcome["original"])
        with closing(sqlite3.connect(self.db)) as connection:
            names = [row[0] for row in connection.execute(
                "SELECT e.canonical_name FROM asset_entity ae JOIN entity e ON e.id=ae.entity_id "
                "WHERE ae.asset_id=1 AND ae.role='performer'")]
        self.assertEqual(names, ["原有演员"])

    def test_capture_original_reads_existing_values(self):
        insert_asset(self.db, code="OLD-001", title="旧标题")
        add_performer(self.db, "演员甲")
        with self.database.read_connection() as connection:
            original = capture_original(connection, 1)
        self.assertEqual(original["code"], "OLD-001")
        self.assertEqual(original["title"], "旧标题")
        self.assertEqual(original["performers"], ["演员甲"])

    def test_rollback_leaves_fields_the_user_took_over_after_the_guess(self):
        from peach.field_owners import USER_MANUAL, write_owned_fields
        insert_asset(self.db)
        with self.database.write_transaction() as connection:
            outcome = apply_auto_ingest(
                connection, 1, GuessResult("ABP-123", "作品名", (), 0.9, "依据"))
        with self.database.write_transaction() as connection:
            write_owned_fields(connection, [1], {"code": "USER-001"}, USER_MANUAL)
            rollback_auto_ingest(connection, 1, outcome["original"])
        row = self.asset()
        self.assertEqual(row["code"], "USER-001")
        self.assertEqual(row["catalog_title"], "")


if __name__ == "__main__":
    unittest.main()
