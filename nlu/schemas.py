"""NLU katmanı veri yapıları ve niyet tanımları."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

INTENTS: tuple[str, ...] = (
    "add_event_with_reminder",
    "add_event",
    "morning_briefing",
    "list_events",
    "delete_event",
    "update_event",
)


@dataclass
class TimeParseResult:
    """Metinden ayrıştırılan tarih, saat ve hatırlatma bilgileri."""

    day_offset: int = 0
    target_date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    reminder_time: Optional[str] = None
    reminder_offset_minutes: Optional[int] = None
    new_start_time: Optional[str] = None
    new_end_time: Optional[str] = None
    has_reminder_cue: bool = False
    daypart: Optional[str] = None
    needs_clarification: bool = False
    clarification_reason: Optional[str] = None
    clarification_question: Optional[str] = None
    clarification_options: list[str] = field(default_factory=list)
    resolution_notes: list[str] = field(default_factory=list)
    cleaned_event_text: str = ""


@dataclass
class ParsedCommand:
    """Kullanıcı komutunun NLU sonrası yapılandırılmış temsili."""

    raw_text: str
    normalized_text: str
    intent: str
    confidence: float
    intent_scores: dict[str, float] = field(default_factory=dict)
    title: Optional[str] = None
    day_offset: int = 0
    target_date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    reminder_time: Optional[str] = None
    reminder_offset_minutes: Optional[int] = None
    new_start_time: Optional[str] = None
    new_end_time: Optional[str] = None
    needs_clarification: bool = False
    clarification_reason: Optional[str] = None
    clarification_question: Optional[str] = None
    clarification_options: list[str] = field(default_factory=list)
    resolution_notes: list[str] = field(default_factory=list)
    top_intents: list[tuple[str, float]] = field(default_factory=list)
    predicted_category: Optional[str] = None
    suggested_end_time: Optional[str] = None
    suggested_reminder_time: Optional[str] = None
    suggested_completions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        """Yapılandırılmış çıktıyı JSON uyumlu sözlüğe çevirir."""
        return {
            "raw_text": self.raw_text,
            "normalized_text": self.normalized_text,
            "intent": self.intent,
            "confidence": round(self.confidence, 4),
            "top_intents": [(lbl, round(prob, 4)) for lbl, prob in self.top_intents],
            "title": self.title,
            "day_offset": self.day_offset,
            "target_date": self.target_date,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "reminder_time": self.reminder_time,
            "reminder_offset_minutes": self.reminder_offset_minutes,
            "new_start_time": self.new_start_time,
            "new_end_time": self.new_end_time,
            "predicted_category": self.predicted_category,
            "suggested_end_time": self.suggested_end_time,
            "suggested_reminder_time": self.suggested_reminder_time,
            "suggested_completions": self.suggested_completions,
            "needs_clarification": self.needs_clarification,
            "clarification_reason": self.clarification_reason,
            "clarification_question": self.clarification_question,
            "clarification_options": self.clarification_options,
            "resolution_notes": self.resolution_notes,
        }
