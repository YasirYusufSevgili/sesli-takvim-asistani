"""Takvim etkinlikleri, hatırlatma durumları ve brifing kayıtları için CRUD deposu."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterator, Optional

from nlu.normalizer import fold_turkish_ascii, turkish_lower
from storage.database import get_connection, init_db


@dataclass
class CalendarEvent:
    """Veritabanındaki tek bir takvim etkinliğini temsil eder."""

    id: int
    title: str
    event_date: str
    start_time: str
    end_time: Optional[str]
    reminder_date: Optional[str]
    reminder_time: Optional[str]
    reminder_offset_minutes: Optional[int]
    reminded: bool
    reminded_at: Optional[str]
    status: str
    notes: Optional[str]
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "CalendarEvent":
        return cls(
            id=int(row["id"]),
            title=str(row["title"]),
            event_date=str(row["event_date"]),
            start_time=str(row["start_time"]),
            end_time=row["end_time"],
            reminder_date=row["reminder_date"],
            reminder_time=row["reminder_time"],
            reminder_offset_minutes=row["reminder_offset_minutes"],
            reminded=bool(row["reminded"]),
            reminded_at=row["reminded_at"],
            status=str(row["status"]),
            notes=row["notes"],
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "event_date": self.event_date,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "reminder_date": self.reminder_date,
            "reminder_time": self.reminder_time,
            "reminder_offset_minutes": self.reminder_offset_minutes,
            "reminded": self.reminded,
            "reminded_at": self.reminded_at,
            "status": self.status,
            "notes": self.notes,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _compute_reminder_date_time(
    event_date: str,
    start_time: str,
    reminder_time: Optional[str],
    reminder_offset_minutes: Optional[int],
) -> tuple[Optional[str], Optional[str]]:
    """Etkinlik tarihi/saatine göre hatırlatma tarihi ve saatini hesaplar."""
    if reminder_time is not None:
        if _to_minutes(reminder_time) > _to_minutes(start_time):
            prev_day = (datetime.strptime(event_date, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
            return prev_day, reminder_time
        return event_date, reminder_time

    if reminder_offset_minutes is not None:
        start_dt = datetime.strptime(f"{event_date} {start_time}", "%Y-%m-%d %H:%M")
        rem_dt = start_dt - timedelta(minutes=reminder_offset_minutes)
        return rem_dt.strftime("%Y-%m-%d"), rem_dt.strftime("%H:%M")

    return None, None


class EventRepository:
    """Thread-safe SQLite etkinlik ve ayar deposu."""

    def __init__(
        self,
        db_path: str | Path = "data/calendar.db",
        initial_settings: dict[str, str] | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        init_db(self.db_path, initial_settings=initial_settings)

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = get_connection(self.db_path)
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    def add_event(
        self,
        title: str,
        event_date: str,
        start_time: str,
        end_time: Optional[str] = None,
        reminder_time: Optional[str] = None,
        reminder_offset_minutes: Optional[int] = None,
        notes: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> CalendarEvent:
        """Yeni takvim etkinliği ekler ve kaydedilen kaydı döndürür."""
        rem_date, rem_time = _compute_reminder_date_time(
            event_date=event_date,
            start_time=start_time,
            reminder_time=reminder_time,
            reminder_offset_minutes=reminder_offset_minutes,
        )
        now_iso = (now or datetime.now()).isoformat(timespec="seconds")

        with self._session() as conn:
            cur = conn.execute(
                """
                INSERT INTO events (
                    title, event_date, start_time, end_time,
                    reminder_date, reminder_time, reminder_offset_minutes,
                    reminded, reminded_at, status, notes, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, 'active', ?, ?, ?)
                """,
                (
                    title.strip(),
                    event_date,
                    start_time,
                    end_time,
                    rem_date,
                    rem_time,
                    reminder_offset_minutes,
                    notes,
                    now_iso,
                    now_iso,
                ),
            )
            event_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            assert row is not None
            return CalendarEvent.from_row(row)

    def get_event(self, event_id: int) -> Optional[CalendarEvent]:
        with self._session() as conn:
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            return CalendarEvent.from_row(row) if row else None

    def list_events_by_date(
        self,
        event_date: str,
        include_cancelled: bool = False,
    ) -> list[CalendarEvent]:
        """Belirli tarihteki etkinlikleri kronolojik sırada döndürür."""
        query = "SELECT * FROM events WHERE event_date = ?"
        params: list[Any] = [event_date]
        if not include_cancelled:
            query += " AND status = 'active'"
        query += " ORDER BY start_time ASC, id ASC"

        with self._session() as conn:
            rows = conn.execute(query, params).fetchall()
            return [CalendarEvent.from_row(r) for r in rows]

    def list_upcoming_events(self, from_date: str, limit: int = 50) -> list[CalendarEvent]:
        """Belirtilen tarihten itibaren aktif etkinlikleri kronolojik listeler."""
        with self._session() as conn:
            rows = conn.execute(
                """
                SELECT * FROM events
                WHERE event_date >= ? AND status = 'active'
                ORDER BY event_date ASC, start_time ASC, id ASC
                LIMIT ?
                """,
                (from_date, limit),
            ).fetchall()
            return [CalendarEvent.from_row(r) for r in rows]

    def search_events(
        self,
        query: Optional[str] = None,
        event_date: Optional[str] = None,
        start_time: Optional[str] = None,
    ) -> list[CalendarEvent]:
        """Başlık, tarih ve başlangıç saatine göre aktif etkinlikleri arar."""
        sql = "SELECT * FROM events WHERE status = 'active'"
        params: list[Any] = []
        if event_date:
            sql += " AND event_date = ?"
            params.append(event_date)
        if start_time:
            sql += " AND start_time = ?"
            params.append(start_time)
        sql += " ORDER BY event_date ASC, start_time ASC, id ASC"

        with self._session() as conn:
            rows = conn.execute(sql, params).fetchall()
            events = [CalendarEvent.from_row(r) for r in rows]

        if not query or not query.strip():
            return events

        q_norm = fold_turkish_ascii(query.strip())
        q_tokens = [t for t in q_norm.split() if len(t) >= 2]
        matched: list[CalendarEvent] = []
        for ev in events:
            title_norm = fold_turkish_ascii(ev.title)
            if q_norm in title_norm or title_norm in q_norm:
                matched.append(ev)
                continue
            title_words = title_norm.split()
            if q_tokens and all(
                any(
                    tok[:4] in w
                    or w[:4] in tok
                    or SequenceMatcher(None, tok, w).ratio() >= 0.72
                    for w in title_words
                )
                for tok in q_tokens
            ):
                matched.append(ev)
                continue
            if SequenceMatcher(None, q_norm, title_norm).ratio() >= 0.72:
                matched.append(ev)
        return matched

    def find_conflicts(
        self,
        event_date: str,
        start_time: str,
        end_time: Optional[str] = None,
        exclude_event_id: Optional[int] = None,
    ) -> list[CalendarEvent]:
        """Aynı tarihte saat çakışması yaşayan aktif etkinlikleri bulur."""
        new_start = _to_minutes(start_time)
        new_end = _to_minutes(end_time) if end_time else new_start + 60

        existing = self.list_events_by_date(event_date, include_cancelled=False)
        conflicts: list[CalendarEvent] = []
        for ev in existing:
            if exclude_event_id is not None and ev.id == exclude_event_id:
                continue
            ev_start = _to_minutes(ev.start_time)
            ev_end = _to_minutes(ev.end_time) if ev.end_time else ev_start + 60
            if new_start < ev_end and ev_start < new_end:
                conflicts.append(ev)
        return conflicts

    def update_event(
        self,
        event_id: int,
        now: Optional[datetime] = None,
        **fields: Any,
    ) -> Optional[CalendarEvent]:
        """Etkinlik alanlarını günceller; zaman değişirse hatırlatmayı sıfırlar."""
        current = self.get_event(event_id)
        if current is None:
            return None

        allowed = {
            "title",
            "event_date",
            "start_time",
            "end_time",
            "reminder_date",
            "reminder_time",
            "reminder_offset_minutes",
            "status",
            "notes",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return current

        new_event_date = str(updates.get("event_date", current.event_date))
        new_start_time = str(updates.get("start_time", current.start_time))

        time_changed = any(
            k in updates
            for k in ("event_date", "start_time", "reminder_time", "reminder_date", "reminder_offset_minutes")
        )
        if time_changed:
            rem_time = updates.get("reminder_time", current.reminder_time)
            rem_offset = updates.get("reminder_offset_minutes", current.reminder_offset_minutes)
            # Eğer sadece start_time güncellendiyse ve offset varsa hatırlatmayı da kaydır
            if "start_time" in updates and "reminder_time" not in updates and rem_offset is not None:
                rem_time = None
            rem_date, calc_rem_time = _compute_reminder_date_time(
                event_date=new_event_date,
                start_time=new_start_time,
                reminder_time=rem_time,
                reminder_offset_minutes=rem_offset,
            )
            updates["reminder_date"] = updates.get("reminder_date", rem_date)
            updates["reminder_time"] = calc_rem_time
            updates["reminded"] = 0
            updates["reminded_at"] = None

        updates["updated_at"] = (now or datetime.now()).isoformat(timespec="seconds")

        set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
        params = list(updates.values()) + [event_id]

        with self._session() as conn:
            conn.execute(f"UPDATE events SET {set_clause} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            return CalendarEvent.from_row(row) if row else None

    def delete_event(self, event_id: int, soft: bool = False, now: Optional[datetime] = None) -> bool:
        """Etkinliği siler (veya soft=True ile iptal edildi olarak işaretler)."""
        with self._session() as conn:
            if soft:
                now_iso = (now or datetime.now()).isoformat(timespec="seconds")
                cur = conn.execute(
                    "UPDATE events SET status = 'cancelled', updated_at = ? WHERE id = ? AND status = 'active'",
                    (now_iso, event_id),
                )
            else:
                cur = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            return cur.rowcount > 0

    def get_due_reminders(self, now: datetime) -> list[CalendarEvent]:
        """Zamanı gelmiş ve henüz okunmamış hatırlatmaları döndürür."""
        today_str = now.strftime("%Y-%m-%d")
        now_hhmm = now.strftime("%H:%M")

        with self._session() as conn:
            rows = conn.execute(
                """
                SELECT * FROM events
                WHERE status = 'active'
                  AND reminded = 0
                  AND reminder_time IS NOT NULL
                  AND event_date >= ?
                  AND (
                      reminder_date < ?
                      OR (reminder_date = ? AND reminder_time <= ?)
                  )
                ORDER BY reminder_date ASC, reminder_time ASC, id ASC
                """,
                (today_str, today_str, today_str, now_hhmm),
            ).fetchall()
            return [CalendarEvent.from_row(r) for r in rows]

    def mark_reminded(self, event_id: int, reminded_at: str) -> bool:
        """Etkinliğin hatırlatma durumunu atomik olarak 'hatırlatıldı' yapar."""
        with self._session() as conn:
            cur = conn.execute(
                """
                UPDATE events
                SET reminded = 1, reminded_at = ?, updated_at = ?
                WHERE id = ? AND reminded = 0
                """,
                (reminded_at, reminded_at, event_id),
            )
            return cur.rowcount == 1

    def has_briefing_run(self, briefing_date: str) -> bool:
        with self._session() as conn:
            row = conn.execute(
                "SELECT 1 FROM briefing_logs WHERE briefing_date = ?",
                (briefing_date,),
            ).fetchone()
            return row is not None

    def record_briefing(self, briefing_date: str, spoken_at: str, summary_text: str) -> bool:
        """Belirli günün sabah brifingini idempotent şekilde kaydeder."""
        with self._session() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO briefing_logs (briefing_date, spoken_at, summary_text)
                VALUES (?, ?, ?)
                """,
                (briefing_date, spoken_at, summary_text),
            )
            return cur.rowcount == 1

    def get_setting(self, key: str, default: str = "") -> str:
        with self._session() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str, now: Optional[datetime] = None) -> None:
        now_iso = (now or datetime.now()).isoformat(timespec="seconds")
        with self._session() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, str(value), now_iso),
            )

    def get_all_settings(self) -> dict[str, str]:
        with self._session() as conn:
            rows = conn.execute("SELECT key, value FROM settings ORDER BY key ASC").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}
