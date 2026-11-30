"""Gerçek zamanlı ve simüle edilebilir saat soyutlamaları."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _resolve_tz(tz_name: str):
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name == "Europe/Istanbul":
            return timezone(timedelta(hours=3))
        return timezone.utc


class Clock(ABC):
    """Test ve zaman simülasyonuna uygun saat arayüzü."""

    @abstractmethod
    def now(self) -> datetime:
        """Geçerli tarih ve saati döndürür."""


class SystemClock(Clock):
    """Belirtilen saat dilimindeki gerçek sistem saatini döndürür."""

    def __init__(self, tz_name: str = "Europe/Istanbul") -> None:
        self.tz_name = tz_name
        self.tz = _resolve_tz(tz_name)

    def now(self) -> datetime:
        return datetime.now(self.tz).replace(tzinfo=None)


class SimulatedClock(Clock):
    """Zamanlayıcıyı test etmek için elle ayarlanabilen ve ilerletilebilen saat."""

    def __init__(self, initial_dt: datetime) -> None:
        self._lock = threading.Lock()
        self._current = initial_dt.replace(tzinfo=None)

    def now(self) -> datetime:
        with self._lock:
            return self._current

    def set_time(self, new_dt: datetime) -> datetime:
        with self._lock:
            self._current = new_dt.replace(tzinfo=None)
            return self._current

    def advance(self, minutes: int = 0, seconds: int = 0, hours: int = 0, days: int = 0) -> datetime:
        with self._lock:
            self._current = self._current + timedelta(
                days=days,
                hours=hours,
                minutes=minutes,
                seconds=seconds,
            )
            return self._current


class SwitchableClock(Clock):
    """Varsayılan olarak gerçek saati kullanır, istenirse simülasyon moduna geçer."""

    def __init__(self, tz_name: str = "Europe/Istanbul") -> None:
        self._system_clock = SystemClock(tz_name=tz_name)
        self._sim_clock: Optional[SimulatedClock] = None
        self._lock = threading.Lock()

    @property
    def is_simulated(self) -> bool:
        with self._lock:
            return self._sim_clock is not None

    def now(self) -> datetime:
        with self._lock:
            if self._sim_clock is not None:
                return self._sim_clock.now()
        return self._system_clock.now()

    def enable_simulation(self, dt: datetime) -> datetime:
        with self._lock:
            self._sim_clock = SimulatedClock(dt)
            return self._sim_clock.now()

    def advance(self, minutes: int = 0, seconds: int = 0, hours: int = 0, days: int = 0) -> datetime:
        with self._lock:
            if self._sim_clock is None:
                self._sim_clock = SimulatedClock(self._system_clock.now())
            return self._sim_clock.advance(minutes=minutes, seconds=seconds, hours=hours, days=days)

    def disable_simulation(self) -> datetime:
        with self._lock:
            self._sim_clock = None
        return self._system_clock.now()
