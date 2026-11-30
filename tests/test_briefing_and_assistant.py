"""Sabah brifingi, uçtan uca asistan akışları ve Web API testleri."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from app.assistant import CalendarAssistant
from app.cli import AppContext
from app.config import AppConfig
from app.web import handle_web_get, handle_web_post
from nlu.pipeline import NLUPipeline
from nlu.train import train_and_evaluate
from scheduler.clock import SwitchableClock
from scheduler.service import CalendarScheduler, build_briefing_text
from storage.repository import EventRepository
from tts.speaker import ConsoleTTS


class TestBriefingAssistantAndWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._model_dir = tempfile.TemporaryDirectory()
        cls.model_path = Path(cls._model_dir.name) / "intent_model.json"
        train_and_evaluate(
            dataset_path="dataset/calendar_commands.jsonl",
            model_output=cls.model_path,
            metrics_output=Path(cls._model_dir.name) / "metrics.json",
            verbose=False,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._model_dir.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "assistant.db"
        self.repo = EventRepository(db_path=self.db_path)
        self.tts = ConsoleTTS(echo=False)
        self.clock = SwitchableClock(tz_name="Europe/Istanbul")
        self.clock.enable_simulation(datetime(2026, 11, 30, 7, 55, 0))
        self.nlu = NLUPipeline(model_path=self.model_path, auto_train_if_missing=False)
        self.scheduler = CalendarScheduler(repository=self.repo, speak_fn=self.tts.speak, clock=self.clock)
        self.assistant = CalendarAssistant(
            repository=self.repo,
            nlu=self.nlu,
            clock=self.clock,
            scheduler=self.scheduler,
            tts=self.tts,
        )

    def tearDown(self) -> None:
        self.scheduler.stop()
        self._tmp.cleanup()

    def test_morning_briefing_chronological_and_empty_day(self) -> None:
        # Boş gün mesajı
        empty_msg = build_briefing_text([], datetime(2026, 11, 30).date(), datetime(2026, 11, 30).date())
        self.assertIn("kayıtlı bir etkinlik bulunmuyor", empty_msg)

        # Etkinlikler ekle (ters sırada eklenip kronolojik okunduğunu doğrula)
        self.repo.add_event("Maç", "2026-11-30", "20:00", "21:00")
        self.repo.add_event("Doktor Randevusu", "2026-11-30", "09:30")

        # 07:55'te brifing tetiklenmemeli
        self.assertEqual(len(self.scheduler.tick()), 0)

        # 08:00'da sabah brifingi kronolojik sırada seslendirilmeli
        self.clock.enable_simulation(datetime(2026, 11, 30, 8, 0, 0))
        notifs = self.scheduler.tick()
        self.assertEqual(len(notifs), 1)
        self.assertEqual(notifs[0].kind, "briefing")
        msg = notifs[0].message
        self.assertIn("2 etkinlik var", msg)
        self.assertLess(msg.index("Doktor Randevusu"), msg.index("Maç"))

        # Aynı gün ikinci tick'te tekrar okunmamalı
        self.clock.advance(minutes=10)
        self.assertEqual(len(self.scheduler.tick()), 0)

    def test_end_to_end_assistant_flows(self) -> None:
        self.clock.enable_simulation(datetime(2026, 11, 30, 14, 0, 0))

        # 1. Sesli komutla hatırlatmalı etkinlik ekleme
        r1 = self.assistant.handle_text("Takvim saat 8 9 arası maçım var 7 de bana hatırlat")
        self.assertTrue(r1.success)
        assert r1.event is not None
        self.assertEqual(r1.event.start_time, "20:00")
        self.assertEqual(r1.event.end_time, "21:00")
        self.assertEqual(r1.event.reminder_time, "19:00")

        # 2. Çakışma uyarısı
        r_conf = self.assistant.handle_text("Bugün akşam 20.30'da telefon görüşmesi ekle")
        self.assertTrue(r_conf.success)
        self.assertEqual(len(r_conf.conflicts), 1)
        self.assertIn("çakışma", r_conf.reply_text.lower())

        # 3. Belirsizlik durumunda kullanıcıya sorma ve teyit alma
        r_ambig = self.assistant.handle_text("Yarın saat 8'de doktor randevusu ekle")
        self.assertTrue(r_ambig.needs_clarification)
        r_clar = self.assistant.handle_text("akşam")
        self.assertTrue(r_clar.success)
        assert r_clar.event is not None
        self.assertEqual(r_clar.event.start_time, "20:00")

        # 4. Program özeti ve listeleme
        r_brief = self.assistant.handle_text("Bugünkü programımı söyle")
        self.assertEqual(r_brief.intent, "morning_briefing")
        self.assertIn("Maç", r_brief.reply_text)

        r_list = self.assistant.handle_text("Yarınki etkinlikleri göster")
        self.assertEqual(r_list.intent, "list_events")
        self.assertIn("Doktor Randevusu", r_list.reply_text)

        # 5. Güncelleme ve silme
        r_upd = self.assistant.handle_text("Maçı akşam 21.30'a al")
        self.assertTrue(r_upd.success)
        assert r_upd.event is not None
        self.assertEqual(r_upd.event.start_time, "21:30")

        r_del = self.assistant.handle_text("Telefon görüşmesi etkinliğini sil")
        self.assertTrue(r_del.success)

    def test_web_ui_http_endpoints(self) -> None:
        cfg = AppConfig(
            db_path=str(Path(self._tmp.name) / "web.db"),
            model_path=str(self.model_path),
            tts_provider="console",
            stt_provider="text",
        )
        ctx = AppContext(cfg)
        ctx.clock.enable_simulation(datetime(2026, 11, 30, 14, 0, 0))
        ctx.repository.record_briefing("2026-11-30", "2026-11-30T08:00:00", "Okundu")

        status_html, ctype_html, body_html = handle_web_get(ctx, "/")
        self.assertEqual(status_html, 200)
        self.assertIn("text/html", ctype_html)
        self.assertIn("Türkçe Akıllı Takvim", body_html.decode("utf-8"))

        status_cmd, payload = handle_web_post(
            ctx,
            "/api/command",
            {"text": "Takvim saat 8 9 arası maçım var 7 de bana hatırlat"},
        )
        self.assertEqual(status_cmd, 200)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["event"]["reminder_time"], "19:00")

        status_sim, sim_payload = handle_web_post(
            ctx,
            "/api/clock/simulate",
            {"datetime": "2026-11-30T19:00"},
        )
        self.assertEqual(status_sim, 200)
        self.assertEqual(len(sim_payload["notifications"]), 1)
        self.assertIn("20.00'de", sim_payload["notifications"][0]["message"])

        status_state, _, state_bytes = handle_web_get(ctx, "/api/state")
        self.assertEqual(status_state, 200)
        state = json.loads(state_bytes.decode("utf-8"))
        self.assertEqual(len(state["today_events"]), 1)
        self.assertTrue(state["today_events"][0]["reminded"])

        status_manifest, ctype_manifest, manifest_bytes = handle_web_get(ctx, "/manifest.json")
        self.assertEqual(status_manifest, 200)
        self.assertIn("manifest+json", ctype_manifest)
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertIn("Sesli Takvim", manifest["name"])

        status_icon, ctype_icon, icon_bytes = handle_web_get(ctx, "/icon.svg")
        self.assertEqual(status_icon, 200)
        self.assertIn("image/svg+xml", ctype_icon)
        self.assertIn("<svg", icon_bytes.decode("utf-8"))

        status_pred, pred_payload = handle_web_post(
            ctx,
            "/api/predict",
            {"text": "yarin 15.00 te disci randevusu ekle"},
        )
        self.assertEqual(status_pred, 200)
        self.assertEqual(pred_payload["intent"], "add_event")
        self.assertEqual(pred_payload["predicted_category"], "Sağlık")
        self.assertEqual(pred_payload["suggested_end_time"], "15:45")
        self.assertEqual(pred_payload["suggested_reminder_time"], "14:00")


if __name__ == "__main__":
    unittest.main()
