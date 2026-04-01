import sqlite3
import time
import re
from typing import Any


class Database:
    def __init__(self, url: str = "sqlite:///demo.db"):
        # Support sqlite:/// prefix
        self.path = url.replace("sqlite:///", "") if url.startswith("sqlite") else "demo.db"
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    created_at TEXT DEFAULT (datetime('now')),
                    country TEXT,
                    plan TEXT DEFAULT 'free'
                );
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT,
                    price REAL NOT NULL,
                    stock INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(id),
                    product_id INTEGER REFERENCES products(id),
                    quantity INTEGER DEFAULT 1,
                    total REAL,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT DEFAULT (datetime('now'))
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(id),
                    event_type TEXT,
                    payload TEXT,
                    created_at TEXT DEFAULT (datetime('now'))
                );
            """)

    def seed_demo_data(self):
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count > 0:
                return  # already seeded

            import random
            random.seed(42)

            countries = ["US", "UK", "CA", "DE", "FR", "JP", "AU", "IN"]
            plans = ["free", "pro", "enterprise"]
            categories = ["SaaS", "Hardware", "Books", "Courses", "Design"]
            statuses = ["pending", "completed", "refunded", "cancelled"]
            event_types = ["page_view", "click", "signup", "purchase", "logout"]

            users = [
                (f"User {i}", f"user{i}@example.com",
                 f"2023-0{(i%9)+1}-{(i%28)+1:02d}",
                 random.choice(countries), random.choice(plans))
                for i in range(1, 201)
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO users (name, email, created_at, country, plan) VALUES (?,?,?,?,?)",
                users
            )

            products = [
                (f"Product {i}", random.choice(categories),
                 round(random.uniform(9.99, 499.99), 2), random.randint(0, 500))
                for i in range(1, 51)
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO products (name, category, price, stock) VALUES (?,?,?,?)",
                products
            )

            orders = [
                (random.randint(1, 200), random.randint(1, 50),
                 random.randint(1, 5), round(random.uniform(10, 1000), 2),
                 random.choice(statuses),
                 f"2024-0{(i%9)+1}-{(i%28)+1:02d}")
                for i in range(1, 501)
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO orders (user_id, product_id, quantity, total, status, created_at) VALUES (?,?,?,?,?,?)",
                orders
            )

            events = [
                (random.randint(1, 200), random.choice(event_types),
                 f'{{"page": "/page-{random.randint(1,20)}"}}',
                 f"2024-0{(i%9)+1}-{(i%28)+1:02d}")
                for i in range(1, 1001)
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO events (user_id, event_type, payload, created_at) VALUES (?,?,?,?)",
                events
            )

    def validate(self, query: str):
        q = query.strip().upper()
        forbidden = ["DROP", "DELETE", "TRUNCATE", "ALTER", "UPDATE", "INSERT", "CREATE", "ATTACH"]
        for word in forbidden:
            if re.search(rf'\b{word}\b', q):
                raise ValueError(f"Query contains forbidden keyword: {word}. Only SELECT queries are allowed.")
        if not q.startswith("SELECT") and not q.startswith("WITH") and not q.startswith("EXPLAIN"):
            raise ValueError("Only SELECT (and WITH/CTE) queries are supported.")

    def explain(self, query: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(f"EXPLAIN QUERY PLAN {query}").fetchall()
            return [dict(r) for r in rows]

    def execute(self, query: str, limit: int = 100) -> dict:
        # Inject LIMIT if not present
        q = query.rstrip(";")
        if "LIMIT" not in q.upper():
            q = f"SELECT * FROM ({q}) LIMIT {limit}"

        start = time.perf_counter()
        with self._connect() as conn:
            cursor = conn.execute(q)
            rows = cursor.fetchall()
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            cols = [d[0] for d in cursor.description] if cursor.description else []

        return {
            "columns": cols,
            "rows": [list(r) for r in rows],
            "row_count": len(rows),
            "elapsed_ms": elapsed,
        }

    def get_stats(self, query: str) -> dict:
        start = time.perf_counter()
        with self._connect() as conn:
            try:
                q = query.rstrip(";")
                if "LIMIT" not in q.upper():
                    q = f"SELECT * FROM ({q}) LIMIT 1000"
                cursor = conn.execute(q)
                rows = cursor.fetchall()
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                return {"execution_ms": elapsed, "rows_examined": len(rows)}
            except Exception:
                return {"execution_ms": 0, "rows_examined": 0}

    def get_schema(self) -> list[dict]:
        with self._connect() as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()

            schema = []
            for (table,) in tables:
                cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
                indexes = conn.execute(f"PRAGMA index_list({table})").fetchall()
                row_count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

                indexed_cols = set()
                for idx in indexes:
                    idx_cols = conn.execute(f"PRAGMA index_info({idx[1]})").fetchall()
                    for ic in idx_cols:
                        indexed_cols.add(ic[2])

                schema.append({
                    "table": table,
                    "row_count": row_count,
                    "columns": [
                        {
                            "name": c[1],
                            "type": c[2],
                            "notnull": bool(c[3]),
                            "pk": bool(c[5]),
                            "indexed": c[1] in indexed_cols,
                        }
                        for c in cols
                    ],
                })
            return schema

    def get_sample_queries(self) -> list[dict]:
        return [
            {
                "label": "Top spenders",
                "sql": "SELECT u.name, SUM(o.total) as total_spent\nFROM users u\nJOIN orders o ON u.id = o.user_id\nWHERE o.status = 'completed'\nGROUP BY u.id, u.name\nORDER BY total_spent DESC\nLIMIT 10"
            },
            {
                "label": "Revenue by category",
                "sql": "SELECT p.category, COUNT(*) as orders, ROUND(SUM(o.total), 2) as revenue\nFROM orders o\nJOIN products p ON o.product_id = p.id\nGROUP BY p.category\nORDER BY revenue DESC"
            },
            {
                "label": "Users with no orders",
                "sql": "SELECT u.name, u.email, u.plan\nFROM users u\nLEFT JOIN orders o ON u.id = o.user_id\nWHERE o.id IS NULL\nLIMIT 20"
            },
            {
                "label": "Slow N+1 pattern",
                "sql": "SELECT u.name,\n  (SELECT COUNT(*) FROM orders WHERE user_id = u.id) as order_count,\n  (SELECT SUM(total) FROM orders WHERE user_id = u.id) as total_spent\nFROM users u\nLIMIT 50"
            },
            {
                "label": "Event funnel",
                "sql": "SELECT event_type, COUNT(*) as count\nFROM events\nGROUP BY event_type\nORDER BY count DESC"
            },
        ]
