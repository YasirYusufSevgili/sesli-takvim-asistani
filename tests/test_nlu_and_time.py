"""Türkçe NLU, normalizasyon, saat ayrıştırma ve model eğitimi testleri."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from nlu.model import TurkishIntentClassifier
from nlu.normalizer import format_time_turkish_locative, replace_number_words, turkish_lower
from nlu.pipeline import NLUPipeline
from nlu.time_parser import parse_time_and_slots
from nlu.train import train_and_evaluate


class TestTurkishNormalizerAndTimeParser(unittest.TestCase):
    def setUp(self) -> None:
        self.ref_afternoon = datetime(2026, 11, 30, 14, 0, 0)
        self.ref_morning = datetime(2026, 11, 30, 10, 0, 0)

    def test_turkish_lower_and_number_words(self) -> None:
        self.assertEqual(turkish_lower("İSTANBUL IĞDIR"), "istanbul ığdır")
        self.assertEqual(replace_number_words("yedi de hatırlat"), "7 de hatırlat")
        self.assertEqual(replace_number_words("on dörtte toplantı"), "14'te toplantı")
        self.assertEqual(replace_number_words("dokuz buçukta ders"), "9 buçukta ders")
        self.assertEqual(replace_number_words("bir saat önce uyar"), "1 saat önce uyar")

    def test_turkish_locative_formatting(self) -> None:
        self.assertEqual(format_time_turkish_locative("20:00"), "20.00'de")
        self.assertEqual(format_time_turkish_locative("14:00"), "14.00'te")
        self.assertEqual(format_time_turkish_locative("19:30"), "19.30'da")

    def test_contextual_evening_match_with_reminder(self) -> None:
        res = parse_time_and_slots(
            "Takvim saat 8 9 arası maçım var 7 de bana hatırlat",
            reference_now=self.ref_afternoon,
        )
        self.assertEqual(res.day_offset, 0)
        self.assertEqual(res.target_date, "2026-11-30")
        self.assertEqual(res.start_time, "20:00")
        self.assertEqual(res.end_time, "21:00")
        self.assertEqual(res.reminder_time, "19:00")
        self.assertFalse(res.needs_clarification)

    def test_tomorrow_range_with_relative_reminder(self) -> None:
        res = parse_time_and_slots(
            "Yarın 14 15 arası proje toplantısı ekle yarım saat önce uyar",
            reference_now=self.ref_afternoon,
        )
        self.assertEqual(res.day_offset, 1)
        self.assertEqual(res.target_date, "2026-12-01")
        self.assertEqual(res.start_time, "14:00")
        self.assertEqual(res.end_time, "15:00")
        self.assertEqual(res.reminder_time, "13:30")
        self.assertEqual(res.reminder_offset_minutes, 30)
        self.assertFalse(res.needs_clarification)

    def test_various_turkish_time_formats(self) -> None:
        r1 = parse_time_and_slots("Akşam 20.00-21.00 halı saha bir saat önce hatırlat", self.ref_morning)
        self.assertEqual((r1.start_time, r1.end_time, r1.reminder_time), ("20:00", "21:00", "19:00"))

        r2 = parse_time_and_slots("Yarın sabah 9 buçukta doktor randevusu 15 dakika önce uyar", self.ref_morning)
        self.assertEqual((r2.start_time, r2.reminder_time), ("09:30", "09:15"))

        r3 = parse_time_and_slots("Bugün öğleden sonra 4 çeyrek geçe toplantı", self.ref_morning)
        self.assertEqual(r3.start_time, "16:15")

        r4 = parse_time_and_slots("Yarın sabah 8'e çeyrek kala koşu", self.ref_morning)
        self.assertEqual(r4.start_time, "07:45")

    def test_ambiguity_and_contradiction_detection(self) -> None:
        ambig = parse_time_and_slots("Yarın 8 9 arası toplantım var", self.ref_morning)
        self.assertTrue(ambig.needs_clarification)
        self.assertEqual(ambig.clarification_reason, "am_pm_ambiguity")

        bad_rem = parse_time_and_slots("Bugün saat 15.00'te maçım var 16.00'da hatırlat", self.ref_morning)
        self.assertTrue(bad_rem.needs_clarification)
        self.assertEqual(bad_rem.clarification_reason, "reminder_after_start")

        bad_range = parse_time_and_slots("Bugün 18.00-17.00 arası toplantı ekle", self.ref_morning)
        self.assertTrue(bad_range.needs_clarification)
        self.assertEqual(bad_range.clarification_reason, "invalid_time_range")

    def test_diacritic_free_relative_future_and_start_end_keywords(self) -> None:
        r_ascii = parse_time_and_slots(
            "yarin aksam 8 9 arasi mac var 7 de hatirlat",
            reference_now=self.ref_morning,
        )
        self.assertEqual(r_ascii.day_offset, 1)
        self.assertEqual(r_ascii.start_time, "20:00")
        self.assertEqual(r_ascii.end_time, "21:00")
        self.assertEqual(r_ascii.reminder_time, "19:00")

        r_rel = parse_time_and_slots(
            "2 saat sonra ilacimi hatirlat",
            reference_now=self.ref_afternoon,
        )
        self.assertEqual(r_rel.day_offset, 0)
        self.assertEqual(r_rel.start_time, "16:00")
        self.assertEqual(r_rel.reminder_time, "16:00")

        r_se = parse_time_and_slots(
            "Başlangıç 20 bitiş 21 maç",
            reference_now=self.ref_afternoon,
        )
        self.assertEqual(r_se.start_time, "20:00")
        self.assertEqual(r_se.end_time, "21:00")


class TestModelTrainingAndPipeline(unittest.TestCase):
    def test_train_save_load_and_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            model_path = Path(tmp) / "intent_model.json"
            metrics_path = Path(tmp) / "metrics.json"
            model, report = train_and_evaluate(
                dataset_path="dataset/calendar_commands.jsonl",
                model_output=model_path,
                metrics_output=metrics_path,
                strict_min_accuracy=0.85,
                verbose=False,
            )
            self.assertGreaterEqual(report["val_metrics"]["accuracy"], 0.85)
            self.assertTrue(model_path.exists())
            self.assertTrue(metrics_path.exists())

            reloaded = TurkishIntentClassifier.load(model_path)
            p1, c1, _ = model.predict("Bugünkü programımı söyle")
            p2, c2, _ = reloaded.predict("Bugünkü programımı söyle")
            self.assertEqual(p1, p2)
            self.assertAlmostEqual(c1, c2, places=4)

            pipeline = NLUPipeline(model_path=model_path, auto_train_if_missing=False)
            parsed = pipeline.parse(
                "Takvim saat 8 9 arası maçım var 7 de bana hatırlat",
                reference_now=datetime(2026, 11, 30, 14, 0, 0),
            )
            self.assertEqual(parsed.intent, "add_event_with_reminder")
            self.assertEqual(parsed.title, "Maç")
            self.assertEqual(parsed.start_time, "20:00")
            self.assertEqual(parsed.end_time, "21:00")
            self.assertEqual(parsed.reminder_time, "19:00")
            self.assertEqual(parsed.predicted_category, "Spor")

            p_pred = pipeline.parse("Başlangıç 20 bitiş 21 maç", reference_now=datetime(2026, 11, 30, 14, 0, 0))
            self.assertEqual(p_pred.title, "Maç")
            self.assertEqual(p_pred.predicted_category, "Spor")
            self.assertEqual(p_pred.suggested_reminder_time, "19:00")

            p_partial = pipeline.parse("Yarın doktor randevusu ekle", reference_now=datetime(2026, 11, 30, 14, 0, 0))
            self.assertEqual(p_partial.predicted_category, "Sağlık")
            self.assertTrue(len(p_partial.suggested_completions) > 0)


if __name__ == "__main__":
    unittest.main()
