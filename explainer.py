import anthropic


class Explainer:
    def __init__(self, api_key: str = None):
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else None

    def explain(self, query: str, plan: list[dict], suggestions: list[dict]) -> str:
        if not self.client:
            return self._fallback_explain(query, plan, suggestions)

        plan_text = "\n".join(r.get("detail", "") for r in plan)
        suggestion_titles = "; ".join(s["title"] for s in suggestions) if suggestions else "none"

        prompt = f"""You are a database expert. Explain this SQL query in plain English in 3-4 sentences.
Be specific and technical but accessible. Describe what data it retrieves and how.
Then in 1-2 sentences mention the key performance characteristic based on the query plan.

SQL Query:
{query}

SQLite EXPLAIN QUERY PLAN output:
{plan_text}

Performance issues found: {suggestion_titles}

Write only the explanation, no labels or preamble. Be direct and specific."""

        message = self.client.messages.create(
            model="claude-opus-4-5",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text.strip()

    def _fallback_explain(self, query: str, plan: list[dict], suggestions: list[dict]) -> str:
        q = query.upper()
        parts = []

        if "JOIN" in q:
            parts.append("This query joins multiple tables to combine related data.")
        if "GROUP BY" in q:
            parts.append("Results are aggregated using GROUP BY.")
        if "ORDER BY" in q:
            parts.append("Results are sorted before being returned.")
        if "WHERE" in q:
            parts.append("A WHERE clause filters rows before processing.")
        if "LEFT JOIN" in q:
            parts.append("A LEFT JOIN ensures all rows from the left table are included, even without matches.")

        scans = [r.get("detail", "") for r in plan if "SCAN" in r.get("detail", "").upper()]
        if scans:
            parts.append(f"⚠ The query performs {len(scans)} full table scan(s), which may be slow on large datasets.")
        else:
            parts.append("The query uses index lookups, which should be efficient.")

        if suggestions:
            parts.append(f"{len(suggestions)} optimization suggestion(s) found.")

        return " ".join(parts) or "This query retrieves data from your database."
