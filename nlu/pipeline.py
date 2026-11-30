"""Niyet sınıflandırıcısı ile zaman/alan ayrıştırıcıyı birleştiren NLU hattı."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from nlu.model import TurkishIntentClassifier
from nlu.normalizer import canonicalize_turkish_keywords, normalize_text
from nlu.predictor import predict_event_details
from nlu.schemas import ParsedCommand
from nlu.time_parser import extract_event_title, parse_time_and_slots


class NLUPipeline:
    """Türkçe sesli/yazılı komutları yapılandırılmış takvim komutlarına dönüştürür."""

    def __init__(
        self,
        model_path: str | Path = "artifacts/intent_model.json",
        dataset_path: str | Path = "dataset/calendar_commands.jsonl",
        auto_train_if_missing: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        self.dataset_path = Path(dataset_path)
        self.model: Optional[TurkishIntentClassifier] = None

        if self.model_path.exists():
            self.model = TurkishIntentClassifier.load(self.model_path)
        elif auto_train_if_missing and self.dataset_path.exists():
            from nlu.train import train_and_evaluate

            self.model, _ = train_and_evaluate(
                dataset_path=self.dataset_path,
                model_output=self.model_path,
                metrics_output=self.model_path.parent / "metrics.json",
                verbose=False,
            )

    def _apply_intent_guardrails(
        self,
        norm_text: str,
        predicted_intent: str,
        confidence: float,
        has_reminder_cue: bool,
        reminder_time: Optional[str],
        reminder_offset: Optional[int],
    ) -> str:
        """ML tahminini kesin dil kurallarıyla tutarlı hale getirir."""
        has_reminder = has_reminder_cue and (reminder_time is not None or reminder_offset is not None)

        if predicted_intent == "add_event" and has_reminder:
            return "add_event_with_reminder"
        if predicted_intent == "add_event_with_reminder" and not has_reminder_cue and reminder_time is None and reminder_offset is None:
            return "add_event"

        # Çok net sabah brifingi ifadeleri için koruma
        if re.search(r"\b(?:sabah\s+brifing\w*|gün\s+başlangıcı|programımı\s+(?:söyle|oku|özetle)|güne\s+başlarken)\b", norm_text):
            if predicted_intent not in {"morning_briefing", "list_events"} or confidence < 0.7:
                return "morning_briefing"

        return predicted_intent

    def parse(self, text: str, reference_now: Optional[datetime] = None) -> ParsedCommand:
        """Ham Türkçe komutu ayrıştırıp `ParsedCommand` döndürür."""
        raw_text = text.strip()
        norm_text = canonicalize_turkish_keywords(raw_text)

        if self.model is not None and self.model.is_trained:
            pred_intent, confidence, scores = self.model.predict(raw_text)
            top_intents = self.model.predict_top_k(raw_text, k=3)
        else:
            pred_intent, confidence, scores = self._heuristic_fallback(norm_text)
            top_intents = [(pred_intent, confidence)]

        time_res = parse_time_and_slots(raw_text, reference_now=reference_now, intent_hint=pred_intent)
        final_intent = self._apply_intent_guardrails(
            norm_text=norm_text,
            predicted_intent=pred_intent,
            confidence=confidence,
            has_reminder_cue=time_res.has_reminder_cue,
            reminder_time=time_res.reminder_time,
            reminder_offset=time_res.reminder_offset_minutes,
        )

        title: Optional[str] = None
        if final_intent in {"add_event_with_reminder", "add_event", "delete_event", "update_event"}:
            title = extract_event_title(time_res.cleaned_event_text)

        needs_clarification = time_res.needs_clarification
        clarification_reason = time_res.clarification_reason
        clarification_question = time_res.clarification_question
        clarification_options = list(time_res.clarification_options)

        # Düşük güven veya eksik bilgi kontrolü
        if not needs_clarification and confidence < 0.45 and final_intent == pred_intent:
            needs_clarification = True
            clarification_reason = "low_confidence_intent"
            intent_labels_tr = {
                "add_event_with_reminder": "hatırlatmalı etkinlik eklemek",
                "add_event": "etkinlik eklemek",
                "morning_briefing": "günlük program özetini dinlemek",
                "list_events": "etkinlikleri listelemek",
                "delete_event": "bir etkinliği silmek",
                "update_event": "bir etkinliği güncellemek",
            }
            guess_desc = intent_labels_tr.get(final_intent, final_intent)
            clarification_question = f"Tahminimce {guess_desc} istiyorsun. Doğru mu anladım?"
            clarification_options = ["Evet", "Hayır"]

        if not needs_clarification and final_intent in {"add_event_with_reminder", "add_event"}:
            if time_res.start_time is None:
                needs_clarification = True
                clarification_reason = "missing_start_time"
                clarification_question = "Etkinliğin saat kaçta başlayacağını belirtir misin?"
            elif not title:
                needs_clarification = True
                clarification_reason = "missing_title"
                clarification_question = "Bu etkinliği takvime hangi başlıkla kaydedeyim?"

        prediction = predict_event_details(
            intent=final_intent,
            title=title,
            raw_text=raw_text,
            target_date=time_res.target_date,
            start_time=time_res.start_time,
            end_time=time_res.end_time,
            reminder_time=time_res.reminder_time,
            top_intents=top_intents,
        )

        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=norm_text,
            intent=final_intent,
            confidence=confidence,
            intent_scores=scores,
            title=title,
            day_offset=time_res.day_offset,
            target_date=time_res.target_date,
            start_time=time_res.start_time,
            end_time=time_res.end_time,
            reminder_time=time_res.reminder_time,
            reminder_offset_minutes=time_res.reminder_offset_minutes,
            new_start_time=time_res.new_start_time,
            new_end_time=time_res.new_end_time,
            needs_clarification=needs_clarification,
            clarification_reason=clarification_reason,
            clarification_question=clarification_question,
            clarification_options=clarification_options,
            resolution_notes=list(time_res.resolution_notes),
            top_intents=top_intents,
            predicted_category=prediction.category,
            suggested_end_time=prediction.suggested_end_time,
            suggested_reminder_time=prediction.suggested_reminder_time,
            suggested_completions=prediction.suggested_completions,
        )

    @staticmethod
    def _heuristic_fallback(norm_text: str) -> tuple[str, float, dict[str, float]]:
        """Model dosyası yoksa devreye giren yedek kural tabanlı sınıflandırıcı."""
        if re.search(r"\b(?:sil|iptal|kaldır)\b", norm_text):
            intent = "delete_event"
        elif re.search(r"\b(?:güncelle|değiştir|ertele|taşı|çek)\b", norm_text):
            intent = "update_event"
        elif re.search(r"\b(?:brifing|programımı\s+(?:söyle|oku|özetle))\b", norm_text):
            intent = "morning_briefing"
        elif re.search(r"\b(?:listele|göster|neler\s+var|hangi\s+etkinlik)\b", norm_text):
            intent = "list_events"
        elif re.search(r"\b(?:hatırlat|uyar|haber\s+ver)\b", norm_text):
            intent = "add_event_with_reminder"
        else:
            intent = "add_event"
        return intent, 0.75, {intent: 0.75}
