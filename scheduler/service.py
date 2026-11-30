"""Arka plan hatırlatma ve günlük sabah brifingi zamanlayıcı servisi."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, Optional

from nlu.normalizer import format_time_turkish_locative, turkish_lower
from scheduler.clock import Clock, SystemClock
from storage.repository import CalendarEvent, EventRepository


@dataclass
class Notification:
    """Zamanlayıcı tarafından üretilen sesli/görsel bildirim kaydı."""

    kind: str  # "reminder" | "briefing"
    message: str
    triggered_at: str
    event_id: Optional[int] = None

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "message": self.message,
            "triggered_at": self.triggered_at,
            "event_id": self.event_id,
        }


def _possessive_event_phrase(title: str) -> str:
    """Etkinlik başlığını 'maçın var' / 'toplantın var' biçiminde doğallaştırır."""
    low = turkish_lower(title.strip())
    single_map = {
        "maç": "maçın",
        "toplantı": "toplantın",
        "randevu": "randevun",
        "ders": "dersin",
        "sınav": "sınavın",
        "görüşme": "görüşmen",
        "eğitim": "eğitimin",
        "spor": "sporun",
        "koşu": "koşun",
        "yürüyüş": "yürüyüşün",
        "sunum": "sunumun",
        "uçuş": "uçuşun",
        "etkinlik": "etkinliğin",
        "kahvaltı": "kahvaltın",
        "yemek": "yemeğin",
        "buluşma": "buluşman",
        "mülakat": "mülakatın",
        "antrenman": "antrenmanın",
    }
    if low in single_map:
        return single_map[low]
    return f"{title} etkinliğin"


def format_reminder_message(event: CalendarEvent) -> str:
    """Etkinlik için doğal Türkçe hatırlatma mesajı üretir."""
    time_phrase = format_time_turkish_locative(event.start_time)
    event_phrase = _possessive_event_phrase(event.title)
    return f"Saat {time_phrase} {event_phrase} var, hatırlatmak istedim."


def build_briefing_text(
    events: list[CalendarEvent],
    target_date: date,
    today: Optional[date] = None,
) -> str:
    """Verilen güne ait kronolojik sabah brifingi / program özeti metni oluşturur."""
    ref_today = today or target_date
    if target_date == ref_today:
        day_label = "Bugün"
        greeting = "Günaydın! "
    elif (target_date - ref_today).days == 1:
        day_label = "Yarın"
        greeting = ""
    else:
        day_label = target_date.strftime("%d.%m.%Y")
        greeting = ""

    if not events:
        if target_date == ref_today:
            return "Günaydın! Bugün için takviminde kayıtlı bir etkinlik bulunmuyor. Rahat bir gün dilerim."
        return f"{day_label} için takviminde kayıtlı bir etkinlik bulunmuyor."

    parts: list[str] = []
    for ev in events:
        if ev.end_time:
            span = f"saat {ev.start_time.replace(':', '.')} ile {ev.end_time.replace(':', '.')} arası {ev.title}"
        else:
            span = f"saat {format_time_turkish_locative(ev.start_time)} {ev.title}"
        parts.append(span)

    if len(parts) == 1:
        joined = parts[0]
    else:
        joined = ", ".join(parts[:-1]) + " ve " + parts[-1]

    return f"{greeting}{day_label} programında {len(events)} etkinlik var: {joined}."


class CalendarScheduler:
    """Arka planda hatırlatma saatlerini ve sabah brifingini denetleyen servis."""

    def __init__(
        self,
        repository: EventRepository,
        speak_fn: Callable[[str], object],
        clock: Optional[Clock] = None,
        poll_interval_seconds: float = 10.0,
        on_notification: Optional[Callable[[Notification], None]] = None,
    ) -> None:
        self.repository = repository
        self.speak_fn = speak_fn
        self.clock: Clock = clock or SystemClock()
        self.poll_interval_seconds = max(0.2, float(poll_interval_seconds))
        self.on_notification = on_notification
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._tick_lock = threading.Lock()
        self._notifications: deque[Notification] = deque(maxlen=100)

    def _emit(self, notification: Notification) -> None:
        self._notifications.appendleft(notification)
        try:
            self.speak_fn(notification.message)
        finally:
            if self.on_notification is not None:
                self.on_notification(notification)

    def tick(self) -> list[Notification]:
        """Tek bir kontrol döngüsü çalıştırır: bekleyen hatırlatmalar ve sabah brifingi."""
        triggered: list[Notification] = []
        with self._tick_lock:
            now = self.clock.now()
            now_iso = now.isoformat(timespec="seconds")
            today_str = now.strftime("%Y-%m-%d")
            now_hhmm = now.strftime("%H:%M")

            # 1. Zamanı gelen hatırlatmaları kontrol et
            due_events = self.repository.get_due_reminders(now)
            for ev in due_events:
                if self.repository.mark_reminded(ev.id, reminded_at=now_iso):
                    msg = format_reminder_message(ev)
                    notif = Notification(
                        kind="reminder",
                        message=msg,
                        triggered_at=now_iso,
                        event_id=ev.id,
                    )
                    self._emit(notif)
                    triggered.append(notif)

            # 2. Sabah brifingi saati geldiyse ve bugün henüz yapılmadıysa seslendir
            briefing_time = self.repository.get_setting("morning_briefing_time", "08:00")
            if now_hhmm >= briefing_time and not self.repository.has_briefing_run(today_str):
                events = self.repository.list_events_by_date(today_str)
                summary = build_briefing_text(events, target_date=now.date(), today=now.date())
                if self.repository.record_briefing(today_str, spoken_at=now_iso, summary_text=summary):
                    notif = Notification(
                        kind="briefing",
                        message=summary,
                        triggered_at=now_iso,
                    )
                    self._emit(notif)
                    triggered.append(notif)

        return triggered

    def run_startup_briefing_if_due(self) -> Optional[Notification]:
        """Açılışta otomatik brifing açıksa ve bugün henüz okunmadıysa brifingi tetikler."""
        auto_enabled = self.repository.get_setting("auto_briefing_on_startup", "true").lower() == "true"
        if not auto_enabled:
            return None

        with self._tick_lock:
            now = self.clock.now()
            today_str = now.strftime("%Y-%m-%d")
            if self.repository.has_briefing_run(today_str):
                return None

            briefing_time = self.repository.get_setting("morning_briefing_time", "08:00")
            if now.strftime("%H:%M") < briefing_time:
                return None

            now_iso = now.isoformat(timespec="seconds")
            events = self.repository.list_events_by_date(today_str)
            summary = build_briefing_text(events, target_date=now.date(), today=now.date())
            if self.repository.record_briefing(today_str, spoken_at=now_iso, summary_text=summary):
                notif = Notification(kind="briefing", message=summary, triggered_at=now_iso)
                self._emit(notif)
                return notif
        return None

    def get_recent_notifications(self, limit: int = 30) -> list[Notification]:
        return list(self._notifications)[:limit]

    def start(self) -> None:
        """Arka plan zamanlayıcı iş parçacığını başlatır."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="CalendarScheduler", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Arka plan zamanlayıcı iş parçacığını güvenli şekilde durdurur."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception as exc:  # pragma: no cover - arka plan döngü koruması
                print(f"[Zamanlayıcı Hatası] {exc}")
            self._stop_event.wait(self.poll_interval_seconds)
