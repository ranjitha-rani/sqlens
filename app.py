from flask import Flask, render_template, request, jsonify
from db import Database
from explainer import Explainer
from optimizer import Optimizer
import os

app = Flask(__name__)

db = Database(os.getenv("DATABASE_URL", "sqlite:///demo.db"))
explainer = Explainer(api_key=os.getenv("ANTHROPIC_API_KEY"))
optimizer = Optimizer()


@app.route("/")
def index():
    schema = db.get_schema()
    sample_queries = db.get_sample_queries()
    return render_template("index.html", schema=schema, sample_queries=sample_queries)


@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.get_json()
    query = data.get("query", "").strip()

    if not query:
        return jsonify({"error": "No query provided"}), 400

    try:
        # Validate query
        db.validate(query)

        # Get execution plan
        plan = db.explain(query)

        # Run actual query (limit results for safety)
        results = db.execute(query, limit=100)

        # Build execution tree for visualization
        tree = optimizer.parse_plan_to_tree(plan)

        # Get optimization suggestions
        suggestions = optimizer.analyze(query, plan, db.get_schema())

        # Get plain-English explanation
        explanation = explainer.explain(query, plan, suggestions)

        # Get query stats
        stats = db.get_stats(query)

        return jsonify({
            "plan": plan,
            "tree": tree,
            "results": results,
            "suggestions": suggestions,
            "explanation": explanation,
            "stats": stats,
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/schema")
def schema():
    return jsonify(db.get_schema())


@app.route("/api/seed", methods=["POST"])
def seed():
    try:
        db.seed_demo_data()
        return jsonify({"ok": True, "message": "Demo data loaded."})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    db.seed_demo_data()
    app.run(debug=True)
