"""Etkinlik kategorisi, süre, hatırlatma zamanı ve akıllı komut tamamlama tahmin modülü."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Optional

from nlu.normalizer import fold_turkish_ascii

_CATEGORY_RULES: list[tuple[str, int, int, tuple[str, ...]]] = [
    (
        "Spor",
        60,
        60,
        (
            "mac",
            "hali saha",
            "tenis",
            "basketbol",
            "voleybol",
            "yuzme",
            "kosu",
            "spor",
            "yoga",
            "pilates",
            "antrenman",
            "fitness",
            "yuruyus",
        ),
    ),
    (
        "Sağlık",
        45,
        60,
        (
            "doktor",
            "disci",
            "muayene",
            "hastane",
            "tahlil",
            "fizik tedavi",
            "veteriner",
            "ilac",
            "psikolog",
            "randevu",
        ),
    ),
    (
        "İş / Toplantı",
        60,
        30,
        (
            "toplanti",
            "sunum",
            "mulakat",
            "gorusme",
            "demo",
            "sprint",
            "degerlendirme",
            "ekip",
            "musteri",
            "proje",
            "rapor",
            "butce",
            "mimari",
            "kod",
            "mentorluk",
            "staj",
        ),
    ),
    (
        "Eğitim",
        60,
        30,
        (
            "ders",
            "sinav",
            "vize",
            "final",
            "egitim",
            "kurs",
            "etut",
            "odev",
            "seminer",
            "atolye",
            "tez",
            "kutuphane",
            "okuma",
        ),
    ),
    (
        "Seyahat",
        90,
        120,
        ("ucus", "ucak", "tren", "otobus", "seyahat", "tatil", "havalimani", "transfer"),
    ),
    (
        "Finans / İşlem",
        30,
        30,
        ("banka", "noter", "fatura", "odeme", "vergi", "kargo", "kuafor", "berber", "alisveris"),
    ),
    (
        "Sosyal / Etkinlik",
        90,
        45,
        ("yemek", "kahvalti", "kahve", "bulusma", "sinema", "tiyatro", "konser", "dugun", "nisan", "dogum gunu"),
    ),
]


@dataclass
class EventPrediction:
    """NLU çıktısına ek olarak üretilen akıllı tahmin ve tamamlamalar."""

    category: str = "Genel"
    suggested_duration_minutes: int = 60
    suggested_end_time: Optional[str] = None
    suggested_reminder_minutes: int = 30
    suggested_reminder_time: Optional[str] = None
    top_intents: list[tuple[str, float]] = field(default_factory=list)
    suggested_completions: list[str] = field(default_factory=list)


def _predict_category_and_defaults(title: Optional[str], raw_text: str) -> tuple[str, int, int]:
    haystack = fold_turkish_ascii(f"{title or ''} {raw_text}")
    tokens = haystack.split()

    best_match: Optional[tuple[str, int, int]] = None
    best_score = 0.0

    for category, duration, rem_mins, keywords in _CATEGORY_RULES:
        for kw in keywords:
            if kw in haystack:
                return category, duration, rem_mins
            for tok in tokens:
                if len(tok) >= 4:
                    sim = SequenceMatcher(None, tok, kw).ratio()
                    if sim >= 0.80 and sim > best_score:
                        best_score = sim
                        best_match = (category, duration, rem_mins)

    if best_match is not None:
        return best_match
    return "Genel", 60, 30


def _add_minutes_hhmm(date_str: str, hhmm: str, delta_minutes: int) -> str:
    dt = datetime.strptime(f"{date_str} {hhmm}", "%Y-%m-%d %H:%M")
    return (dt + timedelta(minutes=delta_minutes)).strftime("%H:%M")


def predict_event_details(
    intent: str,
    title: Optional[str],
    raw_text: str,
    target_date: Optional[str],
    start_time: Optional[str],
    end_time: Optional[str],
    reminder_time: Optional[str],
    top_intents: list[tuple[str, float]],
) -> EventPrediction:
    """Başlık ve bağlama göre kategori, tahmini bitiş/hatırlatma saati ve tamamlamalar üretir."""
    category, duration, rem_mins = _predict_category_and_defaults(title, raw_text)

    suggested_end: Optional[str] = None
    suggested_rem: Optional[str] = None
    if target_date and start_time:
        if end_time is None and intent in {"add_event_with_reminder", "add_event"}:
            suggested_end = _add_minutes_hhmm(target_date, start_time, duration)
        if reminder_time is None and intent in {"add_event_with_reminder", "add_event"}:
            suggested_rem = _add_minutes_hhmm(target_date, start_time, -rem_mins)

    completions: list[str] = []
    if intent in {"add_event_with_reminder", "add_event"}:
        if start_time is None:
            completions = ["bugün saat 18:00'de", "yarın 14 15 arası", "2 saat sonra"]
        elif reminder_time is None:
            completions = [
                f"{rem_mins} dakika önce hatırlat",
                "yarım saat önce uyar",
                "1 saat önce hatırlat",
            ]
        elif not title:
            completions = ["toplantısı ekle", "randevusu ekle", "maçım var"]
    elif intent == "list_events":
        completions = ["Bugünkü programımı söyle", "Yarınki etkinlikleri göster"]
    elif intent == "update_event":
        completions = ["saat 16:00 olarak güncelle", "yarına ertele"]
    elif intent == "delete_event":
        completions = ["iptal et", "takvimden sil"]

    return EventPrediction(
        category=category,
        suggested_duration_minutes=duration,
        suggested_end_time=suggested_end,
        suggested_reminder_minutes=rem_mins,
        suggested_reminder_time=suggested_rem,
        top_intents=top_intents,
        suggested_completions=completions,
    )
