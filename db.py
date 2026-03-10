import os
import sqlite3
from pathlib import Path

DB_PATH = os.environ.get("SQLITE_DB_PATH", os.path.join("data", "app.db"))
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def get_connection() -> sqlite3.Connection:
    """
    Returns a SQLite connection with row access by column name.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """
    Initializes the database if it does not already exist.
    Loads schema.sql and creates all tables.
    Safe to call multiple times.
    """
    # Ensure DB directory exists (important for Docker volumes)
    db_file = Path(DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    with get_connection() as conn:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            schema_sql = f.read()
        conn.executescript(schema_sql)
        conn.commit()


if __name__ == "__main__":
    init_db()
    print(f"[+] Database initialized at {DB_PATH}")
