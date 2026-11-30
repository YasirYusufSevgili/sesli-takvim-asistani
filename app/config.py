""".env ve ortam değişkenlerinden uygulama yapılandırmasını yükler."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv_file(env_path: str | Path = ".env") -> None:
    """Varsa .env dosyasını okur; mevcut ortam değişkenlerini ezmez."""
    path = Path(env_path)
    if not path.exists():
        return

    try:
        from dotenv import load_dotenv  # type: ignore[import-not-found]

        load_dotenv(dotenv_path=path, override=False)
        return
    except ImportError:
        pass

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


@dataclass
class AppConfig:
    """Akıllı takvim asistanı çalışma ayarları."""

    timezone: str = "Europe/Istanbul"
    db_path: str = "data/calendar.db"
    model_path: str = "artifacts/intent_model.json"
    dataset_path: str = "dataset/calendar_commands.jsonl"
    morning_briefing_time: str = "08:00"
    default_reminder_minutes: int = 30
    auto_briefing_on_startup: bool = True
    scheduler_poll_seconds: float = 10.0
    stt_provider: str = "auto"
    vosk_model_path: str = ""
    whisper_model_size: str = "small"
    tts_provider: str = "auto"
    tts_voice: str = "Yelda"
    web_host: str = "127.0.0.1"
    web_port: int = 8080
    desktop_notifications: bool = True

    @classmethod
    def from_env(cls, env_path: str | Path = ".env") -> "AppConfig":
        load_dotenv_file(env_path)
        tts_provider = os.getenv("TTS_PROVIDER", "auto")
        default_notif = "false" if tts_provider.strip().lower() == "console" else "true"
        return cls(
            timezone=os.getenv("APP_TIMEZONE", "Europe/Istanbul"),
            db_path=os.getenv("DB_PATH", "data/calendar.db"),
            model_path=os.getenv("MODEL_PATH", "artifacts/intent_model.json"),
            dataset_path=os.getenv("DATASET_PATH", "dataset/calendar_commands.jsonl"),
            morning_briefing_time=os.getenv("MORNING_BRIEFING_TIME", "08:00"),
            default_reminder_minutes=int(os.getenv("DEFAULT_REMINDER_MINUTES", "30")),
            auto_briefing_on_startup=os.getenv("AUTO_BRIEFING_ON_STARTUP", "true").lower() == "true",
            scheduler_poll_seconds=float(os.getenv("SCHEDULER_POLL_SECONDS", "10")),
            stt_provider=os.getenv("STT_PROVIDER", "auto"),
            vosk_model_path=os.getenv("VOSK_MODEL_PATH", ""),
            whisper_model_size=os.getenv("WHISPER_MODEL_SIZE", "small"),
            tts_provider=tts_provider,
            tts_voice=os.getenv("TTS_VOICE", "Yelda"),
            web_host=os.getenv("WEB_HOST", "127.0.0.1"),
            web_port=int(os.getenv("WEB_PORT", "8080")),
            desktop_notifications=os.getenv("DESKTOP_NOTIFICATIONS", default_notif).lower() == "true",
        )

    def initial_db_settings(self) -> dict[str, str]:
        return {
            "morning_briefing_time": self.morning_briefing_time,
            "default_reminder_minutes": str(self.default_reminder_minutes),
            "timezone": self.timezone,
            "auto_briefing_on_startup": "true" if self.auto_briefing_on_startup else "false",
        }
