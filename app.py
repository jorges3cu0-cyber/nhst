import os
import uuid
import time
import sqlite3
from functools import wraps
from typing import Any, Dict, Optional

from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    session,
    make_response,
)

# DB path (persisted via Docker volume)
DB_PATH = os.environ.get("SQLITE_DB_PATH", os.path.join("data", "app.db"))


def create_app() -> Flask:
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

    # Ensure data dir exists (important for Docker volume mounts)
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    # ---- DB helpers (simple; db.py/schema.sql will be added in other files) ----
    def get_conn() -> sqlite3.Connection:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_user() -> None:
        """
        Auto-create a session user on first visit.
        Stores a stable session_id in the Flask session and mirrors it in SQLite.
        """
        if "session_id" not in session:
            session["session_id"] = str(uuid.uuid4())

        if "unlocked_tier" not in session:
            session["unlocked_tier"] = 0

        # Create user row if missing
        with get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    display_name TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                )
                """
            )
            row = conn.execute(
                "SELECT id FROM users WHERE session_id = ?",
                (session["session_id"],),
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO users (session_id, role, display_name, created_at) VALUES (?, 'user', '', ?)",
                    (session["session_id"], int(time.time())),
                )

            # Minimal tables to avoid boot errors if other files aren't created yet.
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS writeups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    tier INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS employees (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    department TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS login_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    password TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS xss_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    note TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    UNIQUE(session_id)
                )
                """
            )
            existing_login = conn.execute(
                "SELECT COUNT(1) AS c FROM login_users"
            ).fetchone()
            if existing_login and existing_login["c"] == 0:
                conn.execute(
                    "INSERT INTO login_users (username, password, role) VALUES ('admin', 'supersecret', 'admin')"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS secrets (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

    def get_user_row() -> sqlite3.Row:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE session_id = ?",
                (session["session_id"],),
            ).fetchone()
            if row is None:
                raise RuntimeError("User row missing")
            return row

    def set_unlocked_tier(tier: int) -> None:
        session["unlocked_tier"] = max(int(session.get("unlocked_tier", 0)), tier)

    # ---- lightweight rate limiting (session-based) ----
    def rate_limit(bucket: str, limit: int = 30, window_seconds: int = 60):
        """
        Very small session-based rate limiter.
        Stores timestamps in session; good enough for this single-container CTF.
        """
        def decorator(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                now = time.time()
                key = f"rl:{bucket}"
                timestamps = session.get(key, [])
                # keep only recent
                timestamps = [t for t in timestamps if now - t < window_seconds]
                if len(timestamps) >= limit:
                    return jsonify({"ok": False, "error": "Rate limit exceeded"}), 429
                timestamps.append(now)
                session[key] = timestamps
                return fn(*args, **kwargs)
            return wrapper
        return decorator

    def require_tier(min_tier: int):
        def decorator(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                unlocked = int(session.get("unlocked_tier", 0))
                if unlocked < min_tier:
                    return jsonify({"ok": False, "error": "Tier locked"}), 403
                return fn(*args, **kwargs)
            return wrapper
        return decorator

    # ---- request hook ----
    @app.before_request
    def _boot():
        ensure_user()

    # ---- page ----
    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/tier/<int:tier>")
    def tier_page(tier: int):
        templates = {
            0: "tier0.html",
            1: "tier1.html",
            2: "tier2.html",
            3: "tier3.html",
            4: "tier4.html",
            5: "tier5.html",
        }
        tpl = templates.get(tier)
        if not tpl:
            return jsonify({"ok": False, "error": "Tier not found"}), 404
        note = ""
        if tier == 5:
            with get_conn() as conn:
                row = conn.execute(
                    "SELECT note FROM xss_notes WHERE session_id = ?",
                    (session.get("session_id"),),
                ).fetchone()
                note = row["note"] if row else ""
        return render_template(tpl, note=note)

    # ---- API: state ----
    @app.get("/api/state")
    def api_state():
        u = get_user_row()
        return jsonify(
            {
                "ok": True,
                "unlocked_tier": int(session.get("unlocked_tier", 0)),
                "role": u["role"],
                "display_name": u["display_name"],
            }
        )

    # ---- Tier 0: ping with header token ----
    @app.get("/api/ping")
    @rate_limit("ping", limit=60, window_seconds=60)
    def api_ping():
        # Generate a per-session token, stored server-side in the session.
        if "tier0_token" not in session:
            session["tier0_token"] = uuid.uuid4().hex

        resp = make_response(jsonify({"ok": True}))
        resp.headers["X-CTF-T0"] = session["tier0_token"]
        return resp

    @app.post("/api/tier/0/submit")
    @rate_limit("tier0_submit", limit=30, window_seconds=60)
    def tier0_submit():
        data = request.get_json(silent=True) or {}
        proof = (data.get("proof") or "").strip()
        expected = session.get("tier0_token", "")
        if proof and expected and proof == expected:
            set_unlocked_tier(1)
            return jsonify({"ok": True, "unlocked_tier": session["unlocked_tier"]})
        return jsonify({"ok": False, "error": "Incorrect proof"}), 400

    # ---- Tier 1: client-side trust flaw (parameter tampering) ----
    @app.post("/api/profile/update")
    @rate_limit("profile_update", limit=40, window_seconds=60)
    def profile_update():
        """
        Intentionally vulnerable: trusts client-provided 'role'.
        """
        data = request.get_json(silent=True) or {}
        new_role = (data.get("role") or "user").strip()

        with get_conn() as conn:
            conn.execute(
                "UPDATE users SET role = ? WHERE session_id = ?",
                (new_role, session["session_id"]),
            )

        return jsonify({"ok": True})

    @app.post("/api/tier/1/submit")
    @rate_limit("tier1_submit", limit=30, window_seconds=60)
    def tier1_submit():
        u = get_user_row()
        # Define what "privileged" means for the challenge
        if u["role"] in ("staff", "admin", "privileged"):
            set_unlocked_tier(2)
            return jsonify({"ok": True, "unlocked_tier": session["unlocked_tier"]})
        return jsonify({"ok": False, "error": "Proof not satisfied"}), 400

    # ---- Tier 2: IDOR report access ----
    @app.get("/api/report")
    @rate_limit("report", limit=60, window_seconds=60)
    def get_report():
        """
        Intentionally vulnerable: checks session exists, but does NOT verify ownership.
        """
        report_id = request.args.get("report_id", "").strip()
        if not report_id.isdigit():
            return jsonify({"ok": False, "error": "Invalid report_id"}), 400

        with get_conn() as conn:
            row = conn.execute(
                "SELECT id, owner_user_id, title, body FROM reports WHERE id = ?",
                (int(report_id),),
            ).fetchone()

        if row is None:
            return jsonify({"ok": False, "error": "Report not found"}), 404

        return jsonify(
            {
                "ok": True,
                "report": {
                    "id": row["id"],
                    "title": row["title"],
                    "body": row["body"],
                },
            }
        )

    @app.post("/api/tier/2/submit")
    @rate_limit("tier2_submit", limit=30, window_seconds=60)
    def tier2_submit():
        data = request.get_json(silent=True) or {}
        proof = (data.get("proof") or "").strip()

        with get_conn() as conn:
            secret = conn.execute(
                "SELECT value FROM secrets WHERE key = 'tier2_secret'"
            ).fetchone()

        expected = secret["value"] if secret else ""
        if proof and expected and proof == expected:
            set_unlocked_tier(3)
            return jsonify({"ok": True, "unlocked_tier": session["unlocked_tier"]})

        return jsonify({"ok": False, "error": "Incorrect proof"}), 400

    # ---- Tier 3: SQL injection (classic search) ----
    @app.post("/api/login")
    @rate_limit("login", limit=60, window_seconds=60)
    def login():
        """
        Intentionally vulnerable: builds SQL via string concatenation.
        """
        data = request.get_json(silent=True) or {}
        username = (data.get("username") or "").strip()
        password = (data.get("password") or "").strip()

        # Vulnerable on purpose:
        sql = (
            "SELECT id, username, role "
            "FROM login_users "
            f"WHERE username = '{username}' AND password = '{password}' "
            "LIMIT 1"
        )

        with get_conn() as conn:
            try:
                row = conn.execute(sql).fetchone()
            except sqlite3.Error:
                return jsonify({"ok": False, "error": "Login error"}), 400

            if row is None:
                return jsonify({"ok": False, "error": "Invalid credentials"}), 401

            secret = conn.execute(
                "SELECT value FROM secrets WHERE key = 'tier3_secret'"
            ).fetchone()

        flag = secret["value"] if secret else ""
        return jsonify({"ok": True, "role": row["role"], "flag": flag})

    # ---- Tier 5: XSS (stored) ----
    @app.post("/api/xss/submit")
    @rate_limit("xss_submit", limit=60, window_seconds=60)
    def xss_submit():
        data = request.get_json(silent=True) or {}
        note = (data.get("note") or "").strip()
        if not note:
            return jsonify({"ok": False, "error": "Empty note"}), 400

        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO xss_notes (session_id, note, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET note = excluded.note
                """,
                (session.get("session_id"), note, int(time.time())),
            )

        return jsonify({"ok": True})

    @app.get("/api/tier/5/flag")
    @rate_limit("xss_flag", limit=60, window_seconds=60)
    def xss_flag():
        with get_conn() as conn:
            secret = conn.execute(
                "SELECT value FROM secrets WHERE key = 'tier5_secret'"
            ).fetchone()
        return jsonify({"ok": True, "flag": secret["value"] if secret else ""})

    @app.get("/api/employee_search")
    @rate_limit("employee_search", limit=60, window_seconds=60)
    def employee_search():
        """
        Intentionally vulnerable: builds SQL via string concatenation.
        """
        q = request.args.get("q", "")
        q = q if isinstance(q, str) else ""

        # Vulnerable on purpose:
        sql = (
            "SELECT id, name, department "
            "FROM employees "
            f"WHERE name LIKE '%{q}%' OR department LIKE '%{q}%' "
            "ORDER BY id ASC LIMIT 50"
        )

        with get_conn() as conn:
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error:
                # Keep error generic (still realistic for a challenge)
                return jsonify({"ok": False, "error": "Search error"}), 400

        results = [{"id": r["id"], "name": r["name"], "department": r["department"]} for r in rows]
        return jsonify({"ok": True, "results": results})

    @app.post("/api/tier/3/submit")
    @rate_limit("tier3_submit", limit=30, window_seconds=60)
    def tier3_submit():
        data = request.get_json(silent=True) or {}
        proof = (data.get("proof") or "").strip()

        with get_conn() as conn:
            secret = conn.execute(
                "SELECT value FROM secrets WHERE key = 'tier3_secret'"
            ).fetchone()

        expected = secret["value"] if secret else ""
        if proof and expected and proof == expected:
            set_unlocked_tier(4)
            return jsonify({"ok": True, "unlocked_tier": session["unlocked_tier"]})

        return jsonify({"ok": False, "error": "Incorrect proof"}), 400

    # ---- Tier 4: second-order issue (stored input used later) ----
    @app.post("/api/settings/display_name")
    @rate_limit("display_name", limit=40, window_seconds=60)
    def set_display_name():
        data = request.get_json(silent=True) or {}
        display_name = (data.get("display_name") or "").strip()

        with get_conn() as conn:
            conn.execute(
                "UPDATE users SET display_name = ? WHERE session_id = ?",
                (display_name, session["session_id"]),
            )
        return jsonify({"ok": True})

    @app.get("/api/admin/export")
    @rate_limit("admin_export", limit=30, window_seconds=60)
    def admin_export():
        """
        Intentionally vulnerable second-order pattern:
        stored display_name is later used in dynamically constructed SQL.
        """
        u = get_user_row()
        dn = u["display_name"] or ""

        # Vulnerable on purpose (second-order):
        sql = (
            "SELECT id, name, department "
            "FROM employees "
            f"WHERE department = '{dn}' "
            "ORDER BY id ASC LIMIT 200"
        )

        with get_conn() as conn:
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error:
                return jsonify({"ok": False, "error": "Export error"}), 400

        # Return CSV-like output
        lines = ["id,name,department"]
        for r in rows:
            # basic CSV escaping for commas/quotes (kept minimal)
            _id = str(r["id"])
            name = (r["name"] or "").replace('"', '""')
            dept = (r["department"] or "").replace('"', '""')
            lines.append(f'{_id},"{name}","{dept}"')

        resp = make_response("\n".join(lines))
        resp.headers["Content-Type"] = "text/plain; charset=utf-8"
        return resp

    @app.post("/api/tier/4/submit")
    @rate_limit("tier4_submit", limit=30, window_seconds=60)
    def tier4_submit():
        data = request.get_json(silent=True) or {}
        proof = (data.get("proof") or "").strip()

        with get_conn() as conn:
            secret = conn.execute(
                "SELECT value FROM secrets WHERE key = 'tier4_secret'"
            ).fetchone()

        expected = secret["value"] if secret else ""
        if proof and expected and proof == expected:
            # Mark complete as tier 5 (or keep at 4, your choice)
            set_unlocked_tier(5)
            return jsonify({"ok": True, "unlocked_tier": session["unlocked_tier"]})

        return jsonify({"ok": False, "error": "Incorrect proof"}), 400

    # ---- Write-ups (saved to DB for interviewer review) ----
    @app.post("/api/writeup")
    @rate_limit("writeup", limit=60, window_seconds=60)
    def save_writeup():
        data = request.get_json(silent=True) or {}
        tier = data.get("tier")
        text = (data.get("text") or "").strip()

        try:
            tier_int = int(tier)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Invalid tier"}), 400

        if not text:
            return jsonify({"ok": False, "error": "Empty write-up"}), 400

        u = get_user_row()
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO writeups (user_id, tier, text, created_at) VALUES (?, ?, ?, ?)",
                (u["id"], tier_int, text, int(time.time())),
            )

        return jsonify({"ok": True})

    # ---- Reset (interviewer) ----
    @app.post("/api/reset")
    def api_reset():
        """
        Clears session progress and resets the user's role/display_name in DB.
        """
        # Preserve session_id so the same user row remains (or generate new one if you prefer)
        session_id = session.get("session_id")
        session.clear()
        if session_id:
            session["session_id"] = session_id

        session["unlocked_tier"] = 0
        session.pop("tier0_token", None)

        with get_conn() as conn:
            conn.execute(
                "UPDATE users SET role = 'user', display_name = '' WHERE session_id = ?",
                (session_id,),
            )

        return jsonify({"ok": True})

    return app


app = create_app()

if __name__ == "__main__":
    # Docker-friendly: bind to all interfaces
    app.run(host="0.0.0.0", port=5000, debug=False)
