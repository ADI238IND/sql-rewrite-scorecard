# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Rule 13 must resolve positional sort keys before checking nullability."""

import sqlite3
import unittest

from sql_rewrite_scorecard import scan_sql_text


class TestOrderPosition(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.executescript("CREATE TABLE t(id INT NOT NULL, x INT); INSERT INTO t VALUES (1, NULL), (2, 9);")

    def test_sqlite_ordinal_is_not_a_constant(self) -> None:
        query = "SELECT x FROM t ORDER BY 1 LIMIT 1"
        self.assertEqual(self.conn.execute(query).fetchone(), (None,))
        self.assertEqual(self.conn.execute("SELECT MIN(x) FROM t").fetchone(), (9,))
        (finding,) = scan_sql_text(self.conn, query, rules="rule13")
        self.assertFalse(finding.allowed)
        self.assertEqual(finding.outer_column, "t.x")

    def test_output_position(self) -> None:
        for query, allowed in (
            ("SELECT DISTINCT id, x AS id FROM t ORDER BY 2 LIMIT 1", False),
            ("SELECT coalesce(x, 0), id k FROM t ORDER BY 2 LIMIT 1", True),
            ("SELECT x FROM t WHERE x IS NOT NULL ORDER BY 1 LIMIT 1", True),
            ("SELECT x FROM t ORDER BY 1 ASC NULLS LAST LIMIT 1", True),
            ("SELECT t.*, id FROM t ORDER BY 2 LIMIT 1", False),
            ("SELECT x + 1 FROM t ORDER BY 1 LIMIT 1", False),
        ):
            with self.subTest(query=query):
                self.conn.execute(query)
                (finding,) = scan_sql_text(self.conn, query, rules="rule13")
                self.assertEqual(finding.allowed, allowed)

    def test_decimal_is_still_a_constant(self) -> None:
        self.assertEqual(scan_sql_text(self.conn, "SELECT x FROM t ORDER BY 1.0 LIMIT 1", rules="rule13"), [])
