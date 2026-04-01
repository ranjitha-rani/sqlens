# SQLens

A visual SQL query explainer and optimizer. Paste any SELECT query and get:

- **Execution plan** — parsed and visualized as an interactive D3 node tree
- **Plain English explanation** — AI-powered description of what the query does and how
- **Optimization suggestions** — detected issues like full table scans, N+1 subqueries, missing indexes, and more
- **Live results** — runs the query against a real SQLite database with 200 users, 50 products, 500 orders, and 1000 events

## Stack

- **Backend**: Python / Flask
- **Database**: SQLite with `EXPLAIN QUERY PLAN` introspection
- **Frontend**: Vanilla JS, D3.js (tree visualization), IBM Plex Mono
- **AI**: Anthropic Claude API (plain-English explanations)

## Setup

```bash
git clone https://github.com/YOUR_USERNAME/sqlens
cd sqlens

python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

pip install -r requirements.txt

# Optional: enable AI explanations
export ANTHROPIC_API_KEY=your_key_here

python app.py
```

Open **http://localhost:5000**

The app auto-seeds a demo SQLite database with realistic data on first run.

## What it detects

| Issue | Severity |
|---|---|
| Full table scan on large tables | High |
| Correlated subquery / N+1 pattern | High |
| SELECT * | Medium |
| Missing LIMIT clause | Medium |
| Sort without index (temp B-tree) | Medium |
| Leading wildcard LIKE | Low |
| OR conditions blocking index use | Low |

## Project Structure

```
sqlens/
├── app.py          # Flask routes
├── db.py           # SQLite wrapper, EXPLAIN, schema introspection, seeding
├── optimizer.py    # Plan parser + optimization rule engine
├── explainer.py    # Claude API plain-English explanations
├── templates/
│   └── index.html  # Single-page app with D3 tree, tabs, editor
├── static/
│   └── style.css
└── requirements.txt
```

## Deploy (Render)

1. Push to GitHub (public repo)
2. New Web Service on render.com → connect repo
3. Build: `pip install -r requirements.txt`
4. Start: `gunicorn app:app`
5. Add `ANTHROPIC_API_KEY` env var in dashboard
