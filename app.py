import os
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from search_engine.text_utils import normalize_persian, sequence_ratio, tokenize

BASE_DIR = Path(__file__).resolve().parent
SEARCH_DB_PATH = Path(os.getenv("SEARCH_DB_PATH", BASE_DIR / "data" / "search.db"))
DEFAULT_LIMIT = 10
MAX_LIMIT = 30

app = Flask(__name__)


def get_db() -> sqlite3.Connection:
    if not SEARCH_DB_PATH.exists():
        raise FileNotFoundError(
            f"Search DB not found at {SEARCH_DB_PATH}. Run scripts/build_index.py first."
        )
    conn = sqlite3.connect(SEARCH_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def build_fts_query(query: str) -> str:
    terms = []
    for token in tokenize(query):
        if token and token not in terms:
            terms.append(token)

    if not terms:
        return ""
    if len(terms) == 1:
        return f'"{terms[0]}"'

    if len(terms) > 8:
        terms = terms[:8]

    return " OR ".join(f'"{term}"' for term in terms)


def _rank_component(raw_rank: float | None) -> float:
    if raw_rank is None:
        return 0.0
    value = abs(raw_rank)
    return 1.0 / (1.0 + value)


def _token_jaccard(a_tokens: list[str], b_tokens: list[str]) -> float:
    if not a_tokens or not b_tokens:
        return 0.0
    a_set = set(a_tokens)
    b_set = set(b_tokens)
    denom = len(a_set | b_set)
    if denom == 0:
        return 0.0
    return len(a_set & b_set) / denom


def score_match(query_normalized: str, row: sqlite3.Row) -> float:
    verse_normalized = row["normalized_text"] or ""
    seq = sequence_ratio(query_normalized, verse_normalized)
    jac = _token_jaccard(tokenize(query_normalized), tokenize(verse_normalized))
    rank = _rank_component(row["rank"])
    combined = (0.55 * seq) + (0.30 * jac) + (0.15 * rank)
    return round(combined * 100.0, 2)


def fetch_candidates(conn: sqlite3.Connection, query: str, limit: int) -> list[sqlite3.Row]:
    candidate_limit = max(limit * 12, 80)

    rows: list[sqlite3.Row] = []
    fts_query = build_fts_query(query)

    if fts_query:
        sql = """
            SELECT
                v.id,
                v.source_verse_id,
                v.verse_text,
                v.normalized_text,
                v.poet_name,
                v.poem_title,
                v.verse_order,
                bm25(verses_fts, 5.0, 1.0, 1.0) AS rank
            FROM verses_fts
            JOIN verses v ON v.id = verses_fts.rowid
            WHERE verses_fts MATCH ?
            ORDER BY rank
            LIMIT ?
        """
        try:
            rows = conn.execute(sql, (fts_query, candidate_limit)).fetchall()
        except sqlite3.OperationalError:
            rows = []

    if rows:
        return rows

    tokens = tokenize(query)
    if not tokens:
        return []

    like_terms = tokens[:4]
    where_like = " OR ".join(["v.normalized_text LIKE ?" for _ in like_terms])

    fallback_sql = f"""
        SELECT
            v.id,
            v.source_verse_id,
            v.verse_text,
            v.normalized_text,
            v.poet_name,
            v.poem_title,
            v.verse_order,
            NULL AS rank
        FROM verses v
        WHERE {where_like}
        LIMIT ?
    """
    params = [f"%{token}%" for token in like_terms] + [candidate_limit]
    return conn.execute(fallback_sql, params).fetchall()


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def healthcheck():
    db_exists = SEARCH_DB_PATH.exists()
    return jsonify({"ok": True, "search_db_present": db_exists, "db_path": str(SEARCH_DB_PATH)})


@app.get("/api/search")
def search():
    raw_query = request.args.get("q", "")
    normalized_query = normalize_persian(raw_query)

    if not normalized_query:
        return jsonify({"error": "Query is required."}), 400

    try:
        requested_limit = int(request.args.get("limit", DEFAULT_LIMIT))
    except ValueError:
        requested_limit = DEFAULT_LIMIT

    limit = max(1, min(requested_limit, MAX_LIMIT))

    try:
        with get_db() as conn:
            rows = fetch_candidates(conn, normalized_query, limit)
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 500

    scored = []
    for row in rows:
        score = score_match(normalized_query, row)
        scored.append(
            {
                "id": row["id"],
                "source_verse_id": row["source_verse_id"],
                "poet": row["poet_name"],
                "poem": row["poem_title"],
                "verse": row["verse_text"],
                "verse_order": row["verse_order"],
                "closeness": score,
                "exact": normalize_persian(row["verse_text"] or "") == normalized_query,
            }
        )

    scored.sort(key=lambda item: item["closeness"], reverse=True)

    return jsonify(
        {
            "query": raw_query,
            "normalized_query": normalized_query,
            "results": scored[:limit],
            "total_candidates": len(scored),
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
