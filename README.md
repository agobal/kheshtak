# Ganjoor Line Search (MVP)

This project is a first production-ready version of your poetry-line search engine:
- Input: one line of poetry.
- Output: top matching lines from Ganjoor + a closeness score.

It is designed to run on Porkbun shared hosting (Python-capable cPanel) and to be extended later into a moshaere validator/game.

## Why this stack

- `Flask` backend: simple deployment on shared hosting (no Node.js dependency).
- `SQLite + FTS5`: fast full-text lookup and no external DB service needed.
- Fuzzy re-ranking in Python: returns a numeric closeness score for top results.
- If FTS5 is unavailable on a host, the app still works using `LIKE` fallback (slower).

## Project layout

- `app.py`: web app + API endpoints.
- `scripts/build_index.py`: builds local search DB from Ganjoor SQLite DB.
- `search_engine/text_utils.py`: Persian normalization + matching helpers.
- `templates/index.html`, `static/*`: minimal UI.
- `passenger_wsgi.py`: entry point for cPanel/Passenger-style hosting.

## 1. Prepare Ganjoor data

Download `ganjoor.s3db` from Ganjoor Desktop releases (asset: `ganjoor.s3db.zip`) and place it in `data/`.

Example expected file:

```txt
data/ganjoor.s3db
```

## 2. Build the searchable index

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/build_index.py --source-db data/ganjoor.s3db --output-db data/search.db --force
```

This creates `data/search.db` with:
- normalized verses
- metadata (poet, poem, verse order)
- FTS table for fast search

## 3. Run locally

```bash
source .venv/bin/activate
python app.py
```

Open:

```txt
http://127.0.0.1:8000
```

Health endpoint:

```txt
GET /api/health
```

Search endpoint:

```txt
GET /api/search?q=<line>&limit=10
```

## 4. Deploy on Porkbun shared hosting (Python app)

1. Upload project files to your hosting directory.
2. In cPanel, create a Python application.
3. Set app root to this project folder.
4. Set startup/entry file to `passenger_wsgi.py`.
5. Install dependencies in the app virtual environment:

```bash
pip install -r requirements.txt
```

6. Ensure `data/search.db` exists on the server.
7. Set environment variable if needed:

```txt
SEARCH_DB_PATH=/full/path/to/your/app/data/search.db
```

8. Restart the Python app from cPanel.

## 5. Closeness score

Current score combines:
- sequence similarity (line-level)
- token overlap (set similarity)
- FTS rank signal

Returned as `closeness` percentage in API response.

## 6. Extension path to moshaere

When you are ready for phase 2, add endpoints such as:
- `POST /api/validate-line` (exact existence in DB)
- `POST /api/moshaere/next` (check first/last-letter rule)
- `POST /api/moshaere/session` (turn tracking)

You can reuse the same normalized verse index and add game/session tables.
