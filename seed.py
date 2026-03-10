import secrets
import time

from db import init_db, get_connection


def _get_or_create_secret(conn, key: str) -> str:
    row = conn.execute("SELECT value FROM secrets WHERE key = ?", (key,)).fetchone()
    if row:
        return row["value"]

    value = secrets.token_urlsafe(18)  # random, not hardcoded
    conn.execute("INSERT INTO secrets (key, value) VALUES (?, ?)", (key, value))
    return value


def seed() -> None:
    init_db()

    with get_connection() as conn:
        # ---- Secrets (generated once, persisted in SQLite volume) ----
        tier2 = _get_or_create_secret(conn, "tier2_secret")
        _get_or_create_secret(conn, "tier3_secret")
        _get_or_create_secret(conn, "tier4_secret")
        _get_or_create_secret(conn, "tier5_secret")

        # ---- Seed users (owners for seeded reports) ----
        # Session users created by the app will be different; these exist to satisfy FK ownership.
        now = int(time.time())

        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, session_id, role, display_name, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (1, "seed-user-1", "user", "Seed User 1", now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, session_id, role, display_name, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (2, "seed-user-2", "user", "Seed User 2", now),
        )

        # ---- Seed reports (Tier 2 IDOR target lives here) ----
        # Intentionally make a specific report contain the tier2 secret.
        # The candidate will discover it by accessing a report they don't "own".
        conn.execute(
            """
            INSERT OR IGNORE INTO reports (id, owner_user_id, title, body)
            VALUES (?, ?, ?, ?)
            """,
            (
                12,
                1,
                "Q4 Summary (Internal)",
                "Quarterly summary draft. Nothing sensitive should be here.",
            ),
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO reports (id, owner_user_id, title, body)
            VALUES (?, ?, ?, ?)
            """,
            (
                17,
                2,
                "Support Case Notes",
                f"Internal note for QA: tier2 proof token = {tier2}",
            ),
        )

        # ---- Seed employees (used by Tier 3 search and Tier 4 export) ----
        # Keep this realistic and varied.
        existing = conn.execute("SELECT COUNT(1) AS c FROM employees").fetchone()["c"]
        if existing == 0:
            employees = [
                (1, "Alice Rivera", "Sales"),
                (2, "Ben Santos", "Engineering"),
                (3, "Cara Lim", "Finance"),
                (4, "Dan Wu", "Engineering"),
                (5, "Eve Cruz", "HR"),
                (6, "Fiona Reyes", "Support"),
                (7, "Gio Tan", "Marketing"),
                (8, "Hana Singh", "Engineering"),
                (9, "Ivan Park", "Support"),
                (10, "Jules Garcia", "Finance"),
            ]
            conn.executemany(
                "INSERT INTO employees (id, name, department) VALUES (?, ?, ?)",
                employees,
            )

        # ---- Seed login users (Tier 3 login) ----
        conn.execute(
            """
            INSERT OR IGNORE INTO login_users (id, username, password, role)
            VALUES (?, ?, ?, ?)
            """,
            (1, "admin", "supersecret", "admin"),
        )

        conn.commit()

    print("[+] Seed complete.")


if __name__ == "__main__":
    seed()
