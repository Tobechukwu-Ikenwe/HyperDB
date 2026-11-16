"""Tests for read-only SQLite file connections used by the NL query UI."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from sqlite_source import database_schema, execute_read_only


class SQLiteSourceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="hyper db ")
        self.database = Path(self.temporary.name) / "application.sqlite"
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("CREATE TABLE records (id INTEGER, label TEXT)")
            connection.executemany(
                "INSERT INTO records VALUES (?, ?)",
                ((index, f"record-{index}") for index in range(10_005)),
            )
            connection.commit()

    def tearDown(self):
        self.temporary.cleanup()

    def test_reads_schema_and_queries_entire_database(self):
        schema = database_schema(self.database)
        self.assertIn("records (id, label)", schema)

        result = execute_read_only(self.database, "SELECT COUNT(*) FROM records")
        self.assertEqual(result["rows"], [[10_005]])
        self.assertFalse(result["truncated"])

    def test_result_display_is_bounded_without_limiting_query(self):
        result = execute_read_only(self.database, "SELECT id FROM records ORDER BY id")
        self.assertEqual(len(result["rows"]), 100)
        self.assertEqual(result["rows"][0], [0])
        self.assertTrue(result["truncated"])

    def test_rejects_writes_and_database_attachment(self):
        with self.assertRaises(sqlite3.DatabaseError):
            execute_read_only(self.database, "DELETE FROM records")
        with self.assertRaises(sqlite3.DatabaseError):
            execute_read_only(
                self.database,
                "ATTACH DATABASE ':memory:' AS other",
            )

    def test_rejects_missing_path_and_non_result_statement(self):
        with self.assertRaises(FileNotFoundError):
            database_schema(Path(self.temporary.name) / "missing.sqlite")
        with self.assertRaises(sqlite3.DatabaseError):
            execute_read_only(self.database, "CREATE TABLE forbidden (id INTEGER)")


if __name__ == "__main__":
    unittest.main()
