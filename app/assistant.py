"""STT, NLU, SQLite deposu, Zamanlayıcı ve TTS katmanlarını birleştiren asistan çekirdeği."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from nlu.normalizer import format_time_turkish_locative, turkish_lower, turkish_title
from nlu.pipeline import NLUPipeline
from nlu.schemas import ParsedCommand
from nlu.time_parser import parse_time_and_slots
from scheduler.clock import SwitchableClock
from scheduler.service import CalendarScheduler, build_briefing_text
from storage.repository import CalendarEvent, EventRepository
from stt.recognizer import STTProvider, TextFallbackSTT
from tts.speaker import ConsoleTTS, TTSProvider


@dataclass
class AssistantResponse:
    """Asistanın kullanıcıya döndüğü yapılandırılmış yanıt."""

    reply_text: str
    intent: str
    action: str
    success: bool = True
    needs_clarification: bool = False
    clarification_options: list[str] = field(default_factory=list)
    event: Optional[CalendarEvent] = None
    events: list[CalendarEvent] = field(default_factory=list)
    conflicts: list[CalendarEvent] = field(default_factory=list)
    parsed: Optional[ParsedCommand] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply_text": self.reply_text,
            "intent": self.intent,
            "action": self.action,
            "success": self.success,
            "needs_clarification": self.needs_clarification,
            "clarification_options": self.clarification_options,
            "event": self.event.to_dict() if self.event else None,
            "events": [e.to_dict() for e in self.events],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "parsed": self.parsed.to_dict() if self.parsed else None,
        }


def _day_label(event_date_str: str, today: datetime) -> str:
    ev_date = datetime.strptime(event_date_str, "%Y-%m-%d").date()
    diff = (ev_date - today.date()).days
    if diff == 0:
        return "bugün"
    if diff == 1:
        return "yarın"
    if diff == 2:
        return "ertesi gün"
    return ev_date.strftime("%d.%m.%Y")


def _shift_hhmm(hhmm: str, delta_hours: int) -> str:
    h, m = map(int, hhmm.split(":"))
    return f"{(h + delta_hours) % 24:02d}:{m:02d}"


class CalendarAssistant:
    """Türkçe sesli ve yazılı akıllı takvim asistanı."""

    def __init__(
        self,
        repository: EventRepository,
        nlu: NLUPipeline,
        clock: SwitchableClock,
        scheduler: CalendarScheduler,
        stt: Optional[STTProvider] = None,
        tts: Optional[TTSProvider] = None,
    ) -> None:
        self.repository = repository
        self.nlu = nlu
        self.clock = clock
        self.scheduler = scheduler
        self.stt: STTProvider = stt or TextFallbackSTT()
        self.tts: TTSProvider = tts or ConsoleTTS()
        self._pending: Optional[dict[str, Any]] = None

    def _speak_if_requested(self, text: str, speak: bool) -> None:
        if speak:
            self.tts.speak(text)

    def handle_voice(self, speak: bool = True) -> AssistantResponse:
        """Mikrofondan (veya fallback metinden) komut alıp işler."""
        stt_res = self.stt.listen()
        if not stt_res.text:
            msg = "Sesli komut algılanamadı. İsterseniz metin olarak yazabilirsiniz."
            self._speak_if_requested(msg, speak)
            return AssistantResponse(reply_text=msg, intent="unknown", action="empty_input", success=False)
        return self.handle_text(stt_res.text, speak=speak)

    def handle_text(self, text: str, speak: bool = True) -> AssistantResponse:
        """Kullanıcının metin komutunu ayrıştırır, çalıştırır ve sesli/görsel yanıt döndürür."""
        raw = text.strip()
        if not raw:
            msg = "Boş bir komut girdiniz. Örneğin 'Yarın 14 15 arası toplantı ekle' diyebilirsiniz."
            self._speak_if_requested(msg, speak)
            return AssistantResponse(reply_text=msg, intent="unknown", action="empty_input", success=False)

        now = self.clock.now()
        if self._pending is not None:
            resp = self._handle_clarification_reply(raw, now)
            self._speak_if_requested(resp.reply_text, speak)
            return resp

        parsed = self.nlu.parse(raw, reference_now=now)
        resp = self._dispatch_parsed(parsed, now)
        self._speak_if_requested(resp.reply_text, speak)
        return resp

    def _dispatch_parsed(self, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        if parsed.needs_clarification and (
            parsed.clarification_reason == "low_confidence_intent"
            or parsed.intent in {"add_event_with_reminder", "add_event"}
        ):
            self._pending = {"type": parsed.clarification_reason, "parsed": parsed}
            return AssistantResponse(
                reply_text=parsed.clarification_question or "Komutu biraz daha netleştirir misin?",
                intent=parsed.intent,
                action="clarification_needed",
                success=False,
                needs_clarification=True,
                clarification_options=list(parsed.clarification_options),
                parsed=parsed,
            )

        if parsed.intent in {"add_event_with_reminder", "add_event"}:
            return self._execute_add(parsed, now)
        if parsed.intent == "morning_briefing":
            return self._execute_morning_briefing(parsed, now)
        if parsed.intent == "list_events":
            return self._execute_list_events(parsed, now)
        if parsed.intent == "delete_event":
            return self._execute_delete_event(parsed, now)
        if parsed.intent == "update_event":
            return self._execute_update_event(parsed, now)

        msg = "Ne yapmak istediğini tam anlayamadım. Etkinlik ekleme, listeleme, güncelleme veya silme komutu verebilirsin."
        return AssistantResponse(reply_text=msg, intent=parsed.intent, action="unhandled", success=False, parsed=parsed)

    def _handle_clarification_reply(self, reply: str, now: datetime) -> AssistantResponse:
        pending = self._pending
        assert pending is not None
        low = turkish_lower(reply)

        if re.search(r"\b(?:vazgeç|iptal\s*et|iptal|boşver)\b", low):
            self._pending = None
            return AssistantResponse(
                reply_text="Tamam, işlemi iptal ettim.",
                intent="cancelled",
                action="clarification_cancelled",
                success=True,
            )

        pending_type = pending["type"]

        if pending_type == "am_pm_ambiguity":
            parsed: ParsedCommand = pending["parsed"]
            if re.search(r"\b(?:sabah\w*|öğleden\s+önce|am)\b", low):
                # 12:00..23:59 aralığındaysa sabah 00..11'e çek
                if parsed.start_time and int(parsed.start_time[:2]) >= 12:
                    parsed.start_time = _shift_hhmm(parsed.start_time, -12)
                    if parsed.end_time and int(parsed.end_time[:2]) >= 12:
                        parsed.end_time = _shift_hhmm(parsed.end_time, -12)
                    if parsed.reminder_time and int(parsed.reminder_time[:2]) >= 12:
                        parsed.reminder_time = _shift_hhmm(parsed.reminder_time, -12)
                parsed.needs_clarification = False
                self._pending = None
                return self._execute_add(parsed, now)

            if re.search(r"\b(?:akşam\w*|öğleden\s+sonra|gece\w*|pm)\b", low):
                if parsed.start_time and int(parsed.start_time[:2]) < 12:
                    parsed.start_time = _shift_hhmm(parsed.start_time, 12)
                if parsed.end_time and int(parsed.end_time[:2]) < 12:
                    parsed.end_time = _shift_hhmm(parsed.end_time, 12)
                if parsed.reminder_time and int(parsed.reminder_time[:2]) < 12:
                    parsed.reminder_time = _shift_hhmm(parsed.reminder_time, 12)
                elif parsed.reminder_offset_minutes and parsed.start_time and parsed.target_date:
                    s_dt = datetime.strptime(f"{parsed.target_date} {parsed.start_time}", "%Y-%m-%d %H:%M")
                    parsed.reminder_time = (s_dt - timedelta(minutes=parsed.reminder_offset_minutes)).strftime("%H:%M")
                parsed.needs_clarification = False
                self._pending = None
                return self._execute_add(parsed, now)

            return AssistantResponse(
                reply_text="Lütfen 'sabah' ya da 'akşam' olarak yanıt verin (veya 'iptal' yazın).",
                intent=parsed.intent,
                action="clarification_needed",
                success=False,
                needs_clarification=True,
                clarification_options=["sabah", "akşam"],
                parsed=parsed,
            )

        if pending_type == "missing_start_time":
            parsed = pending["parsed"]
            t_res = parse_time_and_slots(reply, reference_now=now)
            if t_res.start_time is None:
                return AssistantResponse(
                    reply_text="Saat bilgisini anlayamadım. Örneğin 'saat 15:00' veya '19 20 arası' yazabilirsin.",
                    intent=parsed.intent,
                    action="clarification_needed",
                    success=False,
                    needs_clarification=True,
                    parsed=parsed,
                )
            parsed.start_time = t_res.start_time
            parsed.end_time = t_res.end_time or parsed.end_time
            if parsed.reminder_offset_minutes and parsed.target_date:
                s_dt = datetime.strptime(f"{parsed.target_date} {parsed.start_time}", "%Y-%m-%d %H:%M")
                parsed.reminder_time = (s_dt - timedelta(minutes=parsed.reminder_offset_minutes)).strftime("%H:%M")
            parsed.needs_clarification = t_res.needs_clarification
            parsed.clarification_reason = t_res.clarification_reason
            parsed.clarification_question = t_res.clarification_question
            parsed.clarification_options = t_res.clarification_options
            self._pending = None
            return self._dispatch_parsed(parsed, now)

        if pending_type == "missing_title":
            parsed = pending["parsed"]
            parsed.title = turkish_title(reply)
            parsed.needs_clarification = False
            self._pending = None
            return self._execute_add(parsed, now)

        if pending_type in {"reminder_after_start", "invalid_reminder_offset"}:
            parsed = pending["parsed"]
            t_res = parse_time_and_slots(f"{reply} hatırlat", reference_now=now)
            if t_res.reminder_offset_minutes and parsed.start_time and parsed.target_date:
                s_dt = datetime.strptime(f"{parsed.target_date} {parsed.start_time}", "%Y-%m-%d %H:%M")
                parsed.reminder_offset_minutes = t_res.reminder_offset_minutes
                parsed.reminder_time = (s_dt - timedelta(minutes=t_res.reminder_offset_minutes)).strftime("%H:%M")
            elif t_res.reminder_time:
                parsed.reminder_time = t_res.reminder_time
            else:
                return AssistantResponse(
                    reply_text="Hatırlatma saatini anlayamadım. Örneğin '18:30' veya 'yarım saat önce' diyebilirsin.",
                    intent=parsed.intent,
                    action="clarification_needed",
                    success=False,
                    needs_clarification=True,
                    parsed=parsed,
                )
            parsed.needs_clarification = False
            self._pending = None
            return self._execute_add(parsed, now)

        if pending_type in {"choose_event_delete", "choose_event_update"}:
            candidates: list[CalendarEvent] = pending["candidates"]
            m = re.search(r"\b(\d+)\b", reply)
            if not m:
                return AssistantResponse(
                    reply_text=f"Lütfen 1 ile {len(candidates)} arasında bir numara seçin.",
                    intent=pending["intent"],
                    action="clarification_needed",
                    success=False,
                    needs_clarification=True,
                )
            idx = int(m.group(1)) - 1
            if not (0 <= idx < len(candidates)):
                return AssistantResponse(
                    reply_text=f"Geçersiz numara. 1 ile {len(candidates)} arasında bir numara seçin.",
                    intent=pending["intent"],
                    action="clarification_needed",
                    success=False,
                    needs_clarification=True,
                )
            chosen = candidates[idx]
            self._pending = None
            if pending_type == "choose_event_delete":
                self.repository.delete_event(chosen.id, now=now)
                msg = f"Tamam, {_day_label(chosen.event_date, now)} saat {format_time_turkish_locative(chosen.start_time)} olan {chosen.title} etkinliğini takvimden sildim."
                return AssistantResponse(reply_text=msg, intent="delete_event", action="event_deleted", event=chosen)
            parsed = pending["parsed"]
            return self._apply_event_update(chosen, parsed, now)

        if pending_type == "low_confidence_intent":
            parsed = pending["parsed"]
            self._pending = None
            if re.search(r"\b(?:evet|doğru|aynen|tamam|onay)\b", low):
                parsed.needs_clarification = False
                return self._dispatch_parsed(parsed, now)
            return AssistantResponse(
                reply_text="Anladım, komutu daha açık yazar veya söyler misin?",
                intent="cancelled",
                action="clarification_cancelled",
                success=False,
            )

        self._pending = None
        return self.handle_text(reply, speak=False)

    def _execute_add(self, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        event_date = parsed.target_date or now.strftime("%Y-%m-%d")
        start_time = parsed.start_time or "09:00"
        title = parsed.title or "Etkinlik"

        reminder_time = parsed.reminder_time
        reminder_offset = parsed.reminder_offset_minutes
        if parsed.intent == "add_event_with_reminder" and reminder_time is None and reminder_offset is None:
            default_mins = int(self.repository.get_setting("default_reminder_minutes", "30"))
            reminder_offset = default_mins

        conflicts = self.repository.find_conflicts(event_date, start_time, parsed.end_time)
        saved = self.repository.add_event(
            title=title,
            event_date=event_date,
            start_time=start_time,
            end_time=parsed.end_time,
            reminder_time=reminder_time,
            reminder_offset_minutes=reminder_offset,
            now=now,
        )

        day_lbl = _day_label(saved.event_date, now)
        if saved.end_time:
            time_desc = f"saat {saved.start_time.replace(':', '.')} ile {saved.end_time.replace(':', '.')} arası"
        else:
            time_desc = f"saat {format_time_turkish_locative(saved.start_time)}"

        if saved.reminder_time:
            rem_desc = f" ve saat {format_time_turkish_locative(saved.reminder_time)} hatırlatma kurdum"
        else:
            rem_desc = ""

        msg = f"Tamam, {day_lbl} {time_desc} {saved.title} etkinliğini ekledim{rem_desc}."
        if conflicts:
            conflict_names = ", ".join(f"{c.title} ({c.start_time})" for c in conflicts)
            msg += f" Dikkat: Aynı saatlerde takvimde şu etkinliklerle çakışma var: {conflict_names}."

        return AssistantResponse(
            reply_text=msg,
            intent=parsed.intent,
            action="event_added",
            success=True,
            event=saved,
            conflicts=conflicts,
            parsed=parsed,
        )

    def _execute_morning_briefing(self, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        target_str = parsed.target_date or now.strftime("%Y-%m-%d")
        target_date = datetime.strptime(target_str, "%Y-%m-%d").date()
        events = self.repository.list_events_by_date(target_str)
        summary = build_briefing_text(events, target_date=target_date, today=now.date())
        return AssistantResponse(
            reply_text=summary,
            intent="morning_briefing",
            action="briefing_spoken",
            success=True,
            events=events,
            parsed=parsed,
        )

    def _execute_list_events(self, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        target_str = parsed.target_date or now.strftime("%Y-%m-%d")
        events = self.repository.list_events_by_date(target_str)
        day_lbl = _day_label(target_str, now).capitalize()

        if not events:
            msg = f"{day_lbl} için takviminde kayıtlı etkinlik bulunmuyor."
            return AssistantResponse(reply_text=msg, intent="list_events", action="events_listed", events=[], parsed=parsed)

        lines = []
        for idx, ev in enumerate(events, start=1):
            span = f"{ev.start_time}-{ev.end_time}" if ev.end_time else ev.start_time
            rem_info = f" (hatırlatma: {ev.reminder_time})" if ev.reminder_time else ""
            lines.append(f"{idx}. {span} {ev.title}{rem_info}")

        msg = f"{day_lbl} takviminde {len(events)} etkinlik var: " + "; ".join(lines) + "."
        return AssistantResponse(
            reply_text=msg,
            intent="list_events",
            action="events_listed",
            success=True,
            events=events,
            parsed=parsed,
        )

    def _execute_delete_event(self, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        target_str = parsed.target_date if ("yarın" in parsed.normalized_text or parsed.day_offset > 0) else None
        matches = self.repository.search_events(
            query=parsed.title,
            event_date=target_str,
            start_time=parsed.start_time,
        )
        if not matches and parsed.title:
            matches = self.repository.search_events(query=parsed.title)

        if not matches:
            msg = "Silmek istediğiniz etkinliği takvimde bulamadım."
            return AssistantResponse(
                reply_text=msg,
                intent="delete_event",
                action="event_not_found",
                success=False,
                parsed=parsed,
            )

        if len(matches) > 1:
            options = [f"{i + 1}) {e.event_date} {e.start_time} {e.title}" for i, e in enumerate(matches[:5])]
            self._pending = {
                "type": "choose_event_delete",
                "candidates": matches[:5],
                "intent": "delete_event",
            }
            msg = "Birden fazla eşleşen etkinlik buldum. Hangisini sileyim? " + " | ".join(options)
            return AssistantResponse(
                reply_text=msg,
                intent="delete_event",
                action="clarification_needed",
                success=False,
                needs_clarification=True,
                events=matches[:5],
                parsed=parsed,
            )

        target = matches[0]
        self.repository.delete_event(target.id, now=now)
        day_lbl = _day_label(target.event_date, now)
        msg = f"Tamam, {day_lbl} saat {format_time_turkish_locative(target.start_time)} olan {target.title} etkinliğini takvimden sildim."
        return AssistantResponse(
            reply_text=msg,
            intent="delete_event",
            action="event_deleted",
            success=True,
            event=target,
            parsed=parsed,
        )

    def _execute_update_event(self, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        target_str = parsed.target_date if ("yarın" in parsed.normalized_text or parsed.day_offset > 0) else None
        matches = self.repository.search_events(query=parsed.title, event_date=target_str)
        if not matches and parsed.title:
            matches = self.repository.search_events(query=parsed.title)

        if not matches:
            msg = "Güncellemek istediğiniz etkinliği takvimde bulamadım."
            return AssistantResponse(
                reply_text=msg,
                intent="update_event",
                action="event_not_found",
                success=False,
                parsed=parsed,
            )

        if len(matches) > 1:
            options = [f"{i + 1}) {e.event_date} {e.start_time} {e.title}" for i, e in enumerate(matches[:5])]
            self._pending = {
                "type": "choose_event_update",
                "candidates": matches[:5],
                "parsed": parsed,
                "intent": "update_event",
            }
            msg = "Birden fazla eşleşen etkinlik buldum. Hangisini güncelleyeyim? " + " | ".join(options)
            return AssistantResponse(
                reply_text=msg,
                intent="update_event",
                action="clarification_needed",
                success=False,
                needs_clarification=True,
                events=matches[:5],
                parsed=parsed,
            )

        return self._apply_event_update(matches[0], parsed, now)

    def _apply_event_update(self, target: CalendarEvent, parsed: ParsedCommand, now: datetime) -> AssistantResponse:
        new_start = parsed.new_start_time or parsed.start_time
        new_end = parsed.new_end_time or parsed.end_time
        if new_start is None and parsed.day_offset == 0:
            msg = "Yeni saat veya tarih bilgisini anlayamadım. Örneğin 'saat 16:00'ya al' diyebilirsiniz."
            return AssistantResponse(
                reply_text=msg,
                intent="update_event",
                action="missing_update_fields",
                success=False,
                parsed=parsed,
            )

        update_fields: dict[str, Any] = {}
        if new_start:
            update_fields["start_time"] = new_start
        if new_end is not None:
            update_fields["end_time"] = new_end
        if parsed.day_offset > 0 and parsed.target_date:
            update_fields["event_date"] = parsed.target_date
        if parsed.reminder_time:
            update_fields["reminder_time"] = parsed.reminder_time
        if parsed.reminder_offset_minutes:
            update_fields["reminder_offset_minutes"] = parsed.reminder_offset_minutes

        check_date = str(update_fields.get("event_date", target.event_date))
        check_start = str(update_fields.get("start_time", target.start_time))
        check_end = update_fields.get("end_time", target.end_time)
        conflicts = self.repository.find_conflicts(check_date, check_start, check_end, exclude_event_id=target.id)

        updated = self.repository.update_event(target.id, now=now, **update_fields)
        assert updated is not None
        day_lbl = _day_label(updated.event_date, now)
        msg = (
            f"Tamam, {updated.title} etkinliğini {day_lbl} "
            f"saat {format_time_turkish_locative(updated.start_time)} güncelledim."
        )
        if conflicts:
            conflict_names = ", ".join(f"{c.title} ({c.start_time})" for c in conflicts)
            msg += f" Dikkat: Çakışan etkinlikler var: {conflict_names}."

        return AssistantResponse(
            reply_text=msg,
            intent="update_event",
            action="event_updated",
            success=True,
            event=updated,
            conflicts=conflicts,
            parsed=parsed,
        )
