
import sqlite3
import os
from pathlib import Path
from .security import hash_password, verify_password

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "civicconnect.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _columns(conn, table):
    return {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }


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

        # Add missing columns for older databases.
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
                conn.execute(
                    f"ALTER TABLE reports ADD COLUMN {column} {definition}"
                )

        # Update old report tracking IDs and timestamps.
        rows = conn.execute(
            "SELECT id, tracking_id, created_at FROM reports"
        ).fetchall()

        for row in rows:
            if not row["tracking_id"]:
                conn.execute(
                    "UPDATE reports SET tracking_id=? WHERE id=?",
                    (f"CIV-OLD-{row['id']:04d}", row["id"])
                )

            conn.execute(
                """
                UPDATE reports
                SET updated_at=COALESCE(updated_at, created_at)
                WHERE id=?
                """,
                (row["id"],)
            )

        # Remove the original demo administrator if its default
        # password is still being used.
        demo_admin = conn.execute(
            "SELECT id, password_hash FROM admins WHERE username=?",
            ("admin",)
        ).fetchone()

        if demo_admin and verify_password(
            "civicadmin123", demo_admin["password_hash"]
        ):
            conn.execute(
                "DELETE FROM admins WHERE id=?",
                (demo_admin["id"],)
            )

        # Create an administrator only using secure environment variables.
        admin_username = os.getenv("ADMIN_USERNAME")
        admin_password = os.getenv("ADMIN_PASSWORD")

        if admin_username and admin_password:
            if len(admin_password) < 16:
                raise RuntimeError(
                    "ADMIN_PASSWORD must contain at least 16 characters."
                )

            existing_admin = conn.execute(
                "SELECT id FROM admins WHERE username=?",
                (admin_username,)
            ).fetchone()

            if not existing_admin:
                conn.execute(
                    """
                    INSERT INTO admins (username, password_hash)
                    VALUES (?, ?)
                    """,
                    (admin_username, hash_password(admin_password))
                )

        # Insert sample records only when no reports exist.
        if conn.execute(
            "SELECT COUNT(*) FROM reports"
        ).fetchone()[0] == 0:

            samples = [
                (
                    "Garbage bin overflowing",
                    "Garbage",
                    "Gandhipuram, Coimbatore",
                    "The public bin near the bus stop is full and waste is scattered around it.",
                    None,
                    "In Progress",
                    "2026-11-26 09:30"
                ),
                (
                    "Pothole near the main road",
                    "Road Damage",
                    "Peelamedu, Coimbatore",
                    "A pothole has formed near the corner. Two-wheelers may find it difficult to pass.",
                    None,
                    "Submitted",
                    "2026-11-27 16:10"
                ),
                (
                    "Streetlight not working",
                    "Streetlight",
                    "RS Puram, Coimbatore",
                    "The streetlight opposite the park has not been working for a few days.",
                    None,
                    "Resolved",
                    "2026-11-24 19:45"
                )
            ]

            for i, row in enumerate(samples, start=1):
                conn.execute("""
                    INSERT INTO reports
                    (
                        title, category, area, description,
                        photo_name, status, created_at,
                        tracking_id, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (*row, f"CIV-DEMO-{i:04d}", row[6]))

        conn.commit()
