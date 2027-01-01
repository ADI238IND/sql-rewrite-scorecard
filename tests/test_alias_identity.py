# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""A WHERE guard belongs to the specific SQLite alias that it names."""

import sqlite3
import unittest
from contextlib import closing

from schema_gate import scan_sql_text


class AliasIdentityTests(unittest.TestCase):
    def test_self_join_aliases_fold_ascii_only(self) -> None:
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.executescript("CREATE TABLE a(x INT); INSERT INTO a VALUES (NULL), (3);")
            for keyword in ("AS ", ""):
                for selected, guarded, safe in (
                    ("k", "K", False), ("K", "k", False), ("K", "k", True), ("K", "K", True),
                ):
                    with self.subTest(keyword=keyword, selected=selected, guarded=guarded):
                        tail = (
                            f' FROM a {keyword}k CROSS JOIN a {keyword}"K"'
                            f' WHERE "{guarded}".x IS NOT NULL'
                        )
                        count = f'SELECT COUNT("{selected}".x)'
                        self.assertEqual(conn.execute(count + ", COUNT(*)" + tail).fetchone(), (2 if safe else 1, 2))
                        findings = scan_sql_text(conn, count + tail, rules="rule02")
                        self.assertEqual([f.allowed for f in findings], [safe])

    def test_left_join_only_extends_the_right_alias(self) -> None:
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.executescript("CREATE TABLE t(x INT NOT NULL); INSERT INTO t VALUES (3);")
            for left, right in (("k", "K"), ("K", "k")):
                tail = f' FROM t AS "{left}" LEFT JOIN t AS "{right}" ON 0 WHERE "{left}".x IS NOT NULL'
                for selected, safe in ((left, True), (right, False)):
                    with self.subTest(left=left, selected=selected):
                        count = f'SELECT COUNT("{selected}".x)'
                        self.assertEqual(conn.execute(count + ", COUNT(*)" + tail).fetchone(), (int(safe), 1))
                        findings = scan_sql_text(conn, count + tail, rules="rule02")
                        self.assertEqual([f.allowed for f in findings], [safe])

    def test_distinct_sources_do_not_form_a_tautology(self) -> None:
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.executescript("CREATE TABLE t(x INT NOT NULL); INSERT INTO t VALUES (1), (2);")
            sql = 'SELECT k.x FROM t k CROSS JOIN t "K" WHERE k.x = "K".x'
            self.assertEqual(len(conn.execute(sql).fetchall()), 2)
            self.assertEqual(scan_sql_text(conn, sql, rules="rule10"), [])

    def test_order_by_uses_the_named_projection(self) -> None:
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.executescript("CREATE TABLE t(x INT, y INT NOT NULL); INSERT INTO t VALUES (NULL, 2), (3, 1);")
            for alias, safe in (("K", True), ("K", False)):
                sql = f'SELECT y AS k, x AS "K" FROM t ORDER BY "{alias}" LIMIT 1'
                self.assertEqual(conn.execute(sql).fetchone(), (1, 3) if safe else (2, None))
                self.assertEqual([f.allowed for f in scan_sql_text(conn, sql, rules="rule13")], [safe])
