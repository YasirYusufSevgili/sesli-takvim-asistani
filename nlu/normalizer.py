"""Türkçe metin normalizasyonu, sayı dönüşümü ve saat telaffuz yardımcıları."""

from __future__ import annotations

import re

_UNITS: dict[str, int] = {
    "sıfır": 0,
    "bir": 1,
    "iki": 2,
    "üç": 3,
    "dört": 4,
    "beş": 5,
    "altı": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
}

_TENS: dict[str, int] = {
    "on": 10,
    "yirmi": 20,
    "otuz": 30,
    "kırk": 40,
    "elli": 50,
}

_SUFFIX_RE = r"(?:'?(?:da|de|ta|te|dan|den|tan|ten|ya|ye|a|e))?"


def turkish_lower(text: str) -> str:
    """Türkçe İ/I harf kurallarına uygun şekilde metni küçültür."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def fold_turkish_ascii(text: str) -> str:
    """Türkçe özel karakterleri ASCII karşılıklarına dönüştürür."""
    lowered = turkish_lower(text)
    return lowered.translate(
        str.maketrans(
            {
                "ç": "c",
                "ğ": "g",
                "ı": "i",
                "ö": "o",
                "ş": "s",
                "ü": "u",
            }
        )
    )


_CANONICAL_KEYWORD_MAP: dict[str, str] = {
    "yarin": "yarın",
    "yarinki": "yarınki",
    "yarinin": "yarının",
    "yarina": "yarına",
    "bugun": "bugün",
    "bugunku": "bugünkü",
    "bugunun": "bugünün",
    "aksam": "akşam",
    "aksamki": "akşamki",
    "aksama": "akşama",
    "oglen": "öğlen",
    "ogle": "öğle",
    "ogleden": "öğleden",
    "bucuk": "buçuk",
    "bucukta": "buçukta",
    "bucuga": "buçuğa",
    "ceyrek": "çeyrek",
    "gece": "gece",
    "once": "önce",
    "gun": "gün",
    "gunku": "günkü",
    "obur": "öbür",
    "sali": "salı",
    "carsamba": "çarşamba",
    "persembe": "perşembe",
    "agustos": "ağustos",
    "eylul": "eylül",
    "kasim": "kasım",
    "aralik": "aralık",
    "subat": "şubat",
    "hatirlat": "hatırlat",
    "hatirlatma": "hatırlatma",
    "hatirlatici": "hatırlatıcı",
    "unutturma": "hatırlat",
    "kacirmayayim": "hatırlat",
    "guncelle": "güncelle",
    "degistir": "değiştir",
    "kaldir": "kaldır",
    "goster": "göster",
    "soyle": "söyle",
    "ozetle": "özetle",
    "baslangic": "başlangıç",
    "bitis": "bitiş",
    "musait": "müsait",
    "bos": "boş",
    "ilac": "ilaç",
    "ilacim": "ilacım",
    "ilacimi": "ilacımı",
    "ucak": "uçak",
    "ucagim": "uçağım",
    "ucus": "uçuş",
    "ucusum": "uçuşum",
    "kuafor": "kuaför",
    "odev": "ödev",
    "odevim": "ödevim",
    "alisveris": "alışveriş",
    "dogum": "doğum",
    "gunu": "günü",
    "gorusme": "görüşme",
    "gorusmesi": "görüşmesi",
    "gorusmem": "görüşmem",
    "gorusmesini": "görüşmesini",
    "dugun": "düğün",
    "nisan": "nişan",
    "etut": "etüt",
    "nobet": "nöbet",
    "odeme": "ödeme",
    "odemem": "ödemem",
    "arac": "araç",
    "disci": "dişçi",
    "mac": "maç",
    "maci": "maçı",
    "macim": "maçım",
    "macimi": "maçımı",
    "macini": "maçını",
    "toplanti": "toplantı",
    "toplantim": "toplantım",
    "toplantisi": "toplantısı",
    "toplantisini": "toplantısını",
    "toplantiyi": "toplantıyı",
    "otobus": "otobüs",
    "otobusum": "otobüsüm",
    "dort": "dört",
    "bes": "beş",
    "alti": "altı",
    "kirk": "kırk",
    "yarim": "yarım",
    "arasi": "arası",
    "arasina": "arasına",
    "arasinda": "arasında",
    "cikar": "çıkar",
}


def canonicalize_turkish_keywords(text: str) -> str:
    """Türkçe karaktersiz (ASCII) yazılmış yaygın takvim kelimelerini standart Türkçe biçime çevirir."""
    cleaned = normalize_text(text)

    # 'uc' kelimesi sadece saat/zaman bağlamında 'üç' olur
    cleaned = re.sub(
        r"\buc(?=\s*(?:saat|buçuk|bucuk|dakika|dk|ile|arası|arasi|te|'te)\b)",
        "üç",
        cleaned,
    )

    def _repl(match: re.Match[str]) -> str:
        word = match.group(0)
        return _CANONICAL_KEYWORD_MAP.get(word, word)

    return re.sub(r"\b[a-zçğıöşü]+\b", _repl, cleaned)


def turkish_upper_first(word: str) -> str:
    """Bir kelimenin ilk harfini Türkçe kurallarına göre büyütür."""
    if not word:
        return word
    first = word[0]
    rest = turkish_lower(word[1:])
    if first == "i":
        upper_first = "İ"
    elif first == "ı":
        upper_first = "I"
    else:
        upper_first = first.upper()
    return upper_first + rest


def turkish_title(text: str) -> str:
    """Metni Türkçe başlık düzenine (Title Case) dönüştürür."""
    tokens = text.split()
    lower_connectors = {"ve", "ile", "veya"}
    result: list[str] = []
    for idx, tok in enumerate(tokens):
        low = turkish_lower(tok)
        if idx > 0 and low in lower_connectors:
            result.append(low)
        else:
            result.append(turkish_upper_first(low))
    return " ".join(result)


def normalize_text(text: str) -> str:
    """Türkçe komutu noktalama ve boşluk açısından normalize eder."""
    cleaned = turkish_lower(text.strip())
    cleaned = (
        cleaned.replace("’", "'")
        .replace("‘", "'")
        .replace("`", "'")
        .replace("–", "-")
        .replace("—", "-")
    )
    cleaned = re.sub(r"[?!,;\"()\[\]{}]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _build_number_patterns() -> list[tuple[re.Pattern[str], str]]:
    patterns: list[tuple[re.Pattern[str], str]] = []
    # İki kelimelik birleşik sayılar (örn. on beş, yirmi dört, kırk beş)
    for tens_word, tens_val in _TENS.items():
        for unit_word, unit_val in _UNITS.items():
            if unit_val == 0:
                continue
            val = tens_val + unit_val
            if val > 59:
                continue
            pat = re.compile(
                rf"\b{tens_word}\s+{unit_word}({_SUFFIX_RE})\b",
                flags=re.UNICODE,
            )
            patterns.append((pat, str(val)))

    # Tek kelimelik onluklar (on, yirmi, otuz, kırk, elli)
    for tens_word, tens_val in _TENS.items():
        pat = re.compile(rf"\b{tens_word}({_SUFFIX_RE})\b", flags=re.UNICODE)
        patterns.append((pat, str(tens_val)))

    # Tek kelimelik birimler ('bir' sadece saat/süre bağlamında)
    for unit_word, unit_val in _UNITS.items():
        if unit_word == "bir":
            pat = re.compile(
                rf"\bbir(?=\s+(?:saat|buçuk|dakika|dk|gün|ile|arası)\b|{_SUFFIX_RE}\b(?=\s+(?:arası|kadar|hatırlat|uyar)))",
                flags=re.UNICODE,
            )
            patterns.append((pat, "1"))
        else:
            pat = re.compile(rf"\b{unit_word}({_SUFFIX_RE})\b", flags=re.UNICODE)
            patterns.append((pat, str(unit_val)))
    return patterns


_NUMBER_PATTERNS = _build_number_patterns()


def replace_number_words(text: str) -> str:
    """Yazı ile yazılmış Türkçe sayıları rakamlara dönüştürür.

    Örnekler:
        "yedi de" -> "7 de"
        "on dörtte" -> "14'te"
        "dokuz buçukta" -> "9 buçukta"
        "bir saat önce" -> "1 saat önce"
    """
    result = canonicalize_turkish_keywords(text)

    # Özel kalıp: "saat bir" / "saat birde"
    result = re.sub(
        rf"\bsaat\s+bir({_SUFFIX_RE})\b",
        lambda m: f"saat 1{m.group(1) or ''}",
        result,
    )

    for pattern, digit in _NUMBER_PATTERNS:
        if "bir(" in pattern.pattern:
            result = pattern.sub(digit, result)
        else:
            def _repl(match: re.Match[str], d: str = digit) -> str:
                suffix = match.group(1) or ""
                if suffix and not suffix.startswith("'"):
                    suffix = "'" + suffix
                return f"{d}{suffix}"

            result = pattern.sub(_repl, result)

    result = re.sub(r"\s+", " ", result).strip()
    return result


def format_time_turkish_locative(hhmm: str) -> str:
    """'HH:MM' biçimindeki saati Türkçe bulunma ekiyle biçimlendirir.

    Örnek: '20:00' -> "20.00'de", '14:00' -> "14.00'te", '19:30' -> "19.30'da".
    """
    hour_str, minute_str = hhmm.split(":")
    hour = int(hour_str)
    minute = int(minute_str)
    display = f"{hour:02d}.{minute:02d}"

    if minute == 0:
        # Saatin okunuşuna göre ek belirle
        if hour in {3, 4, 5, 13, 14, 15, 23}:
            suffix = "te"
        elif hour in {0, 6, 9, 10, 16, 19}:
            suffix = "da"
        else:
            # 1, 2, 7, 8, 11, 12, 17, 18, 20, 21, 22
            suffix = "de"
        return f"{display}'{suffix}"

    # Dakika 00 değilse dakikanın okunuşuna göre ek belirle
    if minute in {30, 10}:
        suffix = "da"
    elif minute == 40:
        suffix = "ta"
    elif minute in {20, 50}:
        suffix = "de"
    else:
        last_digit = minute % 10
        if last_digit in {3, 4, 5}:
            suffix = "te"
        elif last_digit in {6, 9}:
            suffix = "da"
        else:
            suffix = "de"
    return f"{display}'{suffix}"


def strip_turkish_possessive(title: str) -> str:
    """Başlıktaki iyelik ve belirtme eklerini temiz bir isim formuna sadeleştirir."""
    normalized = normalize_text(title)
    if not normalized:
        return ""
    tokens = normalized.split()
    if not tokens:
        return ""

    single_word_map = {
        "maçım": "maç",
        "maçı": "maç",
        "maçımı": "maç",
        "maçın": "maç",
        "toplantım": "toplantı",
        "toplantıyı": "toplantı",
        "toplantımı": "toplantı",
        "toplantımız": "toplantı",
        "randevum": "randevu",
        "randevuyu": "randevu",
        "randevumu": "randevu",
        "dersim": "ders",
        "dersi": "ders",
        "dersimi": "ders",
        "sınavım": "sınav",
        "sınavı": "sınav",
        "sınavımı": "sınav",
        "görüşmem": "görüşme",
        "görüşmeyi": "görüşme",
        "görüşmemi": "görüşme",
        "eğitimim": "eğitim",
        "eğitimi": "eğitim",
        "sporum": "spor",
        "sporu": "spor",
        "koşum": "koşu",
        "yürüyüşüm": "yürüyüş",
        "sunumum": "sunum",
        "sunumu": "sunum",
        "sunumumu": "sunum",
        "uçuşum": "uçuş",
        "uçuşu": "uçuş",
        "etkinliğim": "etkinlik",
        "etkinliği": "etkinlik",
        "etkinliğimi": "etkinlik",
        "etkinlik": "etkinlik",
        "kahvaltım": "kahvaltı",
        "yemeğim": "yemek",
        "buluşmam": "buluşma",
        "buluşmayı": "buluşma",
        "mülakatım": "mülakat",
        "mülakatı": "mülakat",
        "pilatesim": "pilates",
        "yogam": "yoga",
        "antrenmanım": "antrenman",
        "antrenmanı": "antrenman",
        "ilacım": "ilaç",
        "ilacı": "ilaç",
        "ilacımı": "ilaç",
        "uçağım": "uçak",
        "trenim": "tren",
        "otobüsüm": "otobüs",
        "faturam": "fatura",
        "faturayı": "fatura",
        "ödemem": "ödeme",
        "ödemeyi": "ödeme",
        "ödevim": "ödev",
        "ödevi": "ödev",
        "projem": "proje",
        "projeyi": "proje",
        "kursum": "kurs",
        "kursu": "kurs",
        "etüdüm": "etüt",
        "etüdü": "etüt",
        "vizem": "vize",
        "vizeyi": "vize",
        "finalim": "final",
        "finali": "final",
        "nöbetim": "nöbet",
        "nöbeti": "nöbet",
        "alışverişim": "alışveriş",
        "düğünüm": "düğün",
        "nişanım": "nişan",
    }

    compound_last_map = {
        "maçım": "maçı",
        "maçımı": "maçı",
        "maçını": "maçı",
        "toplantım": "toplantısı",
        "toplantımı": "toplantısı",
        "toplantısını": "toplantısı",
        "toplantıyı": "toplantı",
        "randevum": "randevusu",
        "randevumu": "randevusu",
        "randevusunu": "randevusu",
        "randevusunun": "randevusu",
        "dersim": "dersi",
        "dersimi": "dersi",
        "dersini": "dersi",
        "dersinin": "dersi",
        "sınavım": "sınavı",
        "sınavını": "sınavı",
        "görüşmem": "görüşmesi",
        "görüşmemi": "görüşmesi",
        "görüşmesi": "görüşmesi",
        "görüşmesini": "görüşmesi",
        "sunumum": "sunumu",
        "sunumumu": "sunumu",
        "sunumunu": "sunumu",
        "mülakatım": "mülakatı",
        "mülakatı": "mülakatı",
        "antrenmanım": "antrenmanı",
        "antrenmanını": "antrenmanı",
        "antrenmanının": "antrenmanı",
        "yemeğim": "yemeği",
        "yemeğini": "yemeği",
        "yemeğinin": "yemeği",
        "buluşmam": "buluşması",
        "ödemem": "ödemesi",
        "ödemesini": "ödemesi",
        "faturam": "faturası",
        "faturasını": "faturası",
        "uçuşum": "uçuşu",
        "uçuşunu": "uçuşu",
        "ilacım": "ilacı",
        "ilacını": "ilacı",
        "sınavını": "sınavı",
        "kursunu": "kursu",
        "oyununu": "oyunu",
        "demosunu": "demosu",
        "koşuyu": "koşu",
        "planını": "planı",
        "programını": "programı",
    }

    last = tokens[-1]
    if len(tokens) == 1 and last in single_word_map:
        tokens[-1] = single_word_map[last]
    elif len(tokens) > 1 and last in compound_last_map:
        tokens[-1] = compound_last_map[last]
    else:
        for suffix in ("'ı", "'i", "'u", "'ü", "'yı", "'yi", "'yu", "'yü"):
            if last.endswith(suffix) and len(last) > len(suffix) + 2:
                tokens[-1] = last[: -len(suffix)]
                break

    cleaned = " ".join(tokens).strip()
    return turkish_title(cleaned)
