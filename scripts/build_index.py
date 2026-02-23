#!/usr/bin/env python3
import argparse
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from search_engine.text_utils import normalize_persian


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a fast local search index from a Ganjoor SQLite database."
    )
    parser.add_argument(
        "--source-db",
        required=True,
        help="Path to Ganjoor source database (ganjoor.s3db).",
    )
    parser.add_argument(
        "--output-db",
        default="data/search.db",
        help="Path to the output search database.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite output DB if it already exists.",
    )
    return parser.parse_args()


def get_existing_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {row[0] for row in rows}


def detect_table(conn: sqlite3.Connection, options: list[str], label: str) -> str:
    tables = get_existing_tables(conn)
    for table_name in options:
        if table_name in tables:
            return table_name
    raise RuntimeError(
        f"Could not find {label} table. Looked for: {', '.join(options)}."
    )


def table_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    rows = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
    return [row[1] for row in rows]


def pick_column(columns: list[str], options: list[str], label: str) -> str:
    for col in options:
        if col in columns:
            return col
    raise RuntimeError(
        f"Could not find column for {label}. Available columns: {', '.join(columns)}."
    )


def pick_column_optional(columns: list[str], options: list[str]) -> str | None:
    for col in options:
        if col in columns:
            return col
    return None


def resolve_schema(conn: sqlite3.Connection) -> dict[str, str | None]:
    verse_table = detect_table(conn, ["verse", "ganjoor_verse", "verses"], "verse")
    poem_table = detect_table(conn, ["poem", "ganjoor_poem", "poems"], "poem")

    verse_cols = table_columns(conn, verse_table)
    poem_cols = table_columns(conn, poem_table)

    mapping: dict[str, str | None] = {
        "verse_table": verse_table,
        "verse_id_col": pick_column_optional(verse_cols, ["id", "verse_id"]),
        "verse_text_col": pick_column(
            verse_cols, ["text", "vtext", "verse", "content"], "verse text"
        ),
        "verse_order_col": pick_column_optional(
            verse_cols, ["vorder", "verse_order", "position", "order"]
        ),
        "verse_poem_fk": pick_column(
            verse_cols, ["poem_id", "poemid", "poemId"], "verse->poem foreign key"
        ),
        "poem_table": poem_table,
        "poem_id_col": pick_column(poem_cols, ["id", "poem_id"], "poem id"),
        "poem_title_col": pick_column(
            poem_cols, ["title", "name", "text"], "poem title"
        ),
        "poem_cat_fk": pick_column_optional(poem_cols, ["cat_id", "catid", "category_id"]),
        "poem_poet_fk": pick_column_optional(poem_cols, ["poet_id", "poetid"]),
    }

    cat_table = None
    poet_table = None

    # Poet relation may be direct on poem table or through category table.
    if mapping["poem_poet_fk"] is None:
        try:
            cat_table = detect_table(conn, ["cat", "ganjoor_cat", "category"], "category")
        except RuntimeError:
            cat_table = None

    if cat_table:
        cat_cols = table_columns(conn, cat_table)
        mapping["cat_table"] = cat_table
        mapping["cat_id_col"] = pick_column(cat_cols, ["id", "cat_id"], "category id")
        mapping["cat_poet_fk"] = pick_column_optional(cat_cols, ["poet_id", "poetid"])
        mapping["cat_title_col"] = pick_column_optional(cat_cols, ["text", "title", "name"])
    else:
        mapping["cat_table"] = None
        mapping["cat_id_col"] = None
        mapping["cat_poet_fk"] = None
        mapping["cat_title_col"] = None

    try:
        poet_table = detect_table(conn, ["poet", "ganjoor_poet", "poets"], "poet")
    except RuntimeError:
        poet_table = None

    if poet_table:
        poet_cols = table_columns(conn, poet_table)
        mapping["poet_table"] = poet_table
        mapping["poet_id_col"] = pick_column(poet_cols, ["id", "poet_id"], "poet id")
        mapping["poet_name_col"] = pick_column(
            poet_cols, ["name", "nickname", "title", "fullname"], "poet name"
        )
    else:
        mapping["poet_table"] = None
        mapping["poet_id_col"] = None
        mapping["poet_name_col"] = None

    return mapping


def build_source_query(mapping: dict[str, str | None]) -> str:
    source_verse_expr = "v.ROWID"
    if mapping["verse_id_col"]:
        source_verse_expr = f'v."{mapping["verse_id_col"]}"'

    verse_order_expr = "0"
    if mapping["verse_order_col"]:
        verse_order_expr = f'COALESCE(v."{mapping["verse_order_col"]}", 0)'

    joins = []

    joins.append(
        (
            f'JOIN "{mapping["poem_table"]}" p '
            f'ON p."{mapping["poem_id_col"]}" = v."{mapping["verse_poem_fk"]}"'
        )
    )

    poet_expr = "''"

    if mapping["poet_table"] and mapping["poem_poet_fk"]:
        joins.append(
            (
                f'LEFT JOIN "{mapping["poet_table"]}" pt '
                f'ON pt."{mapping["poet_id_col"]}" = p."{mapping["poem_poet_fk"]}"'
            )
        )
        poet_expr = f'COALESCE(pt."{mapping["poet_name_col"]}", \'\')'

    elif (
        mapping["cat_table"]
        and mapping["poem_cat_fk"]
        and mapping["cat_id_col"]
        and mapping["poet_table"]
        and mapping["cat_poet_fk"]
    ):
        joins.append(
            (
                f'LEFT JOIN "{mapping["cat_table"]}" c '
                f'ON c."{mapping["cat_id_col"]}" = p."{mapping["poem_cat_fk"]}"'
            )
        )
        joins.append(
            (
                f'LEFT JOIN "{mapping["poet_table"]}" pt '
                f'ON pt."{mapping["poet_id_col"]}" = c."{mapping["cat_poet_fk"]}"'
            )
        )
        poet_expr = f'COALESCE(pt."{mapping["poet_name_col"]}", \'\')'

    elif mapping["cat_table"] and mapping["poem_cat_fk"] and mapping["cat_title_col"]:
        joins.append(
            (
                f'LEFT JOIN "{mapping["cat_table"]}" c '
                f'ON c."{mapping["cat_id_col"]}" = p."{mapping["poem_cat_fk"]}"'
            )
        )
        poet_expr = f'COALESCE(c."{mapping["cat_title_col"]}", \'\')'

    query = f'''
        SELECT
            {source_verse_expr} AS source_verse_id,
            v."{mapping["verse_text_col"]}" AS verse_text,
            {verse_order_expr} AS verse_order,
            COALESCE(p."{mapping["poem_title_col"]}", '') AS poem_title,
            {poet_expr} AS poet_name
        FROM "{mapping["verse_table"]}" v
        {' '.join(joins)}
        WHERE COALESCE(TRIM(v."{mapping["verse_text_col"]}"), '') <> ''
    '''
    return query


def ensure_parent(path: Path) -> None:
    if path.parent:
        path.parent.mkdir(parents=True, exist_ok=True)


def init_output_db(output_conn: sqlite3.Connection) -> bool:
    output_conn.executescript(
        """
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;

        CREATE TABLE verses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_verse_id INTEGER,
            poet_name TEXT NOT NULL,
            poem_title TEXT NOT NULL,
            verse_text TEXT NOT NULL,
            normalized_text TEXT NOT NULL,
            verse_order INTEGER NOT NULL DEFAULT 0
        );

        CREATE INDEX idx_verses_source_verse_id ON verses(source_verse_id);
        CREATE INDEX idx_verses_poet ON verses(poet_name);
        """
    )
    try:
        output_conn.executescript(
            """
            CREATE VIRTUAL TABLE verses_fts USING fts5(
                verse_text,
                normalized_text,
                poet_name,
                poem_title,
                content='verses',
                content_rowid='id'
            );
            """
        )
        return True
    except sqlite3.OperationalError:
        return False


def copy_data(
    source_conn: sqlite3.Connection,
    output_conn: sqlite3.Connection,
    query: str,
    has_fts: bool,
) -> int:
    cursor = source_conn.execute(query)

    insert_sql = """
        INSERT INTO verses (
            source_verse_id,
            poet_name,
            poem_title,
            verse_text,
            normalized_text,
            verse_order
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """

    total = 0
    while True:
        rows = cursor.fetchmany(1000)
        if not rows:
            break

        batch = []
        for row in rows:
            verse_text = row[1] or ""
            normalized = normalize_persian(verse_text)
            if not normalized:
                continue

            batch.append(
                (
                    row[0],
                    (row[4] or "").strip(),
                    (row[3] or "").strip(),
                    verse_text.strip(),
                    normalized,
                    int(row[2] or 0),
                )
            )

        if not batch:
            continue

        output_conn.executemany(insert_sql, batch)
        total += len(batch)
        if total % 50000 < len(batch):
            print(f"Indexed {total:,} verses...")

    if has_fts:
        output_conn.execute(
            """
            INSERT INTO verses_fts(rowid, verse_text, normalized_text, poet_name, poem_title)
            SELECT id, verse_text, normalized_text, poet_name, poem_title FROM verses
            """
        )

    output_conn.commit()
    return total


def main() -> int:
    args = parse_args()

    source_path = Path(args.source_db).expanduser().resolve()
    output_path = Path(args.output_db).expanduser().resolve()

    if not source_path.exists():
        print(f"Source DB does not exist: {source_path}")
        return 1

    if output_path.exists() and not args.force:
        print(f"Output DB already exists: {output_path} (use --force to overwrite)")
        return 1

    if output_path.exists() and args.force:
        output_path.unlink()

    ensure_parent(output_path)

    with sqlite3.connect(source_path) as source_conn:
        mapping = resolve_schema(source_conn)
        query = build_source_query(mapping)

        print("Detected schema mapping:")
        for key in sorted(mapping.keys()):
            print(f"  {key}: {mapping[key]}")

        with sqlite3.connect(output_path) as output_conn:
            has_fts = init_output_db(output_conn)
            if has_fts:
                print("FTS5 is available and enabled.")
            else:
                print("FTS5 is not available. Falling back to LIKE-only search.")
            total = copy_data(source_conn, output_conn, query, has_fts)

    print(f"Done. Indexed {total:,} verses into: {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
