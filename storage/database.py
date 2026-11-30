"""SQLite veritabanı şeması ve bağlantı yardımcıları."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    event_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT,
    reminder_date TEXT,
    reminder_time TEXT,
    reminder_offset_minutes INTEGER,
    reminded INTEGER NOT NULL DEFAULT 0,
    reminded_at TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_date_status
    ON events (event_date, status, start_time);

CREATE INDEX IF NOT EXISTS idx_events_reminder
    ON events (reminder_date, reminder_time, reminded, status);

CREATE TABLE IF NOT EXISTS briefing_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    briefing_date TEXT NOT NULL UNIQUE,
    spoken_at TEXT NOT NULL,
    summary_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

DEFAULT_SETTINGS: dict[str, str] = {
    "morning_briefing_time": "08:00",
    "default_reminder_minutes": "30",
    "timezone": "Europe/Istanbul",
    "auto_briefing_on_startup": "true",
}


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    """Satır sözlüğü desteğiyle SQLite bağlantısı açar."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(db_path: str | Path, initial_settings: dict[str, str] | None = None) -> Path:
    """Veritabanı tablolarını ve varsayılan ayarları oluşturur."""
    path = Path(db_path)
    conn = get_connection(path)
    try:
        conn.executescript(SCHEMA_SQL)
        now_iso = datetime.now().isoformat(timespec="seconds")
        merged_settings = dict(DEFAULT_SETTINGS)
        if initial_settings:
            merged_settings.update(initial_settings)

        for key, value in merged_settings.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, str(value), now_iso),
            )
        conn.commit()
    finally:
        conn.close()
    return path
