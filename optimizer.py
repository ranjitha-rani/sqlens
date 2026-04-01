import re
from typing import Any


class Optimizer:
    def parse_plan_to_tree(self, plan: list[dict]) -> dict:
        """Convert SQLite EXPLAIN QUERY PLAN rows into a nested tree for D3."""
        if not plan:
            return {"id": 0, "label": "Empty Plan", "detail": "", "children": [], "type": "scan"}

        nodes = {}
        roots = []

        for row in plan:
            node_id = row.get("id", row.get("selectid", 0))
            parent = row.get("parent", row.get("order", -1))
            detail = row.get("detail", row.get("detail", ""))

            node = {
                "id": node_id,
                "label": self._label(detail),
                "detail": detail,
                "type": self._node_type(detail),
                "children": [],
            }
            nodes[node_id] = node

            if parent == 0 or parent not in nodes:
                roots.append(node)
            else:
                nodes[parent]["children"].append(node)

        if len(roots) == 1:
            return roots[0]

        return {
            "id": -1,
            "label": "Query",
            "detail": "",
            "type": "root",
            "children": roots,
        }

    def _label(self, detail: str) -> str:
        detail_upper = detail.upper()
        if "SCAN" in detail_upper:
            match = re.search(r'SCAN (\w+)', detail, re.IGNORECASE)
            return f"SCAN {match.group(1)}" if match else "TABLE SCAN"
        if "SEARCH" in detail_upper:
            match = re.search(r'SEARCH (\w+)', detail, re.IGNORECASE)
            return f"INDEX SEARCH {match.group(1)}" if match else "INDEX SEARCH"
        if "USE TEMP" in detail_upper:
            return "TEMP TABLE"
        if "SORT" in detail_upper:
            return "SORT"
        if "GROUP" in detail_upper:
            return "GROUP BY"
        if "SUBQUERY" in detail_upper or "CORRELATED" in detail_upper:
            return "SUBQUERY"
        if "UNION" in detail_upper:
            return "UNION"
        return detail[:40] if detail else "OPERATION"

    def _node_type(self, detail: str) -> str:
        d = detail.upper()
        if "SCAN" in d:
            return "scan"       # red — bad
        if "SEARCH" in d and "INDEX" in d:
            return "index"      # green — good
        if "SEARCH" in d:
            return "search"     # yellow
        if "USE TEMP" in d or "SORT" in d:
            return "sort"       # orange
        if "SUBQUERY" in d or "CORRELATED" in d:
            return "subquery"   # purple
        return "other"

    def analyze(self, query: str, plan: list[dict], schema: list[dict]) -> list[dict]:
        suggestions = []
        q_upper = query.upper()
        plan_text = " ".join(r.get("detail", "") for r in plan).upper()

        # --- Full table scans ---
        scanned = re.findall(r'SCAN (\w+)', plan_text, re.IGNORECASE)
        for table in set(scanned):
            table_schema = next((t for t in schema if t["table"].lower() == table.lower()), None)
            if table_schema and table_schema["row_count"] > 100:
                # Find columns used in WHERE for this table
                where_cols = self._extract_where_columns(query, table)
                if where_cols:
                    suggestions.append({
                        "type": "index",
                        "severity": "high",
                        "title": f"Full table scan on `{table}`",
                        "detail": f"`{table}` has {table_schema['row_count']:,} rows and is being fully scanned. "
                                  f"Consider adding an index on: {', '.join(f'`{c}`' for c in where_cols)}",
                        "fix": f"CREATE INDEX idx_{table}_{'_'.join(where_cols)} ON {table}({', '.join(where_cols)});",
                    })

        # --- Correlated subqueries (N+1 pattern) ---
        correlated = re.findall(r'CORRELATED SCALAR SUBQUERY|SUBQUERY', plan_text)
        if correlated or re.search(r'SELECT\s+.+\(\s*SELECT', query, re.IGNORECASE | re.DOTALL):
            suggestions.append({
                "type": "rewrite",
                "severity": "high",
                "title": "Correlated subquery detected (N+1 pattern)",
                "detail": "A subquery is being executed once per row of the outer query. "
                          "This causes N+1 queries and will be very slow at scale. "
                          "Rewrite using a JOIN or a CTE.",
                "fix": self._suggest_join_rewrite(query),
            })

        # --- SELECT * ---
        if re.search(r'SELECT\s+\*', query, re.IGNORECASE):
            suggestions.append({
                "type": "rewrite",
                "severity": "medium",
                "title": "Avoid SELECT *",
                "detail": "Selecting all columns transfers unnecessary data and prevents index-only scans. "
                          "Specify only the columns you need.",
                "fix": "SELECT id, name, email FROM ... (specify columns explicitly)",
            })

        # --- Missing LIMIT ---
        if "LIMIT" not in q_upper and "COUNT" not in q_upper and "SUM" not in q_upper:
            suggestions.append({
                "type": "safety",
                "severity": "medium",
                "title": "No LIMIT clause",
                "detail": "Without a LIMIT, this query will return all matching rows. "
                          "On large tables this can be slow and memory-intensive.",
                "fix": "Add LIMIT 100 (or appropriate value) to your query.",
            })

        # --- Temp table / filesort ---
        if "USE TEMP B-TREE" in plan_text or "USE TEMP" in plan_text:
            suggestions.append({
                "type": "index",
                "severity": "medium",
                "title": "Sorting without an index",
                "detail": "SQLite is using a temporary B-tree to sort results. "
                          "An index on the ORDER BY column(s) can eliminate this sort.",
                "fix": self._suggest_sort_index(query),
            })

        # --- LIKE with leading wildcard ---
        if re.search(r"LIKE\s+'%", query, re.IGNORECASE):
            suggestions.append({
                "type": "rewrite",
                "severity": "low",
                "title": "Leading wildcard in LIKE prevents index use",
                "detail": "LIKE '%value' cannot use a B-tree index and requires a full scan. "
                          "Consider full-text search (FTS5) or reversing the pattern.",
                "fix": "Use SQLite FTS5 for full-text search: CREATE VIRTUAL TABLE ... USING fts5(...)",
            })

        # --- OR conditions ---
        if re.search(r'\bOR\b', query, re.IGNORECASE):
            suggestions.append({
                "type": "rewrite",
                "severity": "low",
                "title": "OR conditions may prevent index use",
                "detail": "OR conditions can block index usage. Consider rewriting as UNION ALL "
                          "if each branch can use its own index.",
                "fix": "SELECT ... WHERE col = 'a'\nUNION ALL\nSELECT ... WHERE col = 'b'",
            })

        return suggestions

    def _extract_where_columns(self, query: str, table: str) -> list[str]:
        where_match = re.search(r'WHERE\s+(.+?)(?:GROUP BY|ORDER BY|LIMIT|$)', query, re.IGNORECASE | re.DOTALL)
        if not where_match:
            return []
        where_clause = where_match.group(1)
        cols = re.findall(r'(?:\w+\.)?(\w+)\s*(?:=|>|<|>=|<=|LIKE|IN|IS)', where_clause, re.IGNORECASE)
        return list(dict.fromkeys(cols))[:3]  # dedupe, max 3

    def _suggest_join_rewrite(self, query: str) -> str:
        return (
            "-- Replace correlated subquery with a JOIN:\n"
            "SELECT u.name, COUNT(o.id) as order_count, SUM(o.total) as total_spent\n"
            "FROM users u\n"
            "LEFT JOIN orders o ON o.user_id = u.id\n"
            "GROUP BY u.id, u.name;"
        )

    def _suggest_sort_index(self, query: str) -> str:
        order_match = re.search(r'ORDER BY\s+([\w\s,]+?)(?:LIMIT|$)', query, re.IGNORECASE)
        if order_match:
            cols = [c.strip().split()[0] for c in order_match.group(1).split(",")]
            table_match = re.search(r'FROM\s+(\w+)', query, re.IGNORECASE)
            table = table_match.group(1) if table_match else "your_table"
            return f"CREATE INDEX idx_{table}_sort ON {table}({', '.join(cols)});"
        return "CREATE INDEX idx_table_sort ON table(order_column);"
