# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""SQLite identifiers must not change the scope of a non-null guard."""

import unittest

from schema_gate import scan_sql_text

from sql_rewrite_scorecard.tokens import extract_clause_slices, tokenize_sql
from tests._helpers import fetch_rows, load_db


class TestClauseIdentifiers(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = load_db([
            'CREATE TABLE t (x INT, y INT NOT NULL, "window" INT, "offset" INT, "fetch" INT, "for" INT)',
            "INSERT INTO t VALUES (NULL, 11, 1, 1, 1, 1), (3, 2, 1, 1, 1, 1)",
            "CREATE TABLE s (z INT NOT NULL)",
            "INSERT INTO s VALUES (4)",
            'CREATE TABLE "window" (value INT)',
            'INSERT INTO "window" VALUES (2)',
        ])
        self.addCleanup(self.conn.close)

    def test_where_does_not_end_at_a_column_name(self) -> None:
        for name in ("window", "t.window", "offset", "fetch", "for", '"window"'):
            for pred in (f"{name} = 1", f"1 = {name}", f"1 + {name} = 2"):
                with self.subTest(pred=pred):
                    tail = f" FROM t WHERE x IS NOT NULL AND {pred} OR y = 11"
                    sql = "SELECT COUNT(x)" + tail
                    self.assertEqual(fetch_rows(self.conn, sql), [(1,)])
                    self.assertEqual(fetch_rows(self.conn, "SELECT COUNT(*)" + tail), [(2,)])
                    self.assertEqual([f.allowed for f in scan_sql_text(self.conn, sql, rules="rule02")], [False])

    def test_in_can_take_an_unquoted_table_name(self) -> None:
        tail = " FROM t WHERE x IS NOT NULL AND y IN window OR y = 11"
        sql = "SELECT COUNT(x)" + tail
        self.assertEqual(fetch_rows(self.conn, sql), [(1,)])
        self.assertEqual(fetch_rows(self.conn, "SELECT COUNT(*)" + tail), [(2,)])
        self.assertEqual([f.allowed for f in scan_sql_text(self.conn, sql, rules="rule02")], [False])

    def test_end_column_does_not_expose_a_case_condition(self) -> None:
        self.conn.execute('ALTER TABLE t ADD COLUMN "end" INT DEFAULT 1')
        for condition in ("end = 1", "t.end = 1", "1 = end", "1 + end = 2", '"end" = 1', "end BETWEEN 0 AND 2"):
            with self.subTest(condition=condition):
                tail = f" FROM t WHERE CASE WHEN {condition} AND x IS NOT NULL AND y > 0 THEN 1 ELSE 1 END"
                sql = "SELECT COUNT(x)" + tail
                self.assertEqual(fetch_rows(self.conn, sql), [(1,)])
                self.assertEqual(fetch_rows(self.conn, "SELECT COUNT(*)" + tail), [(2,)])
                self.assertEqual([f.allowed for f in scan_sql_text(self.conn, sql, rules="rule02")], [False])

    def test_real_case_end_restores_the_outer_boolean_scope(self) -> None:
        self.conn.execute('ALTER TABLE t ADD COLUMN "end" INT DEFAULT 1')
        for expr in ("CASE WHEN end = 1 THEN end ELSE 0 END", "CASE t.end WHEN 1 THEN CASE WHEN y > 0 THEN 1 END END"):
            for op, allowed in (("AND", True), ("OR", False)):
                with self.subTest(expr=expr, op=op):
                    tail = f" FROM t WHERE {expr} {op} x IS NOT NULL"
                    sql = "SELECT COUNT(x)" + tail
                    self.assertEqual(fetch_rows(self.conn, "SELECT COUNT(*)" + tail), [(1 if allowed else 2,)])
                    self.assertEqual([f.allowed for f in scan_sql_text(self.conn, sql, rules="rule02")], [allowed])

    def test_case_parameter_preserves_the_preceding_comparison(self) -> None:
        for param in (":case", "@case"):
            with self.subTest(param=param):
                sql = f"SELECT y FROM t WHERE y = NULL AND x = {param}"
                self.assertEqual(self.conn.execute(sql, {"case": 3}).fetchall(), [])
                findings = scan_sql_text(self.conn, sql, rules="rule16")
                self.assertEqual([(f.outer_column, f.allowed) for f in findings], [("y", False)])

    def test_disjunction_also_blocks_not_in_and_min(self) -> None:
        where = "x IS NOT NULL AND window = 1 OR y = 11"
        for rule, query, rewrite in [
            ("rule01", f"SELECT z FROM s WHERE z NOT IN (SELECT x FROM t WHERE {where})",
             f"SELECT z FROM s WHERE NOT EXISTS (SELECT 1 FROM t WHERE ({where}) AND t.x = s.z)"),
            ("rule13", f"SELECT x FROM t WHERE {where} ORDER BY x ASC LIMIT 1", f"SELECT MIN(x) FROM t WHERE {where}"),
        ]:
            with self.subTest(rule=rule):
                self.assertNotEqual(fetch_rows(self.conn, query), fetch_rows(self.conn, rewrite))
                self.assertEqual([f.allowed for f in scan_sql_text(self.conn, query, rules=rule)], [False])

    def test_real_clauses_still_end_the_filter(self) -> None:
        for suffix in ("WINDOW w AS (ORDER BY y)", "FETCH FIRST 1 ROW ONLY", "OFFSET 1 ROW", "FOR UPDATE"):
            with self.subTest(suffix=suffix):
                sql = f"SELECT COUNT(x) FROM t WHERE x IS NOT NULL {suffix}"
                where = extract_clause_slices(tokenize_sql(sql), frozenset({"WHERE"}))
                self.assertEqual(where, [tokenize_sql("x IS NOT NULL")])
                self.assertEqual([f.allowed for f in scan_sql_text(self.conn, sql, rules="rule02")], [True])
                bound = tokenize_sql(f"SELECT COUNT(x) FROM t WHERE y = ? {suffix}")
                self.assertEqual(extract_clause_slices(bound, frozenset({"WHERE"})), [tokenize_sql("y = ?")])
