# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

import sqlite3
import unittest
from contextlib import closing

from schema_gate import scan_sql_text


class QuotedCheckTests(unittest.TestCase):
    def test_quoted_column_proves_non_null(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            for name in ('"X"', '[x]', '`x`'):
                with self.subTest(name=name):
                    conn.execute(f"CREATE TABLE t(x INTEGER CHECK ({name} IS NOT NULL))")
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute("INSERT INTO t VALUES (NULL)")
                    finding, = scan_sql_text(conn, "SELECT x FROM t ORDER BY x LIMIT 1", rules="rule13")
                    conn.execute("DROP TABLE t")
                    self.assertTrue(finding.allowed)

    def test_quoted_null_is_a_column(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.execute('CREATE TABLE t(x INT, "null" INT, CHECK ("x" IS NOT "null"))')
            conn.execute("INSERT INTO t VALUES (NULL, 2)")
            finding, = scan_sql_text(conn, "SELECT x FROM t ORDER BY x LIMIT 1", rules="rule13")
            self.assertFalse(finding.allowed)
