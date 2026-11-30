"""Türkçe metin seslendirme (TTS) sağlayıcıları ve güvenli konsol yedeği."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class TTSResult:
    """Seslendirme işleminin sonucunu temsil eder."""

    spoken: bool
    provider: str
    text: str
    error: Optional[str] = None


class TTSProvider(ABC):
    """Ses çıkış arayüzü."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Sağlayıcının bu ortamda çalışıp çalışamayacağını döndürür."""

    @abstractmethod
    def speak(self, text: str) -> TTSResult:
        """Verilen metni seslendirir (veya yedek olarak ekrana yazar)."""


class ConsoleTTS(TTSProvider):
    """Ses cihazı olmadığında veya testlerde kullanılan güvenli konsol çıktısı."""

    name = "console"

    def __init__(self, echo: bool = True) -> None:
        self.echo = echo
        self.spoken_history: list[str] = []
        self._lock = threading.Lock()

    def is_available(self) -> bool:
        return True

    def speak(self, text: str) -> TTSResult:
        with self._lock:
            self.spoken_history.append(text)
        if self.echo:
            print(f"[Asistan Sesli] {text}")
        return TTSResult(spoken=False, provider=self.name, text=text)


class MacOSSayTTS(TTSProvider):
    """macOS yerleşik `say` komutu ile Türkçe seslendirme sağlar."""

    name = "macos_say"

    def __init__(self, voice: str = "Yelda") -> None:
        self.voice = voice
        self._resolved_voice: Optional[str] = None
        self._lock = threading.Lock()

    def is_available(self) -> bool:
        return sys.platform == "darwin" and shutil.which("say") is not None

    def _pick_voice(self) -> Optional[str]:
        if self._resolved_voice is not None:
            return self._resolved_voice or None
        try:
            proc = subprocess.run(
                ["say", "-v", "?"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            voices_output = proc.stdout
            if self.voice and self.voice in voices_output:
                self._resolved_voice = self.voice
            elif "Yelda" in voices_output:
                self._resolved_voice = "Yelda"
            else:
                self._resolved_voice = ""
        except Exception:
            self._resolved_voice = ""
        return self._resolved_voice or None

    def speak(self, text: str) -> TTSResult:
        if not self.is_available():
            return ConsoleTTS().speak(text)
        try:
            cmd = ["say"]
            voice = self._pick_voice()
            if voice:
                cmd.extend(["-v", voice])
            cmd.append(text)
            with self._lock:
                subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=20)
            return TTSResult(spoken=True, provider=self.name, text=text)
        except Exception as exc:
            print(f"[Asistan Sesli - Yedek] {text}")
            return TTSResult(spoken=False, provider="console_fallback", text=text, error=str(exc))


class Pyttsx3TTS(TTSProvider):
    """Çapraz platform çevrimdışı pyttsx3 seslendirme sağlayıcısı."""

    name = "pyttsx3"

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def is_available(self) -> bool:
        return importlib.util.find_spec("pyttsx3") is not None

    def speak(self, text: str) -> TTSResult:
        if not self.is_available():
            return ConsoleTTS().speak(text)
        try:
            import pyttsx3  # type: ignore[import-not-found]

            with self._lock:
                engine = pyttsx3.init()
                for voice in engine.getProperty("voices"):
                    v_info = f"{getattr(voice, 'id', '')} {getattr(voice, 'name', '')}".lower()
                    if "tr" in v_info or "yelda" in v_info or "turkish" in v_info:
                        engine.setProperty("voice", voice.id)
                        break
                engine.say(text)
                engine.runAndWait()
            return TTSResult(spoken=True, provider=self.name, text=text)
        except Exception as exc:
            print(f"[Asistan Sesli - Yedek] {text}")
            return TTSResult(spoken=False, provider="console_fallback", text=text, error=str(exc))


class EspeakTTS(TTSProvider):
    """Linux/macOS espeak/espeak-ng Türkçe TTS sağlayıcısı."""

    name = "espeak"

    def __init__(self) -> None:
        self._bin = shutil.which("espeak-ng") or shutil.which("espeak")
        self._lock = threading.Lock()

    def is_available(self) -> bool:
        return self._bin is not None

    def speak(self, text: str) -> TTSResult:
        if not self._bin:
            return ConsoleTTS().speak(text)
        try:
            with self._lock:
                subprocess.run([self._bin, "-v", "tr", text], check=True, capture_output=True, timeout=20)
            return TTSResult(spoken=True, provider=self.name, text=text)
        except Exception as exc:
            print(f"[Asistan Sesli - Yedek] {text}")
            return TTSResult(spoken=False, provider="console_fallback", text=text, error=str(exc))


def create_tts_provider(provider_name: str = "auto", voice: str = "Yelda") -> TTSProvider:
    """Yapılandırmaya göre uygun TTS motorunu seçer; yoksa konsol yedeğine düşer."""
    name = (provider_name or "auto").strip().lower()
    if name in {"console", "none", "silent"}:
        return ConsoleTTS(echo=(name == "console"))

    candidates: list[TTSProvider]
    if name == "macos_say":
        candidates = [MacOSSayTTS(voice=voice)]
    elif name == "pyttsx3":
        candidates = [Pyttsx3TTS()]
    elif name == "espeak":
        candidates = [EspeakTTS()]
    else:
        candidates = [
            MacOSSayTTS(voice=voice),
            Pyttsx3TTS(),
            EspeakTTS(),
        ]

    for cand in candidates:
        if cand.is_available():
            return cand
    return ConsoleTTS()
