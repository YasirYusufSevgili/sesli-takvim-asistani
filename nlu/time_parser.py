"""Türkçe tarih, saat aralığı, göreli hatırlatma ve bağlamsal 24 saat ayrıştırıcısı."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

from nlu.normalizer import normalize_text, replace_number_words, strip_turkish_possessive
from nlu.schemas import TimeParseResult

_WEEKDAYS: dict[str, int] = {
    "pazartesi": 0,
    "salı": 1,
    "çarşamba": 2,
    "perşembe": 3,
    "cuma": 4,
    "cumartesi": 5,
    "pazar": 6,
}

_MONTHS: dict[str, int] = {
    "ocak": 1,
    "şubat": 2,
    "mart": 3,
    "nisan": 4,
    "mayıs": 5,
    "haziran": 6,
    "temmuz": 7,
    "ağustos": 8,
    "eylül": 9,
    "ekim": 10,
    "kasım": 11,
    "aralık": 12,
}

_REMINDER_VERBS = r"(?:hatırlat\w*|uyar\w*|haber\s*ver\w*|bildir\w*|alarm\s*kur\w*|hatırlatma\s*(?:ekle|kur)\w*)"

_FILLER_WORDS = {
    "takvim",
    "takvime",
    "takvimde",
    "takvimden",
    "takvimdeki",
    "lütfen",
    "acaba",
    "bana",
    "benim",
    "için",
    "bir",
    "ekle",
    "ekler",
    "misin",
    "mısın",
    "kaydet",
    "oluştur",
    "kur",
    "yaz",
    "planla",
    "var",
    "olacak",
    "oluyor",
    "saat",
    "saatte",
    "saati",
    "saatini",
    "saatinde",
    "arası",
    "arasına",
    "arasında",
    "arasını",
    "arasındaki",
    "ile",
    "ve",
    "kadar",
    "olarak",
    "güncelle",
    "değiştir",
    "ertele",
    "çek",
    "al",
    "taşı",
    "sil",
    "iptal",
    "et",
    "kaldır",
    "bugün",
    "bugünkü",
    "bugünün",
    "yarın",
    "yarınki",
    "yarının",
    "ertesi",
    "öbür",
    "gün",
    "günkü",
    "sabah",
    "sabahki",
    "akşam",
    "akşamki",
    "gece",
    "öğle",
    "öğlen",
    "öğleden",
    "sonra",
    "önce",
    "bu",
    "etkinlik",
    "etkinliği",
    "etkinliğimi",
    "etkinlikleri",
    "etkinliklerimi",
    "program",
    "programı",
    "programımı",
    "programım",
    "söyle",
    "listele",
    "göster",
    "neler",
    "ne",
    "hatırlat",
    "uyar",
    "yap",
    "adlı",
    "isimli",
    "olan",
    "başlangıç",
    "bitiş",
    "zaman",
    "zamanı",
    "zamanında",
    "lazım",
    "gerek",
    "gerekiyor",
    "bi",
    "hatırlatma",
    "hatırlatıcı",
    "alarm",
    "alarmı",
    "unutturma",
    "olsun",
    "diye",
    "mı",
    "mi",
    "mu",
    "mü",
    "hadi",
    "ya",
    "şey",
    "boş",
    "muyum",
    "müsait",
    "miyim",
    "ekleyebilir",
    "koy",
    "ayarla",
}


def _extract_daypart(text: str) -> Optional[str]:
    if re.search(r"\b(?:öğleden\s+sonra|akşam\w*|gece\w*)\b", text):
        if re.search(r"\bgece\w*\b", text):
            return "night"
        return "pm"
    if re.search(r"\b(?:sabah\w*|öğleden\s+önce)\b", text):
        return "am"
    if re.search(r"\b(?:öğle|öğlen)\b", text):
        return "noon"
    return None


def _extract_date_offset(text: str, ref_date: date) -> tuple[int, str, list[tuple[int, int]]]:
    """Metinden gün ofseti ve hedef tarihi (YYYY-MM-DD) çıkarır."""
    spans: list[tuple[int, int]] = []

    # 1. Explicit DD.MM.YYYY or DD/MM/YYYY
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", text)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            target = date(year, month, day)
            spans.append(m.span())
            return (target - ref_date).days, target.isoformat(), spans
        except ValueError:
            pass

    # 2. DD <month_name>
    month_names_pat = "|".join(_MONTHS.keys())
    m = re.search(rf"\b(\d{{1,2}})\s+({month_names_pat})\b", text)
    if m:
        day = int(m.group(1))
        month = _MONTHS[m.group(2)]
        year = ref_date.year
        try:
            target = date(year, month, day)
            if target < ref_date:
                target = date(year + 1, month, day)
            spans.append(m.span())
            return (target - ref_date).days, target.isoformat(), spans
        except ValueError:
            pass

    # 3. Relative N days later
    m = re.search(r"\b(\d{1,2})\s+gün\s+sonra\b", text)
    if m:
        offset = int(m.group(1))
        target = ref_date + timedelta(days=offset)
        spans.append(m.span())
        return offset, target.isoformat(), spans

    # 4. öbür gün / ertesi gün
    m = re.search(r"\b(?:öbür|ertesi)\s+gün(?:kü|ü|e|ün)?\b", text)
    if m:
        target = ref_date + timedelta(days=2)
        spans.append(m.span())
        return 2, target.isoformat(), spans

    # 5. yarın / yarınki
    m = re.search(r"\byarın(?:ki|ın|a)?\b", text)
    if m:
        target = ref_date + timedelta(days=1)
        spans.append(m.span())
        return 1, target.isoformat(), spans

    # 6. Weekday names
    weekday_pat = "|".join(_WEEKDAYS.keys())
    m = re.search(rf"\b({weekday_pat})(?:'?(?:yı|yi|yu|yü|a|e|da|de|ta|te))?\b", text)
    if m:
        target_wd = _WEEKDAYS[m.group(1)]
        delta = (target_wd - ref_date.weekday()) % 7
        if delta == 0 and "bugün" not in text:
            delta = 7
        target = ref_date + timedelta(days=delta)
        spans.append(m.span())
        return delta, target.isoformat(), spans

    # 7. bugün (default)
    m = re.search(r"\bbugün(?:kü|ün|e)?\b", text)
    if m:
        spans.append(m.span())

    return 0, ref_date.isoformat(), spans


def _parse_clock_token(hour: int, minute: int, explicit_leading_zero: bool, explicit_24h: bool) -> dict[str, object]:
    return {
        "hour": hour,
        "minute": minute,
        "leading_zero": explicit_leading_zero,
        "explicit_24h": explicit_24h or hour >= 13 or hour == 0,
    }


def _extract_reminder_info(text: str) -> tuple[Optional[int], Optional[dict[str, object]], Optional[str], bool, str]:
    """Metindeki hatırlatma ifadesini ve temizlenmiş etkinlik metnini döndürür.

    Returns:
        (offset_minutes, absolute_clock_dict, reminder_daypart, has_cue, cleaned_text)
    """
    working = text
    has_cue = bool(re.search(_REMINDER_VERBS, working))
    offset_minutes: Optional[int] = None
    abs_clock: Optional[dict[str, object]] = None
    rem_daypart: Optional[str] = None

    # 1. Göreli hatırlatma kalıpları ("yarım saat önce uyar", "15 dk önce hatırlat")
    rel_patterns = [
        (r"\b(?:yarım|0[.,]5)\s*saat\s*önce(?:\s*(?:bana\s*)?" + _REMINDER_VERBS + r")?", 30),
        (r"\bçeyrek\s*saat\s*önce(?:\s*(?:bana\s*)?" + _REMINDER_VERBS + r")?", 15),
        (r"\b(?:1\s*buçuk|1[.,]5)\s*saat\s*önce(?:\s*(?:bana\s*)?" + _REMINDER_VERBS + r")?", 90),
    ]
    for pat, fixed_mins in rel_patterns:
        m = re.search(pat, working)
        if m:
            offset_minutes = fixed_mins
            has_cue = True
            working = (working[: m.start()] + " " + working[m.end() :]).strip()
            break

    if offset_minutes is None:
        m = re.search(
            rf"\b(\d{{1,2}})\s*saat\s*önce(?:\s*(?:bana\s*)?{_REMINDER_VERBS})?",
            working,
        )
        if m:
            offset_minutes = int(m.group(1)) * 60
            has_cue = True
            working = (working[: m.start()] + " " + working[m.end() :]).strip()

    if offset_minutes is None:
        m = re.search(
            rf"\b(\d{{1,3}})\s*(?:dakika|dk)\s*önce(?:\s*(?:bana\s*)?{_REMINDER_VERBS})?",
            working,
        )
        if m:
            offset_minutes = int(m.group(1))
            has_cue = True
            working = (working[: m.start()] + " " + working[m.end() :]).strip()

    # 2. Mutlak saatli hatırlatma ("7 de bana hatırlat", "saat 19.30'da uyar", "hatırlat saat 8'de")
    if offset_minutes is None:
        rem_loc = r"(?:\s*'?\s*(?:de|da|te|ta))?"
        pre_cue = re.search(
            rf"\b(?:(sabah|akşam|gece|öğleden\s+sonra)\s+)?(?:saat\s*)?(\d{{1,2}})(?:[:.](\d{{2}})|\s*(buçuk))?{rem_loc}\s*(?:bana\s*)?{_REMINDER_VERBS}",
            working,
        )
        post_cue = re.search(
            rf"{_REMINDER_VERBS}\s*(?:bana\s*)?(?:(sabah|akşam|gece|öğleden\s+sonra)\s+)?(?:saat\s*)?(\d{{1,2}})(?:[:.](\d{{2}})|\s*(buçuk))?{rem_loc}",
            working,
        )
        m = pre_cue or post_cue
        if m:
            dp_raw = m.group(1)
            h_str = m.group(2)
            m_str = m.group(3)
            is_half = bool(m.group(4))
            hour = int(h_str)
            minute = 30 if is_half else (int(m_str) if m_str else 0)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                abs_clock = _parse_clock_token(
                    hour,
                    minute,
                    explicit_leading_zero=len(h_str) == 2 and h_str.startswith("0"),
                    explicit_24h=bool(m_str and hour >= 13),
                )
                if dp_raw:
                    rem_daypart = _extract_daypart(dp_raw)
                has_cue = True
                working = (working[: m.start()] + " " + working[m.end() :]).strip()

    # Kalan tekil hatırlatma fiillerini temizle
    working = re.sub(rf"\b(?:bana\s*)?{_REMINDER_VERBS}\b", " ", working)
    working = re.sub(r"\s+", " ", working).strip()
    return offset_minutes, abs_clock, rem_daypart, has_cue, working


def _extract_relative_future_time(text: str, ref: datetime) -> tuple[Optional[datetime], str]:
    """'2 saat sonra', 'yarım saat sonra', '45 dk sonra' gibi göreli gelecek zamanları çözer."""
    patterns: list[tuple[str, Optional[int]]] = [
        (r"\b(?:yarım|0[.,]5)\s*saat\s*sonra\b", 30),
        (r"\bçeyrek\s*saat\s*sonra\b", 15),
        (r"\b(?:1\s*buçuk|1[.,]5)\s*saat\s*sonra\b", 90),
        (r"\b(\d{1,2})\s*saat\s*sonra\b", None),
        (r"\b(\d{1,3})\s*(?:dakika|dk)\s*sonra\b", None),
    ]
    for idx, (pat, fixed_mins) in enumerate(patterns):
        m = re.search(pat, text)
        if m:
            if fixed_mins is not None:
                delta_mins = fixed_mins
            elif idx == 3:
                delta_mins = int(m.group(1)) * 60
            else:
                delta_mins = int(m.group(1))
            target_dt = ref + timedelta(minutes=delta_mins)
            cleaned = (text[: m.start()] + " " + text[m.end() :]).strip()
            cleaned = re.sub(r"\s+", " ", cleaned).strip()
            return target_dt, cleaned
    return None, text


def _extract_time_tokens(text: str) -> tuple[Optional[dict[str, object]], Optional[dict[str, object]], str]:
    """Metinden başlangıç ve bitiş saat tokenlarını çıkarır ve kalan metni döndürür."""
    working = text

    # 0. "başlangıç HH[:MM] bitiş HH[:MM]"
    m = re.search(
        r"\bbaşlangıç\s+(\d{1,2})(?:[:.](\d{2}))?\s+bitiş\s+(\d{1,2})(?:[:.](\d{2}))?\b",
        working,
    )
    if m:
        h1, m1 = int(m.group(1)), int(m.group(2) or 0)
        h2, m2 = int(m.group(3)), int(m.group(4) or 0)
        if 0 <= h1 <= 23 and 0 <= m1 <= 59 and 0 <= h2 <= 23 and 0 <= m2 <= 59:
            t1 = _parse_clock_token(h1, m1, m.group(1).startswith("0") and len(m.group(1)) == 2, h1 >= 13)
            t2 = _parse_clock_token(h2, m2, m.group(3).startswith("0") and len(m.group(3)) == 2, h2 >= 13)
            cleaned = (working[: m.start()] + " " + working[m.end() :]).strip()
            return t1, t2, cleaned

    # 1. HH:MM - HH:MM or HH.MM - HH.MM
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\s*[-–]\s*(\d{1,2})[:.](\d{2})(?:'?(?:arası\w*|de|da|te|ta))?", working)
    if m:
        h1, m1, h2, m2 = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        if 0 <= h1 <= 23 and 0 <= m1 <= 59 and 0 <= h2 <= 23 and 0 <= m2 <= 59:
            t1 = _parse_clock_token(h1, m1, m.group(1).startswith("0") and len(m.group(1)) == 2, h1 >= 13)
            t2 = _parse_clock_token(h2, m2, m.group(3).startswith("0") and len(m.group(3)) == 2, h2 >= 13)
            cleaned = (working[: m.start()] + " " + working[m.end() :]).strip()
            return t1, t2, cleaned

    # 2. H1 [buçuk] [ile] H2 [buçuk] arası
    m = re.search(
        r"\b(?:saat\s+)?(\d{1,2})(?:[:.](\d{2})|\s*(buçuk))?\s*(?:ile|-|ve)?\s*(\d{1,2})(?:[:.](\d{2})|\s*(buçuk))?\s*arası\w*",
        working,
    )
    if m:
        h1 = int(m.group(1))
        m1 = 30 if m.group(3) else (int(m.group(2)) if m.group(2) else 0)
        h2 = int(m.group(4))
        m2 = 30 if m.group(6) else (int(m.group(5)) if m.group(5) else 0)
        if 0 <= h1 <= 23 and 0 <= m1 <= 59 and 0 <= h2 <= 23 and 0 <= m2 <= 59:
            t1 = _parse_clock_token(h1, m1, m.group(1).startswith("0") and len(m.group(1)) == 2, h1 >= 13)
            t2 = _parse_clock_token(h2, m2, m.group(4).startswith("0") and len(m.group(4)) == 2, h2 >= 13)
            cleaned = (working[: m.start()] + " " + working[m.end() :]).strip()
            return t1, t2, cleaned

    # 3. H1'den H2'ye [kadar]
    m = re.search(
        r"\b(?:saat\s+)?(\d{1,2})(?:[:.](\d{2})|\s*(buçuk))?\s*(?:'?(?:den|dan|ten|tan))\s*(\d{1,2})(?:[:.](\d{2})|\s*(buçuk))?\s*(?:'?(?:e|a|ye|ya))(?:\s*kadar)?\b",
        working,
    )
    if m:
        h1 = int(m.group(1))
        m1 = 30 if m.group(3) else (int(m.group(2)) if m.group(2) else 0)
        h2 = int(m.group(4))
        m2 = 30 if m.group(6) else (int(m.group(5)) if m.group(5) else 0)
        if 0 <= h1 <= 23 and 0 <= m1 <= 59 and 0 <= h2 <= 23 and 0 <= m2 <= 59:
            t1 = _parse_clock_token(h1, m1, m.group(1).startswith("0") and len(m.group(1)) == 2, h1 >= 13)
            t2 = _parse_clock_token(h2, m2, m.group(4).startswith("0") and len(m.group(4)) == 2, h2 >= 13)
            cleaned = (working[: m.start()] + " " + working[m.end() :]).strip()
            return t1, t2, cleaned

    # 4. Single times (iterate up to 2 matches in case update has "from X to Y" without standard connector)
    loc_or_dat = r"(?:\s*'?\s*(?:deki|daki|teki|taki|de|da|te|ta|e|a|ye|ya))"
    single_patterns = [
        # HH:MM or HH.MM
        rf"\b(?:saat\s+)?(\d{{1,2}})[:.](\d{{2}}){loc_or_dat}?\b",
        # H buçuk(ta)
        rf"\b(?:saat\s+)?(\d{{1,2}})\s+buçuk(?:'?(?:taki|daki|ta|a|da|de))?\b",
        # H çeyrek geçe
        r"\b(?:saat\s+)?(\d{1,2})(?:'?(?:i|ı|u|ü|yi|yı))?\s+çeyrek\s+geçe\b",
        # H'e çeyrek kala
        r"\b(?:saat\s+)?(\d{1,2})(?:'?(?:e|a|ye|ya))?\s+çeyrek\s+kala\b",
        # saat H('de)
        rf"\bsaat\s+(\d{{1,2}}){loc_or_dat}?\b",
        # H'de / H de
        rf"\b(\d{{1,2}})(?:\s*'|\s+)(?:deki|daki|teki|taki|de|da|te|ta|e|a|ye|ya)\b",
        # H'de attached without space (e.g. 7'de, 14'teki, 8de, 14te)
        r"\b(\d{1,2})'?(?:deki|daki|teki|taki|de|da|te|ta|ye|ya)\b",
    ]

    for idx, pat in enumerate(single_patterns):
        m = re.search(pat, working)
        if m:
            if idx == 0:
                h, min_val = int(m.group(1)), int(m.group(2))
            elif idx == 1:
                h, min_val = int(m.group(1)), 30
            elif idx == 2:
                h, min_val = int(m.group(1)), 15
            elif idx == 3:
                raw_h = int(m.group(1))
                h = (raw_h - 1) % 24
                min_val = 45
            else:
                h, min_val = int(m.group(1)), 0

            if 0 <= h <= 23 and 0 <= min_val <= 59:
                t1 = _parse_clock_token(h, min_val, m.group(1).startswith("0") and len(m.group(1)) == 2, h >= 13)
                cleaned = (working[: m.start()] + " " + working[m.end() :]).strip()
                return t1, None, cleaned

    return None, None, working


def _resolve_hour_with_context(
    token: dict[str, object],
    daypart: Optional[str],
    day_offset: int,
    reference_now: datetime,
) -> tuple[int, int, bool, Optional[str]]:
    """Tek bir saat tokenını bağlama göre 24 saatlik (hour, minute) formatına çözer.

    Returns:
        (hour24, minute, is_ambiguous, resolution_note)
    """
    hour = int(token["hour"])
    minute = int(token["minute"])
    leading_zero = bool(token["leading_zero"])
    explicit_24h = bool(token["explicit_24h"])

    if explicit_24h or leading_zero or hour == 0 or hour >= 13:
        return hour, minute, False, None

    if daypart == "am":
        return hour, minute, False, None
    if daypart == "pm":
        return (hour + 12 if hour < 12 else hour), minute, False, None
    if daypart == "night":
        if hour == 12:
            return 0, minute, False, None
        if 7 <= hour <= 11:
            return hour + 12, minute, False, None
        return hour, minute, False, None
    if daypart == "noon":
        if hour == 12:
            return 12, minute, False, None
        if 1 <= hour <= 5:
            return hour + 12, minute, False, None
        return hour, minute, False, None

    # Belirgin gün dilimi yok ve saat 1..12 arası
    if hour == 12:
        return 12, minute, False, None

    # Bugün için referans saat ile bağlamsal çözümleme
    if day_offset == 0:
        am_dt = reference_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        pm_dt = reference_now.replace(hour=hour + 12, minute=minute, second=0, microsecond=0)
        if am_dt < reference_now <= pm_dt:
            note = (
                f"{hour:02d}:{minute:02d} geçmişte kaldığı için bağlama göre "
                f"akşam {hour + 12:02d}:{minute:02d} olarak çözümlendi."
            )
            return hour + 12, minute, False, note
        if am_dt >= reference_now:
            return hour + 12, minute, True, None
        # Her ikisi de geçmişteyse varsayılan PM döndür ama belirsiz işaretle
        return hour + 12, minute, True, None

    # Gelecek günler (ör. yarın) için 1..11 arası gün dilimsiz saat belirsizdir
    return hour, minute, True, None


def _minutes_of_day(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _format_hhmm(hour: int, minute: int) -> str:
    return f"{hour:02d}:{minute:02d}"


def _extract_title(cleaned_text: str) -> Optional[str]:
    """Zaman, tarih ve hatırlatma ifadelerinden arındırılmış metinden etkinlik başlığını çıkarır."""
    text = normalize_text(cleaned_text)
    text = re.sub(r"\b\d+\b", " ", text)
    text = re.sub(r"['.:-]", " ", text)
    # "akşam yemeği" / "öğle yemeği" gibi tamlamalarda gün dilimi kelimesini başlıkta koru
    raw_tokens = [tok for tok in text.split() if tok]
    tokens: list[str] = []
    for idx, tok in enumerate(raw_tokens):
        next_tok = raw_tokens[idx + 1] if idx + 1 < len(raw_tokens) else ""
        if tok in {"akşam", "öğle", "öğlen", "sabah"} and next_tok.startswith(("yeme", "kahvalt")):
            tokens.append(tok)
        elif tok not in _FILLER_WORDS:
            tokens.append(tok)
    if not tokens:
        return None
    raw_title = " ".join(tokens)
    cleaned_title = strip_turkish_possessive(raw_title)
    return cleaned_title or None


def parse_time_and_slots(
    text: str,
    reference_now: Optional[datetime] = None,
    intent_hint: Optional[str] = None,
) -> TimeParseResult:
    """Türkçe komuttan tarih, saat, hatırlatma ve belirsizlik bilgilerini ayrıştırır."""
    ref = reference_now or datetime.now()
    normalized = replace_number_words(text)

    day_offset, target_date, date_spans = _extract_date_offset(normalized, ref.date())
    without_date = normalized
    for start_idx, end_idx in sorted(date_spans, reverse=True):
        without_date = (without_date[:start_idx] + " " + without_date[end_idx:]).strip()
    without_date = re.sub(r"\s+", " ", without_date).strip()

    offset_minutes, abs_rem_clock, rem_daypart, has_cue, without_reminder = _extract_reminder_info(without_date)
    daypart = _extract_daypart(without_reminder)

    # Göreli gelecek zaman ("2 saat sonra", "30 dk sonra") kontrolü
    rel_future_dt, without_rel_future = _extract_relative_future_time(without_reminder, ref)

    # Tarih ifadelerini başlık çıkarmadan önce temizleyebilmek için tutuyoruz
    start_tok, end_tok, without_time = _extract_time_tokens(without_rel_future)

    # Eğer güncelleme komutunda iki ayrı saat varsa (örn. "saat 14'teki toplantıyı 16'ya al")
    second_start_tok = None
    if intent_hint == "update_event" or re.search(r"\b(?:güncelle|değiştir|ertele|çek|taşı|al)\b", without_time):
        second_start_tok, second_end_tok, without_second_time = _extract_time_tokens(without_time)
        if second_start_tok is not None:
            without_time = without_second_time
        else:
            second_end_tok = None
    else:
        second_end_tok = None

    result = TimeParseResult(
        day_offset=day_offset,
        target_date=target_date,
        reminder_offset_minutes=offset_minutes,
        has_reminder_cue=has_cue,
        daypart=daypart,
        cleaned_event_text=without_time,
    )

    if start_tok is not None:
        s_hour, s_min, s_ambig, s_note = _resolve_hour_with_context(start_tok, daypart, day_offset, ref)
        if s_note:
            result.resolution_notes.append(s_note)
        result.start_time = _format_hhmm(s_hour, s_min)

        if end_tok is not None:
            e_hour = int(end_tok["hour"])
            e_min = int(end_tok["minute"])
            e_explicit = bool(end_tok["explicit_24h"] or end_tok["leading_zero"])

            if not e_explicit and daypart is None:
                # Başlangıç PM'ye çözümlendiyse ve bitiş 1..11 arasıysa bitişi de PM yap
                if s_hour >= 12 and 1 <= e_hour <= 11 and (e_hour + 12) * 60 + e_min > s_hour * 60 + s_min:
                    e_hour += 12
                elif s_hour < 12 and e_hour < s_hour and 1 <= e_hour <= 6:
                    # Örn: "11 1 arası" -> 11:00 - 13:00
                    e_hour += 12
                    s_ambig = False
            elif not e_explicit and daypart in {"pm", "night"} and e_hour < 12:
                e_hour += 12
            elif not e_explicit and daypart == "noon" and 1 <= e_hour <= 5:
                e_hour += 12

            result.end_time = _format_hhmm(e_hour, e_min)

            if _minutes_of_day(result.end_time) <= _minutes_of_day(result.start_time):
                result.needs_clarification = True
                result.clarification_reason = "invalid_time_range"
                result.clarification_question = (
                    f"Bitiş saati ({result.end_time}) başlangıç saatinden ({result.start_time}) "
                    "önce veya aynı görünüyor. Saat aralığını netleştirir misin?"
                )
        if s_ambig and not result.needs_clarification:
            raw_h = int(start_tok["hour"])
            raw_m = int(start_tok["minute"])
            result.needs_clarification = True
            result.clarification_reason = "am_pm_ambiguity"
            result.clarification_question = (
                f"Saat {raw_h:02d}:{raw_m:02d} sabah ({raw_h:02d}:{raw_m:02d}) mı "
                f"yoksa akşam ({raw_h + 12:02d}:{raw_m:02d}) mı olsun?"
            )
            result.clarification_options = ["sabah", "akşam"]
    elif rel_future_dt is not None:
        result.day_offset = (rel_future_dt.date() - ref.date()).days
        result.target_date = rel_future_dt.date().isoformat()
        result.start_time = rel_future_dt.strftime("%H:%M")
        result.resolution_notes.append(
            f"Göreli zaman ifadesi {result.target_date} {result.start_time} olarak çözümlendi."
        )

    # Güncelleme komutunda ikinci zaman varsa new_start_time / new_end_time doldur
    if second_start_tok is not None:
        ns_h, ns_m, _, _ = _resolve_hour_with_context(second_start_tok, daypart, day_offset, ref)
        result.new_start_time = _format_hhmm(ns_h, ns_m)
        if second_end_tok is not None:
            ne_h = int(second_end_tok["hour"])
            ne_m = int(second_end_tok["minute"])
            if ns_h >= 12 and 1 <= ne_h <= 11:
                ne_h += 12
            result.new_end_time = _format_hhmm(ne_h, ne_m)

    # Hatırlatma saatini hesapla
    if offset_minutes is not None and result.start_time is not None:
        start_dt = datetime.strptime(f"{result.target_date} {result.start_time}", "%Y-%m-%d %H:%M")
        rem_dt = start_dt - timedelta(minutes=offset_minutes)
        result.reminder_time = rem_dt.strftime("%H:%M")
        if offset_minutes <= 0:
            result.needs_clarification = True
            result.clarification_reason = "invalid_reminder_offset"
            result.clarification_question = "Hatırlatma süresi 0 dakikadan büyük olmalıdır. Kaç dakika önce hatırlatayım?"
    elif abs_rem_clock is not None:
        r_hour = int(abs_rem_clock["hour"])
        r_min = int(abs_rem_clock["minute"])
        r_explicit = bool(abs_rem_clock["explicit_24h"] or abs_rem_clock["leading_zero"])

        if rem_daypart == "pm" and r_hour < 12:
            r_hour += 12
        elif rem_daypart == "am":
            pass
        elif not r_explicit and 1 <= r_hour <= 11:
            if result.start_time is not None:
                s_mins = _minutes_of_day(result.start_time)
                pm_cand = (r_hour + 12) * 60 + r_min
                am_cand = r_hour * 60 + r_min
                # Başlangıç öğleden sonra/akşam ise ve PM hatırlatma başlangıçtan önceyse PM seç
                if s_mins >= 12 * 60 and pm_cand < s_mins:
                    r_hour += 12
                    result.resolution_notes.append(
                        f"Hatırlatma saati etkinlik saatine göre {r_hour:02d}:{r_min:02d} olarak çözümlendi."
                    )
                elif s_mins < 12 * 60 and am_cand < s_mins:
                    pass
                elif pm_cand < s_mins:
                    r_hour += 12
            else:
                r_hour, r_min, _, _ = _resolve_hour_with_context(abs_rem_clock, daypart, day_offset, ref)

        result.reminder_time = _format_hhmm(r_hour, r_min)

        if result.start_time is not None and not result.needs_clarification:
            if _minutes_of_day(result.reminder_time) >= _minutes_of_day(result.start_time):
                result.needs_clarification = True
                result.clarification_reason = "reminder_after_start"
                result.clarification_question = (
                    f"Hatırlatma saati ({result.reminder_time}) etkinlik başlangıç saatinden ({result.start_time}) "
                    "sonra veya aynı görünüyor. Hatırlatmayı etkinlikten önce hangi saate kurayım?"
                )
    elif rel_future_dt is not None and start_tok is None and has_cue and result.start_time is not None:
        # Örn: "2 saat sonra ilacımı hatırlat" -> hatırlatma tam o gelecek saatte
        result.reminder_time = result.start_time

    return result


def extract_event_title(cleaned_event_text: str) -> Optional[str]:
    """Temizlenmiş etkinlik metninden başlık çıkarır."""
    return _extract_title(cleaned_event_text)
