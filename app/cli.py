"""Komut satırı arayüzü (REPL), tekil komut çalıştırıcı ve arka plan servisi."""

from __future__ import annotations

import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta
from typing import Optional

from app.assistant import CalendarAssistant
from app.config import AppConfig
from nlu.pipeline import NLUPipeline
from scheduler.clock import SwitchableClock
from scheduler.service import CalendarScheduler, Notification
from storage.repository import EventRepository
from stt.recognizer import create_stt_provider
from tts.speaker import create_tts_provider


def _send_macos_notification(title: str, subtitle: str, message: str) -> None:
    """macOS Bildirim Merkezi üzerinden masaüstü bildirimi gösterir."""
    if sys.platform != "darwin" or shutil.which("osascript") is None:
        return
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    script = f'display notification "{esc(message)}" with title "{esc(title)}" subtitle "{esc(subtitle)}"'
    try:
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True, timeout=3)
    except Exception:
        pass


class AppContext:
    """Uygulamanın tüm bağımlılıklarını tek noktada toplar."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.repository = EventRepository(
            db_path=config.db_path,
            initial_settings=config.initial_db_settings(),
        )
        self.nlu = NLUPipeline(
            model_path=config.model_path,
            dataset_path=config.dataset_path,
            auto_train_if_missing=True,
        )
        self.clock = SwitchableClock(tz_name=config.timezone)
        self.stt = create_stt_provider(
            provider_name=config.stt_provider,
            vosk_model_path=config.vosk_model_path,
            whisper_model_size=config.whisper_model_size,
        )
        self.tts = create_tts_provider(
            provider_name=config.tts_provider,
            voice=config.tts_voice,
        )
        self.scheduler = CalendarScheduler(
            repository=self.repository,
            speak_fn=self.tts.speak,
            clock=self.clock,
            poll_interval_seconds=config.scheduler_poll_seconds,
            on_notification=self._on_notification,
        )
        self.assistant = CalendarAssistant(
            repository=self.repository,
            nlu=self.nlu,
            clock=self.clock,
            scheduler=self.scheduler,
            stt=self.stt,
            tts=self.tts,
        )

    def _on_notification(self, notification: Notification) -> None:
        tag = "HATIRLATMA" if notification.kind == "reminder" else "SABAH BRİFİNGİ"
        print(f"\n[{tag} | {notification.triggered_at}] {notification.message}")
        if self.config.desktop_notifications and self.config.tts_provider != "console":
            subtitle = "Takvim Hatırlatması" if notification.kind == "reminder" else "Sabah Brifingi"
            _send_macos_notification("Sesli Takvim", subtitle, notification.message)


def _print_help() -> None:
    print(
        "\nKullanılabilir Komutlar:\n"
        "  Doğal Türkçe komut yazın (örn: 'Takvim saat 8 9 arası maçım var 7 de bana hatırlat')\n"
        "  /voice                    Mikrofonla sesli komut al (yoksa metin fallback)\n"
        "  /list                     Bugünkü etkinlikleri listele\n"
        "  /tomorrow                 Yarınki etkinlikleri listele\n"
        "  /briefing                 Sabah brifingini şimdi oku\n"
        "  /sim YYYY-MM-DD HH:MM     Saat simülasyonunu başlat\n"
        "  /advance <dakika>         Simüle saati ileri sar\n"
        "  /tick                     Zamanlayıcıyı hemen kontrol et\n"
        "  /realtime                 Gerçek sistem saatine dön\n"
        "  /settings [anahtar değer] Ayarları görüntüle veya güncelle\n"
        "  /help                     Bu yardımı göster\n"
        "  /quit                     Çıkış yap\n"
    )


def run_cli_repl(config: AppConfig) -> int:
    """Etkileşimli Türkçe sesli/yazılı takvim asistanı terminal arayüzünü çalıştırır."""
    ctx = AppContext(config)
    print("=" * 68)
    print("Türkçe Akıllı Takvim ve Sesli Asistan (CLI)")
    print(f"STT: {ctx.stt.name} | TTS: {ctx.tts.name} | Saat: {ctx.clock.now().strftime('%Y-%m-%d %H:%M')}")
    print("Yardım için /help yazabilirsiniz.")
    print("=" * 68)

    ctx.scheduler.start()
    ctx.scheduler.run_startup_briefing_if_due()

    try:
        while True:
            try:
                raw = input("\nKomut > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGörüşmek üzere!")
                break

            if not raw:
                continue

            if raw in {"/quit", "/exit", "çıkış", "kapat"}:
                print("Görüşmek üzere!")
                break

            if raw == "/help":
                _print_help()
                continue

            if raw == "/voice":
                resp = ctx.assistant.handle_voice(speak=True)
                print(f"Asistan: {resp.reply_text}")
                continue

            if raw == "/list":
                resp = ctx.assistant.handle_text("Bugünkü etkinliklerimi listele", speak=False)
                print(f"Asistan: {resp.reply_text}")
                continue

            if raw == "/tomorrow":
                resp = ctx.assistant.handle_text("Yarınki etkinlikleri göster", speak=False)
                print(f"Asistan: {resp.reply_text}")
                continue

            if raw == "/briefing":
                resp = ctx.assistant.handle_text("Bugünkü programımı söyle", speak=True)
                print(f"Asistan: {resp.reply_text}")
                continue

            if raw.startswith("/sim "):
                dt_str = raw[5:].strip()
                try:
                    sim_dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M")
                except ValueError:
                    print("Biçim hatası. Örnek: /sim 2026-11-30 19:00")
                    continue
                ctx.clock.enable_simulation(sim_dt)
                triggered = ctx.scheduler.tick()
                print(f"Simülasyon saati: {ctx.clock.now().strftime('%Y-%m-%d %H:%M')} (tetiklenen: {len(triggered)})")
                continue

            if raw.startswith("/advance "):
                try:
                    mins = int(raw.split(maxsplit=1)[1])
                except (IndexError, ValueError):
                    print("Biçim hatası. Örnek: /advance 30")
                    continue
                ctx.clock.advance(minutes=mins)
                triggered = ctx.scheduler.tick()
                print(f"Saat ilerletildi -> {ctx.clock.now().strftime('%Y-%m-%d %H:%M')} (tetiklenen: {len(triggered)})")
                continue

            if raw == "/tick":
                triggered = ctx.scheduler.tick()
                print(f"Zamanlayıcı kontrol edildi ({ctx.clock.now().strftime('%H:%M')}), tetiklenen: {len(triggered)}")
                continue

            if raw == "/realtime":
                ctx.clock.disable_simulation()
                print(f"Gerçek zamana dönüldü: {ctx.clock.now().strftime('%Y-%m-%d %H:%M')}")
                continue

            if raw.startswith("/settings"):
                parts = raw.split(maxsplit=2)
                if len(parts) == 1:
                    for k, v in ctx.repository.get_all_settings().items():
                        print(f"  {k} = {v}")
                elif len(parts) == 3:
                    ctx.repository.set_setting(parts[1], parts[2], now=ctx.clock.now())
                    print(f"Ayar güncellendi: {parts[1]} = {parts[2]}")
                else:
                    print("Kullanım: /settings [anahtar değer]")
                continue

            resp = ctx.assistant.handle_text(raw, speak=True)
            print(f"Asistan: {resp.reply_text}")
    finally:
        ctx.scheduler.stop()
    return 0


def run_once(config: AppConfig, command: Optional[str] = None, voice: bool = False) -> int:
    """Tek bir sesli veya yazılı komutu işleyip çıkar."""
    ctx = AppContext(config)
    if voice or not command:
        resp = ctx.assistant.handle_voice(speak=True)
    else:
        resp = ctx.assistant.handle_text(command, speak=True)
    print(resp.reply_text)
    return 0 if resp.success or resp.needs_clarification else 1


def run_daemon(config: AppConfig) -> int:
    """Sadece arka plan hatırlatma ve sabah brifingi zamanlayıcısını çalıştırır."""
    ctx = AppContext(config)
    stop_flag = False

    def _handle_signal(_sig: int, _frame: object) -> None:
        nonlocal stop_flag
        stop_flag = True

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    print(f"Takvim Zamanlayıcı Servisi başlatıldı (saat: {ctx.clock.now().strftime('%Y-%m-%d %H:%M')}).")
    ctx.scheduler.start()
    ctx.scheduler.run_startup_briefing_if_due()
    try:
        while not stop_flag:
            time.sleep(0.5)
    finally:
        ctx.scheduler.stop()
        print("Zamanlayıcı servisi durduruldu.")
    return 0
