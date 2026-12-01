import sqlite3
from pathlib import Path
from .security import hash_password

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "civicconnect.db"

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def _columns(conn, table):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}

def initialize_database():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                area TEXT NOT NULL,
                description TEXT NOT NULL,
                photo_name TEXT,
                status TEXT NOT NULL DEFAULT 'Submitted',
                created_at TEXT NOT NULL
            )
        """)
        # Add columns safely for databases created by earlier CivicConnect versions.
        existing = _columns(conn, "reports")
        additions = {
            "tracking_id": "TEXT",
            "user_id": "INTEGER REFERENCES users(id)",
            "resolution_photo": "TEXT",
            "feedback_rating": "INTEGER",
            "feedback_comment": "TEXT",
            "updated_at": "TEXT"
        }
        for column, definition in additions.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE reports ADD COLUMN {column} {definition}")

        # Give old reports a tracking ID and timestamp.
        rows = conn.execute("SELECT id, tracking_id, created_at FROM reports").fetchall()
        for row in rows:
            if not row["tracking_id"]:
                conn.execute("UPDATE reports SET tracking_id=? WHERE id=?",
                             (f"CIV-OLD-{row['id']:04d}", row["id"]))
            conn.execute("UPDATE reports SET updated_at=COALESCE(updated_at, created_at) WHERE id=?",
                         (row["id"], row["id"]))

        # Create one administrator only on first run.
        if conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0:
            conn.execute("INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                         ("admin", hash_password("civicadmin123")))

        # Insert sample records only if there are no reports yet.
        if conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0:
            samples = [
                ("Garbage bin overflowing", "Garbage", "Gandhipuram, Coimbatore",
                 "The public bin near the bus stop is full and waste is scattered around it.",
                 None, "In Progress", "2026-11-26 09:30"),
                ("Pothole near the main road", "Road Damage", "Peelamedu, Coimbatore",
                 "A pothole has formed near the corner. Two-wheelers may find it difficult to pass.",
                 None, "Submitted", "2026-11-27 16:10"),
                ("Streetlight not working", "Streetlight", "RS Puram, Coimbatore",
                 "The streetlight opposite the park has not been working for a few days.",
                 None, "Resolved", "2026-11-24 19:45")
            ]
            for i, row in enumerate(samples, start=1):
                conn.execute("""
                    INSERT INTO reports
                    (title, category, area, description, photo_name, status, created_at,
                     tracking_id, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (*row, f"CIV-DEMO-{i:04d}", row[6]))
        conn.commit()
