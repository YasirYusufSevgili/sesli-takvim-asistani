# Türkçe Akıllı Takvim ve Sesli Asistan

Türkçe sesli veya yazılı komutlarla takvime etkinlik ekleyen, etkinlik saatinden önce sesli hatırlatma yapan, gün başlangıcında o günkü programı kronolojik olarak sesli özetleyen ve tüm geliştirme/test/CI süreci GitHub deposuna bağlı modüler bir akıllı takvim asistanıdır.

Çekirdek uygulama (Türkçe NLU sınıflandırıcısı, zaman ayrıştırıcısı, SQLite deposu, arka plan zamanlayıcısı, CLI ve Web arayüzü) harici zorunlu bağımlılık olmadan doğrudan Python standart kütüphanesi ile çalışır; mikrofon/ses çıkışı için isteğe bağlı yerel motorlar (`Vosk`, `faster-whisper`, `SpeechRecognition`, `macOS say`, `pyttsx3`, `espeak`) otomatik algılanır ve donanım yoksa güvenli metin/konsol yedeğine düşer.

---

## Mimari ve Dizin Yapısı

```text
sesli-takvim-asistani/
├── .github/
│   └── workflows/
│       └── ci.yml                  # GitHub Actions CI: sözdizimi, eğitim doğrulaması ve pytest
├── app/
│   ├── __init__.py
│   ├── assistant.py                # Çok turlu teyit, çakışma kontrolü ve niyet yönlendiricisi
│   ├── cli.py                      # Etkileşimli CLI (REPL), tekil komut ve daemon servisi
│   ├── config.py                   # .env ve ortam değişkeni yükleyici
│   └── web.py                      # Zaman simülasyonlu Web UI ve JSON REST API
├── artifacts/
│   └── .gitkeep                    # Eğitilen model ağırlıkları (.gitignore ile hariç tutulur)
├── dataset/
│   └── calendar_commands.jsonl     # 6 niyetli, çeşitli Türkçe saat/hatırlatma eğitim veri seti
├── nlu/
│   ├── __init__.py
│   ├── model.py                    # Saf Python TF-IDF + Çok Sınıflı Lojistik Regresyon modeli
│   ├── normalizer.py               # Türkçe küçük/büyük harf, sayı dönüşümü ve saat eki kuralları
│   ├── pipeline.py                 # Model tahmini + dil koruma kuralları + slot birleştirme
│   ├── schemas.py                  # Niyetler ve ParsedCommand / TimeParseResult şemaları
│   ├── time_parser.py              # Tarih, saat aralığı, göreli hatırlatma ve 24s çözücüsü
│   └── train.py                    # Eğitim, stratifiye doğrulama, hata analizi ve raporlama
├── scheduler/
│   ├── __init__.py
│   ├── clock.py                    # Gerçek saat, simüle saat ve değiştirilebilir saat katmanı
│   └── service.py                  # Arka plan hatırlatma ve sabah brifingi zamanlayıcısı
├── storage/
│   ├── __init__.py
│   ├── database.py                 # SQLite şema başlatma (events, briefing_logs, settings)
│   └── repository.py               # Thread-safe CRUD, çakışma bulma ve hatırlatma kilidi
├── stt/
│   ├── __init__.py
│   └── recognizer.py               # Vosk, faster-whisper, SpeechRecognition + metin fallback
├── tts/
│   ├── __init__.py
│   └── speaker.py                  # macOS say, pyttsx3, espeak + konsol fallback
├── tests/
│   ├── __init__.py
│   ├── test_briefing_and_assistant.py
│   ├── test_nlu_and_time.py
│   └── test_storage_and_scheduler.py
├── .env.example
├── .gitignore
├── main.py                         # Ana CLI/Web/Daemon giriş noktası
├── pyproject.toml
├── requirements.txt
├── requirements-voice.txt
├── train.py                        # Model eğitim kısayolu
└── README.md
```

---

## Kurulum ve Ortam Değişkenleri

### 1. Sanal Ortam Oluşturma ve Kurulum

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Mikrofon ve çevrimdışı ses tanıma/seslendirme paketlerini de kurmak isterseniz:

```bash
# macOS'ta PyAudio gerekiyorsa önce: brew install portaudio
pip install -r requirements-voice.txt
```

### 2. Ortam Değişkenleri (`.env`)

```bash
cp .env.example .env
```

Başlıca ayarlar:

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `APP_TIMEZONE` | `Europe/Istanbul` | Takvim ve brifing saat dilimi |
| `DB_PATH` | `data/calendar.db` | Yerel SQLite veritabanı yolu |
| `MODEL_PATH` | `artifacts/intent_model.json` | Eğitilmiş NLU model dosyası |
| `DATASET_PATH` | `dataset/calendar_commands.jsonl` | Eğitim veri seti yolu |
| `MORNING_BRIEFING_TIME` | `08:00` | Gün başlangıcı sesli özet saati |
| `DEFAULT_REMINDER_MINUTES` | `30` | Saat belirtilmezse varsayılan hatırlatma süresi |
| `AUTO_BRIEFING_ON_STARTUP` | `true` | Sabah açılışında otomatik brifing okuma |
| `STT_PROVIDER` | `auto` | `auto`, `vosk`, `faster_whisper`, `speech_recognition`, `text` |
| `TTS_PROVIDER` | `auto` | `auto`, `macos_say`, `pyttsx3`, `espeak`, `console` |
| `TTS_VOICE` | `Yelda` | macOS `say` için Türkçe ses adı |
| `WEB_HOST` / `WEB_PORT` | `127.0.0.1` / `8080` | Web arayüzü adresi |

---

## Model Eğitimi ve Veri Setini Genişletme

Türkçe NLU modelini eğitmek ve doğrulama metriklerini görmek için:

```bash
python3 train.py --strict-min-accuracy 0.85
```

Bu komut:
1. `dataset/calendar_commands.jsonl` dosyasını doğrular,
2. %80 eğitim / %20 doğrulama ayrımı ile sınıf bazlı Precision/Recall/F1, hata analizi ve slot doğruluğunu yazdırır,
3. Nihai modeli `artifacts/intent_model.json` dosyasına ve raporu `artifacts/metrics.json` dosyasına kaydeder.

### Veri Setine Yeni Örnek Ekleme

`dataset/calendar_commands.jsonl` dosyasına yeni bir satır ekleyin:

```json
{"text": "Yarın akşam 19.00'da gitar dersim var 18.15'te uyar", "intent": "add_event_with_reminder", "reference_time": "2026-11-30T11:00:00", "slots": {"title": "Gitar Dersi", "day_offset": 1, "start_time": "19:00", "end_time": null, "reminder_time": "18:15"}}
```

Ardından tek komutla yeniden eğitin:

```bash
python3 train.py
```

---

## Uygulamayı Çalıştırma

### 1. Etkileşimli Terminal (CLI)

```bash
python3 main.py cli
```

CLI içinde kullanabileceğiniz özel komutlar:
- `/voice` — Mikrofondan sesli komut alır (mikrofon yoksa metin girişine düşer)
- `/list` / `/tomorrow` — Bugünkü veya yarınki etkinlikleri listeler
- `/briefing` — Sabah brifingini hemen sesli okur
- `/sim 2026-11-30 19:00` — Zaman simülasyonu ile hatırlatıcıyı anında test eder
- `/advance 30` — Simüle saati 30 dakika ileri alır
- `/realtime` — Gerçek sistem saatine döner
- `/settings morning_briefing_time 07:30` — Ayar günceller

### 2. Web Arayüzü (Görsel Takvim + Tarayıcı Mikrofonu + Zaman Simülatörü)

```bash
python3 main.py web --port 8080
```

Tarayıcıda `http://127.0.0.1:8080` adresini açarak etkinlikleri görebilir, **Mikrofon** butonuyla Türkçe sesli komut verebilir ve **Zaman Simülasyonu** panelinden saat 19:00 / 08:00 senaryolarını canlı test edebilirsiniz.

### 3. Arka Plan Zamanlayıcı Servisi (Daemon)

```bash
python3 main.py daemon
```

### 4. Tekil Komut

```bash
python3 main.py once "Takvim saat 8 9 arası maçım var 7 de bana hatırlat"
python3 main.py briefing
```

### 5. macOS Masaüstü Uygulaması ve Arka Plan Servisi (`Sesli Takvim.app`)

Uygulamayı Mac'inizde bilgisayar açılışında otomatik başlayan hafif bir arka plan servisi (`launchd`) ve çift tıklanabilir `Sesli Takvim.app` masaüstü uygulaması olarak kurmak için:

```bash
bash scripts/install_macos_app.sh
```

Bu kurulum:
- `~/Applications/Sesli Takvim.app` uygulamasını oluşturur (Dock'a sürükleyebilirsiniz),
- `~/Library/LaunchAgents/com.seslitakvim.asistan.plist` servisini başlatarak tarayıcı kapalıyken bile hatırlatma saatlerinde macOS `say` sesi ve Bildirim Merkezi uyarısı verir,
- Terminalde tek kelimelik `takvim` kısayolunu ekler:
  - `takvim durdur` — arka plan servisini durdurur
  - `takvim baslat` — arka plan servisini başlatır
  - `takvim durum` — servisin çalışıp çalışmadığını gösterir
  - `takvim ac` — `Sesli Takvim.app` penceresini açar

Servisi durdurmak ve uygulamayı kaldırmak için:

```bash
bash scripts/uninstall_macos_app.sh
```

---

## Örnek Sesli / Yazılı Senaryolar

1. **Hatırlatmalı etkinlik ekleme (bağlamsal saat çözümleme):**
   - Komut (saat 14:00 iken): `"Takvim saat 8 9 arası maçım var 7 de bana hatırlat"`
   - Çıkarım: `add_event_with_reminder` | `Maç` | `20:00 - 21:00` | Hatırlatma: `19:00`
   - Saat 19:00 olduğunda sesli uyarı: *"Saat 20.00'de maçın var, hatırlatmak istedim."*
2. **Yarın + göreli hatırlatma:**
   - Komut: `"Yarın 14 15 arası proje toplantısı ekle yarım saat önce uyar"`
   - Çıkarım: `day_offset=1` | `Proje Toplantısı` | `14:00 - 15:00` | Hatırlatma: `13:30`
3. **Belirsizlik çözümü:**
   - Komut: `"Yarın saat 8'de doktor randevusu ekle"`
   - Asistan teyit ister: *"Saat 08:00 sabah (08:00) mı yoksa akşam (20:00) mı olsun?"*
4. **Gün başlangıcı brifingi:**
   - Komut / saat 08:00: `"Bugünkü programımı söyle"`
   - Etkinlikler varsa kronolojik olarak özetler; yoksa *"Günaydın! Bugün için takviminde kayıtlı bir etkinlik bulunmuyor."* der.
5. **Güncelleme ve silme:**
   - `"Toplantıyı saat 16:00 olarak güncelle"`
   - `"Maçı iptal et"`

---

## Testleri Çalıştırma

```bash
# unittest ile (ek paket gerektirmez)
python3 -m unittest discover -s tests -v

# veya pytest ile
pytest -v
```

---

## Git ve GitHub İş Akışı

Bu depo, özellik dalı (feature branch) ve Pull Request tabanlı geliştirme akışına uygun hazırlanmıştır.

### Mevcut Branch Geçmişi

- `main`: Kararlı ana dal
- `feat/nlu-training`: Türkçe veri seti, normalizasyon, saat ayrıştırıcısı ve NLU eğitim hattı
- `feat/calendar-scheduler`: SQLite veritabanı deposu ve arka plan zamanlayıcı servisi
- `feat/voice-stt-tts`: STT, TTS, çok turlu asistan çekirdeği, CLI ve Web arayüzü
- `feat/github-workflow`: GitHub Actions CI, birim testleri ve dokümantasyon

### Uzak GitHub Deposuna Bağlama ve Push

GitHub'da yeni bir boş depo oluşturduktan sonra:

```bash
git remote add origin https://github.com/<kullanici-adin>/sesli-takvim-asistani.git
git push -u origin main
```

Tüm özellik dallarını da göndermek isterseniz:

```bash
git push origin --all
```

### Yeni Özellik Geliştirme Döngüsü

```bash
git checkout main
git pull origin main
git checkout -b feat/yeni-ozellik

# Değişiklikleri yaptıktan sonra test ve eğitim kontrolü:
python3 train.py --strict-min-accuracy 0.85
python3 -m unittest discover -s tests -v

git add .
git commit -m "feat: yeni özellik açıklaması"
git push -u origin feat/yeni-ozellik
```

Push sonrası `.github/workflows/ci.yml` otomatik çalışarak Python 3.11 ve 3.12 üzerinde model eğitimini ve tüm `pytest` testlerini doğrular.

---

## Sorun Giderme

- **Mikrofon çalışmıyor / PyAudio hatası:**
  - macOS'ta Sistem Ayarları -> Gizlilik ve Güvenlik -> Mikrofon izinlerini terminal/IDE için açın.
  - `PyAudio` derlenemiyorsa `brew install portaudio` kurduktan sonra tekrar yükleyin; ya da `STT_PROVIDER=text` ile doğrudan metin modunda çalıştırın.
- **Ses çıkışı yok (TTS çalışmıyor):**
  - macOS'ta Türkçe ses için Sistem Ayarları -> Erişilebilirlik -> Seslendirilen İçerik bölümünden `Yelda` sesini indirin (`say -v '?' | grep tr_TR`).
  - Sunucu veya ses kartsız ortamda `TTS_PROVIDER=console` kullanın; uygulama çökmeden konsola yazar.
- **Saat dilimi uyuşmazlığı:**
  - `.env` içinde `APP_TIMEZONE=Europe/Istanbul` olduğundan emin olun. Linux'ta `tzdata` eksikse zamanlayıcı otomatik UTC+3 yedeğini kullanır.
- **GitHub kimlik doğrulama hatası (`push` sırasında):**
  - `gh auth login` ile GitHub CLI oturumu açın veya HTTPS yerine SSH anahtarı (`git@github.com:...`) kullanın.
