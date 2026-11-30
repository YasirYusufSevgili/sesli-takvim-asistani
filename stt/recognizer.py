"""Türkçe ses tanıma (STT) sağlayıcıları ve mikrofon yoksa metin girişi yedeği."""

from __future__ import annotations

import importlib.util
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class STTResult:
    """Konuşma tanıma sonucunu ve kullanılan sağlayıcı bilgisini taşır."""

    text: str
    provider: str
    used_fallback: bool = False
    error: Optional[str] = None


class STTProvider(ABC):
    """Ses-metin dönüştürücü arayüzü."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Bu sağlayıcının mevcut ortamda çalışabilir olup olmadığını döndürür."""

    @abstractmethod
    def listen(self, prompt: str = "Komutunuzu söyleyin (veya yazın): ") -> STTResult:
        """Mikrofondan ses alır (veya destek yoksa metin girişine düşer)."""


class TextFallbackSTT(STTProvider):
    """Mikrofon veya STT kütüphanesi olmadığında güvenli terminal metin girişi sağlar."""

    name = "text_fallback"

    def is_available(self) -> bool:
        return True

    def listen(self, prompt: str = "Komutunuzu yazın: ") -> STTResult:
        try:
            text = input(prompt).strip()
        except EOFError:
            text = ""
        return STTResult(text=text, provider=self.name, used_fallback=True)


class SpeechRecognitionSTT(STTProvider):
    """SpeechRecognition (Google Web Speech tr-TR) ile mikrofon dinleyicisi."""

    name = "speech_recognition"

    def __init__(self, language: str = "tr-TR", timeout: int = 6, phrase_time_limit: int = 12) -> None:
        self.language = language
        self.timeout = timeout
        self.phrase_time_limit = phrase_time_limit

    def is_available(self) -> bool:
        return importlib.util.find_spec("speech_recognition") is not None

    def listen(self, prompt: str = "Dinleniyor (Türkçe konuşabilirsiniz)... ") -> STTResult:
        if not self.is_available():
            return TextFallbackSTT().listen(prompt)
        try:
            import speech_recognition as sr  # type: ignore[import-not-found]

            recognizer = sr.Recognizer()
            with sr.Microphone() as source:
                print(prompt)
                recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = recognizer.listen(
                    source,
                    timeout=self.timeout,
                    phrase_time_limit=self.phrase_time_limit,
                )
            text = recognizer.recognize_google(audio, language=self.language)
            return STTResult(text=str(text).strip(), provider=self.name, used_fallback=False)
        except Exception as exc:
            fallback = TextFallbackSTT().listen("Mikrofon kullanılamadı, komutunuzu yazın: ")
            fallback.error = str(exc)
            return fallback


class VoskOfflineSTT(STTProvider):
    """Vosk ile tamamen çevrimdışı Türkçe ses tanıma sağlayıcısı."""

    name = "vosk"

    def __init__(self, model_path: str | Path, sample_rate: int = 16000, duration_seconds: float = 5.0) -> None:
        self.model_path = Path(model_path) if model_path else Path("")
        self.sample_rate = sample_rate
        self.duration_seconds = duration_seconds

    def is_available(self) -> bool:
        return (
            bool(str(self.model_path))
            and self.model_path.exists()
            and importlib.util.find_spec("vosk") is not None
            and importlib.util.find_spec("sounddevice") is not None
        )

    def listen(self, prompt: str = "Çevrimdışı Vosk dinliyor (konuşun)... ") -> STTResult:
        if not self.is_available():
            return TextFallbackSTT().listen(prompt)
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
            from vosk import KaldiRecognizer, Model  # type: ignore[import-not-found]

            model = Model(str(self.model_path))
            rec = KaldiRecognizer(model, self.sample_rate)
            print(prompt)
            frames = int(self.duration_seconds * self.sample_rate)
            audio = sd.rec(frames, samplerate=self.sample_rate, channels=1, dtype="int16")
            sd.wait()
            rec.AcceptWaveform(audio.tobytes())
            payload = json.loads(rec.FinalResult())
            return STTResult(text=str(payload.get("text", "")).strip(), provider=self.name, used_fallback=False)
        except Exception as exc:
            fallback = TextFallbackSTT().listen("Vosk dinleme başarısız, komutunuzu yazın: ")
            fallback.error = str(exc)
            return fallback


class FasterWhisperSTT(STTProvider):
    """faster-whisper ile yerel Türkçe konuşma tanıma sağlayıcısı."""

    name = "faster_whisper"

    def __init__(self, model_size: str = "small", sample_rate: int = 16000, duration_seconds: float = 5.0) -> None:
        self.model_size = model_size
        self.sample_rate = sample_rate
        self.duration_seconds = duration_seconds
        self._model = None

    def is_available(self) -> bool:
        return (
            importlib.util.find_spec("faster_whisper") is not None
            and importlib.util.find_spec("sounddevice") is not None
            and importlib.util.find_spec("numpy") is not None
        )

    def listen(self, prompt: str = "Whisper dinliyor (konuşun)... ") -> STTResult:
        if not self.is_available():
            return TextFallbackSTT().listen(prompt)
        try:
            import numpy as np  # type: ignore[import-not-found]
            import sounddevice as sd  # type: ignore[import-not-found]
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            if self._model is None:
                self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
            print(prompt)
            frames = int(self.duration_seconds * self.sample_rate)
            audio = sd.rec(frames, samplerate=self.sample_rate, channels=1, dtype="float32")
            sd.wait()
            flat = np.squeeze(audio)
            segments, _ = self._model.transcribe(flat, language="tr")
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return STTResult(text=text, provider=self.name, used_fallback=False)
        except Exception as exc:
            fallback = TextFallbackSTT().listen("Whisper dinleme başarısız, komutunuzu yazın: ")
            fallback.error = str(exc)
            return fallback


def create_stt_provider(
    provider_name: str = "auto",
    vosk_model_path: str = "",
    whisper_model_size: str = "small",
) -> STTProvider:
    """Yapılandırmaya göre en uygun STT sağlayıcısını döndürür; yoksa metin yedeğine düşer."""
    name = (provider_name or "auto").strip().lower()
    if name in {"text", "text_fallback", "fallback"}:
        return TextFallbackSTT()

    candidates: list[STTProvider]
    if name == "vosk":
        candidates = [VoskOfflineSTT(model_path=vosk_model_path)]
    elif name == "faster_whisper":
        candidates = [FasterWhisperSTT(model_size=whisper_model_size)]
    elif name == "speech_recognition":
        candidates = [SpeechRecognitionSTT()]
    else:
        candidates = [
            VoskOfflineSTT(model_path=vosk_model_path),
            FasterWhisperSTT(model_size=whisper_model_size),
            SpeechRecognitionSTT(),
        ]

    for cand in candidates:
        if cand.is_available():
            return cand
    return TextFallbackSTT()
