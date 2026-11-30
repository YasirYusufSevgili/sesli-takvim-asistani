"""SQLite depolama, çakışma kontrolü ve hatırlatma zamanlayıcısı testleri."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scheduler.clock import SimulatedClock
from scheduler.service import CalendarScheduler
from storage.repository import EventRepository
from tts.speaker import ConsoleTTS


class TestStorageAndScheduler(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_calendar.db"
        self.repo = EventRepository(db_path=self.db_path)
        self.tts = ConsoleTTS(echo=False)
        self.clock = SimulatedClock(datetime(2026, 11, 30, 18, 50, 0))
        self.scheduler = CalendarScheduler(repository=self.repo, speak_fn=self.tts.speak, clock=self.clock)

    def tearDown(self) -> None:
        self.scheduler.stop()
        self._tmp.cleanup()

    def test_crud_chronological_and_conflicts(self) -> None:
        e1 = self.repo.add_event("Akşam Maçı", "2026-11-30", "20:00", "21:00", reminder_time="19:00")
        e2 = self.repo.add_event("Sabah Toplantısı", "2026-11-30", "09:00", "10:00")

        events = self.repo.list_events_by_date("2026-11-30")
        self.assertEqual([e.title for e in events], ["Sabah Toplantısı", "Akşam Maçı"])

        conflicts = self.repo.find_conflicts("2026-11-30", "20:30", "21:30")
        self.assertEqual([c.id for c in conflicts], [e1.id])

        searched = self.repo.search_events("maç")
        self.assertEqual([s.id for s in searched], [e1.id])

        fuzzy_ascii = self.repo.search_events("aksam maci")
        self.assertEqual([s.id for s in fuzzy_ascii], [e1.id])

        fuzzy_typo = self.repo.search_events("toplantyi")
        self.assertEqual([s.id for s in fuzzy_typo], [e2.id])

        self.assertTrue(self.repo.delete_event(e2.id))
        self.assertIsNone(self.repo.get_event(e2.id))

    def test_reminder_fires_once_and_persists_reminded_state(self) -> None:
        ev = self.repo.add_event(
            title="Maç",
            event_date="2026-11-30",
            start_time="20:00",
            end_time="21:00",
            reminder_time="19:00",
            now=self.clock.now(),
        )
        # 18:50'de henüz tetiklenmemeli (sabah brifingini testte izole etmek için logged işaretleyelim)
        self.repo.record_briefing("2026-11-30", "2026-11-30T08:00:00", "Test")

        notifs_early = self.scheduler.tick()
        self.assertEqual(len(notifs_early), 0)
        self.assertEqual(len(self.tts.spoken_history), 0)

        # Saat 19:00 olunca hatırlatma çalmalı
        self.clock.set_time(datetime(2026, 11, 30, 19, 0, 0))
        notifs_due = self.scheduler.tick()
        self.assertEqual(len(notifs_due), 1)
        self.assertEqual(notifs_due[0].kind, "reminder")
        self.assertEqual(notifs_due[0].message, "Saat 20.00'de maçın var, hatırlatmak istedim.")
        self.assertEqual(len(self.tts.spoken_history), 1)

        # Veritabanında reminded=True ve reminded_at kaydedilmiş olmalı
        reloaded = self.repo.get_event(ev.id)
        assert reloaded is not None
        self.assertTrue(reloaded.reminded)
        self.assertEqual(reloaded.reminded_at, "2026-11-30T19:00:00")

        # 19:01 ve 19:05'te tekrar tetiklenmemeli
        self.clock.advance(minutes=1)
        self.assertEqual(len(self.scheduler.tick()), 0)
        self.clock.advance(minutes=4)
        self.assertEqual(len(self.scheduler.tick()), 0)
        self.assertEqual(len(self.tts.spoken_history), 1)

    def test_updating_event_time_resets_reminded_flag(self) -> None:
        ev = self.repo.add_event(
            title="Toplantı",
            event_date="2026-11-30",
            start_time="20:00",
            reminder_offset_minutes=60,
        )
        self.repo.record_briefing("2026-11-30", "2026-11-30T08:00:00", "Test")
        self.clock.set_time(datetime(2026, 11, 30, 19, 0, 0))
        self.assertEqual(len(self.scheduler.tick()), 1)

        updated = self.repo.update_event(ev.id, start_time="21:00")
        assert updated is not None
        self.assertFalse(updated.reminded)
        self.assertEqual(updated.reminder_time, "20:00")

        self.clock.set_time(datetime(2026, 11, 30, 20, 0, 0))
        again = self.scheduler.tick()
        self.assertEqual(len(again), 1)
        self.assertIn("21.00'de", again[0].message)


if __name__ == "__main__":
    unittest.main()
